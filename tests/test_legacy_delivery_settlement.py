"""Cohort-gated settlement of abandoned legacy deliveries (DP-201, B07/270).

A legacy upload keeps its committed row and its artefact when submission is
unverifiable, because the broker may have accepted the job. Something must
eventually decide those rows, and the deciding rule is bounded twice:

* by a **cohort**: rows created before ``upload.legacy_delivery_cohort_started_at``
  were submitted under random RQ ids, so "no job at the derived id" proves
  nothing about them. An unset cohort disables the sweep entirely and costs no
  broker call and no database read;
* by a **grace**: a row younger than the delivery grace may still be publishing.

Inside those bounds a candidate is inspected through the normalized delivery
status. A missing or terminal job settles the row to ``FAILED`` exactly once
(conditional on ``QUEUED``), a waiting or running job is left alone, and an
unverifiable delivery is left alone and counted as unsafe.

These cases need PostgreSQL (real conditional transitions on committed rows) and
the real Redis/RQ broker (the verdict is a real ``Job.fetch``), so they run in
the container lane.
"""

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
import redis
from rq.job import JobStatus
from sqlalchemy import delete, select, update

import mkobi.core.task_queue as task_queue
import mkobi.workers.data_worker as data_worker
from mkobi.config import clear_config_cache
from mkobi.core.reconciler_lease import ReconcilerStatus
from mkobi.db.models.dashboard import Dashboard
from mkobi.db.models.processing_logs import ProcessingLog
from mkobi.db.repositories.dashboard_repo import DashboardRepository
from mkobi.db.repositories.processing_log_repo import ProcessingLogRepository
from mkobi.models.enums import ErrorCode, ProcessingStatus
from mkobi.workers.data_worker import (
    CLAIMABLE_PROCESSING_STATUSES,
    LEGACY_DELIVERY_SETTLEMENT_DETAIL,
    LEGACY_DELIVERY_SETTLEMENT_GRACE_SECONDS,
    LEGACY_DELIVERY_SETTLEMENT_MESSAGE,
    LEGACY_DELIVERY_SETTLEMENT_SCAN_LIMIT,
    ClaimOutcome,
    _queued_legacy_delivery_candidates,
    _update_processing_log_status,
    settle_abandoned_legacy_deliveries,
)
from tests.template_release_support import THEISS_RELEASE_ID


@pytest.fixture
async def settlement_dashboard(async_db_session) -> AsyncIterator[UUID]:
    """A dashboard whose processing rows are removed after the test."""
    dashboard = await DashboardRepository().create(
        db=async_db_session,
        name=f"settlement_{uuid4().hex[:8]}",
        description="Legacy delivery settlement",
        template_release_id=THEISS_RELEASE_ID,
    )
    await async_db_session.commit()
    try:
        yield dashboard.id
    finally:
        await async_db_session.execute(
            delete(Dashboard).where(Dashboard.id == dashboard.id)
        )
        await async_db_session.commit()


@pytest.fixture
async def isolated_settlement_window(async_db_session) -> None:
    """Keep other tests' committed ``QUEUED`` rows out of this test's window.

    The sweep is global by design, and the test database is shared for the whole
    session, so a ``QUEUED`` row another module committed and abandoned would be
    a candidate here and would be counted by the counters these cases assert on.
    Moving every such row to the present puts it inside the grace window, where
    it is deliberately not a candidate. Only the disposable test database is
    touched.
    """
    await async_db_session.execute(
        update(ProcessingLog)
        .where(ProcessingLog.status == ProcessingStatus.QUEUED)
        .values(started_at=datetime.now(UTC))
    )
    await async_db_session.commit()


@pytest.fixture
def settlement_clock() -> datetime:
    """The fixed instant the sweep's grace window is evaluated at."""
    return datetime.now(UTC)


@pytest.fixture
def cohort(monkeypatch, settlement_clock) -> datetime:
    """Pin the settlement cohort an hour before the sweep's reference instant."""
    cohort_started_at = settlement_clock - timedelta(hours=1)
    monkeypatch.setattr(
        data_worker,
        "get_config",
        lambda: SimpleNamespace(
            upload=SimpleNamespace(legacy_delivery_cohort_started_at=cohort_started_at)
        ),
    )
    return cohort_started_at


