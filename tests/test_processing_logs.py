"""Tests for processing logs functionality."""

import io
import json
import logging
import os
import struct
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete

from mkobi.core.operational_alerts import (
    AlertClass,
    OperationalSnapshot,
    classify_health_status,
    classify_http_response,
    evaluate_alerts,
    snapshot_from_mapping,
)
from mkobi.core.operational_metrics import get_process_metrics
from mkobi.data.storage.manager import StorageManager
from mkobi.db.models.aggregated_data import AggregatedData
from mkobi.db.models.dashboard import Dashboard
from mkobi.db.models.graphs import Graph
from mkobi.db.models.processing_logs import ProcessingLog
from mkobi.db.repositories.ingestion_batch_repo import _stage_event
from mkobi.db.repositories.processing_log_repo import ProcessingLogRepository
from mkobi.models.enums import GraphType, ProcessingStatus
from mkobi.models.processing_logs import (
    ProcessingLogCreate,
    ProcessingLogFilter,
    ProcessingLogRead,
)
from mkobi.services.processing_log_service import (
    ProcessingLogService,
    _validate_transition,
)
from mkobi.utils.exceptions import AppException, ErrorCode
from mkobi.workers.data_worker import (
    cleanup_stale_processing_logs,
    mark_orphaned_uploaded_logs_failed,
)
from tests.template_release_support import THEISS_RELEASE_ID


class TestProcessingLogModelShape:
    """The record's shape, pinned: it names no artefact.

    Under ruling D-06-A = (b) the accepted artefact is scratch space, so the
    durable record deliberately carries **no** filename or path column. This
    test holds that decision: adding one would re-introduce exactly the false
    claim FAB-3 removed (a record that can disagree with a store), and it is
    phase-14's DDL surface (C06-03), not this block's.
    """

    def test_processing_log_has_no_artefact_name_or_path_column(self):
        """No column claims to name the artefact."""
        columns = set(ProcessingLog.__table__.columns.keys())
        forbidden = {
            "artifact_filename",
            "artefact_filename",
            "filename",
            "file_path",
            "filepath",
            "path",
            "artifact_path",
            "artefact_path",
        }
        offending = columns & forbidden
        assert offending == set(), (
            f"ProcessingLog must not name an artefact, found {sorted(offending)}"
        )

    def test_processing_log_keeps_its_declared_columns(self):
        """The declared columns are unchanged apart from the DP-104 detail column.

        DP-104 adds a nullable ``detail`` column carrying structured,
        client-facing failure context (skipped chart names); no artefact-naming
        column is introduced.
        """
        columns = set(ProcessingLog.__table__.columns.keys())
        assert columns == {
            "id",
            "dashboard_id",
            "status",
            "message",
            "started_at",
            "finished_at",
            "error_code",
            "detail",
        }


class TestProcessingLogFilter:
    """Tests for ProcessingLogFilter model."""

    def test_filter_defaults(self):
        """Test default values for filter."""
        filter_obj = ProcessingLogFilter()
        assert filter_obj.dashboard_id is None
        assert filter_obj.status is None
        assert filter_obj.date_from is None
        assert filter_obj.date_to is None
        assert filter_obj.skip == 0
        assert filter_obj.limit == 100

    def test_filter_with_values(self):
        """Test filter with values."""
        dashboard_id = uuid4()
        filter_obj = ProcessingLogFilter(
            dashboard_id=dashboard_id,
            status=ProcessingStatus.STARTED,
            skip=10,
            limit=50,
        )
        assert filter_obj.dashboard_id == dashboard_id
        assert filter_obj.status == ProcessingStatus.STARTED
        assert filter_obj.skip == 10
        assert filter_obj.limit == 50


class TestProcessingLogModels:
    """Tests for ProcessingLog models."""

    def test_create_model(self):
        """Test ProcessingLogCreate model."""
        create_obj = ProcessingLogCreate(
            status=ProcessingStatus.STARTED,
            message="Test message",
        )
        assert create_obj.dashboard_id is None
        assert create_obj.status == ProcessingStatus.STARTED
        assert create_obj.message == "Test message"

    def test_read_model(self):
        """Test ProcessingLogRead model."""
        log_id = uuid4()
        read_obj = ProcessingLogRead(
            id=log_id,
            status=ProcessingStatus.COMPLETED,
            message="Completed",
            started_at=datetime.now(),
            finished_at=datetime.now(),
        )
        assert read_obj.id == log_id
        assert read_obj.status == ProcessingStatus.COMPLETED


class TestProcessingLogRepository:
    """Tests for ProcessingLogRepository."""

    @pytest.mark.asyncio
    async def test_create_log(self, async_db_session):
        """Test creating a log entry."""
        repo = ProcessingLogRepository()

        log = await repo.create_log(
            dashboard_id=None,
            status=ProcessingStatus.STARTED,
            message="Test log",
            db=async_db_session,
        )

        assert log.dashboard_id is None
        assert log.status == ProcessingStatus.STARTED
        assert log.message == "Test log"
        assert log.started_at is not None

    @pytest.mark.asyncio
    async def test_update_status(self, async_db_session):
        """Test updating log status."""
        repo = ProcessingLogRepository()

        log = await repo.create_log(
            dashboard_id=None,
            status=ProcessingStatus.STARTED,
            message="Test",
            db=async_db_session,
        )

        await repo.update_status(
            log_id=log.id,
            status=ProcessingStatus.COMPLETED,
            message="Completed",
            db=async_db_session,
        )

        # Verify update
        updated = await repo.get_by_id(log.id, db=async_db_session)
        assert updated is not None
        assert updated.status == ProcessingStatus.COMPLETED
        assert updated.message == "Completed"
        assert updated.finished_at is not None

    @pytest.mark.asyncio
    async def test_get_by_dashboard(self, async_db_session):
        """Test getting logs by dashboard."""
        repo = ProcessingLogRepository()

        # Clean up any existing logs with None dashboard_id for test isolation
        from sqlalchemy import delete

        from mkobi.db.models.processing_logs import ProcessingLog

        await async_db_session.execute(
            delete(ProcessingLog).where(ProcessingLog.dashboard_id.is_(None))
        )
        await async_db_session.commit()

        # Create multiple logs with None dashboard_id
        log1 = await repo.create_log(
            dashboard_id=None,
            status=ProcessingStatus.STARTED,
            message="Test1",
            db=async_db_session,
        )
        log2 = await repo.create_log(
            dashboard_id=None,
            status=ProcessingStatus.COMPLETED,
            message="Test2",
            db=async_db_session,
        )
        await async_db_session.commit()

        logs = await repo.get_by_dashboard(None, db=async_db_session)
        # Filter to only count our test logs (other tests may have added data)
        test_logs = [log for log in logs if log.id in (log1.id, log2.id)]
        assert len(test_logs) == 2

    @pytest.mark.asyncio
    async def test_get_filtered(self, async_db_session):
        """Test filtered log retrieval."""
        repo = ProcessingLogRepository()

        # Clean up any existing COMPLETED logs with None dashboard_id for test isolation
        from sqlalchemy import delete

        from mkobi.db.models.processing_logs import ProcessingLog

        await async_db_session.execute(
            delete(ProcessingLog).where(
                ProcessingLog.status == ProcessingStatus.COMPLETED,
                ProcessingLog.dashboard_id.is_(None),
            )
        )
        await async_db_session.commit()

        log2 = await repo.create_log(
            dashboard_id=None,
            status=ProcessingStatus.COMPLETED,
            message="Test2",
            db=async_db_session,
        )
        await async_db_session.commit()

        filters = ProcessingLogFilter(
            status=ProcessingStatus.COMPLETED,
        )

        logs = await repo.get_filtered(filters, db=async_db_session)
        # Verify our log2 is in the results
        assert any(log.id == log2.id for log in logs)
        assert any(log.status == ProcessingStatus.COMPLETED for log in logs)


class TestProcessingLogService:
    """Tests for ProcessingLogService."""

    @pytest.fixture
    def service(self, async_db_session):
        """Create service with repository."""
        from mkobi.db.repositories.processing_log_repo import ProcessingLogRepository

        repo = ProcessingLogRepository()
        return ProcessingLogService(repo)

    @pytest.mark.asyncio
    async def test_create_started_log(self, service, async_db_session):
        """Test creating started log via service."""
        result = await service.create_started_log(None, async_db_session)

        assert isinstance(result, ProcessingLogRead)
        assert result.dashboard_id is None
        assert result.status == ProcessingStatus.STARTED

    @pytest.mark.asyncio
    async def test_update_to_completed(self, service, async_db_session):
        """Test updating log to completed via valid state transitions."""
        # Create a log and follow proper state transitions
        log = await service.create_started_log(None, async_db_session)

        # Follow proper flow: STARTED -> UPLOADED -> PROCESSING -> COMPLETED
        await service.update_to_uploaded(log.id, async_db_session)
        await service.update_to_processing(log.id, async_db_session)

        # Update to completed
        result = await service.update_to_completed(
            log.id,
            "All good",
            async_db_session,
        )

        assert result is not None
        assert result.status == ProcessingStatus.COMPLETED
        assert result.message == "All good"

    @pytest.mark.asyncio
    async def test_update_to_failed(self, service, async_db_session):
        """Test updating log to failed."""
        # First create a log
        log = await service.create_started_log(None, async_db_session)

        # Update to failed
        result = await service.update_to_failed(
            log.id, "Error occurred", async_db_session
        )

        assert result is not None
        assert result.status == ProcessingStatus.FAILED
        assert result.message == "Error occurred"

    @pytest.mark.asyncio
    async def test_get_filtered(self, service, async_db_session):
        """Test getting filtered logs via service."""
        # Clean up any existing COMPLETED logs with None dashboard_id for test isolation
        from sqlalchemy import delete

        from mkobi.db.models.processing_logs import ProcessingLog

        await async_db_session.execute(
            delete(ProcessingLog).where(
                ProcessingLog.status == ProcessingStatus.COMPLETED,
                ProcessingLog.dashboard_id.is_(None),
            )
        )
        await async_db_session.commit()

        # Create logs
        log1 = await service.create_started_log(None, async_db_session)
        await service.update_to_uploaded(log1.id, async_db_session)
        await service.update_to_processing(log1.id, async_db_session)
        await service.update_to_completed(
            log1.id,
            "Done",
            async_db_session,
        )
        await service.create_started_log(None, async_db_session)

        filters = ProcessingLogFilter(
            status=ProcessingStatus.COMPLETED,
        )

        logs = await service.get_filtered(filters, async_db_session)
        # Verify log1 is in the results - filter to only check our test log
        test_logs = [log for log in logs if log.id == log1.id]
        assert len(test_logs) == 1
        assert test_logs[0].status == ProcessingStatus.COMPLETED

    @pytest.mark.asyncio
    async def test_update_processing_log_with_finished_at(
        self, service, async_db_session
    ):
        """Test update_processing_log with custom finished_at timestamp."""
        # Create a log and set to PROCESSING status for valid transition to COMPLETED
        log = await service.create_started_log(None, async_db_session)
        await service.update_to_uploaded(log.id, async_db_session)
        await service.update_to_processing(log.id, async_db_session)

        # Update with custom finished_at (UTC-aware for consistency)
        custom_finished = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
        result = await service.update_processing_log(
            log_id=log.id,
            status="completed",
            message="Custom finished",
            finished_at=custom_finished,
            db=async_db_session,
        )

        assert result is not None
        assert result.status == ProcessingStatus.COMPLETED
        assert result.message == "Custom finished"
        # finished_at should be close to our custom time (within 1 second tolerance)
        assert result.finished_at is not None
        expected_time = datetime.fromisoformat(custom_finished)
        diff = abs((result.finished_at - expected_time).total_seconds())
        assert diff < 1.0, "finished_at should be close to the custom timestamp"

    @pytest.mark.asyncio
    async def test_update_processing_log_invalid_finished_at(
        self, service, async_db_session
    ):
        """Test update_processing_log with invalid finished_at format."""
        # Create a log and set to PROCESSING status for valid transition to COMPLETED
        log = await service.create_started_log(None, async_db_session)
        await service.update_to_uploaded(log.id, async_db_session)
        await service.update_to_processing(log.id, async_db_session)

        # Update with invalid finished_at - should fall back to None/default behavior
        result = await service.update_processing_log(
            log_id=log.id,
            status="completed",
            message="Invalid timestamp",
            finished_at="not-a-valid-timestamp",
            db=async_db_session,
        )

        assert result is not None
        assert result.status == ProcessingStatus.COMPLETED
        # finished_at should be set automatically for COMPLETED
        assert result.finished_at is not None


