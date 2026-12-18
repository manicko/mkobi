"""Acceptance-path delivery compensation and row-lock discipline (DP-201).

These cases need PostgreSQL (the compensation is a conditional UPDATE on a
committed row, and the row lock is a real ``FOR UPDATE NOWAIT``) and, where the
case proves a present job, the real Redis/RQ broker.

Two outcomes are pinned, and they are opposites:

* a DEFINITE refusal -- the move is refused, or the broker conclusively never
  accepted the job -- leaves a terminal FAILED row and no usable artefact;
* an UNVERIFIABLE delivery -- a present job, an unreachable broker, a timeout or
  a cancellation -- keeps both the committed row and the artefact, because the
  job may still run and a worker or the reconciler must be able to settle it.
"""

import asyncio
import errno
from pathlib import Path
from uuid import UUID, uuid4

import pytest
import redis
from sqlalchemy import select

import mkobi.core.task_queue as task_queue
import mkobi.services.file_processing as file_processing
from mkobi.config import clear_config_cache, get_config
from mkobi.db.models.processing_logs import ProcessingLog
from mkobi.db.repositories.dashboard_repo import DashboardRepository
from mkobi.db.repositories.graph_repo import GraphRepository
from mkobi.db.repositories.processing_log_repo import ProcessingLogRepository
from mkobi.models.enums import ErrorCode, GraphType, ProcessingStatus, UploadMode
from mkobi.services.file_processing import (
    LEGACY_ACCEPTANCE_REFUSAL_MESSAGE,
    process_upload_with_session,
)
from mkobi.utils.exceptions import AppException
from mkobi.workers.data_worker import process_csv_background
from tests.template_release_support import THEISS_RELEASE_ID

CSV_CONTENT = (
    b"category,region,sales,profit,date,qty\n"
    b"A,North,100.50,25.25,2023-01-01,10\n"
    b"B,South,200.75,50.00,2023-01-02,20\n"
    b"C,East,150.00,37.50,2023-01-03,15\n"
)


@pytest.fixture
def acceptance_tree(tmp_path, monkeypatch) -> Path:
    """Route the configured staging root at a test-owned directory.

    The processing path resolves ``get_user_temp_dir(user_id)`` under
    ``<UploadSettings.temp_dir>/users``. Redirecting the configured root --
    rather than faking the imported helper -- keeps the real resolver in play
    and keeps the tree out of the host cache. Returns the ``users`` segment so a
    test can locate the admitted artefact at ``base / str(user_id)``.

    What is redirected: ``mkobi.config.get_config`` (the resolver's lazy import
    target) and ``services.file_processing.get_config`` (this path's own
    binding). What is not: the upload route is not exercised, and the queue
    admission helpers in this module read the real queue settings on purpose.
    """
    from mkobi.config import get_config
    from mkobi.utils.file_utils import USERS_SEGMENT

    root = tmp_path / "staging"
    real_settings = get_config()
    settings = real_settings.model_copy(
        update={
            "upload": real_settings.upload.model_copy(update={"temp_dir": str(root)})
        }
    )
    for target in (
        "mkobi.config.get_config",
        "mkobi.services.file_processing.get_config",
    ):
        monkeypatch.setattr(target, lambda: settings)
    return root / USERS_SEGMENT


@pytest.fixture
def staged_csv(tmp_path) -> Path:
    """The staged artefact the route would have streamed before admission."""
    path = tmp_path / "staged.csv"
    path.write_bytes(CSV_CONTENT)
    return path


@pytest.fixture
async def legacy_dashboard(async_db_session):
    """A dashboard the accepted row can reference."""
    dashboard = await DashboardRepository().create(
        db=async_db_session,
        name=f"legacy_delivery_{uuid4().hex[:8]}",
        description="Dashboard for legacy delivery acceptance tests",
        template_release_id=THEISS_RELEASE_ID,
    )
    await async_db_session.commit()
    return dashboard


@pytest.fixture
async def dashboard_with_graph(async_db_session, legacy_dashboard):
    """A dashboard a later worker run can actually complete against."""
    await GraphRepository().create(
        db=async_db_session,
        dashboard_id=legacy_dashboard.id,
        name="legacy_delivery_graph",
        type=GraphType.TABLE,
        dimensions=["category"],
        metrics=["sales"],
    )
    await async_db_session.commit()
    return legacy_dashboard


