"""Semantics of the shared in-memory Redis double.

These tests assert the *double*, not production rate-limiter correctness: the
real-server fixed-window assertions belong to plan 07. What is pinned here is
the contract every consumer of ``tests.conftest.MockRedis`` relies on:
absolute deadlines read through an injectable clock, the Redis TTL sentinels,
and the bookkeeping shared by the direct and pipeline command paths.
"""

import pytest

from tests.conftest import MockRedis


class _Clock:
    """Controllable monotonic clock for the fake."""

    def __init__(self, now: float = 0.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


@pytest.mark.asyncio
async def test_key_is_readable_immediately_before_its_deadline() -> None:
    """One tick short of the deadline the key is present."""
    clock = _Clock()
    redis = MockRedis(clock=clock)
    await redis.set("key", "value", ex=10)

    clock.now = 9.999
    assert await redis.get("key") == "value"
    assert await redis.exists("key") == 1


@pytest.mark.asyncio
async def test_key_is_absent_at_its_deadline() -> None:
    """At the deadline the key is gone, not one tick later."""
    clock = _Clock()
    redis = MockRedis(clock=clock)
    await redis.set("key", "value", ex=10)

    clock.now = 10.0
    assert await redis.get("key") is None
    assert await redis.exists("key") == 0
    assert "key" not in redis._data


@pytest.mark.asyncio
async def test_ttl_reports_remaining_whole_seconds_rounded_down() -> None:
    """``ttl`` returns rounded-down seconds while the duration stays recorded."""
    clock = _Clock()
    redis = MockRedis(clock=clock)
    await redis.set("key", "value", ex=30)

    clock.now = 7.5
    assert await redis.ttl("key") == 22
    # The configured duration is the compatibility surface consumers assert on.
    assert redis._ttls["key"] == 30


@pytest.mark.asyncio
async def test_persistent_key_reports_minus_one() -> None:
    """A key without a deadline, including a direct ``_data`` write, is -1."""
    clock = _Clock()
    redis = MockRedis(clock=clock)

    await redis.set("set_without_ex", "value")
    redis._data["written_directly"] = "value"

    assert await redis.ttl("set_without_ex") == -1
    assert await redis.ttl("written_directly") == -1


@pytest.mark.asyncio
async def test_missing_key_reports_minus_two() -> None:
    """A key that was never stored is -2, not a fabricated duration."""
    redis = MockRedis()

    assert await redis.ttl("absent") == -2


@pytest.mark.asyncio
async def test_a_normal_set_clears_the_prior_ttl() -> None:
    """Replacing the value without ``ex`` removes the old deadline."""
    clock = _Clock()
    redis = MockRedis(clock=clock)
    await redis.set("key", "first", ex=5)

    await redis.set("key", "second")

    assert await redis.ttl("key") == -1
    assert "key" not in redis._deadlines
    clock.now = 60.0
    assert await redis.get("key") == "second"


@pytest.mark.asyncio
async def test_expire_on_a_missing_key_is_a_no_op() -> None:
    """``expire`` cannot create a key, so nothing is recorded."""
    clock = _Clock()
    redis = MockRedis(clock=clock)

    await redis.expire("absent", 60)

    assert "absent" not in redis._data
    assert "absent" not in redis._deadlines
    assert "absent" not in redis._ttls


@pytest.mark.asyncio
async def test_expire_on_an_existing_key_sets_its_deadline() -> None:
    """``expire`` installs the deadline and records the configured duration."""
    clock = _Clock()
    redis = MockRedis(clock=clock)
    await redis.set("key", "value")

    await redis.expire("key", 40)

    assert await redis.ttl("key") == 40
    assert redis._ttls["key"] == 40
    clock.now = 40.0
    assert await redis.get("key") is None


@pytest.mark.asyncio
async def test_delete_removes_the_value_and_the_deadline() -> None:
    """A direct delete clears both maps, so a re-set key starts clean."""
    clock = _Clock()
    redis = MockRedis(clock=clock)
    await redis.set("key", "value", ex=60)

    assert await redis.delete("key") == 1

    assert "key" not in redis._data
    assert "key" not in redis._deadlines
    assert "key" not in redis._ttls
    assert await redis.delete("key") == 0


@pytest.mark.asyncio
async def test_pipeline_delete_clears_the_deadline() -> None:
    """The queued ``get``/``delete`` path honours and clears deadlines."""
    clock = _Clock()
    redis = MockRedis(clock=clock)
    await redis.set("key", "value", ex=60)

    async with redis.pipeline() as pipe:
        pipe.get("key")
        pipe.delete("key")
        results = await pipe.execute()

    assert results == ["value", 1]
    assert "key" not in redis._data
    assert "key" not in redis._deadlines
    assert "key" not in redis._ttls


@pytest.mark.asyncio
async def test_pipeline_get_prunes_an_expired_key() -> None:
    """A queued read of an expired key reports absence, exactly like ``get``."""
    clock = _Clock()
    redis = MockRedis(clock=clock)
    await redis.set("key", "value", ex=10)
    clock.now = 10.0

    async with redis.pipeline() as pipe:
        pipe.get("key")
        results = await pipe.execute()

    assert results == [None]


@pytest.mark.asyncio
async def test_pipeline_awaited_incr_and_expire_honour_deadlines() -> None:
    """The limiter's awaited ``incr``/``expire`` convention expires the window."""
    clock = _Clock()
    redis = MockRedis(clock=clock)

    async with redis.pipeline() as pipe:
        await pipe.incr("window")
        await pipe.expire("window", 60)
        await pipe.execute()

    assert await redis.get("window") == "1"
    assert await redis.ttl("window") == 60

    clock.now = 60.0
    assert await redis.get("window") is None


@pytest.mark.asyncio
async def test_incr_prunes_an_expired_counter() -> None:
    """An expired counter restarts at one instead of continuing to grow."""
    clock = _Clock()
    redis = MockRedis(clock=clock)
    await redis.incr("counter")
    await redis.expire("counter", 5)

    clock.now = 5.0
    assert await redis.incr("counter") == 1


@pytest.mark.asyncio
async def test_subclass_override_of_setex_is_honoured() -> None:
    """A subclass may replace ``setex`` and still inherit the read semantics."""
    clock = _Clock()

    class RecordingRedis(MockRedis):
        def __init__(self) -> None:
            super().__init__(clock=clock)
            self.setex_calls: list[tuple[str, int, object]] = []

        async def setex(self, key, ttl, value) -> None:
            self.setex_calls.append((key, ttl, value))
            await super().setex(key, ttl, value)

    redis = RecordingRedis()

    await redis.setex("key", 30, "value")

    assert redis.setex_calls == [("key", 30, "value")]
    assert await redis.get("key") == "value"
    assert await redis.ttl("key") == 30


@pytest.mark.asyncio
async def test_clear_resets_deadlines() -> None:
    """A reset cannot leave a deadline that prunes a re-seeded key."""
    clock = _Clock()
    redis = MockRedis(clock=clock)
    await redis.set("key", "value", ex=5)

    redis.clear()
    redis._data["key"] = "reseeded"

    clock.now = 10.0
    assert await redis.get("key") == "reseeded"
    assert await redis.ttl("key") == -1