@pytest.fixture
def legacy_jobs():
    """Ids of the jobs this test enqueued, drained from the broker afterwards."""
    clear_config_cache()
    task_queue.get_rq_queue.cache_clear()
    queue = task_queue.get_rq_queue()
    job_ids: list[str] = []
    try:
        yield queue, job_ids
    finally:
        with queue.connection.pipeline() as pipeline:
            for job_id in job_ids:
                pipeline.lrem(queue.key, 0, job_id)
                pipeline.delete(f"rq:job:{job_id}")
                pipeline.delete(f"rq:results:{job_id}")
            pipeline.execute()
        clear_config_cache()
        task_queue.get_rq_queue.cache_clear()


async def _seed_queued(
    session,
    *,
    dashboard_id: UUID | None,
    started_at: datetime,
) -> UUID:
    """Commit one ``QUEUED`` row carrying the given dashboard and acceptance time."""
    log = await ProcessingLogRepository().create_log(
        dashboard_id=dashboard_id,
        status=ProcessingStatus.QUEUED,
        message="File accepted, awaiting processing",
        db=session,
    )
    await session.execute(
        update(ProcessingLog)
        .where(ProcessingLog.id == log.id)
        .values(started_at=started_at)
    )
    await session.commit()
    return log.id


async def _read_row(session, log_id: UUID) -> dict:
    """Read one row's settlement-relevant columns."""
    result = await session.execute(
        select(
            ProcessingLog.status,
            ProcessingLog.message,
            ProcessingLog.detail,
            ProcessingLog.error_code,
        ).where(ProcessingLog.id == log_id)
    )
    row = result.one()
    return {
        "status": row[0],
        "message": row[1],
        "detail": row[2],
        "error_code": row[3],
    }


def _enqueue_legacy(queue, *, task_id: str, dashboard_id: str) -> str:
    """Enqueue the real legacy job whose identity the sweep verifies."""
    job_id = task_queue.legacy_job_id(task_id)
    queue.enqueue(
        task_queue.LEGACY_WORKER_FUNCTION,
        file_path_str=f"/tmp/{task_id}.csv",
        dashboard_id_str=dashboard_id,
        task_id=task_id,
        mode="overwrite",
        processing_config_dict=None,
        job_id=job_id,
    )
    return job_id


class TestInertWithoutACohort:
    """An unset cohort costs nothing."""

    async def test_an_unset_cohort_settles_nothing_and_opens_no_broker(
        self,
        async_db_session,
        settlement_dashboard,
        settlement_clock,
        monkeypatch,
    ):
        """No cohort means no settlement, no database read and no broker client."""
        log_id = await _seed_queued(
            async_db_session,
            dashboard_id=settlement_dashboard,
            started_at=(
                settlement_clock
                - timedelta(seconds=LEGACY_DELIVERY_SETTLEMENT_GRACE_SECONDS + 60)
            ),
        )

        def broker_must_not_open():  # pragma: no cover - asserted by failure
            raise AssertionError("an unset cohort must not open a broker client")

        def session_must_not_open():  # pragma: no cover - asserted by failure
            raise AssertionError("an unset cohort must not read the database")

        def config_without_cohort():
            return SimpleNamespace(
                upload=SimpleNamespace(legacy_delivery_cohort_started_at=None)
            )

        monkeypatch.setattr(data_worker, "get_config", config_without_cohort)
        monkeypatch.setattr(task_queue, "get_rq_queue", broker_must_not_open)
        monkeypatch.setattr(data_worker, "get_session", session_must_not_open)

        snapshot = ReconcilerStatus()
        settled = await settle_abandoned_legacy_deliveries(
            status=snapshot, now=settlement_clock
        )

        assert settled == 0
        assert snapshot.settled_count == 0
        assert snapshot.terminal_count == 0
        assert snapshot.busy_count == 0
        assert snapshot.unsafe_count == 0

        row = await _read_row(async_db_session, log_id)
        assert row["status"] == ProcessingStatus.QUEUED


