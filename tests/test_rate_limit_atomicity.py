"""Real-Redis proofs for atomic rate-limit admission and fixed-window expiry.

These tests talk to the configured test Redis directly, constructing
``redis.Redis`` / ``redis.asyncio.Redis`` themselves. The autouse fixture only
replaces the application's client factory, so a direct client is the only way
to observe the atomic primitive. Each test owns unique keys and deletes them in
``finally``.

The subject is one server-side operation per decision: exactly the configured
number of concurrent decisions is admitted, an existing bucket refuses with a
positive window, continuing traffic does not extend the deadline, and the
configured fail-open/fail-closed arms never touch a successful window.
"""

import asyncio
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from uuid import uuid4

import redis as redis_sync
import redis.asyncio as redis_async

from mkobi.config import get_config
from mkobi.core.security import AsyncRateLimiter, RateLimiter


def _sync_client() -> redis_sync.Redis:
    settings = get_config().redis
    return redis_sync.Redis(
        host=settings.host,
        port=settings.port,
        db=settings.db,
        password=settings.password,
        decode_responses=True,
    )


def _async_client() -> redis_async.Redis:
    settings = get_config().redis
    return redis_async.Redis(
        host=settings.host,
        port=settings.port,
        db=settings.db,
        password=settings.password,
        decode_responses=True,
    )


def _unique_key(label: str) -> str:
    return f"test:atomic:{label}:{uuid4().hex}"


class _SyncOutage:
    """Synchronous Redis double whose single command raises, modelling an outage."""

    def eval(self, *args: Any, **kwargs: Any) -> Any:
        raise ConnectionError("redis unavailable")


class _AsyncOutage:
    """Asynchronous Redis double whose single command raises, modelling an outage."""

    async def eval(self, *args: Any, **kwargs: Any) -> Any:
        raise ConnectionError("redis unavailable")


def test_sync_concurrent_decisions_do_not_exceed_the_bound() -> None:
    """A synchronised sync burst admits exactly ``max_attempts`` decisions."""
    client = _sync_client()
    key = _unique_key("sync-burst")
    max_attempts, ttl, burst = 5, 30, 20
    limiter = RateLimiter(client)
    barrier = threading.Barrier(burst)

    def decide(_: int) -> tuple[bool, int | None]:
        barrier.wait(timeout=10)
        return limiter.check_rate_limit(key, max_attempts, ttl)

    try:
        with ThreadPoolExecutor(max_workers=burst) as pool:
            results = list(pool.map(decide, range(burst)))
        allowed = sum(1 for is_allowed, _retry in results if is_allowed)
        assert allowed == max_attempts
        assert int(client.get(key)) == max_attempts
    finally:
        client.delete(key)
        client.close()


async def test_async_concurrent_decisions_do_not_exceed_the_bound() -> None:
    """A gathered async burst admits exactly ``max_attempts`` decisions."""
    client = _async_client()
    key = _unique_key("async-burst")
    max_attempts, ttl, burst = 5, 30, 20
    limiter = AsyncRateLimiter(client)
    try:
        results = await asyncio.gather(
            *(
                limiter.check_rate_limit(key, max_attempts, ttl)
                for _ in range(burst)
            )
        )
        allowed = sum(1 for is_allowed, _retry in results if is_allowed)
        assert allowed == max_attempts
        assert int(await client.get(key)) == max_attempts
    finally:
        await client.delete(key)
        await client.aclose()


async def test_pre_seeded_near_limit_bucket_admits_one_then_refuses() -> None:
    """A surviving bucket one short of the limit admits one, then refuses."""
    client = _async_client()
    key = _unique_key("near-limit")
    max_attempts, ttl = 5, 30
    limiter = AsyncRateLimiter(client)
    try:
        await client.set(key, str(max_attempts - 1), ex=ttl)
        allowed, retry = await limiter.check_rate_limit(key, max_attempts, ttl)
        assert allowed is True
        assert retry is None
        assert int(await client.get(key)) == max_attempts

        allowed, retry = await limiter.check_rate_limit(key, max_attempts, ttl)
        assert allowed is False
        assert retry is not None and 0 < retry <= ttl
        assert int(await client.get(key)) == max_attempts, "refusal must not increment"
    finally:
        await client.delete(key)
        await client.aclose()


async def test_rate_limit_window_expires_while_traffic_continues() -> None:
    """Traffic does not extend the deadline; expiry starts a fresh window."""
    client = _async_client()
    key = _unique_key("window")
    max_attempts, ttl = 1000, 3
    limiter = AsyncRateLimiter(client)
    try:
        allowed, _ = await limiter.check_rate_limit(key, max_attempts, ttl)
        assert allowed is True
        previous_pttl = await client.pttl(key)
        assert previous_pttl > 0

        # Continuing allowed traffic inside the window must not refresh it.
        for _ in range(6):
            await asyncio.sleep(0.1)
            allowed, _ = await limiter.check_rate_limit(key, max_attempts, ttl)
            assert allowed is True
            current_pttl = await client.pttl(key)
            assert 0 <= current_pttl <= previous_pttl
            previous_pttl = current_pttl

        assert int(await client.get(key)) > 1, "traffic must keep counting"

        # After the fixed deadline the next allowed decision starts afresh.
        await asyncio.sleep(ttl)
        allowed, _ = await limiter.check_rate_limit(key, max_attempts, ttl)
        assert allowed is True
        assert int(await client.get(key)) == 1
        assert await client.pttl(key) > 0
    finally:
        await client.delete(key)
        await client.aclose()