async def _accept(db, *, staged: Path, dashboard_id: UUID, user_id: UUID) -> UUID:
    """Run the accepting path exactly as the upload route runs it."""
    return await process_upload_with_session(
        file_path=staged,
        dashboard_id=dashboard_id,
        log_repo=ProcessingLogRepository(),
        filename="legacy.csv",
        content_type="text/csv",
        mode=UploadMode.OVERWRITE,
        max_file_size=get_config().max_file_size,
        db=db,
        user_id=user_id,
    )


async def _committed_rows(session_maker, dashboard_id: UUID) -> list[dict]:
    """Read this dashboard's rows from an independent connection."""
    async with session_maker() as independent:
        result = await independent.execute(
            ProcessingLog.__table__.select().where(
                ProcessingLog.dashboard_id == dashboard_id
            )
        )
        return [dict(row) for row in result.mappings().all()]


def _drain_job(queue, job_id: str) -> None:
    """Remove exactly this test's job: its queue entry, hash and result stream."""
    with queue.connection.pipeline() as connection:
        connection.lrem(queue.key, 0, job_id)
        connection.delete(f"rq:job:{job_id}")
        connection.delete(f"rq:results:{job_id}")
        connection.execute()


def _admitted_files(tree: Path, user_id: UUID) -> list[Path]:
    return list((tree / str(user_id)).glob("*.csv*"))