class TestSettlementOfAbandonedRows:
    """A missing or terminal new-cohort job settles its row exactly once."""

    async def test_an_absent_job_settles_the_row_once_and_the_next_tick_is_a_noop(
        self,
        async_db_session,
        isolated_settlement_window,
        settlement_dashboard,
        settlement_clock,
        cohort,
    ):
        """Nothing was ever published, so the row can never run: settle it once."""
        log_id = await _seed_queued(
            async_db_session,
            dashboard_id=settlement_dashboard,
            started_at=(
                settlement_clock
                - timedelta(seconds=LEGACY_DELIVERY_SETTLEMENT_GRACE_SECONDS + 1)
            ),
        )
        snapshot = ReconcilerStatus()

        settled = await settle_abandoned_legacy_deliveries(
            status=snapshot, session=async_db_session, now=settlement_clock
        )
        await async_db_session.commit()

        assert settled == 1
        assert snapshot.settled_count == 1
        assert snapshot.terminal_count == 0
        assert snapshot.busy_count == 0
        assert snapshot.unsafe_count == 0

        row = await _read_row(async_db_session, log_id)
        assert row["status"] == ProcessingStatus.FAILED
        assert row["message"] == LEGACY_DELIVERY_SETTLEMENT_MESSAGE
        assert row["detail"] == LEGACY_DELIVERY_SETTLEMENT_DETAIL
        assert row["error_code"] == ErrorCode.FILE_PROCESSING_ERROR.value

        # Second tick: the row is no longer QUEUED, so it is not a candidate.
        settled_again = await settle_abandoned_legacy_deliveries(
            status=snapshot, session=async_db_session, now=settlement_clock
        )
        await async_db_session.commit()

        assert settled_again == 0
        assert snapshot.settled_count == 1, "a settled row cannot settle twice"

    @pytest.mark.parametrize(
        "job_status",
        [JobStatus.FAILED, JobStatus.STOPPED, JobStatus.CANCELED],
    )
    async def test_a_terminal_job_settles_the_row_and_is_counted_terminal(
        self,
        async_db_session,
        isolated_settlement_window,
        settlement_dashboard,
        settlement_clock,
        cohort,
        legacy_jobs,
        job_status,
    ):
        """A job that already ended unsuccessfully settles its row, once."""
        queue, job_ids = legacy_jobs
        log_id = await _seed_queued(
            async_db_session,
            dashboard_id=settlement_dashboard,
            started_at=(
                settlement_clock
                - timedelta(seconds=LEGACY_DELIVERY_SETTLEMENT_GRACE_SECONDS + 1)
            ),
        )
        job_id = _enqueue_legacy(
            queue, task_id=str(log_id), dashboard_id=str(settlement_dashboard)
        )
        job_ids.append(job_id)
        queue.fetch_job(job_id).set_status(job_status)

        snapshot = ReconcilerStatus()
        settled = await settle_abandoned_legacy_deliveries(
            status=snapshot, session=async_db_session, now=settlement_clock
        )
        await async_db_session.commit()

        assert settled == 1
        assert snapshot.settled_count == 1
        assert snapshot.terminal_count == 1
        assert snapshot.busy_count == 0
        assert snapshot.unsafe_count == 0
        row = await _read_row(async_db_session, log_id)
        assert row["status"] == ProcessingStatus.FAILED

    async def test_a_pre_cohort_row_is_never_inspected(
        self,
        async_db_session,
        isolated_settlement_window,
        settlement_dashboard,
        settlement_clock,
        cohort,
        monkeypatch,
    ):
        """A row older than the cohort may hold a random-id job; leave it alone."""
        log_id = await _seed_queued(
            async_db_session,
            dashboard_id=settlement_dashboard,
            started_at=cohort - timedelta(seconds=1),
        )

        def broker_must_not_open():  # pragma: no cover - asserted by failure
            raise AssertionError("a pre-cohort row must not be inspected")

        monkeypatch.setattr(task_queue, "get_rq_queue", broker_must_not_open)

        snapshot = ReconcilerStatus()
        settled = await settle_abandoned_legacy_deliveries(
            status=snapshot, session=async_db_session, now=settlement_clock
        )

        assert settled == 0
        assert snapshot.settled_count == 0
        row = await _read_row(async_db_session, log_id)
        assert row["status"] == ProcessingStatus.QUEUED

    async def test_a_row_without_a_dashboard_is_unsafe_and_never_settled(
        self,
        async_db_session,
        isolated_settlement_window,
        settlement_clock,
        cohort,
        monkeypatch,
    ):
        """A row without a dashboard id is unsafe, not inspectable.

        The submitted job carries the dashboard id as a correlation key, so a
        row without one cannot be identified. Inspecting it under a fabricated
        key would produce an unverifiable verdict -- and, finding no job at that
        key, would settle the row -- so the sweep counts the candidate unsafe
        and leaves the row exactly as it was.
        """
        log_id = await _seed_queued(
            async_db_session,
            dashboard_id=None,
            started_at=(
                settlement_clock
                - timedelta(seconds=LEGACY_DELIVERY_SETTLEMENT_GRACE_SECONDS + 1)
            ),
        )

        inspected: list[str] = []

        async def record_inspection(job_id: str, *, task_id: str, dashboard_id: str):
            """An unidentifiable row must never reach the broker seam."""
            inspected.append(dashboard_id)
            return "absent"

        monkeypatch.setattr(data_worker, "legacy_delivery_status", record_inspection)

        snapshot = ReconcilerStatus()
        settled = await settle_abandoned_legacy_deliveries(
            status=snapshot, session=async_db_session, now=settlement_clock
        )
        await async_db_session.commit()

        assert inspected == [], "a dashboard-less row must not be inspected"
        assert settled == 0
        assert snapshot.settled_count == 0
        assert snapshot.terminal_count == 0
        assert snapshot.busy_count == 0
        assert snapshot.unsafe_count == 1, "an unidentifiable delivery is unsafe"

        row = await _read_row(async_db_session, log_id)
        assert row["status"] == ProcessingStatus.QUEUED
        assert row["message"] == "File accepted, awaiting processing"


