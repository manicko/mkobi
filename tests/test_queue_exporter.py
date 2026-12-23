"""Tests for the internal RQ queue metrics exporter (OPS-025)."""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from redis.exceptions import RedisError

from mkobi.config import get_config
from mkobi.core.operational_metrics import (
    ContainerResourceSnapshot,
    OperationalMetrics,
    render_build_info_lines,
    render_container_resource_lines,
    sample_container_resources,
)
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
    return (_NOW - timedelta(seconds=seconds_ago)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


class _FakeRedis:
    """Minimal async Redis surface the collector reads."""

    def __init__(
        self,
        *,
        depth: int = 0,
        oldest_job_id: str | None = None,
        job_enqueued_at: str | None = None,
        job_ids: list[str] | None = None,
        job_hashes: dict[str, str | None] | None = None,
        worker_heartbeats: dict[str, str] | None = None,
        permits: int = 0,
        permit_scores: list[int] | None = None,
        refusals: int | None = None,
        fail: bool = False,
    ) -> None:
        self.depth = depth
        self.oldest_job_id = oldest_job_id
        self.job_enqueued_at = job_enqueued_at
        self.job_ids = job_ids
        self.job_hashes = job_hashes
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
        # RQ 3 enqueues with RPUSH (tail) and the worker dequeues with LPOP
        # (head), so the oldest waiting job is index 0 of the queue list.
        assert index == 0, "the oldest job is the queue list's head"
        if self.job_ids is not None:
            return self.job_ids[index] if index < len(self.job_ids) else None
        return self.oldest_job_id

    async def hget(self, key: str, field: str) -> str | None:
        self._maybe_fail()
        if key.startswith("rq:job:"):
            if self.job_hashes is not None:
                return self.job_hashes.get(key)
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
            f'mkobi_rq_queue_live_subscribers{{queue="{DEFAULT_QUEUE_NAME}"}} 0' in text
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
            f"mkobi_rq_queue_admission_refusals_total"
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
            f"mkobi_rq_queue_oldest_job_age_seconds"
            f'{{queue="{DEFAULT_QUEUE_NAME}"}} 30.000'
        ) in text
        assert (
            f'mkobi_rq_queue_live_subscribers{{queue="{DEFAULT_QUEUE_NAME}"}} 1' in text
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


class TestOldestJobAgeReconciliation:
    """Reconcile the 510 ``oldest_job_read_unavailable`` with the RQ layout.

    The managed job hash carries ``enqueued_at`` (RQ ``Job.to_dict`` runs inside
    the atomic save/enqueue), so the exporter can read the age. The 510 hosted
    cells recorded ``oldest_job_read_unavailable`` because the qualification
    scenario did not start ``queue-metrics`` and typed the field unavailable,
    not because the job shape was unreadable. While probing that path with RQ
    3.0.1 a real defect was found and fixed: RQ pushes with ``RPUSH`` and
    dequeues with ``LPOP``, so the oldest waiting job is the list head
    (index ``0``) - the exporter had read the tail (newest job). When the head
    job hash is gone or has no readable timestamp the series stays absent; it
    never falls back to a newer job and never renders zero.
    """

    async def test_oldest_waiting_job_is_the_list_head(self) -> None:
        head_enqueued = _rq_timestamp(seconds_ago=600)
        tail_enqueued = _rq_timestamp(seconds_ago=5)
        snapshot = await collect_snapshot(
            _FakeRedis(
                depth=2,
                job_ids=["job-head", "job-tail"],
                job_hashes={
                    "rq:job:job-head": head_enqueued,
                    "rq:job:job-tail": tail_enqueued,
                },
            ),
            now=_NOW,
        )

        assert snapshot.queues[0].oldest_job_age_seconds == pytest.approx(600.0)
        text = render_prometheus(snapshot, scrape_duration_seconds=0.01)
        assert (
            f"mkobi_rq_queue_oldest_job_age_seconds"
            f'{{queue="{DEFAULT_QUEUE_NAME}"}} 600.000' in text
        )
        assert " 5.000" not in text

    async def test_missing_head_hash_never_falls_back_to_a_newer_job(self) -> None:
        snapshot = await collect_snapshot(
            _FakeRedis(
                depth=2,
                job_ids=["job-head", "job-tail"],
                job_hashes={
                    "rq:job:job-head": None,
                    "rq:job:job-tail": _rq_timestamp(seconds_ago=5),
                },
            ),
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
            f"mkobi_rq_queue_admission_refusals_total"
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
        redis_factory = mocker.patch("mkobi.queue_exporter.get_async_redis_client")
        writer = self._Writer()

        await _handle_client(
            self._Reader(b"GET /healthz HTTP/1.1\r\n", b"Host: test\r\n", b"\r\n"),
            writer,
        )

        assert b"200 OK" in writer.payload
        assert b"ok\n" in writer.payload
        redis_factory.assert_not_called()


class TestExporterBuildInfoAndHeadroom:
    """Additive deployment-identity and cgroup headroom lines on 9101."""

    async def test_build_info_and_container_gauges_render_additively(
        self,
    ) -> None:
        snapshot = await collect_snapshot(_FakeRedis(depth=0), now=_NOW)
        resources = ContainerResourceSnapshot(
            memory_usage_bytes=512,
            memory_limit_bytes=1024,
            cpu_total_periods=200,
            cpu_throttled_periods=50,
        )
        text = render_prometheus(
            snapshot,
            scrape_duration_seconds=0.01,
            build_info_revision="sha-test",
            container_resources=resources,
        )

        assert 'mkobi_build_info{revision="sha-test"} 1' in text
        assert "mkobi_container_memory_usage_bytes 512" in text
        assert "mkobi_container_memory_limit_bytes 1024" in text
        assert "mkobi_container_memory_utilization_ratio 0.500000" in text
        assert "mkobi_container_cpu_total_periods_total 200" in text
        assert "mkobi_container_cpu_throttled_periods_total 50" in text
        assert "mkobi_container_cpu_throttling_ratio 0.250000" in text
        # The pinned queue series are unchanged beside the additions.
        assert f'mkobi_rq_queue_depth{{queue="{DEFAULT_QUEUE_NAME}"}} 0' in text

    async def test_unavailable_container_snapshot_renders_no_zero_gauges(
        self,
    ) -> None:
        snapshot = await collect_snapshot(_FakeRedis(depth=0), now=_NOW)
        text = render_prometheus(
            snapshot,
            scrape_duration_seconds=0.01,
            build_info_revision="sha-test",
            container_resources=ContainerResourceSnapshot(),
        )

        assert 'mkobi_build_info{revision="sha-test"} 1' in text
        assert "mkobi_container_" not in text

    async def test_build_info_survives_a_failed_redis_scrape(self, mocker) -> None:
        mocker.patch(
            "mkobi.queue_exporter.get_async_redis_client",
            return_value=_FakeRedis(fail=True),
        )
        mocker.patch(
            "mkobi.queue_exporter.sample_container_resources",
            return_value=ContainerResourceSnapshot(),
        )

        text = await collect_metrics_text()

        assert "mkobi_metrics_scrape_up 0" in text
        assert "mkobi_build_info{" in text
        # Build info is process context, not a queue series: absence of queue
        # families is still what marks the unavailable scrape.
        assert "mkobi_rq_queue_depth" not in text
        assert "mkobi_container_" not in text


class TestCgroupHeadroomReading:
    """Absent/unavailable cgroup readings are typed absent, never zero."""

    def test_non_cgroup_root_returns_all_absent(self, tmp_path) -> None:
        snapshot = sample_container_resources(tmp_path)

        assert snapshot == ContainerResourceSnapshot()
        assert snapshot.memory_utilization_ratio is None
        assert snapshot.cpu_throttling_ratio is None
        assert render_container_resource_lines(snapshot) == []

    def test_v2_cgroup_reads_usage_limit_and_cpu_throttling(self, tmp_path) -> None:
        (tmp_path / "memory.current").write_text("256\n", encoding="ascii")
        (tmp_path / "memory.max").write_text("1024\n", encoding="ascii")
        (tmp_path / "cpu.stat").write_text(
            "usage_usec 100\nnr_periods 200\nnr_throttled 60\n",
            encoding="ascii",
        )

        snapshot = sample_container_resources(tmp_path)

        assert snapshot.memory_usage_bytes == 256
        assert snapshot.memory_limit_bytes == 1024
        assert snapshot.memory_utilization_ratio == pytest.approx(0.25)
        assert snapshot.cpu_total_periods == 200
        assert snapshot.cpu_throttled_periods == 60
        assert snapshot.cpu_throttling_ratio == pytest.approx(0.3)

    def test_v2_unlimited_max_is_absent_not_zero(self, tmp_path) -> None:
        (tmp_path / "memory.current").write_text("256\n", encoding="ascii")
        (tmp_path / "memory.max").write_text("max\n", encoding="ascii")

        snapshot = sample_container_resources(tmp_path)

        assert snapshot.memory_usage_bytes == 256
        assert snapshot.memory_limit_bytes is None
        assert snapshot.memory_utilization_ratio is None

    def test_v1_cgroup_layout_is_read(self, tmp_path) -> None:
        memory_dir = tmp_path / "memory"
        memory_dir.mkdir()
        (memory_dir / "memory.usage_in_bytes").write_text("128\n", encoding="ascii")
        (memory_dir / "memory.limit_in_bytes").write_text("512\n", encoding="ascii")
        cpu_dir = tmp_path / "cpu,cpuacct"
        cpu_dir.mkdir()
        (cpu_dir / "cpu.stat").write_text(
            "nr_periods 40\nnr_throttled 10\n", encoding="ascii"
        )

        snapshot = sample_container_resources(tmp_path)

        assert snapshot.memory_usage_bytes == 128
        assert snapshot.memory_limit_bytes == 512
        assert snapshot.cpu_total_periods == 40
        assert snapshot.cpu_throttled_periods == 10

    def test_malformed_or_unlimited_reading_is_absent(self, tmp_path) -> None:
        memory_dir = tmp_path / "memory"
        memory_dir.mkdir()
        (memory_dir / "memory.usage_in_bytes").write_text(
            "not-a-number\n", encoding="ascii"
        )
        (memory_dir / "memory.limit_in_bytes").write_text(
            str(1 << 70), encoding="ascii"
        )
        (tmp_path / "cpu.stat").write_text(
            "nr_periods nope\nnr_throttled nope\n", encoding="ascii"
        )

        snapshot = sample_container_resources(tmp_path)

        assert snapshot == ContainerResourceSnapshot()
        assert render_container_resource_lines(snapshot) == []

    def test_zero_denominator_and_partial_reading_render_only_present_gauges(
        self,
    ) -> None:
        partial = ContainerResourceSnapshot(
            memory_usage_bytes=100,
            memory_limit_bytes=0,
            cpu_total_periods=0,
            cpu_throttled_periods=5,
        )
        lines = render_container_resource_lines(partial)
        rendered = "\n".join(lines)

        assert "mkobi_container_memory_usage_bytes 100" in rendered
        assert "mkobi_container_memory_utilization_ratio" not in rendered
        assert "mkobi_container_cpu_throttled_periods_total 5" in rendered
        assert "mkobi_container_cpu_throttling_ratio" not in rendered


class TestOperationalMetricsExposition:
    """The shared bounded registry, renderer and internal listener."""

    @staticmethod
    def _reader_writer(*lines: bytes):
        class _Reader:
            def __init__(self) -> None:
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

        return _Reader(), _Writer()

    async def test_internal_listener_serves_metrics_healthz_and_refusals(
        self,
    ) -> None:
        from mkobi.core.operational_metrics import handle_process_metrics_client

        rendered = OperationalMetrics(revision="rev-listener")
        rendered.observe_stage(stage="settled", duration_ms=25.0)

        reader, writer = self._reader_writer(
            b"GET /metrics HTTP/1.1\r\n", b"Host: app\r\n", b"\r\n"
        )
        await handle_process_metrics_client(
            reader, writer, render=lambda: rendered.render()
        )
        assert b"200 OK" in writer.payload
        assert b"text/plain; version=0.0.4" in writer.payload
        assert b'mkobi_build_info{revision="rev-listener"} 1' in writer.payload
        assert b"mkobi_batch_stage_duration_seconds_count" in writer.payload

        reader, writer = self._reader_writer(b"GET /healthz HTTP/1.1\r\n", b"\r\n")
        await handle_process_metrics_client(
            reader, writer, render=lambda: rendered.render()
        )
        assert b"200 OK" in writer.payload
        assert b"ok\n" in writer.payload

        reader, writer = self._reader_writer(b"POST /metrics HTTP/1.1\r\n", b"\r\n")
        await handle_process_metrics_client(
            reader, writer, render=lambda: rendered.render()
        )
        assert b"405 Method Not Allowed" in writer.payload

        reader, writer = self._reader_writer(b"GET /unknown HTTP/1.1\r\n", b"\r\n")
        await handle_process_metrics_client(
            reader, writer, render=lambda: rendered.render()
        )
        assert b"404 Not Found" in writer.payload

    def test_renderer_escapes_label_values_and_rejects_bad_stage_names(
        self,
    ) -> None:
        registry = OperationalMetrics(revision="rev-1")
        registry.observe_stage(stage="user-supplied-stage-label", duration_ms=5)
        registry.record_request(
            route="/bad?query=1", method="GET", status=200, duration_ms=1
        )
        registry.record_request(
            route="/route",
            method="GET",
            status=200,
            duration_ms=1,
        )
        text = registry.render()

        assert "user-supplied-stage-label" not in text
        assert "mkobi_batch_stage_duration_seconds" not in text
        # A concrete path carrying a query string is folded to unmatched.
        assert 'route="unmatched"' in text
        assert "query=1" not in text
        assert render_build_info_lines('a"b\\c')[2] == (
            'mkobi_build_info{revision="a\\"b\\\\c"} 1'
        )
        assert render_build_info_lines(None) == []

    def test_invalid_observations_are_ignored_without_raising(self) -> None:
        registry = OperationalMetrics(revision="rev")
        registry.record_request(
            route="/route", method="GET", status=200, duration_ms=float("nan")
        )
        registry.record_request(
            route="/route", method="GET", status=200, duration_ms=-1.0
        )
        registry.observe_stage(stage="settled", duration_ms=float("inf"))
        registry.observe_stage(stage="settled", duration_ms=None)

        text = registry.render()
        assert "mkobi_http_requests_total" not in text
        assert "mkobi_batch_stage_duration_seconds" not in text

    async def test_process_metrics_listener_binds_and_serves_healthz(
        self,
    ) -> None:
        from mkobi.core.operational_metrics import start_process_metrics_server

        server = await start_process_metrics_server("127.0.0.1", 0)
        try:
            port = server.sockets[0].getsockname()[1]
            reader, writer = await asyncio.wait_for(
                asyncio.open_connection("127.0.0.1", port), timeout=2.0
            )
            writer.write(b"GET /healthz HTTP/1.1\r\nHost: localhost\r\n\r\n")
            await writer.drain()
            payload = await asyncio.wait_for(reader.read(1024), timeout=2.0)
            writer.close()
            await writer.wait_closed()
        finally:
            server.close()
            await server.wait_closed()

        assert b"200 OK" in payload
        assert b"ok\n" in payload
