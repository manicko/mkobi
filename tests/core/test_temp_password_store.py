"""Tests for TempPasswordStore class."""

import asyncio
import logging
import os

import pytest

from mkobi.core.temp_password_store import (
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


class MockPipeline:
    """Mock Redis pipeline that executes commands immediately."""

    def __init__(self, redis_client: "MockRedis"):
        self._redis = redis_client
        self._cmds: list[tuple[str, str]] = []  # List of (cmd, key) tuples

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    def get(self, key: str):
        """Queue GET command."""
        self._cmds.append(("get", key))
        return self

    def delete(self, key: str):
        """Queue DELETE command."""
        self._cmds.append(("delete", key))
        return self

    async def execute(self) -> list[str | None | int]:
        """Execute all queued commands and return results.

        Returns results where results[0] is GET result.
        """
        results: list[str | None | int] = []
        for cmd, key in self._cmds:
            if cmd == "get":
                results.append(self._redis._data.get(key))
            elif cmd == "delete":
                if key in self._redis._data:
                    del self._redis._data[key]
                results.append(1)
        return results


class MockRedis:
    """Mock Redis client for testing without real Redis."""

    def __init__(self):
        self._data: dict[str, str | None] = {}

    async def set(self, key: str, value: str, ex: int | None = None) -> None:
        """Set a key with optional TTL (TTL not enforced in mock)."""
        self._data[key] = value

    async def get(self, key: str) -> str | None:
        """Get a key value."""
        return self._data.get(key)

    async def delete(self, key: str) -> int:
        """Delete a key and return count of deleted keys."""
        if key in self._data:
            del self._data[key]
            return 1
        return 0

    def pipeline(self, transaction: bool = True):
        """Return a mock pipeline context manager."""
        return MockPipeline(self)


class FailingPipeline:
    """Mock pipeline that raises errors on execute."""

    def __init__(self, transaction: bool = True):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    def get(self, key):
        return self

    def delete(self, key):
        return self

    async def execute(self):
        raise RuntimeError("Redis pipeline failed")


class FailingRedis:
    """Mock Redis that always fails."""

    def pipeline(self, transaction: bool = True):
        return FailingPipeline()


class TestTempPasswordStore:
    """Tests for TempPasswordStore class."""

    def test_init_with_defaults(self) -> None:
        """TempPasswordStore should initialize with default TTL of 86400 seconds."""
        mock_redis = MockRedis()
        store = TempPasswordStore(mock_redis)
        assert store._ttl == 86400

    def test_init_with_custom_ttl(self) -> None:
        """TempPasswordStore should accept custom TTL."""
        mock_redis = MockRedis()
        store = TempPasswordStore(mock_redis, ttl_seconds=3600)
        assert store._ttl == 3600

    def test_ttl_setting_is_pinned_as_the_accepted_window(self) -> None:
        """Pin the accepted credential window to the configured TTL surface.

        The temporary credential has no revocation path -- the TTL is its only
        expiry and the accepted risk is scoped by this value (24 hours by
        default). Asserting the *default* alone would not notice a silent change
        to the setting's own default, so this pins both the settings-level
        default and the value the store resolves through ``get_config()``. A
        change to the window then fails here and must be reviewed as a change to
        an accepted risk, not merely a config tweak.
        """
        from mkobi.config import get_config

        config = get_config()
        assert config.temp_password_ttl_seconds == 86400
        # The production factory binds this exact value into the store.
        store = TempPasswordStore(MockRedis(), ttl_seconds=config.temp_password_ttl_seconds)
        assert store._ttl == config.temp_password_ttl_seconds

    def test_store_exposes_no_revocation_method(self) -> None:
        """Pin that the store has no way to revoke a live credential.

        Under ruling D-06-G = (c) the TTL is the sole expiry: no method removes
        a token before it expires. This asserts the absence of a revocation
        surface so that adding one -- a deliberate architectural act -- shows up
        as a change to this test. It is not a proof of correctness; it is a
        tripwire against a silent revocation path appearing.
        """
        for name in ("revoke", "delete", "invalidate"):
            assert not hasattr(TempPasswordStore, name), (
                f"TempPasswordStore gained a revocation surface '{name}'; "
                "the accepted risk (TTL as sole expiry) is being changed"
            )

    @pytest.mark.asyncio
    async def test_store_and_retrieve_password(self) -> None:
        """Password should be stored and retrieved correctly via pipeline."""
        mock_redis = MockRedis()
        store = TempPasswordStore(mock_redis, ttl_seconds=3600)

        token = "test_token_abc123"
        password = "TempPass123!"

        await store.store(token, password)
        result = await store.retrieve(token)

        assert result == password

    @pytest.mark.asyncio
    async def test_store_and_retrieve_log_no_part_of_the_handle(self) -> None:
        """Neither the credential nor any fragment of the handle is logged."""
        store = TempPasswordStore(MockRedis(), ttl_seconds=3600)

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

    @pytest.mark.asyncio
    async def test_retrieve_deletes_password(self) -> None:
        """Retrieve should delete the password, making it unavailable on second call."""
        mock_redis = MockRedis()
        store = TempPasswordStore(mock_redis)

        token = "single_use_token"
        password = "OneTimePass"

        await store.store(token, password)
        result1 = await store.retrieve(token)

        # Password should be deleted after retrieve
        assert result1 == password

        # Verify password is deleted from Redis
        result2 = await mock_redis.get(f"temp_pwd:{token}")
        assert result2 is None

        # Second retrieve should return None
        result3 = await store.retrieve(token)
        assert result3 is None

    @pytest.mark.asyncio
    async def test_retrieve_nonexistent_returns_none(self) -> None:
        """Retrieve for nonexistent token should return None."""
        mock_redis = MockRedis()
        store = TempPasswordStore(mock_redis)

        result = await store.retrieve("nonexistent_token")
        assert result is None

    @pytest.mark.asyncio
    async def test_store_fail_open_on_error(self) -> None:
        """Store should log error but not raise on Redis failure."""
        from unittest.mock import patch

        class FailingSetRedis(MockRedis):
            async def set(self, key, value, ex=None):
                raise RuntimeError("Redis connection failed")

        store = TempPasswordStore(FailingSetRedis())

        # Capture log output via mock
        with patch("mkobi.core.temp_password_store.logger") as mock_logger:
            # Should not raise - graceful degradation
            result = await store.store("token", "password")

            # The failure is reported to the caller, not merely swallowed.
            assert result is False

            # Verify error was logged
            mock_logger.error.assert_called_once()
            assert "Failed to store temp password in Redis" in mock_logger.error.call_args[0][0]

    @pytest.mark.asyncio
    async def test_store_returns_true_on_success(self) -> None:
        """Store against a healthy fake must return True, not merely not raise."""
        mock_redis = MockRedis()
        store = TempPasswordStore(mock_redis)

        result = await store.store("healthy_token", "HealthyPass1")

        assert result is True

    @pytest.mark.asyncio
    async def test_retrieve_raises_on_store_fault(self) -> None:
        """Retrieve must fail loud when the Redis pipeline faults.

        The store no longer pretends a fault is a missing token: a caller
        cannot tell an outage from an absent key if both return None.

        ``FailingRedis`` needs no change - its only method is ``pipeline``, so
        the fault arises from ``execute()``.
        """
        store = TempPasswordStore(FailingRedis())

        with pytest.raises(TempPasswordStoreUnavailableError):
            await store.retrieve("token")

    @pytest.mark.asyncio
    async def test_retrieve_absent_key_returns_none_without_fault(self) -> None:
        """An unseeded token against a healthy fake returns None, not an exception.

        This passes at HEAD and exists only as the control for the fault test:
        without it, a change that raised on *every* retrieve would look correct.
        """
        mock_redis = MockRedis()
        store = TempPasswordStore(mock_redis)

        result = await store.retrieve("never_stored_token")

        assert result is None

    @pytest.mark.asyncio
    async def test_retrieve_concurrent_claimants_single_winner(self) -> None:
        """Exactly one of two concurrent retrieves on one token wins.

        Scope statement: the local fake does NOT model ``transaction=True``.
        ``MockRedis.pipeline`` accepts ``transaction`` and discards it, and
        ``MockPipeline.execute()`` iterates its queued commands with no
        ``await`` in the loop, so the GET-then-DELETE pair is serialised by the
        absence of an await, not by MULTI/EXEC. This test therefore demonstrates
        the call sequence is sound against a single-threaded event loop; it does
        NOT observe Redis's transactional guarantee.
        """
        mock_redis = MockRedis()
        store = TempPasswordStore(mock_redis)

        token = "concurrent_claim_token"
        password = "ConcurrentPass1"
        await store.store(token, password)

        results = await asyncio.gather(
            store.retrieve(token),
            store.retrieve(token),
        )

        winners = [r for r in results if r is not None]
        assert len(winners) == 1
        assert winners[0] == password


@pytest.mark.asyncio
async def test_retrieve_concurrent_claimants_single_winner_real_redis() -> None:
    """The single-use guarantee observed against a real redis.asyncio server.

    The in-process test above proves the call sequence; it cannot fail by
    construction, because its fake discards ``transaction`` and serialises the
    GET-then-DELETE pair by the absence of an await. This test drives the same
    two concurrent ``retrieve`` calls against a real ``redis.asyncio`` client
    with ``pipeline(transaction=True)``, where MULTI/EXEC, not single-threaded
    scheduling, is what makes exactly one claimant win.

    The test skips cleanly when no real Redis is reachable, so a host without
    the test stack reports a skip rather than a false pass. It does not fall
    back to the fake: an unavailable server must be visible as a skip.
    """
    import redis.asyncio as aioredis

    redis_url = os.environ.get("MKOBI_TEST_REDIS_URL", "redis://test-redis:6379/0")
    client = aioredis.from_url(redis_url)
    try:
        await client.ping()
    except Exception as exc:  # noqa: BLE001 - any connection fault means skip
        await client.aclose()
        pytest.skip(f"real Redis not reachable at {redis_url}: {exc}")

    store = TempPasswordStore(client, ttl_seconds=60)
    token = f"integration_concurrent_{os.getpid()}"
    password = "ConcurrentPass1"
    try:
        await store.store(token, password)

        results = await asyncio.gather(
            store.retrieve(token),
            store.retrieve(token),
        )
    finally:
        await client.delete(f"temp_pwd:{token}")
        await client.aclose()

    winners = [r for r in results if r is not None]
    assert len(winners) == 1, (
        "the real pipeline(transaction=True) must resolve to exactly one winner"
    )
    # redis.asyncio returns bytes; the store's fake returns str. Decode so the
    # winner is compared against the plaintext that was stored.
    winner = winners[0]
    if isinstance(winner, bytes):
        winner = winner.decode("utf-8")
    assert winner == password