class TestSurvivingDeliveriesAreLeftAlone:
    """A job that exists, or a verdict that cannot be reached, changes nothing."""

    @pytest.mark.parametrize(
        ("job_status", "counter_field"),
        [
            (JobStatus.QUEUED, "busy_count"),
            (JobStatus.STARTED, "busy_count"),
            (JobStatus.DEFERRED, "busy_count"),
        ],
    )
    async def test_a_waiting_or_running_job_is_untouched(
        self,
        async_db_session,
        isolated_settlement_window,
        settlement_dashboard,
        settlement_clock,
        cohort,
        legacy_jobs,
        job_status,
        counter_field,
    ):
        """The job still exists and may run, so its row keeps waiting."""
        queue, job_ids = legacy_jobs
        log_id = await _seed_queued(
            async_db_session,
            dashboard_id=settlement_dashboard,
            started_at=(
                settlement_clock
                - timedelta(seconds=LEGACY_DELIVERY_SETTLEMENT_GRACE_SECONDS + 1)
            ),
        )
        job_id = _enqueue_legacy(
            queue, task_id=str(log_id), dashboard_id=str(settlement_dashboard)
        )
        job_ids.append(job_id)
        queue.fetch_job(job_id).set_status(job_status)

        snapshot = ReconcilerStatus()
        settled = await settle_abandoned_legacy_deliveries(
            status=snapshot, session=async_db_session, now=settlement_clock
        )
        await async_db_session.commit()

        assert settled == 0
        assert snapshot.settled_count == 0
        assert getattr(snapshot, counter_field) == 1
        row = await _read_row(async_db_session, log_id)
        assert row["status"] == ProcessingStatus.QUEUED

    @pytest.mark.parametrize("job_status", [JobStatus.QUEUED, JobStatus.STARTED])
    async def test_a_surviving_job_is_untouched_across_two_ticks(
        self,
        async_db_session,
        isolated_settlement_window,
        settlement_dashboard,
        settlement_clock,
        cohort,
        legacy_jobs,
        job_status,
    ):
        """Two consecutive ticks leave a surviving delivery alone.

        One tick proves the verdict; a second proves the sweep keeps no state
        that would settle the row simply because it was seen again, and that a
        surviving job's counters do not drift.
        """
        queue, job_ids = legacy_jobs
        log_id = await _seed_queued(
            async_db_session,
            dashboard_id=settlement_dashboard,
            started_at=(
                settlement_clock
                - timedelta(seconds=LEGACY_DELIVERY_SETTLEMENT_GRACE_SECONDS + 1)
            ),
        )
        job_id = _enqueue_legacy(
            queue, task_id=str(log_id), dashboard_id=str(settlement_dashboard)
        )
        job_ids.append(job_id)
        queue.fetch_job(job_id).set_status(job_status)

        snapshot = ReconcilerStatus()
        first_tick = await settle_abandoned_legacy_deliveries(
            status=snapshot, session=async_db_session, now=settlement_clock
        )
        await async_db_session.commit()
        second_tick = await settle_abandoned_legacy_deliveries(
            status=snapshot, session=async_db_session, now=settlement_clock
        )
        await async_db_session.commit()

        assert first_tick == 0
        assert second_tick == 0, "a second tick must not settle a surviving job"
        assert snapshot.settled_count == 0
        assert snapshot.terminal_count == 0
        assert snapshot.unsafe_count == 0
        assert snapshot.busy_count == 2, "each tick reports the surviving candidate"

        row = await _read_row(async_db_session, log_id)
        assert row["status"] == ProcessingStatus.QUEUED
        assert row["message"] == "File accepted, awaiting processing"

    async def test_an_unavailable_broker_leaves_the_candidate_untouched(
        self,
        async_db_session,
        isolated_settlement_window,
        settlement_dashboard,
        settlement_clock,
        cohort,
        monkeypatch,
    ):
        """An unreachable broker is never read as absence."""
        log_id = await _seed_queued(
            async_db_session,
            dashboard_id=settlement_dashboard,
            started_at=(
                settlement_clock
                - timedelta(seconds=LEGACY_DELIVERY_SETTLEMENT_GRACE_SECONDS + 1)
            ),
        )

        def unavailable(*_args, **_kwargs):
            raise redis.exceptions.TimeoutError("read timed out")

        monkeypatch.setattr(task_queue.Job, "fetch", unavailable)

        snapshot = ReconcilerStatus()
        settled = await settle_abandoned_legacy_deliveries(
            status=snapshot, session=async_db_session, now=settlement_clock
        )
        await async_db_session.commit()

        assert settled == 0
        assert snapshot.unsafe_count == 1
        assert snapshot.settled_count == 0
        row = await _read_row(async_db_session, log_id)
        assert row["status"] == ProcessingStatus.QUEUED
        assert row["message"] == "File accepted, awaiting processing"


