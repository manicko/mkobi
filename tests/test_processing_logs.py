"""Tests for processing logs functionality."""

import pytest
from datetime import datetime, timedelta, UTC
from pathlib import Path
from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid4

from sqlalchemy import delete

from mkobi.models.enums import GraphType, ProcessingStatus
from mkobi.models.processing_logs import ProcessingLogFilter, ProcessingLogRead, ProcessingLogCreate
from mkobi.db.repositories.processing_log_repo import ProcessingLogRepository
from mkobi.services.processing_log_service import ProcessingLogService, _validate_transition
from mkobi.workers.data_worker import (
    cleanup_stale_processing_logs,
    mark_orphaned_uploaded_logs_failed,
)
from mkobi.db.models.processing_logs import ProcessingLog
from mkobi.db.models.aggregated_data import AggregatedData
from mkobi.db.models.dashboard import Dashboard
from mkobi.db.models.graphs import Graph
from mkobi.data.storage.manager import StorageManager
from mkobi.utils.exceptions import AppException, ErrorCode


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
            log.id, "All good", async_db_session,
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
    async def test_update_processing_log_with_finished_at(self, service, async_db_session):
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
    async def test_update_processing_log_invalid_finished_at(self, service, async_db_session):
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
        stmt = sa_update(ProcessingLog).where(ProcessingLog.id == stale_log.id).values({"started_at": old_time})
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
        await cleanup_stale_processing_logs(timeout_minutes=30, session=async_db_session)

        # Verify stale log is now FAILED
        updated_stale = await repo.get_by_id(stale_log.id, db=async_db_session)
        assert updated_stale is not None
        assert updated_stale.status == ProcessingStatus.FAILED
        assert "Worker timeout" in updated_stale.message or updated_stale.message is not None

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
        count = await cleanup_stale_processing_logs(timeout_minutes=30, session=async_db_session)

        assert count == 0, "Should have marked 0 entries as FAILED"


