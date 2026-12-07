"""Tests for the issuer-local credential holder and its Redis locator registry.

The store no longer writes plaintext to Redis. These tests pin the split:
:class:`TempPasswordHolder` owns the plaintext in process memory, and the
store's Redis side carries a fixed opaque marker only.
"""

import asyncio
import logging
import os

import pytest

from mkobi.core.temp_password_store import (
    _LOCATOR_KEY_PREFIX,
    _LOCATOR_MARKER,
    TempPasswordHolder,
    TempPasswordStore,
    TempPasswordStoreUnavailableError,
)


class _CollectorHandler(logging.Handler):
    """A handler that keeps every record it is given."""

    def __init__(self, records: list[logging.LogRecord], level: int) -> None:
        super().__init__(level=level)
        self._records = records

    def emit(self, record: logging.LogRecord) -> None:
        self._records.append(record)


class _LogCollector:
    """Attach a collector handler to a logger and restore its state on exit.

    The test tier runs with ``LOGGING__LEVEL=WARNING``, so an ``INFO`` record is
    dropped before it reaches any handler unless the emitting logger's level is
    raised for the duration of the capture.
    """

    def __init__(self, logger_name: str, level: int) -> None:
        self.records: list[logging.LogRecord] = []
        self._logger = logging.getLogger(logger_name)
        self._level = level
        self._original_level = self._logger.level
        self._was_disabled = self._logger.disabled
        self._handler = _CollectorHandler(self.records, level)

    def __enter__(self) -> list[logging.LogRecord]:
        self._logger.addHandler(self._handler)
        self._logger.setLevel(self._level)
        self._logger.disabled = False
        return self.records

    def __exit__(self, *exc_info: object) -> None:
        self._logger.removeHandler(self._handler)
        self._logger.setLevel(self._original_level)
        self._logger.disabled = self._was_disabled