class TestClaimAndSettlementRace:
    """The worker claim and the sweep settle at most once, between them."""

    async def test_a_worker_claim_between_the_scan_and_the_settle_wins(
        self,
        async_db_session,
        isolated_settlement_window,
        settlement_dashboard,
        settlement_clock,
        cohort,
        legacy_jobs,
        monkeypatch,
    ):
        """The sweep loses the conditional transition, so it settles nothing."""
        queue, job_ids = legacy_jobs
        log_id = await _seed_queued(
            async_db_session,
            dashboard_id=settlement_dashboard,
            started_at=(
                settlement_clock
                - timedelta(seconds=LEGACY_DELIVERY_SETTLEMENT_GRACE_SECONDS + 1)
            ),
        )
        job_id = _enqueue_legacy(
            queue, task_id=str(log_id), dashboard_id=str(settlement_dashboard)
        )
        job_ids.append(job_id)
        queue.fetch_job(job_id).set_status(JobStatus.FAILED)

        original_status = data_worker.legacy_delivery_status
        claimed: list[ClaimOutcome] = []

        async def claim_then_inspect(job_id: str, *, task_id: str, dashboard_id: str):
            """The worker wins the row after the scan, before the settle."""
            claimed.append(
                await _update_processing_log_status(
                    task_id=task_id,
                    status=ProcessingStatus.PROCESSING,
                    message="Processing started",
                    started_at=settlement_clock,
                    session=async_db_session,
                    expected_status=CLAIMABLE_PROCESSING_STATUSES,
                )
            )
            return await original_status(
                job_id, task_id=task_id, dashboard_id=dashboard_id
            )

        monkeypatch.setattr(data_worker, "legacy_delivery_status", claim_then_inspect)

        snapshot = ReconcilerStatus()
        settled = await settle_abandoned_legacy_deliveries(
            status=snapshot, session=async_db_session, now=settlement_clock
        )
        await async_db_session.commit()

        assert claimed == [ClaimOutcome.CLAIMED]
        assert settled == 0, "the sweep must not settle a row the worker claimed"
        assert snapshot.settled_count == 0
        row = await _read_row(async_db_session, log_id)
        assert row["status"] == ProcessingStatus.PROCESSING

        # A later tick finds no candidate, so the race settles at most once.
        settled_later = await settle_abandoned_legacy_deliveries(
            status=snapshot, session=async_db_session, now=settlement_clock
        )
        assert settled_later == 0
        assert snapshot.settled_count == 0