class TestDefiniteRefusalIsCompensated:
    """A definite refusal leaves a terminal row and no usable artefact."""

    async def test_move_refusal_leaves_failed_row_and_no_artefact(
        self,
        async_db_session,
        async_session_maker,
        legacy_dashboard,
        staged_csv,
        acceptance_tree,
        monkeypatch,
    ) -> None:
        """The move is the first definite refusal; the staged file is named."""

        def refuse_move(self, target):  # noqa: ANN001 - patched Path.replace
            raise PermissionError("staging tree is read-only")

        monkeypatch.setattr(Path, "replace", refuse_move)
        user_id = uuid4()

        with pytest.raises(PermissionError):
            await _accept(
                async_db_session,
                staged=staged_csv,
                dashboard_id=legacy_dashboard.id,
                user_id=user_id,
            )

        rows = await _committed_rows(async_session_maker, legacy_dashboard.id)
        assert len(rows) == 1, f"expected exactly one accepted row, saw {rows}"
        assert rows[0]["status"] == ProcessingStatus.FAILED
        assert rows[0]["message"] == LEGACY_ACCEPTANCE_REFUSAL_MESSAGE
        assert rows[0]["error_code"] == ErrorCode.FILE_PROCESSING_ERROR.value
        assert rows[0]["finished_at"] is not None
        # The staged file was the artefact at that point, and it is gone.
        assert not staged_csv.exists()
        assert _admitted_files(acceptance_tree, user_id) == []

    async def test_capacity_exhaustion_on_the_move_maps_to_the_retryable_refusal(
        self,
        async_db_session,
        async_session_maker,
        legacy_dashboard,
        staged_csv,
        acceptance_tree,
        monkeypatch,
    ) -> None:
        """A move refused for lack of space is a capacity refusal, not a fault.

        The move never happened, so this is still a definite refusal: the row is
        compensated and the staged artefact removed exactly like any other
        refused move. What changes is the error the caller receives -- a full
        staging volume is temporary, so it must answer the retryable
        ``UPLOAD_STORAGE_UNAVAILABLE`` problem instead of a generic 500.
        """

        def refuse_move(self, target):  # noqa: ANN001 - patched Path.replace
            raise OSError(errno.ENOSPC, "No space left on device")

        monkeypatch.setattr(Path, "replace", refuse_move)
        user_id = uuid4()

        with pytest.raises(AppException) as exc_info:
            await _accept(
                async_db_session,
                staged=staged_csv,
                dashboard_id=legacy_dashboard.id,
                user_id=user_id,
            )

        assert exc_info.value.code is ErrorCode.UPLOAD_STORAGE_UNAVAILABLE
        assert exc_info.value.status_code == 503
        assert exc_info.value.headers is not None
        assert int(exc_info.value.headers["Retry-After"]) >= 1

        rows = await _committed_rows(async_session_maker, legacy_dashboard.id)
        assert len(rows) == 1, f"expected exactly one accepted row, saw {rows}"
        assert rows[0]["status"] == ProcessingStatus.FAILED
        assert rows[0]["message"] == LEGACY_ACCEPTANCE_REFUSAL_MESSAGE
        assert rows[0]["finished_at"] is not None
        # No usable artefact survives the refusal.
        assert not staged_csv.exists()
        assert _admitted_files(acceptance_tree, user_id) == []

    async def test_pre_write_enqueue_refusal_leaves_failed_row_and_no_artefact(
        self,
        async_db_session,
        async_session_maker,
        legacy_dashboard,
        staged_csv,
        acceptance_tree,
        monkeypatch,
    ) -> None:
        """A conclusively absent job is compensated; the submission is never used."""

        async def unpublished_submission(*_args, **_kwargs) -> str:
            raise AppException(
                code=ErrorCode.FILE_PROCESSING_ERROR,
                detail=task_queue.ENQUEUE_FAILURE_DETAIL,
            )

        async def verified_absent(*_args, **_kwargs) -> str:
            return "absent"

        # The admission gate verifies the shared queue before acceptance, so the
        # broker is legitimately opened there; only the submission seam must stay
        # unused on a definite refusal.
        monkeypatch.setattr(file_processing, "enqueue_job", unpublished_submission)
        monkeypatch.setattr(file_processing, "inspect_legacy_delivery", verified_absent)

        user_id = uuid4()
        with pytest.raises(AppException) as exc_info:
            await _accept(
                async_db_session,
                staged=staged_csv,
                dashboard_id=legacy_dashboard.id,
                user_id=user_id,
            )

        # The caller receives the sanitized failure, not the broker's own error.
        assert exc_info.value.code is ErrorCode.FILE_PROCESSING_ERROR
        assert exc_info.value.detail == task_queue.ENQUEUE_FAILURE_DETAIL

        rows = await _committed_rows(async_session_maker, legacy_dashboard.id)
        assert len(rows) == 1, f"expected exactly one accepted row, saw {rows}"
        assert rows[0]["status"] == ProcessingStatus.FAILED
        assert rows[0]["message"] == LEGACY_ACCEPTANCE_REFUSAL_MESSAGE
        # The admitted artefact was removed by the won compensation.
        assert not staged_csv.exists()
        assert _admitted_files(acceptance_tree, user_id) == []

    async def test_a_lost_compensation_removes_nothing(
        self,
        async_db_session,
        async_session_maker,
        legacy_dashboard,
        staged_csv,
        acceptance_tree,
        monkeypatch,
    ) -> None:
        """A lost conditional transition keeps the artefact for its new owner."""

        async def lost_transition(self, *args, **kwargs) -> bool:
            """The row left QUEUED first, so this compensation must not win."""
            return False

        async def unpublished_submission(*_args, **_kwargs) -> str:
            raise AppException(
                code=ErrorCode.FILE_PROCESSING_ERROR,
                detail=task_queue.ENQUEUE_FAILURE_DETAIL,
            )

        async def verified_absent(*_args, **_kwargs) -> str:
            return "absent"

        monkeypatch.setattr(
            ProcessingLogRepository, "update_status_if_current", lost_transition
        )
        monkeypatch.setattr(file_processing, "enqueue_job", unpublished_submission)
        monkeypatch.setattr(file_processing, "inspect_legacy_delivery", verified_absent)

        user_id = uuid4()
        with pytest.raises(AppException) as exc_info:
            await _accept(
                async_db_session,
                staged=staged_csv,
                dashboard_id=legacy_dashboard.id,
                user_id=user_id,
            )

        assert exc_info.value.code is ErrorCode.FILE_PROCESSING_ERROR
        assert exc_info.value.detail == task_queue.ENQUEUE_FAILURE_DETAIL

        rows = await _committed_rows(async_session_maker, legacy_dashboard.id)
        assert len(rows) == 1, f"expected exactly one accepted row, saw {rows}"
        # The transition was lost, so the row keeps its own status and nothing
        # was removed: the artefact stays with whoever owns its outcome now.
        assert rows[0]["status"] == ProcessingStatus.QUEUED
        admitted = acceptance_tree / str(user_id) / f"{rows[0]['id']}.csv"
        assert admitted.exists()
        assert not staged_csv.exists()