async def test_legacy_counter_without_expiry_gains_a_bounded_lifetime() -> None:
    """A bucket seeded before the atomic form gains a window, keeping its count.

    This is the rollback property: counters written by the old limiter have no
    TTL. Both the allowed and the refused decision must give such a bucket the
    configured lifetime without losing the traffic already recorded.
    """
    client = _async_client()
    key = _unique_key("legacy")
    max_attempts, ttl = 5, 30
    limiter = AsyncRateLimiter(client)
    try:
        # (a) An allowed decision increments and bounds a legacy bucket.
        await client.set(key, "3")
        assert await client.pttl(key) == -1

        allowed, retry = await limiter.check_rate_limit(key, max_attempts, ttl)
        assert allowed is True
        assert retry is None
        assert int(await client.get(key)) == 4
        assert await client.pttl(key) > 0

        # (b) A refused decision keeps the count and bounds a legacy bucket.
        await client.delete(key)
        await client.set(key, str(max_attempts))
        assert await client.pttl(key) == -1

        allowed, retry = await limiter.check_rate_limit(key, max_attempts, ttl)
        assert allowed is False
        assert retry is not None and 0 < retry <= ttl
        assert int(await client.get(key)) == max_attempts, "refusal must not increment"
        assert await client.pttl(key) > 0
    finally:
        await client.delete(key)
        await client.aclose()


def test_fail_closed_returns_the_window_on_outage() -> None:
    """The fail-closed arm refuses with the configured window, no Redis op."""
    limiter = RateLimiter(_SyncOutage(), fail_closed=True)
    allowed, retry = limiter.check_rate_limit("test:atomic:outage", 5, 42)
    assert allowed is False
    assert retry == 42


async def test_fail_open_allows_on_outage_without_extending_a_window() -> None:
    """The fail-open arm allows on outage and never extends a live window."""
    limiter = AsyncRateLimiter(_AsyncOutage(), fail_closed=False)
    allowed, retry = await limiter.check_rate_limit("test:atomic:outage", 5, 42)
    assert allowed is True
    assert retry is None

    client = _async_client()
    key = _unique_key("outage-window")
    ttl = 30
    try:
        real = AsyncRateLimiter(client)
        allowed, _ = await real.check_rate_limit(key, 5, ttl)
        assert allowed is True
        before = await client.pttl(key)
        assert before > 0

        outage_limiter = AsyncRateLimiter(_AsyncOutage(), fail_closed=False)
        allowed, retry = await outage_limiter.check_rate_limit(key, 5, ttl)
        assert allowed is True
        assert retry is None

        after = await client.pttl(key)
        assert after <= before, "an outage must not extend a successful window"
    finally:
        await client.delete(key)
        await client.aclose()


async def test_caller_namespaces_limits_and_ttls_are_preserved() -> None:
    """Auth, telemetry, and both upload namespaces keep their contracts."""
    from mkobi.api.routes.auth import _identifier_digest, _rate_limit_keys
    from mkobi.models.ingestion_batch import managed_upload_attempt_allowance

    peer_key, identifier_key = _rate_limit_keys(
        "login", "203.0.113.7", _identifier_digest("contract@example.com")
    )
    assert peer_key == "login:203.0.113.7"
    assert identifier_key.startswith("login:id:")

    refresh_peer, refresh_id = _rate_limit_keys(
        "refresh", None, _identifier_digest("refresh-cookie")
    )
    assert refresh_peer == "refresh:unknown"
    assert refresh_id.startswith("refresh:id:")

    register_peer, register_id = _rate_limit_keys(
        "register-request", "203.0.113.8", _identifier_digest("reg@example.com")
    )
    assert register_peer == "register-request:203.0.113.8"
    assert register_id.startswith("register-request:id:")

    managed_max = managed_upload_attempt_allowance(64, 1)
    cases = [
        (f"login:id:{_identifier_digest(uuid4().hex)}", 5, 300),
        (f"refresh:id:{_identifier_digest(uuid4().hex)}", 10, 300),
        (f"register-request:id:{_identifier_digest(uuid4().hex)}", 3, 3600),
        (f"client-errors:{uuid4().hex}", 100, 3600),
        (f"upload:{uuid4()}", 100, 3600),
        (f"managed-upload:{uuid4()}", managed_max, 3600),
    ]

    client = _async_client()
    limiter = AsyncRateLimiter(client)
    try:
        for key, max_attempts, ttl in cases:
            for _ in range(max_attempts):
                allowed, retry = await limiter.check_rate_limit(key, max_attempts, ttl)
                assert allowed is True, key
                assert retry is None, key
            allowed, retry = await limiter.check_rate_limit(key, max_attempts, ttl)
            assert allowed is False, key
            assert retry is not None and 0 < retry <= ttl, key
    finally:
        for key, _max_attempts, _ttl in cases:
            await client.delete(key)
        await client.aclose()
