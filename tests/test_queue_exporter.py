"""Tests for the internal RQ queue metrics exporter (OPS-025)."""

from datetime import UTC, datetime, timedelta

import pytest
from redis.exceptions import RedisError

from mkobi.config import get_config
from mkobi.core.task_queue import DEFAULT_QUEUE_NAME, admission_depth
from mkobi.queue_exporter import (
    QueueSnapshot,
    _handle_client,
    collect_metrics_text,
    collect_snapshot,
    render_prometheus,
)

_NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


def _rq_timestamp(seconds_ago: int) -> str:
    """Format an RQ-style UTC timestamp (ISO-8601, ``Z`` suffix)."""
    return (_NOW - timedelta(seconds=seconds_ago)).strftime(
        "%Y-%m-%dT%H:%M:%S.%fZ"
    )


class _FakeRedis:
    """Minimal async Redis surface the collector reads."""

    def __init__(
        self,
        *,
        depth: int = 0,
        oldest_job_id: str | None = None,
        job_enqueued_at: str | None = None,
        worker_heartbeats: dict[str, str] | None = None,
        permits: int = 0,
        permit_scores: list[int] | None = None,
        refusals: int | None = None,
        fail: bool = False,
    ) -> None:
        self.depth = depth
        self.oldest_job_id = oldest_job_id
        self.job_enqueued_at = job_enqueued_at
        self.worker_heartbeats = worker_heartbeats or {}
        self.permits = permits
        self.permit_scores = permit_scores
        self.refusals = refusals
        self.fail = fail

    def _maybe_fail(self) -> None:
        if self.fail:
            raise RedisError("redis unavailable")

    async def llen(self, key: str) -> int:
        self._maybe_fail()
        return self.depth

    async def lindex(self, key: str, index: int) -> str | None:
        self._maybe_fail()
        assert index == -1, "the oldest job is the queue list's tail"
        return self.oldest_job_id

    async def hget(self, key: str, field: str) -> str | None:
        self._maybe_fail()
        if key.startswith("rq:job:"):
            return self.job_enqueued_at
        if field == "last_heartbeat":
            return self.worker_heartbeats.get(key)
        return None

    async def smembers(self, key: str) -> set[str]:
        self._maybe_fail()
        return set(self.worker_heartbeats)

    async def zcount(self, key: str, minimum: object, maximum: object) -> int:
        self._maybe_fail()
        if self.permit_scores is None:
            return self.permits
        floor = None if minimum == "-inf" else int(minimum)  # type: ignore[arg-type]
        return sum(1 for score in self.permit_scores if floor is None or score >= floor)

    async def get(self, key: str) -> str | None:
        self._maybe_fail()
        return None if self.refusals is None else str(self.refusals)


class TestCollectSnapshot:
    """A healthy empty queue is distinguishable from an unavailable source."""

    async def test_healthy_empty_queue_is_zero_not_absent(self) -> None:
        snapshot = await collect_snapshot(_FakeRedis(depth=0), now=_NOW)

        expected_limit = admission_depth(
            get_config().managed_batch.job_timeout_seconds,
            get_config().queue.waiting_budget_seconds,
        )
        assert snapshot.redis_available is True
        assert snapshot.queues == (
            QueueSnapshot(
                name=DEFAULT_QUEUE_NAME,
                depth=0,
                oldest_job_age_seconds=None,
                live_subscribers=0,
                admission_permits=0,
                admission_limit=expected_limit,
                admission_refusals=0,
            ),
        )
        text = render_prometheus(snapshot, scrape_duration_seconds=0.01)
        assert "mkobi_metrics_scrape_up 1" in text
        assert f'mkobi_rq_queue_depth{{queue="{DEFAULT_QUEUE_NAME}"}} 0' in text
        assert (
            f'mkobi_rq_queue_live_subscribers{{queue="{DEFAULT_QUEUE_NAME}"}} 0'
            in text
        )
        assert (
            f'mkobi_rq_queue_admission_permits{{queue="{DEFAULT_QUEUE_NAME}"}} 0'
            in text
        )
        assert (
            f'mkobi_rq_queue_admission_limit{{queue="{DEFAULT_QUEUE_NAME}"}} '
            f"{expected_limit}" in text
        )
        assert (
            f'mkobi_rq_queue_admission_refusals_total'
            f'{{queue="{DEFAULT_QUEUE_NAME}"}} 0' in text
        )
        # An empty queue has no oldest job, so the age family is absent rather
        # than a fabricated zero age.
        assert "mkobi_rq_queue_oldest_job_age_seconds" not in text

    async def test_reports_queued_work_and_live_subscribers(self) -> None:
        snapshot = await collect_snapshot(
            _FakeRedis(
                depth=3,
                oldest_job_id="job-1",
                job_enqueued_at=_rq_timestamp(seconds_ago=30),
                worker_heartbeats={"rq:worker:a": _rq_timestamp(seconds_ago=5)},
            ),
            now=_NOW,
        )

        queue = snapshot.queues[0]
        assert queue.depth == 3
        assert queue.oldest_job_age_seconds == pytest.approx(30.0)
        assert queue.live_subscribers == 1

        text = render_prometheus(snapshot, scrape_duration_seconds=0.01)
        assert f'mkobi_rq_queue_depth{{queue="{DEFAULT_QUEUE_NAME}"}} 3' in text
        assert (
            f'mkobi_rq_queue_oldest_job_age_seconds'
            f'{{queue="{DEFAULT_QUEUE_NAME}"}} 30.000'
        ) in text
        assert (
            f'mkobi_rq_queue_live_subscribers{{queue="{DEFAULT_QUEUE_NAME}"}} 1'
            in text
        )

    async def test_stale_subscriber_is_not_counted_as_live(self) -> None:
        snapshot = await collect_snapshot(
            _FakeRedis(
                depth=0,
                worker_heartbeats={"rq:worker:a": _rq_timestamp(seconds_ago=600)},
            ),
            now=_NOW,
        )

        assert snapshot.queues[0].live_subscribers == 0

    async def test_missing_enqueued_at_omits_the_age_series(self) -> None:
        snapshot = await collect_snapshot(
            _FakeRedis(depth=1, oldest_job_id="job-1", job_enqueued_at=None),
            now=_NOW,
        )

        assert snapshot.queues[0].oldest_job_age_seconds is None
        text = render_prometheus(snapshot, scrape_duration_seconds=0.01)
        assert "mkobi_rq_queue_oldest_job_age_seconds" not in text


