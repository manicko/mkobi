"""Authenticated Redis wiring for the isolated Docker stack (B15 / plan 15.2).

The suite's autouse fixture replaces the Redis factories with an in-memory
double for every test, so authentication is invisible to the ordinary suite.
These tests capture the real factory at import time and talk to the provisioned
test stack directly. They are the live evidence that:

* the mounted ``REDIS__PASSWORD_FILE`` resolves into ``RedisSettings.password``;
* an authenticated client can PING and round-trip a value;
* an unauthenticated or wrongly authenticated client is refused (the server
  really requires the secret);
* ``/health/detailed`` reports the Redis component ``connected`` with the
  provisioned credential and ``disconnected`` with a mismatched one.

Every test skips cleanly when the lane has no authenticated Redis (for example
a host run without the test stack). The module-scoped gate runs before the
database-dependent fixtures, so a host run skips instead of failing on a
missing database.
"""

import os

import pytest
import redis
import redis.asyncio as aioredis

from mkobi.config import clear_config_cache, get_config

# Captured at import time, before the autouse fixture patches the module.
from mkobi.core.redis_client import get_async_redis_client as _real_async_factory

_DETAILED_HEALTH_URL = "http://testserver/health/detailed"


def _configured_redis():
    """Return the current ``RedisSettings`` rebuilt from the environment."""
    clear_config_cache()
    return get_config().redis


def _build_async(settings, password):
    """Build a direct async client with the project's bounded transport."""
    return aioredis.Redis(
        host=settings.host,
        port=settings.port,
        db=settings.db,
        password=password,
        decode_responses=True,
        socket_timeout=1.0,
        socket_connect_timeout=1.0,
    )


def _require_authenticated_stack():
    """Skip unless the configured credential reaches a live Redis."""
    settings = _configured_redis()
    if not settings.password:
        pytest.skip("REDIS__PASSWORD_FILE is not configured for this lane")
    probe = redis.Redis(
        host=settings.host,
        port=settings.port,
        db=settings.db,
        password=settings.password,
        socket_timeout=1.0,
        socket_connect_timeout=1.0,
    )
    try:
        probe.ping()
    except Exception as exc:  # noqa: BLE001 - any fault means this lane cannot prove auth
        pytest.skip(
            f"no live authenticated Redis at {settings.host}:{settings.port}: {exc}"
        )
    finally:
        probe.close()
    return settings


@pytest.fixture(scope="module")
def authenticated_stack():
    """Module-scoped gate: skip before the database fixtures on a bare host."""
    return _require_authenticated_stack()


class TestAuthenticatedStack:
    """The provisioned secret is required and accepted by the server."""

    async def test_authenticated_round_trip(self, authenticated_stack) -> None:
        """An authenticated client can SET and read back a value with a TTL."""
        settings = authenticated_stack
        client = _build_async(settings, settings.password)
        key = f"mkobi:test:auth:{os.getpid()}"
        try:
            await client.set(key, "authenticated", ex=30)
            assert await client.get(key) == "authenticated"
        finally:
            await client.delete(key)
            await client.aclose()

    async def test_readiness_ping_succeeds_with_provisioned_credential(
        self, authenticated_stack
    ) -> None:
        """The process-wide factory authenticates and PINGs the real server."""
        client = _real_async_factory()
        try:
            assert await client.ping() is True
        finally:
            await client.aclose()

    async def test_unauthenticated_client_is_refused(self, authenticated_stack) -> None:
        """A client with no password is refused, proving the server requires auth."""
        settings = authenticated_stack
        client = _build_async(settings, None)
        try:
            with pytest.raises(redis.exceptions.AuthenticationError):
                await client.ping()
        finally:
            await client.aclose()

    async def test_mismatched_credential_is_refused(self, authenticated_stack) -> None:
        """A wrong password is refused, not silently downgraded."""
        settings = authenticated_stack
        client = _build_async(settings, "not-the-stack-secret")
        try:
            with pytest.raises(redis.exceptions.AuthenticationError):
                await client.ping()
        finally:
            await client.aclose()


class TestReadinessReportsAuthentication:
    """``/health/detailed`` reflects an authenticated vs mismatched Redis."""

    async def test_readiness_reports_connected_with_provisioned_credential(
        self, authenticated_stack, async_client, auth_headers
    ) -> None:
        """The detailed health component is connected with the real secret."""
        import mkobi.app as app_module

        settings = authenticated_stack
        client = _build_async(settings, settings.password)
        try:
            original = app_module.get_async_redis_client
            app_module.get_async_redis_client = lambda: client
            try:
                response = await async_client.get(
                    _DETAILED_HEALTH_URL, headers=auth_headers
                )
            finally:
                app_module.get_async_redis_client = original
        finally:
            await client.aclose()

        assert response.status_code == 200
        assert response.json()["components"]["redis"]["status"] == "connected"

    async def test_readiness_reports_redis_disconnected_with_mismatched_credential(
        self, authenticated_stack, async_client, auth_headers
    ) -> None:
        """A mismatched credential surfaces as a ``disconnected`` Redis component.

        The contract is component-level: ``/health/detailed`` still answers HTTP
        200 (a Redis authentication fault is degradation, not liveness death,
        decision D18) while ``components.redis.status`` reports ``disconnected``.
        """
        import mkobi.app as app_module

        settings = authenticated_stack
        client = _build_async(settings, "not-the-stack-secret")
        try:
            original = app_module.get_async_redis_client
            app_module.get_async_redis_client = lambda: client
            try:
                response = await async_client.get(
                    _DETAILED_HEALTH_URL, headers=auth_headers
                )
            finally:
                app_module.get_async_redis_client = original
        finally:
            await client.aclose()

        assert response.status_code == 200
        # Redis is degraded, not liveness-fatal; the component must say so.
        assert response.json()["components"]["redis"]["status"] == "disconnected"
