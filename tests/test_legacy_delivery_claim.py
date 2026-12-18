"""Conditional claim of a legacy processing row by the worker (DP-201, B07/269).

The worker used to publish ``PROCESSING`` unconditionally by id, so a run that
started after acceptance had compensated its row -- or after reconciliation had
settled it, or after a duplicate delivery had claimed it -- could resurrect a
settled row and replace the dashboard's aggregates on the strength of work it no
longer owned.

These cases pin the replacement contract:

* the entry transition is a *claim*: it applies only while the row still carries
  one of the claimable statuses and reports ``claimed`` / ``lost`` / ``missing``;
* a lost claim or a missing row returns before any mutation and before every
  unlink site, and a missing row is never created or resurrected;
* rows a direct caller seeds as ``UPLOADED`` still process, because that is the
  pre-queue state the suite's own fixtures write;
* the production-only lock-wait policy is still evaluated before the claim.

PostgreSQL is required: the claim is a real conditional ``UPDATE`` and the
``missing`` verdict is decided by reading the row inside the same transaction.
"""

import os
from collections.abc import AsyncIterator
from pathlib import Path
from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, func, select

from mkobi.db.models.aggregated_data import AggregatedData
from mkobi.db.models.dashboard import Dashboard
from mkobi.db.models.processing_logs import ProcessingLog
from mkobi.db.repositories.dashboard_repo import DashboardRepository
from mkobi.db.repositories.graph_repo import GraphRepository
from mkobi.db.repositories.processing_log_repo import ProcessingLogRepository
from mkobi.models.enums import ErrorCode, GraphType, ProcessingStatus
from mkobi.utils.exceptions import AppException
from mkobi.workers.data_worker import (
    ClaimOutcome,
    _process_csv_file_async,
    _update_processing_log_status,
    process_csv_background,
)
from tests.template_release_support import THEISS_RELEASE_ID

CSV_CONTENT = b"category,sales\nAlpha,10\nBeta,20\n"