class TestAdmissionSeries:
    """The admission series are additive and never redefine queue depth."""

    async def test_permits_and_refusals_render_with_depth_unchanged(self) -> None:
        snapshot = await collect_snapshot(
            _FakeRedis(depth=0, permits=2, refusals=7), now=_NOW
        )

        queue = snapshot.queues[0]
        # Depth keeps its exact "jobs waiting" meaning: permits never inflate it.
        assert queue.depth == 0
        assert queue.admission_permits == 2
        assert queue.admission_refusals == 7

        text = render_prometheus(snapshot, scrape_duration_seconds=0.01)
        assert f'mkobi_rq_queue_depth{{queue="{DEFAULT_QUEUE_NAME}"}} 0' in text
        assert (
            f'mkobi_rq_queue_admission_permits{{queue="{DEFAULT_QUEUE_NAME}"}} 2'
            in text
        )
        assert (
            f'mkobi_rq_queue_admission_refusals_total'
            f'{{queue="{DEFAULT_QUEUE_NAME}"}} 7' in text
        )

    async def test_expired_but_unpruned_permit_is_excluded_from_the_gauge(self) -> None:
        now_ms = int(_NOW.timestamp() * 1000)
        snapshot = await collect_snapshot(
            _FakeRedis(
                depth=0,
                permit_scores=[now_ms - 5_000, now_ms + 5_000],
            ),
            now=_NOW,
        )

        # ZCOUNT now..+inf, so a permit whose deadline already passed (but which
        # no admission has pruned yet) can never inflate the gauge.
        assert snapshot.queues[0].admission_permits == 1

    async def test_absent_refusal_key_renders_zero(self) -> None:
        snapshot = await collect_snapshot(_FakeRedis(depth=0), now=_NOW)
        assert snapshot.queues[0].admission_refusals == 0


class TestUnavailableScrape:
    """A Redis failure is visible, not rendered as an idle queue."""

    async def test_unavailable_redis_reports_scrape_down(self, mocker) -> None:
        mocker.patch(
            "mkobi.queue_exporter.get_async_redis_client",
            return_value=_FakeRedis(fail=True),
        )

        text = await collect_metrics_text()

        assert "mkobi_metrics_scrape_up 0" in text
        # No queue family at all: a zero depth here would be a false "idle".
        assert "mkobi_rq_queue_depth" not in text
        assert "mkobi_rq_queue_oldest_job_age_seconds" not in text
        assert "mkobi_rq_queue_live_subscribers" not in text
        # The admission series follow the same rule: absent, never zero, when the
        # scrape could not reach Redis.
        assert "mkobi_rq_queue_admission_permits" not in text
        assert "mkobi_rq_queue_admission_limit" not in text
        assert "mkobi_rq_queue_admission_refusals_total" not in text


class TestListener:
    """The liveness endpoint does not depend on Redis."""

    class _Reader:
        def __init__(self, *lines: bytes) -> None:
            self.lines = list(lines)

        async def readline(self) -> bytes:
            return self.lines.pop(0) if self.lines else b""

    class _Writer:
        def __init__(self) -> None:
            self.payload = b""

        def write(self, data: bytes) -> None:
            self.payload += data

        async def drain(self) -> None:
            return None

        def close(self) -> None:
            return None

        async def wait_closed(self) -> None:
            return None

    async def test_healthz_answers_without_touching_redis(self, mocker) -> None:
        redis_factory = mocker.patch(
            "mkobi.queue_exporter.get_async_redis_client"
        )
        writer = self._Writer()

        await _handle_client(
            self._Reader(b"GET /healthz HTTP/1.1\r\n", b"Host: test\r\n", b"\r\n"),
            writer,
        )

        assert b"200 OK" in writer.payload
        assert b"ok\n" in writer.payload
        redis_factory.assert_not_called()