class TestStaleProcessingCleanup:
    """Tests for stale processing cleanup functionality."""

    @pytest.mark.asyncio
    async def test_cleanup_stale_processing_logs(self, async_db_session):
        """Test that stale PROCESSING entries are marked as FAILED."""
        repo = ProcessingLogRepository()

        # Clean up any existing PROCESSING logs with None dashboard_id for test isolation
        from sqlalchemy import delete

        await async_db_session.execute(
            delete(ProcessingLog).where(
                ProcessingLog.status == ProcessingStatus.PROCESSING,
                ProcessingLog.dashboard_id.is_(None),
            )
        )
        await async_db_session.commit()

        # Create a stale PROCESSING log (started 40 minutes ago - older than default 30 min timeout)
        old_time = datetime.now(UTC) - timedelta(minutes=40)
        stale_log = await repo.create_log(
            dashboard_id=None,
            status=ProcessingStatus.PROCESSING,
            message="Processing started",
            db=async_db_session,
        )
        # Manually set started_at to simulate old entry
        from sqlalchemy import update as sa_update

        stmt = (
            sa_update(ProcessingLog)
            .where(ProcessingLog.id == stale_log.id)
            .values({"started_at": old_time})
        )
        await async_db_session.execute(stmt)
        await async_db_session.commit()

        # Create a fresh PROCESSING log (should not be affected)
        fresh_log = await repo.create_log(
            dashboard_id=None,
            status=ProcessingStatus.PROCESSING,
            message="Fresh processing",
            db=async_db_session,
        )

        # Create a COMPLETED log (should not be affected)
        completed_log = await repo.create_log(
            dashboard_id=None,
            status=ProcessingStatus.COMPLETED,
            message="Completed",
            db=async_db_session,
        )

        # Run cleanup with 30 minute timeout, passing the test session
        await cleanup_stale_processing_logs(
            timeout_minutes=30, session=async_db_session
        )

        # Verify stale log is now FAILED
        updated_stale = await repo.get_by_id(stale_log.id, db=async_db_session)
        assert updated_stale is not None
        assert updated_stale.status == ProcessingStatus.FAILED
        assert (
            "Worker timeout" in updated_stale.message
            or updated_stale.message is not None
        )

        # Verify fresh log is still PROCESSING
        fresh = await repo.get_by_id(fresh_log.id, db=async_db_session)
        assert fresh is not None
        assert fresh.status == ProcessingStatus.PROCESSING

        # Verify COMPLETED log is unchanged
        completed = await repo.get_by_id(completed_log.id, db=async_db_session)
        assert completed is not None
        assert completed.status == ProcessingStatus.COMPLETED

    @pytest.mark.asyncio
    async def test_cleanup_no_stale_entries(self, async_db_session):
        """Test cleanup when there are no stale entries."""
        repo = ProcessingLogRepository()

        # Delete any stale entries from previous runs to ensure test isolation
        from sqlalchemy import delete

        from mkobi.db.models.processing_logs import ProcessingLog

        await async_db_session.execute(
            delete(ProcessingLog).where(
                ProcessingLog.status == ProcessingStatus.PROCESSING,
                ProcessingLog.started_at < datetime.now(UTC) - timedelta(minutes=1),
            )
        )
        await async_db_session.commit()

        # Create only fresh entries
        await repo.create_log(
            dashboard_id=None,
            status=ProcessingStatus.PROCESSING,
            message="Fresh processing",
            db=async_db_session,
        )

        # Run cleanup with test session
        count = await cleanup_stale_processing_logs(
            timeout_minutes=30, session=async_db_session
        )

        assert count == 0, "Should have marked 0 entries as FAILED"


class TestStateTransitionValidation:
    """Tests for processing status state machine validation."""

    def test_valid_transition_started_to_uploaded(self):
        """Test valid transition from STARTED to UPLOADED."""
        _validate_transition(ProcessingStatus.STARTED, ProcessingStatus.UPLOADED)

    def test_valid_transition_started_to_failed(self):
        """Test valid transition from STARTED to FAILED."""
        _validate_transition(ProcessingStatus.STARTED, ProcessingStatus.FAILED)

    def test_valid_transition_started_to_queued(self):
        """Test valid transition from STARTED to QUEUED."""
        _validate_transition(ProcessingStatus.STARTED, ProcessingStatus.QUEUED)

    def test_valid_transition_queued_to_processing(self):
        """Test valid transition from QUEUED to PROCESSING."""
        _validate_transition(ProcessingStatus.QUEUED, ProcessingStatus.PROCESSING)

    def test_valid_transition_uploaded_to_processing(self):
        """Test valid transition from UPLOADED to PROCESSING."""
        _validate_transition(ProcessingStatus.UPLOADED, ProcessingStatus.PROCESSING)

    def test_valid_transition_uploaded_to_failed(self):
        """Test valid transition from UPLOADED to FAILED."""
        _validate_transition(ProcessingStatus.UPLOADED, ProcessingStatus.FAILED)

    def test_valid_transition_processing_to_completed(self):
        """Test valid transition from PROCESSING to COMPLETED."""
        _validate_transition(ProcessingStatus.PROCESSING, ProcessingStatus.COMPLETED)

    def test_valid_transition_processing_to_failed(self):
        """Test valid transition from PROCESSING to FAILED."""
        _validate_transition(ProcessingStatus.PROCESSING, ProcessingStatus.FAILED)

    def test_same_status_transition_allowed(self):
        """Test that same status transition is allowed (no-op)."""
        _validate_transition(ProcessingStatus.STARTED, ProcessingStatus.STARTED)

    def test_invalid_transition_completed_to_processing(self):
        """Test that COMPLETED -> PROCESSING is blocked."""
        with pytest.raises(AppException) as exc_info:
            _validate_transition(
                ProcessingStatus.COMPLETED, ProcessingStatus.PROCESSING
            )
        assert exc_info.value.code == ErrorCode.INVALID_TRANSITION
        assert "completed -> processing" in exc_info.value.detail

    def test_invalid_transition_completed_to_failed(self):
        """Test that COMPLETED -> FAILED is blocked."""
        with pytest.raises(AppException) as exc_info:
            _validate_transition(ProcessingStatus.COMPLETED, ProcessingStatus.FAILED)
        assert exc_info.value.code == ErrorCode.INVALID_TRANSITION

    def test_invalid_transition_failed_to_completed(self):
        """Test that FAILED -> COMPLETED is blocked."""
        with pytest.raises(AppException) as exc_info:
            _validate_transition(ProcessingStatus.FAILED, ProcessingStatus.COMPLETED)
        assert exc_info.value.code == ErrorCode.INVALID_TRANSITION

    def test_invalid_transition_started_to_processing(self):
        """Test that STARTED -> PROCESSING is blocked (must go through UPLOADED)."""
        with pytest.raises(AppException) as exc_info:
            _validate_transition(ProcessingStatus.STARTED, ProcessingStatus.PROCESSING)
        assert exc_info.value.code == ErrorCode.INVALID_TRANSITION

    def test_invalid_transition_queued_to_failed(self):
        """Test that QUEUED -> FAILED is blocked.

        Ageing an accepted, still-queued row to FAILED is the defect TOPO-103
        fixes, so the QUEUED -> FAILED edge is deliberately absent from the
        transition map.
        """
        with pytest.raises(AppException) as exc_info:
            _validate_transition(ProcessingStatus.QUEUED, ProcessingStatus.FAILED)
        assert exc_info.value.code == ErrorCode.INVALID_TRANSITION

    def test_invalid_transition_queued_to_completed(self):
        """Test that QUEUED -> COMPLETED is blocked (must go through PROCESSING)."""
        with pytest.raises(AppException) as exc_info:
            _validate_transition(ProcessingStatus.QUEUED, ProcessingStatus.COMPLETED)
        assert exc_info.value.code == ErrorCode.INVALID_TRANSITION

    def test_invalid_transition_started_to_completed(self):
        """Test that STARTED -> COMPLETED is blocked (must go through PROCESSING)."""
        with pytest.raises(AppException) as exc_info:
            _validate_transition(ProcessingStatus.STARTED, ProcessingStatus.COMPLETED)
        assert exc_info.value.code == ErrorCode.INVALID_TRANSITION

    @pytest.mark.asyncio
    async def test_service_invalid_transition_raises_error(self, async_db_session):
        """Test that service method raises error for invalid transitions."""
        service = ProcessingLogService(ProcessingLogRepository())
        # Create log in COMPLETED state
        log = await service.create_started_log(None, async_db_session)
        await service.update_to_uploaded(log.id, async_db_session)
        await service.update_to_processing(log.id, async_db_session)
        await service.update_to_completed(log.id, "Done", async_db_session)

        # Try to transition from COMPLETED to PROCESSING (invalid)
        with pytest.raises(AppException) as exc_info:
            await service.update_to_processing(log.id, async_db_session)
        assert exc_info.value.code == ErrorCode.INVALID_TRANSITION