@pytest.fixture
async def claim_dashboard(async_db_session) -> AsyncIterator[UUID]:
    """A dashboard with one graph, removed with its rows after the test."""
    dashboard = await DashboardRepository().create(
        db=async_db_session,
        name=f"claim_{uuid4().hex[:8]}",
        description="Conditional claim acceptance",
        template_release_id=THEISS_RELEASE_ID,
    )
    await GraphRepository().create(
        db=async_db_session,
        dashboard_id=dashboard.id,
        name="Sales",
        type=GraphType.TABLE,
        dimensions=["category"],
        metrics=["sales"],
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
def claim_csv(tmp_path) -> Path:
    """A parsable CSV the worker could process if it won the claim."""
    path = tmp_path / f"{uuid4()}.csv"
    path.write_bytes(CSV_CONTENT)
    return path


async def _seed_row(
    session,
    *,
    dashboard_id: UUID,
    status: ProcessingStatus,
    message: str = "seeded",
) -> ProcessingLog:
    """Create and commit one processing row in the requested status."""
    log = await ProcessingLogRepository().create_log(
        dashboard_id=dashboard_id,
        status=status,
        message=message,
        db=session,
    )
    await session.commit()
    return log


async def _read_status(session, log_id: UUID) -> tuple[ProcessingStatus, str | None]:
    """Read one row's status and message as an independent statement."""
    result = await session.execute(
        select(ProcessingLog.status, ProcessingLog.message).where(
            ProcessingLog.id == log_id
        )
    )
    row = result.one()
    return row[0], row[1]


class TestConditionalStatusTransition:
    """The three-state outcome of the guarded status write."""

    async def test_a_queued_row_is_claimed(self, async_db_session, claim_dashboard):
        """A ``QUEUED`` row is claimed and moved to ``PROCESSING``."""
        log = await _seed_row(
            async_db_session,
            dashboard_id=claim_dashboard,
            status=ProcessingStatus.QUEUED,
        )

        outcome = await _update_processing_log_status(
            task_id=str(log.id),
            status=ProcessingStatus.PROCESSING,
            message="Processing started",
            session=async_db_session,
            expected_status=(
                ProcessingStatus.QUEUED,
                ProcessingStatus.UPLOADED,
            ),
        )

        assert outcome is ClaimOutcome.CLAIMED
        await async_db_session.commit()
        status, message = await _read_status(async_db_session, log.id)
        assert status == ProcessingStatus.PROCESSING
        assert message == "Processing started"

    async def test_an_uploaded_row_is_claimable_for_direct_callers(
        self, async_db_session, claim_dashboard
    ):
        """``UPLOADED`` stays claimable: direct-call fixtures seed that status."""
        log = await _seed_row(
            async_db_session,
            dashboard_id=claim_dashboard,
            status=ProcessingStatus.UPLOADED,
        )

        outcome = await _update_processing_log_status(
            task_id=str(log.id),
            status=ProcessingStatus.PROCESSING,
            message="Processing started",
            session=async_db_session,
            expected_status=(
                ProcessingStatus.QUEUED,
                ProcessingStatus.UPLOADED,
            ),
        )

        assert outcome is ClaimOutcome.CLAIMED

    async def test_a_settled_row_is_lost_and_left_untouched(
        self, async_db_session, claim_dashboard
    ):
        """A row another actor settled reports ``lost``, not a claim."""
        log = await _seed_row(
            async_db_session,
            dashboard_id=claim_dashboard,
            status=ProcessingStatus.FAILED,
            message="settled by reconciliation",
        )

        outcome = await _update_processing_log_status(
            task_id=str(log.id),
            status=ProcessingStatus.PROCESSING,
            message="Processing started",
            session=async_db_session,
            expected_status=(
                ProcessingStatus.QUEUED,
                ProcessingStatus.UPLOADED,
            ),
        )

        assert outcome is ClaimOutcome.LOST
        await async_db_session.commit()
        status, message = await _read_status(async_db_session, log.id)
        assert status == ProcessingStatus.FAILED
        assert message == "settled by reconciliation"

    async def test_an_already_processing_row_is_lost(
        self, async_db_session, claim_dashboard
    ):
        """A duplicate delivery of an in-flight run cannot claim it again."""
        log = await _seed_row(
            async_db_session,
            dashboard_id=claim_dashboard,
            status=ProcessingStatus.PROCESSING,
            message="already running",
        )

        outcome = await _update_processing_log_status(
            task_id=str(log.id),
            status=ProcessingStatus.PROCESSING,
            message="Processing started",
            session=async_db_session,
            expected_status=(
                ProcessingStatus.QUEUED,
                ProcessingStatus.UPLOADED,
            ),
        )

        assert outcome is ClaimOutcome.LOST
        await async_db_session.commit()
        status, message = await _read_status(async_db_session, log.id)
        assert status == ProcessingStatus.PROCESSING
        assert message == "already running"

    async def test_a_missing_row_is_missing_and_not_created(self, async_db_session):
        """No row is ``missing`` -- distinct from ``lost`` -- and none appears."""
        absent_id = uuid4()

        outcome = await _update_processing_log_status(
            task_id=str(absent_id),
            status=ProcessingStatus.PROCESSING,
            message="Processing started",
            session=async_db_session,
            expected_status=(
                ProcessingStatus.QUEUED,
                ProcessingStatus.UPLOADED,
            ),
        )

        assert outcome is ClaimOutcome.MISSING
        stored = await async_db_session.execute(
            select(func.count())
            .select_from(ProcessingLog)
            .where(ProcessingLog.id == absent_id)
        )
        assert stored.scalar_one() == 0, "a missing row must never be created"

    async def test_unconditional_callers_still_raise_for_a_missing_row(
        self, async_db_session
    ):
        """The historical raise-on-zero-row contract is unchanged."""
        with pytest.raises(AppException) as raised:
            await _update_processing_log_status(
                task_id=str(uuid4()),
                status=ProcessingStatus.COMPLETED,
                message="Processing completed",
                session=async_db_session,
            )

        assert raised.value.code is ErrorCode.NOT_FOUND


class TestWorkerClaim:
    """The worker's entry transition, observed through the public entry point."""

    async def test_a_lost_claim_mutates_nothing_and_unlinks_no_file(
        self, async_db_session, claim_dashboard, claim_csv
    ):
        """A settled row is neither processed nor stripped of its artefact."""
        log = await _seed_row(
            async_db_session,
            dashboard_id=claim_dashboard,
            status=ProcessingStatus.FAILED,
            message="settled before the worker started",
        )

        result = await process_csv_background(
            file_path_str=str(claim_csv),
            task_id=str(log.id),
            dashboard_id_str=str(claim_dashboard),
            processing_config_dict=None,
            mode="overwrite",
            db_session=async_db_session,
        )

        assert result["success"] is False
        assert result["claimed"] is False
        assert result["claim_outcome"] == ClaimOutcome.LOST.value
        assert result["rows_processed"] == 0
        assert claim_csv.exists(), "a lost claim must not remove the input file"

        await async_db_session.commit()
        status, message = await _read_status(async_db_session, log.id)
        assert status == ProcessingStatus.FAILED
        assert message == "settled before the worker started"
        stored = await async_db_session.execute(
            select(func.count())
            .select_from(AggregatedData)
            .where(AggregatedData.dashboard_id == claim_dashboard)
        )
        assert stored.scalar_one() == 0, "a lost claim must not write aggregates"

    async def test_a_missing_row_is_reported_missing_and_never_recreated(
        self, async_db_session, claim_dashboard, claim_csv
    ):
        """A run whose row does not exist owns nothing and leaves the file."""
        absent_id = uuid4()

        result = await process_csv_background(
            file_path_str=str(claim_csv),
            task_id=str(absent_id),
            dashboard_id_str=str(claim_dashboard),
            processing_config_dict=None,
            mode="overwrite",
            db_session=async_db_session,
        )

        assert result["success"] is False
        assert result["claim_outcome"] == ClaimOutcome.MISSING.value
        assert claim_csv.exists(), "a missing row must not remove the input file"

        stored = await async_db_session.execute(
            select(func.count())
            .select_from(ProcessingLog)
            .where(ProcessingLog.id == absent_id)
        )
        assert stored.scalar_one() == 0, "a missing row must never be recreated"

    async def test_an_uploaded_row_seeded_by_a_direct_caller_still_processes(
        self, async_db_session, claim_dashboard, claim_csv
    ):
        """Direct-call fixtures seed ``UPLOADED``; the claim must accept it."""
        log = await _seed_row(
            async_db_session,
            dashboard_id=claim_dashboard,
            status=ProcessingStatus.UPLOADED,
        )

        result = await process_csv_background(
            file_path_str=str(claim_csv),
            task_id=str(log.id),
            dashboard_id_str=str(claim_dashboard),
            processing_config_dict=None,
            mode="overwrite",
            db_session=async_db_session,
        )

        assert result["success"] is True
        assert result["rows_processed"] > 0
        await async_db_session.commit()
        status, _ = await _read_status(async_db_session, log.id)
        assert status == ProcessingStatus.COMPLETED
        assert not claim_csv.exists(), "a claimable run still reclaims its file"


class TestProductionPolicyPrecedesTheClaim:
    """The unbounded-lock-wait refusal runs before the claim and the session."""

    async def test_the_policy_refusal_precedes_the_claim(self, monkeypatch, tmp_path):
        """An unbounded lock wait is refused before any claim or session opens."""
        import mkobi.workers.data_worker as data_worker
        from mkobi.config import Settings

        for key in list(os.environ):
            if key.startswith(("DATABASE__", "MANAGED_BATCH__", "UPLOAD__")):
                monkeypatch.delenv(key, raising=False)
        monkeypatch.delenv("ENV", raising=False)
        monkeypatch.delenv("DEBUG", raising=False)
        monkeypatch.setenv("DATABASE__LOCK_TIMEOUT_MS", "0")
        config = Settings(_env_file=None)

        claim = AsyncMock()
        session_opened = AsyncMock()

        with (
            patch.object(data_worker, "get_config", return_value=config),
            patch.object(data_worker, "_update_processing_log_status", new=claim),
            patch.object(data_worker, "get_session", new=session_opened),
        ):
            with pytest.raises(AppException) as raised:
                await _process_csv_file_async(
                    file_path_str=str(tmp_path / "absent.csv"),
                    task_id=str(uuid4()),
                    dashboard_id_str=str(uuid4()),
                )

        assert raised.value.code is ErrorCode.INTERNAL_ERROR
        assert "DATABASE__LOCK_TIMEOUT_MS" in (raised.value.detail or "")
        assert session_opened.await_count == 0, "no session may open before the policy"
        assert claim.await_count == 1
        claim_kwargs = claim.await_args.kwargs
        # The one status write is the compensation's FAILED report, not a claim.
        assert claim_kwargs["status"] is ProcessingStatus.FAILED
        assert "expected_status" not in claim_kwargs