class TestAmbiguousDeliveryIsRetained:
    """An unverifiable delivery keeps the row and the artefact."""

    async def test_timeout_with_a_present_job_is_settled_by_a_later_worker(
        self,
        async_db_session,
        async_session_maker,
        dashboard_with_graph,
        staged_csv,
        acceptance_tree,
        monkeypatch,
    ) -> None:
        """A transport timeout after publication keeps everything and still runs."""
        queue = task_queue.get_rq_queue()
        published: list[str] = []
        user_id = uuid4()

        async def publish_then_time_out(func, *args, **kwargs) -> str:
            job_id = kwargs.pop("job_id")
            queue.enqueue(func, *args, **kwargs, job_id=job_id)
            published.append(job_id)
            raise AppException(
                code=ErrorCode.FILE_PROCESSING_ERROR,
                detail=task_queue.ENQUEUE_FAILURE_DETAIL,
            ) from redis.exceptions.TimeoutError(
                "read timed out after the job was published"
            )

        monkeypatch.setattr(file_processing, "enqueue_job", publish_then_time_out)
        try:
            with pytest.raises(AppException) as exc_info:
                await _accept(
                    async_db_session,
                    staged=staged_csv,
                    dashboard_id=dashboard_with_graph.id,
                    user_id=user_id,
                )
            assert exc_info.value.code is ErrorCode.FILE_PROCESSING_ERROR
            assert exc_info.value.detail == task_queue.ENQUEUE_FAILURE_DETAIL

            rows = await _committed_rows(async_session_maker, dashboard_with_graph.id)
            assert len(rows) == 1, f"expected exactly one accepted row, saw {rows}"
            assert rows[0]["status"] == ProcessingStatus.QUEUED
            task_id = rows[0]["id"]

            # The job really exists under the derived identity, so the
            # ambiguity was earned rather than assumed.
            assert published == [task_queue.legacy_job_id(str(task_id))]
            assert (
                await task_queue.inspect_legacy_delivery(
                    published[0],
                    task_id=str(task_id),
                    dashboard_id=str(dashboard_with_graph.id),
                )
                == "present"
            )

            # The artefact survives at its admitted path.
            admitted = acceptance_tree / str(user_id) / f"{task_id}.csv"
            assert admitted.exists()

            # A later worker completes the retained work from that file.
            await process_csv_background(
                file_path_str=str(admitted),
                task_id=str(task_id),
                dashboard_id_str=str(dashboard_with_graph.id),
                processing_config_dict=None,
                mode="overwrite",
                db_session=async_db_session,
            )
            # The worker shares this test's session, so commit before an
            # independent connection reads the outcome.
            await async_db_session.commit()

            rows = await _committed_rows(async_session_maker, dashboard_with_graph.id)
            assert rows[0]["status"] == ProcessingStatus.COMPLETED
            assert not admitted.exists()
        finally:
            for job_id in published:
                _drain_job(queue, job_id)

    async def test_outer_timeout_cancellation_retains_row_and_artefact(
        self,
        async_db_session,
        async_session_maker,
        legacy_dashboard,
        staged_csv,
        acceptance_tree,
        monkeypatch,
    ) -> None:
        """A cancelled submission keeps everything: its thread may still publish."""
        release_submission = asyncio.Event()

        async def submission_that_hangs(*_args, **_kwargs) -> str:
            await release_submission.wait()
            return "never-reached"

        monkeypatch.setattr(file_processing, "enqueue_job", submission_that_hangs)
        user_id = uuid4()

        try:
            with pytest.raises(asyncio.TimeoutError):
                async with asyncio.timeout(1.0):
                    await _accept(
                        async_db_session,
                        staged=staged_csv,
                        dashboard_id=legacy_dashboard.id,
                        user_id=user_id,
                    )
        finally:
            release_submission.set()

        rows = await _committed_rows(async_session_maker, legacy_dashboard.id)
        assert len(rows) == 1, f"expected exactly one accepted row, saw {rows}"
        assert rows[0]["status"] == ProcessingStatus.QUEUED
        # Nothing was compensated: the artefact stays where the move put it.
        admitted = acceptance_tree / str(user_id) / f"{rows[0]['id']}.csv"
        assert admitted.exists()

    async def test_unlink_failure_does_not_replace_the_sanitized_error(
        self,
        async_db_session,
        async_session_maker,
        legacy_dashboard,
        staged_csv,
        acceptance_tree,
        monkeypatch,
    ) -> None:
        """A failed removal is a warning; the caller still sees the refusal."""
        original_unlink = Path.unlink

        def refusing_unlink(self, *args, **kwargs):  # noqa: ANN001 - Path.unlink
            if str(self).endswith(".csv"):
                raise OSError("filesystem refused the removal")
            return original_unlink(self, *args, **kwargs)

        async def unpublished_submission(*_args, **_kwargs) -> str:
            raise AppException(
                code=ErrorCode.FILE_PROCESSING_ERROR,
                detail=task_queue.ENQUEUE_FAILURE_DETAIL,
            )

        async def verified_absent(*_args, **_kwargs) -> str:
            return "absent"

        monkeypatch.setattr(file_processing, "enqueue_job", unpublished_submission)
        monkeypatch.setattr(file_processing, "inspect_legacy_delivery", verified_absent)
        monkeypatch.setattr(Path, "unlink", refusing_unlink)

        user_id = uuid4()
        with pytest.raises(AppException) as exc_info:
            await _accept(
                async_db_session,
                staged=staged_csv,
                dashboard_id=legacy_dashboard.id,
                user_id=user_id,
            )

        assert exc_info.value.code is ErrorCode.FILE_PROCESSING_ERROR
        assert exc_info.value.detail == task_queue.ENQUEUE_FAILURE_DETAIL

        rows = await _committed_rows(async_session_maker, legacy_dashboard.id)
        assert len(rows) == 1, f"expected exactly one accepted row, saw {rows}"
        # Compensation still won the transition; only the removal failed.
        assert rows[0]["status"] == ProcessingStatus.FAILED
        assert rows[0]["message"] == LEGACY_ACCEPTANCE_REFUSAL_MESSAGE
        admitted = acceptance_tree / str(user_id) / f"{rows[0]['id']}.csv"
        assert admitted.exists()