@pytest.mark.asyncio
class TestDurableProcessingTransitions:
    """Durable processing-log transitions of the production worker path.

    Production calls ``_process_csv_file_async`` with ``db_session=None``. The
    PROCESSING transition is published by a short transaction on its own
    session, and the COMPLETED transition commits with the aggregate write in
    the main transaction. These tests prove both boundaries against a real
    database, reading the row back from an *independent* session - the one view
    the old single-transaction shape could not produce.
    """

    async def test_processing_transition_is_visible_to_an_independent_connection_while_the_job_is_in_flight(
        self, async_db_session, async_session_maker, tmp_path: Path
    ) -> None:
        """The row reads PROCESSING from a second session while the job runs.

        The probe runs *inside* the job's own flow, at a patched seam
        (``_store_aggregates``), so it is sequenced rather than raced: at the
        instant it runs COMMIT 1 has already committed and the main transaction
        has not. A regression to the old shape shows up as UPLOADED.
        """
        import polars as pl

        from mkobi.db.repositories.dashboard_repo import DashboardRepository
        from mkobi.db.repositories.graph_repo import GraphRepository
        from mkobi.workers.data_worker import _process_csv_file_async

        task_id = uuid4()
        task_file = tmp_path / f"{task_id}.csv"
        task_file.write_text("category,sales\na,1\n")

        # A graph is required for aggregates to be produced at all.
        dashboard_repo = DashboardRepository()
        graph_repo = GraphRepository()
        dashboard = await dashboard_repo.create(
            db=async_db_session,
            name=f"durable_{uuid4().hex[:8]}",
            description="d",
            template_release_id=THEISS_RELEASE_ID,
        )
        await graph_repo.create(
            db=async_db_session,
            dashboard_id=dashboard.id,
            name="g",
            type=GraphType.TABLE,
            dimensions=["category"],
            metrics=["sales"],
            config={},
        )

        # Seed a committed row the worker's early PROCESSING UPDATE can match.
        await async_db_session.execute(
            ProcessingLog.__table__.insert().values(
                id=task_id,
                dashboard_id=None,
                status=ProcessingStatus.UPLOADED,
                message="uploaded",
                started_at=datetime.now(UTC),
            )
        )
        await async_db_session.commit()

        observed: dict[str, object] = {}
        valid_frame = pl.DataFrame({"category": ["a"], "sales": [1]})

        async def probe(*args, **kwargs):
            """Read the row from an independent session while the job runs."""
            async with async_session_maker() as other:
                result = await other.execute(
                    ProcessingLog.__table__.select().where(ProcessingLog.id == task_id)
                )
                row = result.mappings().one()
                observed["status"] = row["status"]
                observed["started_at"] = row["started_at"]
                # The main transaction is still open here, so an independent
                # connection must not see the aggregates this run just wrote.
                manager = StorageManager(other)
                observed["aggregates_visible"] = bool(
                    await manager.get_aggregates(dashboard.id)
                )

        from mkobi.workers.data_worker import CSVLoader

        original_save_aggregates = StorageManager.save_aggregates

        async def save_then_probe(self, *args, **kwargs) -> int:
            """Run the real aggregate write, then probe while still uncommitted."""
            inserted = await original_save_aggregates(self, *args, **kwargs)
            await probe()
            return inserted

        with (
            patch.object(CSVLoader, "load_csv", return_value=valid_frame),
            patch.object(StorageManager, "save_aggregates", new=save_then_probe),
        ):
            await _process_csv_file_async(
                file_path_str=str(task_file),
                task_id=str(task_id),
                dashboard_id_str=str(dashboard.id),
                processing_config_dict=None,
                mode="overwrite",
                db_session=None,
            )

        assert observed["status"] == ProcessingStatus.PROCESSING
        assert observed["started_at"] is not None
        assert observed["aggregates_visible"] is False

        # Delete the committed rows so they cannot leak into other tests.
        await async_db_session.execute(
            delete(ProcessingLog).where(ProcessingLog.id == task_id)
        )
        await async_db_session.commit()

    async def test_terminal_status_and_aggregates_become_visible_together(
        self, async_db_session, async_session_maker, tmp_path: Path
    ) -> None:
        """COMPLETED and its aggregate rows are visible together afterwards."""
        import polars as pl

        from mkobi.db.repositories.dashboard_repo import DashboardRepository
        from mkobi.db.repositories.graph_repo import GraphRepository
        from mkobi.workers.data_worker import _process_csv_file_async

        task_id = uuid4()
        task_file = tmp_path / f"{task_id}.csv"
        task_file.write_text("category,sales\na,1\nb,2\n")

        dashboard_repo = DashboardRepository()
        graph_repo = GraphRepository()
        dashboard = await dashboard_repo.create(
            db=async_db_session,
            name=f"durable_{uuid4().hex[:8]}",
            description="d",
            template_release_id=THEISS_RELEASE_ID,
        )
        await graph_repo.create(
            db=async_db_session,
            dashboard_id=dashboard.id,
            name="g",
            type=GraphType.TABLE,
            dimensions=["category"],
            metrics=["sales"],
            config={},
        )
        await async_db_session.execute(
            ProcessingLog.__table__.insert().values(
                id=task_id,
                dashboard_id=None,
                status=ProcessingStatus.UPLOADED,
                message="uploaded",
                started_at=datetime.now(UTC),
            )
        )
        await async_db_session.commit()

        valid_frame = pl.DataFrame({"category": ["a", "b"], "sales": [1, 2]})

        from mkobi.workers.data_worker import CSVLoader

        with patch.object(CSVLoader, "load_csv", return_value=valid_frame):
            await _process_csv_file_async(
                file_path_str=str(task_file),
                task_id=str(task_id),
                dashboard_id_str=str(dashboard.id),
                processing_config_dict=None,
                mode="overwrite",
                db_session=None,
            )

        async with async_session_maker() as other:
            log_result = await other.execute(
                ProcessingLog.__table__.select().where(ProcessingLog.id == task_id)
            )
            log_row = log_result.mappings().one()
            assert log_row["status"] == ProcessingStatus.COMPLETED
            assert log_row["finished_at"] is not None

            manager = StorageManager(other)
            aggregates = await manager.get_aggregates(dashboard.id)
        assert aggregates, "aggregates must be committed with the terminal status"

        # Success path: the temp file was unlinked inside the transaction body.
        assert not task_file.exists()

        # Delete the committed rows so they cannot leak into other tests.
        await async_db_session.execute(
            delete(ProcessingLog).where(ProcessingLog.id == task_id)
        )
        await async_db_session.execute(
            delete(AggregatedData).where(AggregatedData.dashboard_id == dashboard.id)
        )
        await async_db_session.execute(
            delete(Graph).where(Graph.dashboard_id == dashboard.id)
        )
        await async_db_session.execute(
            delete(Dashboard).where(Dashboard.id == dashboard.id)
        )
        await async_db_session.commit()

    async def test_mid_job_failure_leaves_exactly_one_failed_row_written_on_its_own_session(
        self, async_db_session, async_session_maker, tmp_path: Path
    ) -> None:
        """A post-transaction failure writes exactly one FAILED row on a fresh session.

        The row must survive the rollback it reports, which is only possible
        because the compensation writes on its own session after the failed
        transaction has exited. The failure is classified as PROCESSING_FAILED
        and no aggregates are persisted.
        """
        from mkobi.workers.data_worker import CSVLoader, _process_csv_file_async

        task_id = uuid4()
        failed_dashboard_id = uuid4()
        task_file = tmp_path / f"{task_id}.csv"
        task_file.write_text("category,sales\na,1\n")

        await async_db_session.execute(
            ProcessingLog.__table__.insert().values(
                id=task_id,
                dashboard_id=None,
                status=ProcessingStatus.UPLOADED,
                message="uploaded",
                started_at=datetime.now(UTC),
            )
        )
        await async_db_session.commit()

        import polars as pl

        valid_frame = pl.DataFrame({"category": ["a"], "sales": [1]})

        raised: BaseException | None = None
        with (
            patch.object(CSVLoader, "load_csv", return_value=valid_frame),
            patch(
                "mkobi.workers.data_worker._store_aggregates",
                new=AsyncMock(side_effect=RuntimeError("forced failure")),
            ),
        ):
            try:
                await _process_csv_file_async(
                    file_path_str=str(task_file),
                    task_id=str(task_id),
                    dashboard_id_str=str(failed_dashboard_id),
                    processing_config_dict=None,
                    mode="overwrite",
                    db_session=None,
                )
            except BaseException as exc:  # noqa: BLE001
                raised = exc

        assert isinstance(raised, RuntimeError)

        async with async_session_maker() as other:
            result = await other.execute(
                ProcessingLog.__table__.select().where(ProcessingLog.id == task_id)
            )
            rows = result.mappings().all()
            aggregates = await StorageManager(other).get_aggregates(failed_dashboard_id)
        assert len(rows) == 1
        assert rows[0]["status"] == ProcessingStatus.FAILED
        assert rows[0]["error_code"] == ErrorCode.PROCESSING_FAILED.value
        assert rows[0]["message"]
        assert rows[0]["started_at"] is not None
        assert aggregates == [], "a failed job must not persist aggregates"

        # Delete the committed row so it cannot leak into other tests.
        await async_db_session.execute(
            delete(ProcessingLog).where(ProcessingLog.id == task_id)
        )
        await async_db_session.commit()

    async def test_marker_shares_the_horizon_and_sweeps_only_its_own_status(
        self, async_db_session
    ) -> None:
        """A 2-minute-old QUEUED row is left alone; the same row as PROCESSING is swept.

        With the marker's shared 30-minute horizon the still-queued QUEUED row
        survives; the sweep is then called with an explicit one-minute horizon,
        so the same-aged PROCESSING row is stale to it. Both predicates are
        played over the same planted row, so the assertions are row-scoped and
        independent of any other committed rows in the table.
        """
        from sqlalchemy import update as sa_update

        task_id = uuid4()
        old_time = datetime.now(UTC) - timedelta(minutes=2)
        # Isolate from rows committed by other tests: both sweeps are unfiltered
        # UPDATEs over the whole table.
        await async_db_session.execute(
            delete(ProcessingLog).where(ProcessingLog.dashboard_id.is_(None))
        )
        await async_db_session.execute(
            ProcessingLog.__table__.insert().values(
                id=task_id,
                dashboard_id=None,
                status=ProcessingStatus.QUEUED,
                message="queued",
                started_at=old_time,
            )
        )
        await async_db_session.commit()

        await mark_orphaned_uploaded_logs_failed(session=async_db_session)
        row = await ProcessingLogRepository().get_by_id(task_id, db=async_db_session)
        assert row is not None and row.status == ProcessingStatus.QUEUED

        # Same age, PROCESSING: the periodic sweep acts on it under a one-minute
        # horizon, while the marker above (configured 30-minute horizon) did not.
        await async_db_session.execute(
            sa_update(ProcessingLog)
            .where(ProcessingLog.id == task_id)
            .values(status=ProcessingStatus.PROCESSING, started_at=old_time)
        )
        await async_db_session.commit()
        await cleanup_stale_processing_logs(timeout_minutes=1, session=async_db_session)
        refreshed = await ProcessingLogRepository().get_by_id(
            task_id, db=async_db_session
        )
        assert refreshed is not None and refreshed.status == ProcessingStatus.FAILED

        # Clean up the planted row so it cannot leak into other tests.
        await async_db_session.execute(
            delete(ProcessingLog).where(ProcessingLog.id == task_id)
        )
        await async_db_session.commit()