class TestStateTransitionValidation:
    """Tests for processing status state machine validation."""

    def test_valid_transition_started_to_uploaded(self):
        """Test valid transition from STARTED to UPLOADED."""
        _validate_transition(
            ProcessingStatus.STARTED, ProcessingStatus.UPLOADED
        )

    def test_valid_transition_started_to_failed(self):
        """Test valid transition from STARTED to FAILED."""
        _validate_transition(
            ProcessingStatus.STARTED, ProcessingStatus.FAILED
        )

    def test_valid_transition_started_to_queued(self):
        """Test valid transition from STARTED to QUEUED."""
        _validate_transition(
            ProcessingStatus.STARTED, ProcessingStatus.QUEUED
        )

    def test_valid_transition_queued_to_processing(self):
        """Test valid transition from QUEUED to PROCESSING."""
        _validate_transition(
            ProcessingStatus.QUEUED, ProcessingStatus.PROCESSING
        )

    def test_valid_transition_uploaded_to_processing(self):
        """Test valid transition from UPLOADED to PROCESSING."""
        _validate_transition(
            ProcessingStatus.UPLOADED, ProcessingStatus.PROCESSING
        )

    def test_valid_transition_uploaded_to_failed(self):
        """Test valid transition from UPLOADED to FAILED."""
        _validate_transition(
            ProcessingStatus.UPLOADED, ProcessingStatus.FAILED
        )

    def test_valid_transition_processing_to_completed(self):
        """Test valid transition from PROCESSING to COMPLETED."""
        _validate_transition(
            ProcessingStatus.PROCESSING, ProcessingStatus.COMPLETED
        )

    def test_valid_transition_processing_to_failed(self):
        """Test valid transition from PROCESSING to FAILED."""
        _validate_transition(
            ProcessingStatus.PROCESSING, ProcessingStatus.FAILED
        )

    def test_same_status_transition_allowed(self):
        """Test that same status transition is allowed (no-op)."""
        _validate_transition(
            ProcessingStatus.STARTED, ProcessingStatus.STARTED
        )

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
            _validate_transition(
                ProcessingStatus.COMPLETED, ProcessingStatus.FAILED
            )
        assert exc_info.value.code == ErrorCode.INVALID_TRANSITION

    def test_invalid_transition_failed_to_completed(self):
        """Test that FAILED -> COMPLETED is blocked."""
        with pytest.raises(AppException) as exc_info:
            _validate_transition(
                ProcessingStatus.FAILED, ProcessingStatus.COMPLETED
            )
        assert exc_info.value.code == ErrorCode.INVALID_TRANSITION

    def test_invalid_transition_started_to_processing(self):
        """Test that STARTED -> PROCESSING is blocked (must go through UPLOADED)."""
        with pytest.raises(AppException) as exc_info:
            _validate_transition(
                ProcessingStatus.STARTED, ProcessingStatus.PROCESSING
            )
        assert exc_info.value.code == ErrorCode.INVALID_TRANSITION

    def test_invalid_transition_queued_to_failed(self):
        """Test that QUEUED -> FAILED is blocked.

        Ageing an accepted, still-queued row to FAILED is the defect TOPO-103
        fixes, so the QUEUED -> FAILED edge is deliberately absent from the
        transition map.
        """
        with pytest.raises(AppException) as exc_info:
            _validate_transition(
                ProcessingStatus.QUEUED, ProcessingStatus.FAILED
            )
        assert exc_info.value.code == ErrorCode.INVALID_TRANSITION

    def test_invalid_transition_queued_to_completed(self):
        """Test that QUEUED -> COMPLETED is blocked (must go through PROCESSING)."""
        with pytest.raises(AppException) as exc_info:
            _validate_transition(
                ProcessingStatus.QUEUED, ProcessingStatus.COMPLETED
            )
        assert exc_info.value.code == ErrorCode.INVALID_TRANSITION

    def test_invalid_transition_started_to_completed(self):
        """Test that STARTED -> COMPLETED is blocked (must go through PROCESSING)."""
        with pytest.raises(AppException) as exc_info:
            _validate_transition(
                ProcessingStatus.STARTED, ProcessingStatus.COMPLETED
            )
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

        from mkobi.workers.data_worker import _process_csv_file_async
        from mkobi.db.repositories.dashboard_repo import DashboardRepository
        from mkobi.db.repositories.graph_repo import GraphRepository

        task_id = uuid4()
        task_file = tmp_path / f"{task_id}.csv"
        task_file.write_text("category,sales\na,1\n")

        # A graph is required for aggregates to be produced at all.
        dashboard_repo = DashboardRepository()
        graph_repo = GraphRepository()
        dashboard = await dashboard_repo.create(
            db=async_db_session, name=f"durable_{uuid4().hex[:8]}", description="d"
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

        with patch.object(CSVLoader, "load_csv", return_value=valid_frame), patch.object(
            StorageManager, "save_aggregates", new=save_then_probe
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

        from mkobi.workers.data_worker import _process_csv_file_async
        from mkobi.db.repositories.dashboard_repo import DashboardRepository
        from mkobi.db.repositories.graph_repo import GraphRepository

        task_id = uuid4()
        task_file = tmp_path / f"{task_id}.csv"
        task_file.write_text("category,sales\na,1\nb,2\n")

        dashboard_repo = DashboardRepository()
        graph_repo = GraphRepository()
        dashboard = await dashboard_repo.create(
            db=async_db_session, name=f"durable_{uuid4().hex[:8]}", description="d"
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
        from mkobi.workers.data_worker import _process_csv_file_async, CSVLoader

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
        with patch.object(CSVLoader, "load_csv", return_value=valid_frame), patch(
            "mkobi.workers.data_worker._store_aggregates",
            new=AsyncMock(side_effect=RuntimeError("forced failure")),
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
        await cleanup_stale_processing_logs(
            timeout_minutes=1, session=async_db_session
        )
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
        from mkobi.workers.data_worker import (
            PROCESSING_LOG_MESSAGE_MAX_LENGTH,
            _compose_completion_message,
        )
        from sqlalchemy import update as sa_update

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
        stored = await ProcessingLogRepository().get_by_id(
            task_id, db=async_db_session
        )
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
        by_dashboard = await repo.get_by_dashboard(
            dashboard.id, db=async_db_session
        )
        assert [log.id for log in by_dashboard] == expected

        # "Latest" keeps its meaning on a tie: the last-written row wins.
        latest = await repo.get_latest_by_dashboard(
            dashboard.id, db=async_db_session
        )
        assert latest is not None
        assert latest.id == expected[0]