class TestCandidateScan:
    """The scan predicate, ordering and bound the sweep depends on."""

    async def test_the_scan_selects_exactly_the_grace_gated_queued_rows(
        self,
        async_db_session,
        isolated_settlement_window,
        settlement_dashboard,
        settlement_clock,
        cohort,
    ):
        """Only ``QUEUED`` rows of the cohort, older than the grace, are returned."""
        grace = timedelta(seconds=LEGACY_DELIVERY_SETTLEMENT_GRACE_SECONDS)
        # The cohort is one hour before the reference instant, so the eligible
        # window is [cohort, now - grace) -- roughly the last hour, less the grace.
        oldest = await _seed_queued(
            async_db_session,
            dashboard_id=settlement_dashboard,
            started_at=settlement_clock - grace - timedelta(minutes=50),
        )
        middle = await _seed_queued(
            async_db_session,
            dashboard_id=settlement_dashboard,
            started_at=settlement_clock - grace - timedelta(minutes=30),
        )
        newest = await _seed_queued(
            async_db_session,
            dashboard_id=settlement_dashboard,
            started_at=settlement_clock - grace - timedelta(minutes=10),
        )
        # Inside the grace: may still be publishing, so never a candidate.
        await _seed_queued(
            async_db_session,
            dashboard_id=settlement_dashboard,
            started_at=settlement_clock - grace + timedelta(seconds=1),
        )
        # Pre-cohort: its job identity is not derivable, so never a candidate.
        await _seed_queued(
            async_db_session,
            dashboard_id=settlement_dashboard,
            started_at=cohort - timedelta(seconds=1),
        )
        # Another status on the same window: never a candidate.
        settled_row = await ProcessingLogRepository().create_log(
            dashboard_id=settlement_dashboard,
            status=ProcessingStatus.FAILED,
            message="already settled",
            db=async_db_session,
        )
        await async_db_session.execute(
            update(ProcessingLog)
            .where(ProcessingLog.id == settled_row.id)
            .values(started_at=settlement_clock - grace - timedelta(minutes=45))
        )
        await async_db_session.commit()

        candidates = await _queued_legacy_delivery_candidates(
            cohort_started_at=cohort,
            cutoff=settlement_clock - grace,
            session=async_db_session,
        )

        assert [candidate.log_id for candidate in candidates] == [
            oldest,
            middle,
            newest,
        ], "candidates are ordered oldest first"

    async def test_the_scan_is_bounded(
        self,
        async_db_session,
        isolated_settlement_window,
        settlement_dashboard,
        settlement_clock,
        cohort,
        monkeypatch,
    ):
        """The scan never inspects more candidates than the module bound."""
        grace = timedelta(seconds=LEGACY_DELIVERY_SETTLEMENT_GRACE_SECONDS)
        for minutes in (50, 40, 30):
            await _seed_queued(
                async_db_session,
                dashboard_id=settlement_dashboard,
                started_at=settlement_clock - grace - timedelta(minutes=minutes),
            )
        monkeypatch.setattr(data_worker, "LEGACY_DELIVERY_SETTLEMENT_SCAN_LIMIT", 2)

        candidates = await _queued_legacy_delivery_candidates(
            cohort_started_at=cohort,
            cutoff=settlement_clock - grace,
            session=async_db_session,
        )

        assert len(candidates) == 2, "the scan honours the module bound"


class TestSettlementCounters:
    """The settlement counters stay out of the generic sweep counters."""

    async def test_settling_does_not_move_the_swept_count_or_the_sweep_count(
        self,
        async_db_session,
        isolated_settlement_window,
        settlement_dashboard,
        settlement_clock,
        cohort,
    ):
        """``last_swept_count`` keeps its "work items disposed of" meaning."""
        await _seed_queued(
            async_db_session,
            dashboard_id=settlement_dashboard,
            started_at=(
                settlement_clock
                - timedelta(seconds=LEGACY_DELIVERY_SETTLEMENT_GRACE_SECONDS + 1)
            ),
        )
        snapshot = ReconcilerStatus()
        snapshot.record_success(5, failed_count=1)

        settled = await settle_abandoned_legacy_deliveries(
            status=snapshot, session=async_db_session, now=settlement_clock
        )
        await async_db_session.commit()

        assert settled == 1
        assert snapshot.settled_count == 1
        assert snapshot.last_swept_count == 5, "settlement must not inflate the sweep"
        assert snapshot.last_failed_count == 1
        assert snapshot.sweep_count == 1, "settlement is not a sweep tick"

    def test_the_grace_is_its_own_bound(self):
        """The settlement grace is not the managed publication grace."""
        assert LEGACY_DELIVERY_SETTLEMENT_GRACE_SECONDS == 300
        assert (
            LEGACY_DELIVERY_SETTLEMENT_GRACE_SECONDS
            != task_queue.MANAGED_DELIVERY_GRACE_SECONDS
        )
        assert LEGACY_DELIVERY_SETTLEMENT_SCAN_LIMIT > 0