class TestCompletionMessageSurvivesWarningTruncation:
    """DP-013 / D-05-F(b): warnings must not displace the completion sentence.

    ``processing_logs.message`` is ``String(1000)`` and this file asserts on its
    content. A warning summary that would overflow the column must be truncated
    rather than allowed to push the completion sentence out of the stored value
    or mangle it.
    """

    async def test_truncated_warning_summary_does_not_corrupt_completion_sentence(
        self, async_db_session
    ) -> None:
        """An overflowing warning set stores the sentence intact at the cap.

        The composed message is written through the real ``String(1000)`` column
        and read back: the completion sentence survives byte-for-byte as the
        prefix, the message is exactly the cap length, and the truncation marker
        is present so a reader knows the summary was shortened.
        """
        from sqlalchemy import update as sa_update

        from mkobi.workers.data_worker import (
            PROCESSING_LOG_MESSAGE_MAX_LENGTH,
            _compose_completion_message,
        )

        task_id = uuid4()
        await async_db_session.execute(
            delete(ProcessingLog).where(ProcessingLog.id == task_id)
        )
        await async_db_session.execute(
            ProcessingLog.__table__.insert().values(
                id=task_id,
                dashboard_id=None,
                status=ProcessingStatus.PROCESSING,
                message="Processing started",
                started_at=datetime.now(UTC),
            )
        )
        await async_db_session.commit()

        sentence = "Processing completed successfully: 3 rows processed"
        overflowing_summary = "Validation result: PASSED " + ("warning-detail " * 200)
        composed = _compose_completion_message(sentence, overflowing_summary)

        # Write through the real ``String(1000)`` column, bypassing the service
        # transition machinery: the subject here is the stored value's length
        # and prefix, not the status state machine.
        await async_db_session.execute(
            sa_update(ProcessingLog)
            .where(ProcessingLog.id == task_id)
            .values(status=ProcessingStatus.COMPLETED, message=composed)
        )
        await async_db_session.commit()
        stored = await ProcessingLogRepository().get_by_id(task_id, db=async_db_session)
        assert stored is not None
        assert stored.message is not None
        # The sentence is intact as the prefix -- not displaced, not mangled.
        assert stored.message.startswith(sentence)
        # The stored value fits the column and carries the truncation marker.
        assert len(stored.message) == PROCESSING_LOG_MESSAGE_MAX_LENGTH
        assert stored.message.endswith("...[truncated]")

        await async_db_session.execute(
            delete(ProcessingLog).where(ProcessingLog.id == task_id)
        )
        await async_db_session.commit()