class TestAdmissionGateBeforeAcceptance:
    """Intake is refused before anything durable, and the recovery path is free.

    The gate reads a dedicated real queue (the same client the delivery seam
    uses) so a full queue can be simulated without touching the shared default
    queue other tests use.
    """

    @pytest.fixture
    def gated_queue(self, monkeypatch):
        from tests import test_task_queue as legacy_queue

        name = f"mkobi_test_admit_{uuid4().hex[:8]}"
        queue = legacy_queue._test_redis_connection(name)
        # The dedicated queue stands in for the shared one for this test, so the
        # legacy identity check (which pins ``origin`` to ``DEFAULT_QUEUE_NAME``)
        # agrees with the queue the gate and the delivery seam read.
        monkeypatch.setattr(task_queue, "DEFAULT_QUEUE_NAME", name)
        monkeypatch.setattr(task_queue, "get_rq_queue", lambda: queue)
        # The shipped waiting budget, so the derived depth is the real four; the
        # suite's global budget is deliberately huge to tolerate the shared
        # queue's ambient residue.
        monkeypatch.setenv("QUEUE__WAITING_BUDGET_SECONDS", "3600")
        clear_config_cache()
        permit_key = task_queue.admission_permit_key(name)
        refusal_key = task_queue.admission_refusal_key(name)
        try:
            yield queue
        finally:
            queue.connection.delete(queue.key, permit_key, refusal_key)
            queue.connection.close()

    @staticmethod
    def _depth() -> int:
        config = get_config()
        return task_queue.admission_depth(
            config.managed_batch.job_timeout_seconds,
            config.queue.waiting_budget_seconds,
        )

    @staticmethod
    def _fill(queue, count: int) -> None:
        if count > 0:
            queue.connection.rpush(
                queue.key, *[f"admission-filler-{uuid4().hex}" for _ in range(count)]
            )

    async def test_full_queue_refuses_before_any_durable_row(
        self,
        async_db_session,
        async_session_maker,
        legacy_dashboard,
        staged_csv,
        acceptance_tree,
        gated_queue,
    ) -> None:
        """A refusal leaves no log row, no QUEUED transition and no move."""
        self._fill(gated_queue, self._depth())
        user_id = uuid4()

        with pytest.raises(AppException) as exc_info:
            await _accept(
                async_db_session,
                staged=staged_csv,
                dashboard_id=legacy_dashboard.id,
                user_id=user_id,
            )

        assert exc_info.value.code is ErrorCode.UPLOAD_QUEUE_UNAVAILABLE
        assert exc_info.value.status_code == 503
        assert int(exc_info.value.headers["Retry-After"]) >= 1

        rows = await _committed_rows(async_session_maker, legacy_dashboard.id)
        assert rows == [], f"a refusal must leave no row, saw {rows}"
        assert _admitted_files(acceptance_tree, user_id) == []
        # The staged file is untouched and still owned by the route's cleanup.
        assert staged_csv.exists()

    async def test_retry_after_drain_succeeds_exactly_once(
        self,
        async_db_session,
        async_session_maker,
        legacy_dashboard,
        staged_csv,
        acceptance_tree,
        gated_queue,
    ) -> None:
        """Draining the queue lets the same upload succeed against one identity."""
        self._fill(gated_queue, self._depth())
        user_id = uuid4()

        with pytest.raises(AppException):
            await _accept(
                async_db_session,
                staged=staged_csv,
                dashboard_id=legacy_dashboard.id,
                user_id=user_id,
            )

        # Drain exactly the fillers; the queue now has room.
        gated_queue.connection.delete(gated_queue.key)

        task_id = await _accept(
            async_db_session,
            staged=staged_csv,
            dashboard_id=legacy_dashboard.id,
            user_id=user_id,
        )

        rows = await _committed_rows(async_session_maker, legacy_dashboard.id)
        assert len(rows) == 1, f"expected exactly one accepted row, saw {rows}"
        assert rows[0]["status"] == ProcessingStatus.QUEUED
        assert (acceptance_tree / str(user_id) / f"{task_id}.csv").exists()

        job_id = task_queue.legacy_job_id(str(task_id))
        try:
            assert job_id in gated_queue.get_job_ids()
        finally:
            _drain_job(gated_queue, job_id)

    async def test_unverifiable_broker_fails_closed(
        self,
        async_db_session,
        async_session_maker,
        legacy_dashboard,
        staged_csv,
        acceptance_tree,
        gated_queue,
        monkeypatch,
    ) -> None:
        """An unreachable broker is the same retryable 503, with no row."""

        def unavailable(*_args, **_kwargs):
            raise redis.exceptions.ConnectionError("broker unreachable")

        monkeypatch.setattr(task_queue, "_decide_admission", unavailable)
        user_id = uuid4()

        with pytest.raises(AppException) as exc_info:
            await _accept(
                async_db_session,
                staged=staged_csv,
                dashboard_id=legacy_dashboard.id,
                user_id=user_id,
            )

        assert exc_info.value.code is ErrorCode.UPLOAD_QUEUE_UNAVAILABLE
        assert exc_info.value.status_code == 503
        rows = await _committed_rows(async_session_maker, legacy_dashboard.id)
        assert rows == []
        assert _admitted_files(acceptance_tree, user_id) == []

    async def test_delivery_and_inspection_paths_stay_ungated(
        self, gated_queue
    ) -> None:
        """The delivery seam and the inspection seam never call the gate."""
        self._fill(gated_queue, self._depth())
        dashboard_id = uuid4()
        task_id = uuid4()
        job_id = task_queue.legacy_job_id(str(task_id))

        try:
            # The delivery seam used by the acceptance path and the settlement
            # sweep still submits at a full queue.
            submitted = await file_processing.enqueue_processing_job(
                file_path="/tmp/ungated.csv",
                dashboard_id=dashboard_id,
                task_id=task_id,
            )
            assert submitted == job_id
            assert job_id in gated_queue.get_job_ids()

            # The inspection seam the sweep reads is also ungated.
            progress = await task_queue.legacy_delivery_status(
                job_id,
                task_id=str(task_id),
                dashboard_id=str(dashboard_id),
            )
            assert progress == "pending"
        finally:
            _drain_job(gated_queue, job_id)