class _FakeClock:
    """Controllable monotonic clock."""

    def __init__(self, start: float = 1_000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class LocatorRedis:
    """Stateful in-memory Redis double for the locator registry."""

    def __init__(self) -> None:
        self.data: dict[str, str] = {}
        self.ttls: dict[str, int | None] = {}

    async def set(self, key: str, value: str, ex: int | None = None) -> None:
        self.data[key] = value
        self.ttls[key] = ex

    async def getdel(self, key: str) -> str | None:
        """Atomically read and delete, mirroring Redis ``GETDEL``.

        The single ``await`` sits before the read, so concurrent claimants can
        interleave up to the command boundary, but the read-then-delete pair is
        one uninterrupted block -- the same atomicity the server provides.
        """
        await asyncio.sleep(0)
        if key not in self.data:
            return None
        self.ttls.pop(key, None)
        return self.data.pop(key)


class _FailingSetRedis(LocatorRedis):
    """Locator registry whose publish fails."""

    async def set(self, key: str, value: str, ex: int | None = None) -> None:
        raise RuntimeError("redis unavailable")


class _FaultingClaimRedis(LocatorRedis):
    """Locator registry whose claim fails."""

    async def getdel(self, key: str) -> str | None:
        raise RuntimeError("redis unavailable")


class TestTempPasswordStore:
    """Constructor, configuration and the no-revocation tripwire."""

    def test_init_with_defaults(self) -> None:
        """TempPasswordStore should initialize with default TTL of 86400 seconds."""
        store = TempPasswordStore(LocatorRedis())
        assert store.ttl_seconds == 86400

    def test_init_with_custom_ttl(self) -> None:
        """TempPasswordStore should accept custom TTL."""
        store = TempPasswordStore(LocatorRedis(), ttl_seconds=3600)
        assert store.ttl_seconds == 3600

    def test_ttl_setting_is_pinned_as_the_accepted_window(self) -> None:
        """Pin the accepted credential window to the configured TTL surface.

        The TTL is the only expiry and the accepted risk is scoped by this
        value (24 hours by default). Asserting the default alone would not
        notice a silent change to the setting's own default, so this pins both
        the settings-level default and the value the store resolves through
        ``get_config()``.
        """
        from mkobi.config import get_config

        config = get_config()
        assert config.temp_password_ttl_seconds == 86400
        store = TempPasswordStore(
            LocatorRedis(), ttl_seconds=config.temp_password_ttl_seconds
        )
        assert store.ttl_seconds == config.temp_password_ttl_seconds

    def test_store_exposes_no_revocation_method(self) -> None:
        """Pin that the store has no way to revoke a live credential.

        The TTL is the sole expiry: no method removes a token before it expires.
        This is a tripwire against a silent revocation surface appearing, not a
        proof of correctness.
        """
        for name in ("revoke", "delete", "invalidate"):
            assert not hasattr(TempPasswordStore, name), (
                f"TempPasswordStore gained a revocation surface '{name}'; "
                "the accepted risk (TTL as sole expiry) is being changed"
            )

    def test_store_holds_its_own_holder_when_none_is_injected(self) -> None:
        """A standalone store owns a holder, so lifespan-less clients work."""
        store = TempPasswordStore(LocatorRedis())
        assert isinstance(store.holder, TempPasswordHolder)


class TestLocatorOnlyRedisContent:
    """Redis receives opaque locator data and never the credential."""

    @pytest.mark.asyncio
    async def test_store_writes_only_an_opaque_locator(self) -> None:
        """The only key is the handle; the only value is the fixed marker."""
        redis = LocatorRedis()
        store = TempPasswordStore(redis, ttl_seconds=3600)
        token = "fixtureHandle1a2b3c"
        password = "TempPassFixture123"

        assert await store.store(token, password) is True

        assert list(redis.data) == [f"{_LOCATOR_KEY_PREFIX}{token}"]
        assert redis.data[f"{_LOCATOR_KEY_PREFIX}{token}"] == _LOCATOR_MARKER
        assert redis.ttls[f"{_LOCATOR_KEY_PREFIX}{token}"] == 3600
        for key, value in redis.data.items():
            assert password not in key
            assert password not in value
        # The legacy plaintext namespace must not be used by this store.
        assert not any(key.startswith("temp_pwd:") for key in redis.data)

    @pytest.mark.asyncio
    async def test_store_and_retrieve_returns_the_password_once(self) -> None:
        """The plaintext travels through memory, not through Redis."""
        redis = LocatorRedis()
        store = TempPasswordStore(redis, ttl_seconds=3600)
        token = "test_token_abc123"
        password = "TempPass123!"

        assert await store.store(token, password) is True
        assert await store.retrieve(token) == password
        assert await store.retrieve(token) is None
        assert redis.data == {}
        assert len(store.holder) == 0

    @pytest.mark.asyncio
    async def test_retrieve_consumes_the_locator_before_returning(self) -> None:
        """A successful claim leaves neither the locator nor the holder entry."""
        redis = LocatorRedis()
        store = TempPasswordStore(redis)
        token = "single_use_token"

        await store.store(token, "OneTimePass")

        assert await store.retrieve(token) == "OneTimePass"
        assert f"{_LOCATOR_KEY_PREFIX}{token}" not in redis.data
        assert token not in store.holder


class TestMissingExpiredAndForeignHandles:
    """Every non-claimable handle state answers as "not found"."""

    @pytest.mark.asyncio
    async def test_retrieve_nonexistent_returns_none(self) -> None:
        """An unknown handle is not found."""
        store = TempPasswordStore(LocatorRedis())
        assert await store.retrieve("nonexistent_token") is None

    @pytest.mark.asyncio
    async def test_previous_process_locator_is_not_found_and_is_consumed(self) -> None:
        """A locator without a local entry claims nothing, and is spent."""
        redis = LocatorRedis()
        token = "previous_process_handle"
        # Only the locator survives; the plaintext died with the old process.
        redis.data[f"{_LOCATOR_KEY_PREFIX}{token}"] = _LOCATOR_MARKER

        store = TempPasswordStore(redis, holder=TempPasswordHolder())

        assert await store.retrieve(token) is None
        assert redis.data == {}

    @pytest.mark.asyncio
    async def test_expired_holder_entry_is_not_found(self) -> None:
        """A holder entry past its monotonic deadline is not returned."""
        clock = _FakeClock()
        redis = LocatorRedis()
        store = TempPasswordStore(
            redis, ttl_seconds=60, holder=TempPasswordHolder(clock=clock)
        )
        token = "expiring_handle"

        assert await store.store(token, "ExpiringPass1") is True
        clock.advance(60)

        assert await store.retrieve(token) is None
        assert redis.data == {}
        assert len(store.holder) == 0

    @pytest.mark.asyncio
    async def test_legacy_plaintext_value_is_not_returned(self) -> None:
        """A non-marker value at the locator key is refused, not echoed.

        A value that is not the store's marker (a legacy plaintext written by a
        process that has not been upgraded, or corruption) must never be handed
        back as a credential.
        """
        redis = LocatorRedis()
        token = "legacy_value_handle"
        redis.data[f"{_LOCATOR_KEY_PREFIX}{token}"] = "LegacyPlaintext1"

        store = TempPasswordStore(redis)

        assert await store.retrieve(token) is None
        assert redis.data == {}


class TestFailurePaths:
    """Write failures fail open; claim failures fail loud."""

    @pytest.mark.asyncio
    async def test_store_publish_failure_discards_the_holder_entry(self) -> None:
        """A faulted publish returns False and leaves no phantom credential."""
        store = TempPasswordStore(_FailingSetRedis())

        assert await store.store("token", "password") is False
        assert len(store.holder) == 0
        # No local credential can be claimed afterwards.
        assert await store.retrieve("token") is None

    @pytest.mark.asyncio
    async def test_store_never_raises_on_publish_fault(self) -> None:
        """The write contract stays fail-open: it reports, it never raises."""
        store = TempPasswordStore(_FailingSetRedis())
        result = await store.store("token", "password")
        assert result is False

    @pytest.mark.asyncio
    async def test_retrieve_raises_on_claim_fault(self) -> None:
        """A claim fault raises the typed error, never a silent "not found"."""
        store = TempPasswordStore(_FaultingClaimRedis())

        with pytest.raises(TempPasswordStoreUnavailableError):
            await store.retrieve("token")

    @pytest.mark.asyncio
    async def test_retrieve_absent_key_returns_none_without_fault(self) -> None:
        """Control for the fault test: a healthy absent key is None, not raising."""
        store = TempPasswordStore(LocatorRedis())
        assert await store.retrieve("never_stored_token") is None


class TestHolderBound:
    """The holder refuses cleanly at its bound."""

    @pytest.mark.asyncio
    async def test_holder_at_capacity_refuses_without_corrupting_entries(self) -> None:
        """A full holder refuses the new entry and keeps the existing one."""
        holder = TempPasswordHolder(capacity=1)

        assert holder.put("first", "FirstPass123", 60) is True
        assert holder.put("second", "SecondPass123", 60) is False

        assert len(holder) == 1
        assert holder.pop("first") == "FirstPass123"

    @pytest.mark.asyncio
    async def test_store_reports_false_when_the_holder_is_full(self) -> None:
        """A full holder maps to the existing ``credential_stored: false`` contract."""
        redis = LocatorRedis()
        store = TempPasswordStore(
            redis, ttl_seconds=60, holder=TempPasswordHolder(capacity=1)
        )

        assert await store.store("first", "FirstPass123") is True
        assert await store.store("second", "SecondPass123") is False

        # The refused handle must not exist in Redis at all.
        assert list(redis.data) == [f"{_LOCATOR_KEY_PREFIX}first"]
        # The earlier credential is untouched and still claimable.
        assert await store.retrieve("first") == "FirstPass123"

    @pytest.mark.asyncio
    async def test_full_holder_with_expired_entries_accepts_a_new_entry(self) -> None:
        """Expiry is purged before the bound is applied, so dead entries do not block."""
        clock = _FakeClock()
        holder = TempPasswordHolder(capacity=1, clock=clock)

        assert holder.put("first", "FirstPass123", 10) is True
        clock.advance(11)

        assert holder.put("second", "SecondPass123", 60) is True
        assert holder.pop("second") == "SecondPass123"

    def test_holder_rejects_a_non_positive_capacity(self) -> None:
        """A bound below one is a programming error, not a silent default."""
        with pytest.raises(ValueError):
            TempPasswordHolder(capacity=0)


class TestExpiryCleanup:
    """Lazy purge and the explicit lifecycle sweep."""

    def test_purge_expired_removes_only_expired_entries(self) -> None:
        """The explicit sweep drops dead entries and keeps live ones."""
        clock = _FakeClock()
        holder = TempPasswordHolder(clock=clock)
        holder.put("short", "ShortPass123", 10)
        holder.put("long", "LongPass123", 100)

        clock.advance(20)
        assert holder.purge_expired() == 1

        assert len(holder) == 1
        assert holder.pop("long") == "LongPass123"

    def test_purge_expired_is_idempotent(self) -> None:
        """A second sweep over an already-clean holder removes nothing."""
        clock = _FakeClock()
        holder = TempPasswordHolder(clock=clock)
        holder.put("only", "OnlyPass123", 5)
        clock.advance(6)

        assert holder.purge_expired() == 1
        assert holder.purge_expired() == 0

    @pytest.mark.asyncio
    async def test_expiry_cleanup_task_purges_on_its_tick(self) -> None:
        """The lifecycle sweep loop removes an entry that was never claimed."""
        clock = _FakeClock()
        holder = TempPasswordHolder(clock=clock)
        holder.put("unclaimed", "UnclaimedPass1", 5)
        clock.advance(6)

        task = asyncio.create_task(holder.run_expiry_cleanup(interval_seconds=0.005))
        try:
            for _ in range(200):
                if len(holder) == 0:
                    break
                await asyncio.sleep(0.005)
        finally:
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task

        assert len(holder) == 0

    def test_clear_discards_every_entry(self) -> None:
        """Shutdown disposal empties the holder and reports what it dropped."""
        holder = TempPasswordHolder()
        holder.put("a", "PasswordA123", 60)
        holder.put("b", "PasswordB123", 60)

        assert holder.clear() == 2
        assert len(holder) == 0


class TestConcurrentClaim:
    """Exactly one claimant per handle wins."""

    @pytest.mark.asyncio
    async def test_concurrent_claimants_single_winner(self) -> None:
        """Two concurrent retrieves yield one credential and one "not found".

        The double yields inside the claim so the two calls genuinely
        interleave; only one can observe the locator, because the read and the
        delete are one uninterrupted block -- the server-side atomicity.
        """
        store = TempPasswordStore(LocatorRedis())
        token = "concurrent_claim_token"
        password = "ConcurrentPass1"
        await store.store(token, password)

        results = await asyncio.gather(
            store.retrieve(token),
            store.retrieve(token),
        )

        winners = [result for result in results if result is not None]
        assert winners == [password]
        assert len(store.holder) == 0


class TestLogging:
    """No handle fragment and no credential ever reaches a record."""

    @pytest.mark.asyncio
    async def test_store_and_retrieve_log_no_part_of_the_handle(self) -> None:
        """Neither the credential nor any fragment of the handle is logged."""
        store = TempPasswordStore(LocatorRedis(), ttl_seconds=3600)

        token = "fixtureStoreHandle1a2b3c"
        password = "TempPassFixture123"

        with _LogCollector("mkobi.core.temp_password_store", logging.INFO) as records:
            assert await store.store(token, password) is True
            assert await store.retrieve(token) == password
            assert await store.retrieve("fixtureUnknownHandle") is None

        assert records, "store and retrieve must emit operational records"
        for record in records:
            message = record.getMessage()
            assert token not in message
            assert token[:8] not in message
            assert "fixtureUnknownHandle" not in message
            assert password not in message


class TestTempPasswordLifetime:
    """Read the credential through the workload's only expiry: its deadline.

    The holder applies the configured window to a monotonic deadline and the
    class exposes no revocation path, so the deadline is the whole lifetime. A
    controllable clock makes the boundary observable without sleeping; the
    expired-eventual and single-use cases are covered by
    ``TestMissingExpiredAndForeignHandles`` and ``TestLocatorOnlyRedisContent``.
    """

    @pytest.mark.asyncio
    async def test_readable_immediately_before_the_configured_deadline(self) -> None:
        """One second short of the window the credential is still collectable."""
        clock = _FakeClock()
        store = TempPasswordStore(
            LocatorRedis(), ttl_seconds=3600, holder=TempPasswordHolder(clock=clock)
        )
        token = "token_before_deadline"

        assert await store.store(token, "BeforePass1") is True

        clock.advance(3599)
        assert await store.retrieve(token) == "BeforePass1"


@pytest.mark.asyncio
async def test_concurrent_claim_single_winner_real_redis() -> None:
    """The single-use guarantee observed against a real, authenticated server.

    The in-process test above proves the call sequence against a double; this
    test drives the same two concurrent claims against the provisioned test
    stack, where ``GETDEL`` -- not single-threaded scheduling -- is what makes
    exactly one claimant win. The client authenticates with the same
    ``RedisSettings`` credential the app uses (sourced from
    ``REDIS__PASSWORD_FILE`` in the container), so the lane fails if the stack
    secret is not wired.

    The test skips cleanly when no authenticated Redis is reachable, so a lane
    without the test stack reports a skip rather than a false pass.
    """
    import redis.asyncio as aioredis

    from mkobi.config import get_config

    redis_settings = get_config().redis
    client = aioredis.Redis(
        host=redis_settings.host,
        port=redis_settings.port,
        db=redis_settings.db,
        password=redis_settings.password,
    )
    try:
        await client.ping()
    except Exception as exc:  # noqa: BLE001 - any connection/auth fault means skip
        await client.aclose()
        pytest.skip(
            f"authenticated Redis not reachable at "
            f"{redis_settings.host}:{redis_settings.port}: {exc}"
        )

    store = TempPasswordStore(client, ttl_seconds=60)
    token = f"integration_concurrent_{os.getpid()}"
    password = "ConcurrentPass1"
    try:
        assert await store.store(token, password) is True

        results = await asyncio.gather(
            store.retrieve(token),
            store.retrieve(token),
        )
    finally:
        await client.delete(f"{_LOCATOR_KEY_PREFIX}{token}")
        await client.aclose()

    winners = [result for result in results if result is not None]
    assert winners == [password], (
        "a real GETDEL claim must resolve to exactly one winner"
    )