class TestProcessingLogListTotalOrder:
    """Paginated log reads have a deterministic total order.

    Batch-86 residual R3: the list assertions were page-independent up to
    ``MAX_LIST_LIMIT`` but the ordering was undefined, so offset paging could
    repeat or skip a row written in the same instant as another. All three list
    reads now order by ``started_at`` descending then ``id`` descending.
    """

    _PAGE_SIZE = 4

    async def test_walking_pages_over_duplicate_started_at_returns_each_log_once(
        self, async_db_session
    ) -> None:
        """Two duplicate ``started_at`` groups page as one stable total order."""
        from mkobi.db.repositories.dashboard_repo import DashboardRepository

        dashboard = await DashboardRepository().create(
            db=async_db_session,
            name=f"log-order-{uuid4().hex[:8]}",
            description="processing-log ordering",
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        repo = ProcessingLogRepository()
        older = datetime.now(UTC) - timedelta(hours=2)
        newer = datetime.now(UTC) - timedelta(hours=1)
        # Six rows share ``newer`` and three share ``older``: only ``id`` can
        # separate the rows inside a group, so the tiebreak is observable.
        planted: list[tuple[UUID, datetime]] = []
        for index in range(9):
            started_at = older if index % 3 == 0 else newer
            log_id = uuid4()
            await async_db_session.execute(
                ProcessingLog.__table__.insert().values(
                    id=log_id,
                    dashboard_id=dashboard.id,
                    status=ProcessingStatus.COMPLETED,
                    message=f"order-{index}",
                    started_at=started_at,
                )
            )
            planted.append((log_id, started_at))
        await async_db_session.flush()

        async def walk() -> list[ProcessingLogRead]:
            """Walk every ``get_filtered`` page until the rows are exhausted."""
            rows: list[ProcessingLogRead] = []
            skip = 0
            while True:
                page = await repo.get_filtered(
                    ProcessingLogFilter(
                        dashboard_id=dashboard.id,
                        skip=skip,
                        limit=self._PAGE_SIZE,
                    ),
                    db=async_db_session,
                )
                rows.extend(page)
                if len(page) < self._PAGE_SIZE:
                    return rows
                skip += self._PAGE_SIZE

        expected = [
            log_id
            for log_id, _ in sorted(
                planted, key=lambda item: (item[1], item[0]), reverse=True
            )
        ]

        first = await walk()
        second = await walk()

        assert [log.id for log in first] == expected
        # Every record exactly once, and the same order on a repeat run.
        assert len({log.id for log in first}) == len(planted)
        assert [log.id for log in second] == expected

        # ``get_by_dashboard`` publishes the same total order.
        by_dashboard = await repo.get_by_dashboard(dashboard.id, db=async_db_session)
        assert [log.id for log in by_dashboard] == expected

        # "Latest" keeps its meaning on a tie: the last-written row wins.
        latest = await repo.get_latest_by_dashboard(dashboard.id, db=async_db_session)
        assert latest is not None
        assert latest.id == expected[0]


class TestManagedBatchStageMetricObservation:
    """Stage durations observe the existing ``managed_batch_stage`` duration_ms."""

    def setup_method(self) -> None:
        self._registry = get_process_metrics()
        self._registry.reset()

    def teardown_method(self) -> None:
        self._registry.reset()

    def test_duration_bearing_stage_event_updates_the_bounded_histogram(
        self,
    ) -> None:
        from types import SimpleNamespace

        batch = SimpleNamespace(id=uuid4(), generation=1, attempts=1)
        _stage_event(
            "member_prepared",
            batch,
            duration_ms=12.5,
            ordinal=0,
            source_rows=1,
        )

        text = self._registry.render()
        assert (
            "mkobi_batch_stage_duration_seconds_count"
            '{stage="member_prepared"} 1' in text
        )
        assert (
            "mkobi_batch_stage_duration_seconds_sum"
            '{stage="member_prepared"} 0.012500' in text
        )
        # The label is the bounded stage vocabulary only; the batch identity is
        # never a label.
        assert str(batch.id) not in text

    def test_event_without_duration_observes_nothing(self) -> None:
        from types import SimpleNamespace

        batch = SimpleNamespace(id=uuid4(), generation=1, attempts=1)
        _stage_event("queued", batch)

        text = self._registry.render()
        assert "mkobi_batch_stage_duration_seconds" not in text

    def test_unknown_stage_and_invalid_durations_are_ignored(self) -> None:
        from mkobi.core.operational_metrics import observe_stage_duration

        observe_stage_duration(stage="unbounded-user-stage", duration_ms=10.0)
        observe_stage_duration(stage="settled", duration_ms=float("nan"))
        observe_stage_duration(stage="settled", duration_ms=-5.0)
        observe_stage_duration(stage="settled", duration_ms=None)

        text = self._registry.render()
        assert "unbounded-user-stage" not in text
        assert "mkobi_batch_stage_duration_seconds" not in text


class TestFourClassClassification:
    """Task 517: typed four-class contract with absence-not-zero."""

    def test_typed_503_capacity_refusal_with_finite_retry_is_capacity(
        self,
    ) -> None:
        assert (
            classify_http_response(
                status=503,
                error_code="UPLOAD_STORAGE_UNAVAILABLE",
                retry_after_seconds=30.0,
            )
            is AlertClass.CAPACITY_REFUSAL
        )
        assert (
            classify_http_response(
                status=503,
                error_code="UPLOAD_QUEUE_UNAVAILABLE",
                retry_after_seconds=1.0,
            )
            is AlertClass.CAPACITY_REFUSAL
        )

    def test_typed_503_without_finite_retry_is_a_correctness_failure(
        self,
    ) -> None:
        for retry_after in (None, float("inf"), float("nan"), -1.0):
            assert (
                classify_http_response(
                    status=503,
                    error_code="UPLOAD_STORAGE_UNAVAILABLE",
                    retry_after_seconds=retry_after,
                )
                is AlertClass.CORRECTNESS_FAILURE
            )

    def test_non_refusal_5xx_is_correctness_and_4xx_is_not_failure(
        self,
    ) -> None:
        assert (
            classify_http_response(
                status=500,
                error_code="INTERNAL_ERROR",
                retry_after_seconds=None,
            )
            is AlertClass.CORRECTNESS_FAILURE
        )
        assert (
            classify_http_response(
                status=503,
                error_code="SERVICE_UNAVAILABLE",
                retry_after_seconds=None,
            )
            is AlertClass.CORRECTNESS_FAILURE
        )
        assert (
            classify_http_response(
                status=404,
                error_code="NOT_FOUND",
                retry_after_seconds=None,
            )
            is None
        )
        assert (
            classify_http_response(
                status=200,
                error_code=None,
                retry_after_seconds=None,
            )
            is None
        )

    def test_health_status_absence_and_unknown_are_missing_data(self) -> None:
        for status in (None, "unavailable", "unknown", "disconnected", "stale"):
            assert classify_health_status(status) is AlertClass.MISSING_DATA

        assert classify_health_status("unhealthy") is AlertClass.CORRECTNESS_FAILURE
        assert classify_health_status("healthy") is None
        assert classify_health_status("ok") is None
        assert classify_health_status("connected") is None

    @staticmethod
    def _healthy(**overrides: object) -> OperationalSnapshot:
        base: dict[str, object] = {
            "scrape_up": 1,
            "health_status": "healthy",
            "telemetry_healthy": True,
            "options_filter_p95_ms": 40.0,
            "queue_depth": 0,
            "queue_admission_limit": 4,
            "queue_at_limit_seconds": 0.0,
            "oldest_job_age_seconds": 10.0,
            "storage_free_bytes": 8 * 1024**3,
            "memory_utilization_ratio": 0.3,
            "memory_above_threshold_seconds": 0.0,
            "cpu_throttling_ratio": 0.05,
            "cpu_above_threshold_seconds": 0.0,
            "capacity_refusals": 0,
            "non_refusal_5xx": 0,
            "failed_settled_batches": 0,
            "admission_refusals_delta": 0,
            "storage_budget_refusals": 0,
        }
        base.update(overrides)
        return OperationalSnapshot(**base)

    def test_missing_data_precedence_and_never_a_pass(self) -> None:
        evaluation = evaluate_alerts(
            self._healthy(
                scrape_up=0,
                health_status="unavailable",
                non_refusal_5xx=2,
                options_filter_p95_ms=400.0,
            )
        )

        assert evaluation.primary_class is AlertClass.MISSING_DATA
        assert evaluation.firing and not evaluation.passed
        assert "mkobi_metrics_scrape_up" in evaluation.missing_signals
        assert "health_status" in evaluation.missing_signals
        # SLO regression is never inferred while telemetry is missing.
        assert not any(
            alert.alert_class is AlertClass.SLO_REGRESSION
            for alert in evaluation.alerts
        )

    def test_absent_required_series_before_threshold_is_not_a_pass(self) -> None:
        short = evaluate_alerts(
            self._healthy(
                required_series_absent=("mkobi_rq_queue_depth",),
                required_series_absent_seconds=120.0,
            )
        )
        long = evaluate_alerts(
            self._healthy(
                required_series_absent=("mkobi_rq_queue_depth",),
                required_series_absent_seconds=301.0,
            )
        )

        assert short.primary_class is AlertClass.MISSING_DATA
        assert not short.passed
        assert not short.firing  # threshold is "more than 5 minutes"
        assert long.primary_class is AlertClass.MISSING_DATA
        assert long.firing and not long.passed
        assert any(
            alert.rule == "missing_data.required_series_absent" for alert in long.alerts
        )

    def test_typed_unavailable_is_missing_not_zero(self) -> None:
        evaluation = evaluate_alerts(
            self._healthy(typed_unavailable=("mkobi_rq_queue_oldest_job_age_seconds",))
        )

        assert evaluation.primary_class is AlertClass.MISSING_DATA
        assert evaluation.firing and not evaluation.passed
        assert "mkobi_rq_queue_oldest_job_age_seconds" in evaluation.missing_signals

    def test_capacity_refusal_is_not_critical_correctness(self) -> None:
        evaluation = evaluate_alerts(
            self._healthy(capacity_refusals=1, admission_refusals_delta=1)
        )

        assert evaluation.primary_class is AlertClass.CAPACITY_REFUSAL
        assert evaluation.firing and not evaluation.passed
        assert all(alert.severity == "warning" for alert in evaluation.alerts)
        assert not any(
            alert.alert_class is AlertClass.CORRECTNESS_FAILURE
            for alert in evaluation.alerts
        )

    def test_correctness_failure_owns_attribution_before_slo(self) -> None:
        for overrides in (
            {"non_refusal_5xx": 1},
            {"failed_settled_batches": 1},
            {"health_status": "unhealthy"},
        ):
            evaluation = evaluate_alerts(
                self._healthy(options_filter_p95_ms=500.0, **overrides)
            )
            assert evaluation.primary_class is AlertClass.CORRECTNESS_FAILURE
            assert not any(
                alert.alert_class is AlertClass.SLO_REGRESSION
                for alert in evaluation.alerts
            )
            assert any(
                alert.alert_class is AlertClass.CORRECTNESS_FAILURE
                and alert.severity == "critical"
                for alert in evaluation.alerts
            )

    def test_slo_threshold_is_strictly_greater_than_200ms(self) -> None:
        at_boundary = evaluate_alerts(self._healthy(options_filter_p95_ms=200.0))
        breached = evaluate_alerts(self._healthy(options_filter_p95_ms=200.001))

        assert at_boundary.passed and not at_boundary.firing
        assert breached.primary_class is AlertClass.SLO_REGRESSION
        assert any(
            alert.rule == "slo_regression.options_filter_p95"
            for alert in breached.alerts
        )

    def test_approved_queue_storage_and_resource_thresholds(self) -> None:
        queue_boundary = evaluate_alerts(
            self._healthy(
                queue_depth=4,
                queue_at_limit_seconds=300.0,
                oldest_job_age_seconds=4500.01,
            )
        )
        assert queue_boundary.primary_class is AlertClass.SLO_REGRESSION
        rules = {alert.rule for alert in queue_boundary.alerts}
        assert "queue_admission_depth_at_limit" in rules
        assert "queue_oldest_job_age" in rules

        queue_not_sustained = evaluate_alerts(
            self._healthy(queue_depth=4, queue_at_limit_seconds=299.9)
        )
        assert "queue_admission_depth_at_limit" not in {
            alert.rule for alert in queue_not_sustained.alerts
        }
        oldest_boundary = evaluate_alerts(self._healthy(oldest_job_age_seconds=4500.0))
        assert "queue_oldest_job_age" not in {
            alert.rule for alert in oldest_boundary.alerts
        }

        storage_low = evaluate_alerts(self._healthy(storage_free_bytes=4 * 1024**3 - 1))
        assert "storage_free_headroom" in {alert.rule for alert in storage_low.alerts}
        storage_at_reserve = evaluate_alerts(
            self._healthy(storage_free_bytes=4 * 1024**3)
        )
        assert not storage_at_reserve.firing
        budget_refusal = evaluate_alerts(self._healthy(storage_budget_refusals=1))
        assert budget_refusal.primary_class is AlertClass.CAPACITY_REFUSAL
        assert any(
            alert.rule == "storage_budget_refusal" for alert in budget_refusal.alerts
        )

        memory_sustained = evaluate_alerts(
            self._healthy(
                memory_utilization_ratio=0.8001,
                memory_above_threshold_seconds=300.0,
            )
        )
        assert "resource_memory_headroom" in {
            alert.rule for alert in memory_sustained.alerts
        }
        memory_not_sustained = evaluate_alerts(
            self._healthy(
                memory_utilization_ratio=0.95,
                memory_above_threshold_seconds=299.9,
            )
        )
        assert "resource_memory_headroom" not in {
            alert.rule for alert in memory_not_sustained.alerts
        }
        memory_at_threshold = evaluate_alerts(
            self._healthy(
                memory_utilization_ratio=0.80,
                memory_above_threshold_seconds=300.0,
            )
        )
        assert not memory_at_threshold.firing

        cpu_sustained = evaluate_alerts(
            self._healthy(
                cpu_throttling_ratio=0.251,
                cpu_above_threshold_seconds=300.0,
            )
        )
        assert "resource_cpu_throttling" in {
            alert.rule for alert in cpu_sustained.alerts
        }
        cpu_at_threshold = evaluate_alerts(
            self._healthy(
                cpu_throttling_ratio=0.25,
                cpu_above_threshold_seconds=300.0,
            )
        )
        assert not cpu_at_threshold.firing

    def test_all_clear_after_every_condition_clears(self) -> None:
        evaluation = evaluate_alerts(self._healthy())

        assert evaluation.passed and not evaluation.firing
        assert evaluation.primary_class is None
        assert evaluation.missing_signals == ()
        assert evaluation.to_dict()["passed"] is True

    def test_snapshot_mapping_rejects_unknown_or_malformed_fields(self) -> None:
        snapshot = snapshot_from_mapping({
            "scrape_up": 1,
            "required_series_absent": ["series-a"],
        })
        assert snapshot.scrape_up == 1
        assert snapshot.required_series_absent == ("series-a",)

        with pytest.raises(ValueError, match="unknown snapshot field"):
            snapshot_from_mapping({"not_a_field": 1})
        with pytest.raises(ValueError, match="list of strings"):
            snapshot_from_mapping({"required_series_absent": [1]})


class TestOperationalAlertDiagnosticCli:
    """The provider-neutral diagnostic command evaluates a snapshot document."""

    def test_cli_normal_and_firing_exit_codes(self, tmp_path: Path) -> None:
        from mkobi.core.operational_alerts import main

        healthy = tmp_path / "healthy.json"
        healthy.write_text(
            json.dumps({"scrape_up": 1, "health_status": "healthy"}),
            encoding="utf-8",
        )
        missing = tmp_path / "missing.json"
        missing.write_text(
            json.dumps({"scrape_up": 0, "health_status": "unavailable"}),
            encoding="utf-8",
        )
        invalid = tmp_path / "invalid.json"
        invalid.write_text("{not json", encoding="utf-8")

        assert main(["--snapshot", str(healthy)]) == 0
        assert main(["--snapshot", str(missing)]) == 1
        assert main(["--snapshot", str(invalid)]) == 3


class TestOperationalSnapshotAndCliControls:
    """Strict operational snapshot validation and machine-readable CLI contract."""

    @staticmethod
    def _healthy_payload(**overrides: object) -> dict[str, object]:
        payload: dict[str, object] = {
            "window_seconds": 300.0,
            "scrape_up": 1,
            "health_status": "healthy",
            "telemetry_healthy": True,
            "options_filter_p95_ms": 40.0,
        }
        payload.update(overrides)
        return payload

    def _run_cli(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        payload: object,
    ):
        from mkobi.core.operational_alerts import main

        if isinstance(payload, str):
            raw = payload
        else:
            raw = json.dumps(payload)
        monkeypatch.setattr(sys, "stdin", io.StringIO(raw))
        code = main(["--snapshot", "-"])
        captured = capsys.readouterr()
        return code, captured

    def test_cli_stdin_healthy_snapshot_returns_machine_json_exit_zero(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code, captured = self._run_cli(monkeypatch, capsys, self._healthy_payload())

        assert code == 0
        document = json.loads(captured.out)
        assert document["passed"] is True
        assert document["firing"] is False
        assert document["telemetry_healthy"] is True
        assert isinstance(document["passed"], bool)
        assert isinstance(document["firing"], bool)
        assert document["alerts"] == []
        assert document["missing_signals"] == []
        assert captured.err == ""

        snapshot = snapshot_from_mapping(self._healthy_payload(window_seconds=300))
        evaluation = evaluate_alerts(snapshot)
        assert evaluation.passed is True
        assert evaluation.to_dict() == document
        assert evaluate_alerts(self._healthy_payload()).passed is True

    @pytest.mark.parametrize(
        "payload",
        [
            {"scrape_up": 1, "health_status": "healthy", "telemetry_healthy": "false"},
            {"scrape_up": 1, "health_status": "healthy", "telemetry_healthy": 1},
            {"scrape_up": 1, "health_status": "healthy", "telemetry_healthy": None},
            '{"scrape_up": 1, "health_status": "healthy", "options_filter_p95_ms": 1e309}',
            '{"scrape_up": 1, "health_status": "healthy", "options_filter_p95_ms": NaN}',
            {"scrape_up": 1, "health_status": "healthy", "options_filter_p95_ms": -1.0},
            {
                "scrape_up": 1,
                "health_status": "healthy",
                "options_filter_p95_ms": "201",
            },
            {"scrape_up": 1, "health_status": "healthy", "window_seconds": 0},
            {"scrape_up": 1, "health_status": "healthy", "window_seconds": -300},
            {"scrape_up": 1, "health_status": "healthy", "window_seconds": 299.9},
            {"scrape_up": 1, "health_status": "healthy", "window_seconds": 301.0},
            {"scrape_up": 1, "health_status": "healthy", "window_seconds": "300"},
            {"scrape_up": 2, "health_status": "healthy"},
            {"scrape_up": True, "health_status": "healthy"},
            {"scrape_up": -1, "health_status": "healthy"},
            {"scrape_up": 1, "health_status": "banana"},
            {"scrape_up": 1, "health_status": 123},
            {"scrape_up": 1, "health_status": ""},
            {"scrape_up": 1, "health_status": "healthy", "capacity_refusals": -1},
            {"scrape_up": 1, "health_status": "healthy", "capacity_refusals": 1.5},
            {"scrape_up": 1, "health_status": "healthy", "queue_depth": True},
            {"scrape_up": 1, "health_status": "healthy", "queue_admission_limit": 0},
            {
                "scrape_up": 1,
                "health_status": "healthy",
                "required_series_absent": [1],
            },
            {
                "scrape_up": 1,
                "health_status": "healthy",
                "typed_unavailable": [""],
            },
            {
                "scrape_up": 1,
                "health_status": "healthy",
                "required_series_absent": "series-name",
            },
            {
                "scrape_up": 1,
                "health_status": "healthy",
                "memory_utilization_ratio": 1.01,
            },
            {
                "scrape_up": 1,
                "health_status": "healthy",
                "cpu_throttling_ratio": -0.1,
            },
            {
                "scrape_up": 1,
                "health_status": "healthy",
                "admission_refusals_delta": -1,
            },
            {
                "scrape_up": 1,
                "health_status": "healthy",
                "storage_free_bytes": -1,
            },
            {
                "scrape_up": 1,
                "health_status": "healthy",
                "options_filter_p95_ms": 40.0,
                "unknown_payload_field": "RAW_UNKNOWN_SENTINEL",
            },
            [],
            "{not valid json RAW_INVALID_JSON_SENTINEL",
        ],
    )
    def test_cli_rejects_invalid_snapshot_contract_with_exit_three_without_leak(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        payload: object,
    ) -> None:
        from mkobi.core import operational_alerts as alerts_module

        logged: list[str] = []

        def capture_error(message: object, *args: object) -> None:
            logged.append(str(message % args if args else message))

        monkeypatch.setattr(alerts_module.logger, "error", capture_error)
        code, captured = self._run_cli(monkeypatch, capsys, payload)

        assert code == 3
        document = json.loads(captured.out)
        assert document["status"] == "invalid"
        assert document["exit_code"] == 3
        assert document["error_code"].startswith("snapshot_")
        combined = captured.out + captured.err + "\n".join(logged)
        assert "RAW_UNKNOWN_SENTINEL" not in combined
        assert "RAW_INVALID_JSON_SENTINEL" not in combined
        assert "false" not in combined  # rejected telemetry string is not echoed
        assert "1e309" not in combined
        assert logged and "snapshot rejected" in logged[0]
        assert "payload" not in logged[0].lower()

    @pytest.mark.parametrize(
        "payload",
        [
            {"telemetry_healthy": "false"},
            {"options_filter_p95_ms": float("inf")},
            {"options_filter_p95_ms": float("-inf")},
            {"options_filter_p95_ms": float("nan")},
            {"options_filter_p95_ms": -1.0},
            {"window_seconds": 0.0},
            {"window_seconds": 301.0},
            {"window_seconds": "300"},
            {"scrape_up": True},
            {"scrape_up": 2},
            {"capacity_refusals": -1},
            {"queue_admission_limit": 0},
            {"health_status": "unknown-vocabulary"},
            {"health_status": 1},
            {"required_series_absent": [1]},
            {"typed_unavailable": "not-a-list"},
            {"memory_utilization_ratio": 1.2},
            {"cpu_throttling_ratio": -0.01},
            {"unknown_field": 1},
        ],
    )
    def test_callable_snapshot_boundary_rejects_invalid_payloads(
        self, payload: dict[str, object]
    ) -> None:
        with pytest.raises(ValueError):
            snapshot_from_mapping(payload)
        with pytest.raises(ValueError):
            evaluate_alerts(payload)
        with pytest.raises(ValueError):
            OperationalSnapshot(**payload)

    def test_callable_snapshot_boundary_messages_are_payload_safe(self) -> None:
        with pytest.raises(ValueError) as raised:
            snapshot_from_mapping({
                "scrape_up": 1,
                "health_status": "healthy",
                "telemetry_healthy": "PAYLOAD_SENTINEL_VALUE",
            })
        assert "PAYLOAD_SENTINEL_VALUE" not in str(raised.value)
        assert "telemetry_healthy" in str(raised.value)

        with pytest.raises(ValueError) as unknown:
            snapshot_from_mapping({"PAYLOAD_KEY_SENTINEL": "x"})
        assert "PAYLOAD_KEY_SENTINEL" not in str(unknown.value)
        assert "unknown snapshot field" in str(unknown.value)

        with pytest.raises(ValueError) as malformed:
            snapshot_from_mapping({"required_series_absent": [1]})
        assert "list of strings" in str(malformed.value)
        assert "1" not in str(malformed.value)

    def test_cli_and_callable_201ms_over_valid_window_alert_then_recover(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        firing = self._healthy_payload(
            window_seconds=300.0, options_filter_p95_ms=201.0
        )
        code, captured = self._run_cli(monkeypatch, capsys, firing)
        assert code == 1
        document = json.loads(captured.out)
        assert document["passed"] is False
        assert document["firing"] is True
        assert document["primary_class"] == "slo_regression"
        assert document["telemetry_healthy"] is True
        assert document["alerts"][0]["rule"] == "slo_regression.options_filter_p95"
        assert "options_filter_p95_ms=201.000" in document["alerts"][0]["detail"]

        evaluation = evaluate_alerts(firing)
        assert evaluation.firing is True
        assert evaluation.passed is False
        assert evaluation.to_dict() == document

        recovery = self._healthy_payload(
            window_seconds=300.0, options_filter_p95_ms=40.0
        )
        recovered_code, recovered_capture = self._run_cli(monkeypatch, capsys, recovery)
        assert recovered_code == 0
        recovered = json.loads(recovered_capture.out)
        assert recovered["passed"] is True
        assert recovered["alerts"] == []
        assert evaluate_alerts(recovery).passed is True

    def test_cli_and_callable_boundary_200ms_is_within_threshold(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        payload = self._healthy_payload(options_filter_p95_ms=200.0)
        code, captured = self._run_cli(monkeypatch, capsys, payload)
        assert code == 0
        assert json.loads(captured.out)["passed"] is True
        assert evaluate_alerts(payload).passed is True

    @pytest.mark.parametrize(
        "payload",
        [
            {},
            {"scrape_up": None, "health_status": None},
            {"scrape_up": 1, "health_status": "unavailable"},
            {"scrape_up": 0, "health_status": "healthy"},
            {"scrape_up": 1, "health_status": "unhealthy"},
            {"scrape_up": 1, "health_status": "healthy", "telemetry_healthy": False},
            {
                "scrape_up": 1,
                "health_status": "healthy",
                "capacity_refusals": 1,
            },
            {
                "scrape_up": 1,
                "health_status": "healthy",
                "required_series_absent": ["mkobi_rq_queue_depth"],
            },
            {
                "scrape_up": 1,
                "health_status": "healthy",
                "typed_unavailable": ["mkobi_rq_queue_oldest_job_age_seconds"],
            },
        ],
    )
    def test_missing_or_failed_required_telemetry_never_passes(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        payload: dict[str, object],
    ) -> None:
        code, captured = self._run_cli(monkeypatch, capsys, payload)
        assert code == 1
        document = json.loads(captured.out)
        assert document["passed"] is False
        assert isinstance(document["passed"], bool)
        assert isinstance(document["telemetry_healthy"], bool)
        if "telemetry_healthy" not in payload:
            assert document["telemetry_healthy"] is True
        evaluation = evaluate_alerts(payload)
        assert evaluation.passed is False
        assert evaluation.to_dict() == document

    def test_both_prints_replaced_by_json_stdout_and_sanitized_logger(self) -> None:
        source = Path("src/mkobi/core/operational_alerts.py").read_text(
            encoding="utf-8"
        )
        assert "print(" not in source
        assert "logger = logging.getLogger(__name__)" in source
        assert "_write_stdout_json" in source
        assert "logger.error(" in source

    def test_staged_recovery_exercise_repeats_under_strict_snapshot(self) -> None:
        from tests.operational_alert_recovery_exercise import (
            run_staged_alert_recovery_exercise,
        )

        report = run_staged_alert_recovery_exercise()
        assert report["staged_synthetic"] is True
        assert report["production_telemetry_claim"] is False
        assert report["steps"][0]["evaluation"]["passed"] is True
        assert report["steps"][0]["evaluation"]["telemetry_healthy"] is True
        assert report["steps"][-1]["evaluation"]["passed"] is True
        assert any(
            step["evaluation"]["primary_class"] == "slo_regression"
            for step in report["steps"]
        )
        assert any(
            step["evaluation"]["primary_class"] == "missing_data"
            for step in report["steps"]
        )


class TestStagedAlertRecoveryExercise:
    """The staged/synthetic exercise fires and recovers all four classes."""

    def test_staged_exercise_completes_and_is_labelled_staged_synthetic(
        self,
    ) -> None:
        from tests.operational_alert_recovery_exercise import (
            run_staged_alert_recovery_exercise,
        )

        report = run_staged_alert_recovery_exercise()

        assert report["staged_synthetic"] is True
        assert report["production_telemetry_claim"] is False
        assert "STAGED/SYNTHETIC" in str(report["label"])
        step_names = [step["step"] for step in report["steps"]]
        assert step_names[0] == "baseline_normal"
        assert step_names[-1] == "final_recovery_normal"
        assert "capacity_refusal" in step_names
        assert "correctness_failure" in step_names
        assert "missing_telemetry" in step_names
        assert "slo_regression" in step_names
        assert "recovery_after_capacity_refusal" in step_names
        assert "recovery_after_correctness_failure" in step_names
        assert "recovery_after_missing_telemetry" in step_names


class TestStructuredLogDeploymentRevision:
    """The deployed revision is constant structured log context, not an id."""

    def test_json_formatter_writes_deployed_revision_without_overwriting_stage_fields(
        self,
    ) -> None:
        from mkobi.core.logging_config import JSONFormatter, build_logging_config

        record = logging.LogRecord(
            name="mkobi.db.repositories.ingestion_batch_repo",
            level=logging.INFO,
            pathname=__file__,
            lineno=0,
            msg="managed_batch_stage",
            args=(),
            exc_info=None,
        )
        record.stage = "member_prepared"
        record.duration_ms = 12.5  # type: ignore[attr-defined]
        record.revision = 7  # type: ignore[attr-defined]

        payload = json.loads(JSONFormatter(revision="sha-log-1").format(record))
        assert payload["deployed_revision"] == "sha-log-1"
        # The stage event's own publication ``revision`` field is untouched.
        assert payload["revision"] == 7

        plain = json.loads(JSONFormatter().format(record))
        assert "deployed_revision" not in plain

        logging_config = build_logging_config(
            log_level="INFO", json_logging=True, revision="sha-log-1"
        )
        assert logging_config["formatters"]["json"]["revision"] == "sha-log-1"


class TestForkedStageObservationTransport:
    """Task 546: bounded 9-byte pipe relay and child-mode observation routing."""

    def test_stage_record_encoding_round_trip_and_domain_rejections(self) -> None:
        from mkobi.core import operational_metrics as om

        assert om.STAGE_RECORD_SIZE == 9
        for index, stage in enumerate(om.MANAGED_BATCH_STAGE_EVENTS):
            record = om.encode_stage_record(stage=stage, duration_ms=25.5)
            assert isinstance(record, bytes)
            assert len(record) == 9
            assert record[0] == index
            assert om.decode_stage_record(record) == (stage, 25.5)

        for duration in (
            True,
            False,
            None,
            "10.0",
            float("nan"),
            float("inf"),
            float("-inf"),
            -0.1,
            complex(1.0, 2.0),
        ):
            assert om.encode_stage_record(stage="settled", duration_ms=duration) is None
        assert om.encode_stage_record(stage="unknown-stage", duration_ms=1.0) is None
        assert om.encode_stage_record(stage=1, duration_ms=1.0) is None

        assert om.decode_stage_record(b"") is None
        assert om.decode_stage_record(b"\x00" * 8) is None
        assert om.decode_stage_record(b"\x00" * 10) is None
        assert om.decode_stage_record("not-bytes") is None
        assert om.decode_stage_record(struct.pack("<Bd", 255, 1.0)) is None
        assert (
            om.decode_stage_record(
                struct.pack("<Bd", len(om.MANAGED_BATCH_STAGE_EVENTS), 1.0)
            )
            is None
        )
        for bad_duration in (float("nan"), float("inf"), float("-inf"), -1.0):
            assert om.decode_stage_record(struct.pack("<Bd", 0, bad_duration)) is None

    def test_stage_relay_merges_in_order_without_duplicates_or_baseline_copy(
        self,
    ) -> None:
        from mkobi.core import operational_metrics as om

        registry = om.OperationalMetrics(revision="relay-test")
        registry.observe_stage(stage="preparation_completed", duration_ms=50.0)
        direct = om.OperationalMetrics(revision="relay-test")
        direct.observe_stage(stage="preparation_completed", duration_ms=50.0)
        events = [
            ("preparation_completed", 125.0),
            ("member_prepared", 15.5),
            ("preparation_completed", 225.5),
            ("settled", 0.0),
        ]
        for stage, duration_ms in events:
            direct.observe_stage(stage=stage, duration_ms=duration_ms)
        encoded = b"".join(
            om.encode_stage_record(stage=stage, duration_ms=duration_ms) or b""
            for stage, duration_ms in events
        )
        assert len(encoded) == len(events) * 9

        relay = om.StageObservationRelay(registry=registry)
        assert relay.ingest(encoded[:4]) == 0
        assert relay.pending_bytes == 4
        assert relay.ingest(encoded[4:]) == len(events)
        assert relay.pending_bytes == 0
        assert relay.ingest(b"") == 0
        assert registry.render() == direct.render()
        text = registry.render()
        assert (
            "mkobi_batch_stage_duration_seconds_count"
            '{stage="preparation_completed"} 3' in text
        )
        assert (
            "mkobi_batch_stage_duration_seconds_sum"
            '{stage="preparation_completed"} 0.400500' in text
        )
        assert (
            "mkobi_batch_stage_duration_seconds_bucket"
            '{stage="preparation_completed",le="0.1"} 1' in text
        )
        assert (
            "mkobi_batch_stage_duration_seconds_bucket"
            '{stage="preparation_completed",le="0.25"} 3' in text
        )
        assert (
            "mkobi_batch_stage_duration_seconds_count"
            '{stage="member_prepared"} 1' in text
        )
        assert (
            "mkobi_batch_stage_duration_seconds_sum"
            '{stage="member_prepared"} 0.015500' in text
        )
        assert (
            "mkobi_batch_stage_duration_seconds_bucket"
            '{stage="member_prepared",le="0.025"} 1' in text
        )
        # Feeding already-consumed bytes is the only way to duplicate; a repeat
        # ingest of no data or a repeated relay flush never re-delivers.
        assert relay.ingest(b"") == 0
        assert registry.render() == direct.render()

    def test_stage_relay_buffer_is_bounded_to_chunk_plus_partial_tail(self) -> None:
        from mkobi.core import operational_metrics as om

        registry = om.OperationalMetrics(revision="relay-bounded")
        relay = om.StageObservationRelay(registry=registry)
        chunk = om.STAGE_READ_CHUNK_BYTES
        oversized = b"\xff" * (chunk * 4 + 8)
        assert relay.ingest(oversized) == 0
        assert relay.pending_bytes == 3
        assert relay.pending_bytes <= chunk + om.STAGE_RECORD_SIZE - 1
        assert "mkobi_batch_stage_duration_seconds" not in registry.render()

    def test_stage_relay_drops_garbage_invalid_and_short_or_partial_frames(
        self,
    ) -> None:
        from mkobi.core import operational_metrics as om

        registry = om.OperationalMetrics(revision="relay-invalid")
        relay = om.StageObservationRelay(registry=registry)
        valid = om.encode_stage_record(stage="preparation_completed", duration_ms=250.0)
        assert valid is not None
        garbage = b"\xff\x01\x02\x03\x04\x05\x06\x07\x08"
        bad_nan = struct.pack("<Bd", 0, float("nan"))
        bad_negative = struct.pack("<Bd", 1, -2.0)
        bad_inf = struct.pack("<Bd", 2, float("inf"))
        trailing = b"\x00\x01\x02"
        assert relay.ingest(garbage + bad_nan + bad_negative + bad_inf) == 0
        assert relay.ingest(valid + trailing) == 1
        assert relay.pending_bytes == len(trailing)
        text = registry.render()
        assert (
            "mkobi_batch_stage_duration_seconds_count"
            '{stage="preparation_completed"} 1' in text
        )
        assert "member_prepared" not in text
        assert "settled" not in text
        assert (
            "mkobi_batch_stage_duration_seconds_sum"
            '{stage="preparation_completed"} 0.250000' in text
        )

        relay.discard_pending()
        assert relay.pending_bytes == 0
        valid_two = om.encode_stage_record(stage="settled", duration_ms=5.0)
        assert valid_two is not None
        assert relay.ingest(valid_two[:4]) == 0
        assert relay.pending_bytes == 4
        assert relay.ingest(valid_two[4:]) == 1
        assert relay.pending_bytes == 0
        text = registry.render()
        assert 'mkobi_batch_stage_duration_seconds_count{stage="settled"} 1' in text
        assert (
            'mkobi_batch_stage_duration_seconds_sum{stage="settled"} 0.005000' in text
        )

    def test_transport_flush_from_nonblocking_pipe_and_stop_closes_handles(
        self,
    ) -> None:
        from mkobi.core import operational_metrics as om

        registry = om.OperationalMetrics(revision="pipe-test")
        read_fd, write_fd = os.pipe()
        try:
            os.set_blocking(read_fd, False)
            os.set_blocking(write_fd, False)
            transport = om.StageObservationTransport(
                reader_fd=read_fd,
                writer_fd=write_fd,
                registry=registry,
            )
            first = om.encode_stage_record(
                stage="preparation_completed", duration_ms=125.0
            )
            second = om.encode_stage_record(stage="member_prepared", duration_ms=15.5)
            assert first is not None and second is not None
            os.write(write_fd, first + second)
            assert transport.flush_pending() == 2
            assert transport.flush_pending() == 0
            partial = second[:4]
            os.write(write_fd, partial)
            assert transport.flush_pending() == 0
            assert transport.relay.pending_bytes == 4
            transport.start()
            transport.start()
            transport.stop()
            transport.stop()
            assert not transport.thread_alive
            assert transport.relay.pending_bytes == 0
            with pytest.raises(OSError):
                os.fstat(read_fd)
            with pytest.raises(OSError):
                os.fstat(write_fd)
            text = registry.render()
            assert (
                "mkobi_batch_stage_duration_seconds_count"
                '{stage="preparation_completed"} 1' in text
            )
            assert (
                "mkobi_batch_stage_duration_seconds_count"
                '{stage="member_prepared"} 1' in text
            )
        finally:
            for descriptor in (read_fd, write_fd):
                try:
                    os.close(descriptor)
                except OSError:
                    pass

    def test_transport_thread_drains_pipe_and_stop_joins_cleanly(self) -> None:
        from mkobi.core import operational_metrics as om

        registry = om.OperationalMetrics(revision="thread-test")
        read_fd, write_fd = os.pipe()
        os.set_blocking(read_fd, False)
        os.set_blocking(write_fd, False)
        transport = om.StageObservationTransport(
            reader_fd=read_fd,
            writer_fd=write_fd,
            registry=registry,
        )
        valid = om.encode_stage_record(stage="settled", duration_ms=42.25)
        assert valid is not None
        transport.start()
        try:
            os.write(write_fd, valid)
        finally:
            transport.stop()
        assert not transport.thread_alive
        text = registry.render()
        assert 'mkobi_batch_stage_duration_seconds_count{stage="settled"} 1' in text
        for descriptor in (read_fd, write_fd):
            with pytest.raises(OSError):
                os.fstat(descriptor)

    def test_render_process_metrics_flushes_pending_records_once(
        self, monkeypatch
    ) -> None:
        from mkobi.core import operational_metrics as om

        registry = get_process_metrics()
        registry.reset()
        read_fd, write_fd = os.pipe()
        os.set_blocking(read_fd, False)
        os.set_blocking(write_fd, False)
        transport = om.StageObservationTransport(reader_fd=read_fd, writer_fd=write_fd)
        monkeypatch.setattr(om, "_ACTIVE_STAGE_TRANSPORT", transport)
        monkeypatch.setattr(om, "_STAGE_CHILD_MODE", False)
        try:
            registry.observe_stage(stage="preparation_completed", duration_ms=50.0)
            records = b"".join(
                om.encode_stage_record(stage=stage, duration_ms=duration_ms) or b""
                for stage, duration_ms in (
                    ("preparation_completed", 125.0),
                    ("preparation_completed", 225.0),
                )
            )
            os.write(write_fd, records)
            first = om.render_process_metrics(resources=om.ContainerResourceSnapshot())
            second = om.render_process_metrics(resources=om.ContainerResourceSnapshot())
            assert first == second
            assert (
                "mkobi_batch_stage_duration_seconds_count"
                '{stage="preparation_completed"} 3' in first
            )
            assert (
                "mkobi_batch_stage_duration_seconds_sum"
                '{stage="preparation_completed"} 0.400000' in first
            )
        finally:
            transport.stop()
            registry.reset()

    def test_child_mode_observation_writes_one_record_without_registry_mutation(
        self, monkeypatch
    ) -> None:
        from mkobi.core import operational_metrics as om

        registry = get_process_metrics()
        registry.reset()
        read_fd, write_fd = os.pipe()
        os.set_blocking(read_fd, False)
        os.set_blocking(write_fd, False)
        monkeypatch.setattr(om, "_STAGE_CHILD_MODE", True)
        monkeypatch.setattr(om, "_STAGE_CHILD_WRITER_FD", write_fd)
        try:
            om.observe_stage_duration(stage="preparation_completed", duration_ms=12.5)
            om.observe_stage_duration(
                stage="preparation_completed", duration_ms=float("nan")
            )
            om.observe_stage_duration(stage="unbounded-stage", duration_ms=5.0)
            payload = os.read(read_fd, 64)
            assert len(payload) == om.STAGE_RECORD_SIZE
            assert om.decode_stage_record(payload) == (
                "preparation_completed",
                12.5,
            )
            assert "mkobi_batch_stage_duration_seconds" not in registry.render()
        finally:
            for descriptor in (read_fd, write_fd):
                try:
                    os.close(descriptor)
                except OSError:
                    pass

    def test_child_mode_write_oserror_is_swallowed_and_job_flow_survives(
        self, monkeypatch
    ) -> None:
        from mkobi.core import operational_metrics as om

        registry = get_process_metrics()
        registry.reset()
        writes: list[tuple[int, bytes]] = []

        def failing_write(fd: int, data: bytes) -> int:
            writes.append((fd, data))
            raise BrokenPipeError("EPIPE")

        monkeypatch.setattr(om, "_STAGE_CHILD_MODE", True)
        monkeypatch.setattr(om, "_STAGE_CHILD_WRITER_FD", 987654)
        monkeypatch.setattr(om.os, "write", failing_write)
        om.observe_stage_duration(stage="preparation_completed", duration_ms=99.0)
        assert len(writes) == 1
        assert len(writes[0][1]) == om.STAGE_RECORD_SIZE
        assert "mkobi_batch_stage_duration_seconds" not in registry.render()

    def test_fork_hook_child_and_nested_fork_disable_writer(self, monkeypatch) -> None:
        from mkobi.core import operational_metrics as om

        read_fd, write_fd = os.pipe()
        transport = om.StageObservationTransport(reader_fd=read_fd, writer_fd=write_fd)
        monkeypatch.setattr(om, "_ACTIVE_STAGE_TRANSPORT", transport)
        monkeypatch.setattr(om, "_STAGE_CHILD_MODE", False)
        monkeypatch.setattr(om, "_STAGE_CHILD_WRITER_FD", None)
        try:
            om._stage_after_fork_in_child()
            assert om._STAGE_CHILD_MODE is True
            assert om._STAGE_CHILD_WRITER_FD == write_fd
            with pytest.raises(OSError):
                os.fstat(read_fd)
            om._stage_after_fork_in_child()
            assert om._STAGE_CHILD_MODE is True
            assert om._STAGE_CHILD_WRITER_FD is None
            with pytest.raises(OSError):
                os.fstat(write_fd)
            registry = get_process_metrics()
            registry.reset()
            calls: list[tuple[int, bytes]] = []
            monkeypatch.setattr(
                om.os,
                "write",
                lambda fd, data: calls.append((fd, data)) or len(data),
            )
            om.observe_stage_duration(stage="settled", duration_ms=10.0)
            assert calls == []
            assert "mkobi_batch_stage_duration_seconds" not in registry.render()
        finally:
            for descriptor in (read_fd, write_fd):
                try:
                    os.close(descriptor)
                except OSError:
                    pass

    def test_stop_stage_transport_closes_handles_and_neutralizes_globals(
        self, monkeypatch
    ) -> None:
        from mkobi.core import operational_metrics as om

        registry = om.OperationalMetrics(revision="stop-test")
        read_fd, write_fd = os.pipe()
        os.set_blocking(read_fd, False)
        os.set_blocking(write_fd, False)
        transport = om.StageObservationTransport(
            reader_fd=read_fd,
            writer_fd=write_fd,
            registry=registry,
        )
        monkeypatch.setattr(om, "_ACTIVE_STAGE_TRANSPORT", transport)
        monkeypatch.setattr(om, "_STAGE_CHILD_MODE", True)
        monkeypatch.setattr(om, "_STAGE_CHILD_WRITER_FD", write_fd)
        transport.start()
        assert transport.thread_alive
        try:
            record = om.encode_stage_record(stage="settled", duration_ms=12.5)
            assert record is not None
            os.write(write_fd, record)
            om.stop_stage_transport(transport)
            assert om._ACTIVE_STAGE_TRANSPORT is None
            assert om._STAGE_CHILD_MODE is False
            assert om._STAGE_CHILD_WRITER_FD is None
            assert not transport.thread_alive
            for descriptor in (read_fd, write_fd):
                with pytest.raises(OSError):
                    os.fstat(descriptor)
            assert (
                'mkobi_batch_stage_duration_seconds_count{stage="settled"} 1'
                in registry.render()
            )
        finally:
            for descriptor in (read_fd, write_fd):
                try:
                    os.close(descriptor)
                except OSError:
                    pass

    def test_no_fork_or_register_at_fork_leaves_direct_behavior_unchanged(
        self, monkeypatch
    ) -> None:
        from mkobi.core import operational_metrics as om

        monkeypatch.setattr(om, "_ACTIVE_STAGE_TRANSPORT", None)
        monkeypatch.setattr(om, "_STAGE_CHILD_MODE", False)
        monkeypatch.setattr(om, "_STAGE_CHILD_WRITER_FD", None)
        monkeypatch.setattr(om, "_STAGE_FORK_HOOK_REGISTERED", False)
        if hasattr(os, "fork"):
            monkeypatch.delattr(os, "fork")
        if hasattr(os, "register_at_fork"):
            monkeypatch.delattr(os, "register_at_fork")
        assert om.start_stage_transport() is None
        registry = get_process_metrics()
        registry.reset()
        try:
            om.observe_stage_duration(stage="settled", duration_ms=12.5)
            assert (
                'mkobi_batch_stage_duration_seconds_count{stage="settled"} 1'
                in registry.render()
            )
        finally:
            registry.reset()