class TestRowLockDiscipline:
    """The post-commit window is serialized by a non-waiting row lock."""

    async def test_a_delayed_producer_rechecks_the_queued_row(
        self,
        async_db_session,
        async_session_maker,
        legacy_dashboard,
        staged_csv,
        acceptance_tree,
        monkeypatch,
    ) -> None:
        """A row that already left QUEUED is neither moved nor submitted."""
        original_update_status = ProcessingLogRepository.update_status

        async def advance_row_immediately(
            self, *, log_id, status, message, db, **kwargs
        ) -> None:
            """Simulate another producer advancing the row before the lock."""
            advanced = (
                ProcessingStatus.PROCESSING
                if status is ProcessingStatus.QUEUED
                else status
            )
            await original_update_status(
                self,
                log_id=log_id,
                status=advanced,
                message=message,
                db=db,
                **kwargs,
            )

        async def submission_must_not_run(*_args, **_kwargs) -> str:
            raise AssertionError("nothing may be submitted for a claimed row")

        monkeypatch.setattr(
            ProcessingLogRepository, "update_status", advance_row_immediately
        )
        # The admission gate verifies the shared queue before acceptance, so the
        # broker is opened there; the submission seam must still never run once
        # the row has left QUEUED.
        monkeypatch.setattr(file_processing, "enqueue_job", submission_must_not_run)

        user_id = uuid4()
        with pytest.raises(AppException) as exc_info:
            await _accept(
                async_db_session,
                staged=staged_csv,
                dashboard_id=legacy_dashboard.id,
                user_id=user_id,
            )

        assert exc_info.value.code is ErrorCode.FILE_PROCESSING_ERROR
        assert exc_info.value.detail == task_queue.ENQUEUE_FAILURE_DETAIL

        rows = await _committed_rows(async_session_maker, legacy_dashboard.id)
        assert len(rows) == 1, f"expected exactly one accepted row, saw {rows}"
        assert rows[0]["status"] == ProcessingStatus.PROCESSING
        # Nothing moved: the staged file is still there for the route's finally.
        assert staged_csv.exists()
        assert _admitted_files(acceptance_tree, user_id) == []

    async def test_lock_contention_moves_nothing_and_leaves_the_staged_file(
        self,
        async_db_session,
        async_session_maker,
        legacy_dashboard,
        staged_csv,
        acceptance_tree,
        monkeypatch,
    ) -> None:
        """A held row lock is refused immediately, not waited out."""
        original_lock = ProcessingLogRepository.lock_row_status
        holder_ready = asyncio.Event()
        release_holder = asyncio.Event()

        async def hold_row_lock(log_id: UUID) -> None:
            """A competing producer: real transaction, real row lock."""
            async with async_session_maker() as holder:
                await holder.execute(
                    select(ProcessingLog.id)
                    .where(ProcessingLog.id == log_id)
                    .with_for_update()
                )
                holder_ready.set()
                await release_holder.wait()
                await holder.rollback()

        async def contended_lock(self, log_id, db):
            """Start the competing holder, then take the lock under test."""
            holder = asyncio.create_task(hold_row_lock(log_id))
            await holder_ready.wait()
            try:
                return await original_lock(self, log_id=log_id, db=db)
            finally:
                release_holder.set()
                await holder

        async def submission_must_not_run(*_args, **_kwargs) -> str:
            raise AssertionError("nothing may be submitted while the row is locked")

        monkeypatch.setattr(ProcessingLogRepository, "lock_row_status", contended_lock)
        monkeypatch.setattr(file_processing, "enqueue_job", submission_must_not_run)

        user_id = uuid4()
        with pytest.raises(AppException) as exc_info:
            await _accept(
                async_db_session,
                staged=staged_csv,
                dashboard_id=legacy_dashboard.id,
                user_id=user_id,
            )

        assert exc_info.value.code is ErrorCode.FILE_PROCESSING_ERROR
        assert exc_info.value.detail == task_queue.ENQUEUE_FAILURE_DETAIL

        rows = await _committed_rows(async_session_maker, legacy_dashboard.id)
        assert len(rows) == 1, f"expected exactly one accepted row, saw {rows}"
        # The row is untouched: settlement is the reconciler's business later.
        assert rows[0]["status"] == ProcessingStatus.QUEUED
        # Nothing moved and nothing was admitted; the route's finally still owns
        # the staged file.
        assert staged_csv.exists()
        assert _admitted_files(acceptance_tree, user_id) == []
