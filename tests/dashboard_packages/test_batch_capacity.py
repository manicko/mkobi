"""Staging-reserve enforcement on the managed member and worker paths (ART-204).

Per-member, per-batch and per-intermediate limits bound one managed batch but say
nothing about the shared staging volume. These cases pin the block B14 contract:

* a managed member the volume cannot hold above the reserve is refused with the
  retryable ``UPLOAD_STORAGE_UNAVAILABLE`` problem before its partial exists;
* the in-flight ``.partial`` is removed on every failure path, not only success;
* a worker that cannot reserve the bounded intermediate footprint maps to the
  same code as a ``BatchFailure`` and leaves the previously published generation
  intact and readable;
* concurrent managed writers that already hold their per-batch mutex respect one
  shared budget with the strict batch -> volume order (no deadlock).

The free-space figure is faked through ``shutil.disk_usage`` on the guard module:
a real full disk is neither portable nor safe to arrange in a test lane. The
legacy route's own concurrency case lives in ``tests/test_upload_capacity.py`` and
uses the same primitive and order.
"""

from __future__ import annotations

import asyncio
import errno
from contextlib import asynccontextmanager, contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, text

from mkobi.db.models.ingestion_batch import IngestionBatch, IngestionBatchMember
from mkobi.models.enums import (
    ErrorCode,
    FileExtensionEnum,
    IngestionBatchStatus as State,
    IngestionCleanupStatus as Cleanup,
)
from mkobi.models.ingestion_batch import (
    BatchCreateRequest,
    BatchInput,
    RecoveryObservation,
)
from mkobi.services import ingestion_batch_service as service_module
from mkobi.utils import staging_capacity
from mkobi.utils.exceptions import AppException
from tests.dashboard_packages import test_batch_publication as publication

# Fixtures are shared with the managed API lane, so both live in one place.
from tests.dashboard_packages.test_batch_api import api_case  # noqa: F401
from tests.dashboard_packages.test_batch_preparation import input_bytes
from tests.dashboard_packages.test_batch_publication import (  # noqa: F401
    managed_case,
    package_env,
)
from tests.dashboard_packages.test_theiss_preprocessing import source_row

MIB = 1024 * 1024


def _patch_free_bytes(monkeypatch: pytest.MonkeyPatch, free: int) -> None:
    """Report a fixed free-byte figure for every volume probe."""
    monkeypatch.setattr(
        staging_capacity.shutil,
        "disk_usage",
        lambda _path: SimpleNamespace(total=free, used=0, free=free),
    )


def _patch_free_from_tree(
    monkeypatch: pytest.MonkeyPatch, root: Path, total: int
) -> None:
    """Simulate a volume whose free bytes shrink with the bytes staged under it."""

    def _disk_usage(_path: str | Path) -> SimpleNamespace:
        written = sum(
            candidate.stat().st_size
            for candidate in root.rglob("*")
            if candidate.is_file()
            and candidate.name
            not in (
                staging_capacity.VOLUME_LOCK_FILE_NAME,
                staging_capacity.STAGED_COUNTER_FILE_NAME,
            )
        )
        return SimpleNamespace(total=total, used=written, free=max(0, total - written))

    monkeypatch.setattr(staging_capacity.shutil, "disk_usage", _disk_usage)


def _member_partials(root: str | Path, batch_id: UUID) -> list[Path]:
    """Every retained in-flight member partial of one batch."""
    batch_root = Path(root) / "batches" / str(batch_id)
    return [
        candidate for candidate in batch_root.rglob("*.partial") if candidate.is_file()
    ]


def _one_member_request() -> BatchCreateRequest:
    return BatchCreateRequest(
        members=(BatchInput(filename="member.csv", extension=FileExtensionEnum.CSV),)
    )


async def _create_one(client, base) -> dict:
    created = await client.post(
        base + "/ingestion-batches",
        json={"members": [{"filename": "small.csv", "extension": "csv"}]},
    )
    assert created.status_code == 201, created.text
    return created.json()


async def _stored_compressed_bytes(maker, batch_id: UUID) -> list:
    async with maker() as db:
        return (
            await db.scalars(
                select(IngestionBatchMember.compressed_bytes).where(
                    IngestionBatchMember.batch_id == batch_id
                )
            )
        ).all()


class TestManagedMemberReserve:
    """A managed member cannot be accepted beyond the configured reserve."""

    async def test_member_above_the_reserve_is_refused_without_a_partial(
        self,
        api_case,  # noqa: F811 - imported fixture
        monkeypatch: pytest.MonkeyPatch,  # noqa: F811 - imported fixture
    ) -> None:
        client, base, case = api_case
        maker, _, _, config = case
        config.upload.data_volume_reserve_bytes = 8 * MIB
        _patch_free_bytes(monkeypatch, 1 * MIB)

        created = await _create_one(client, base)
        batch = base + "/ingestion-batches/" + created["id"]
        member = batch + "/members/" + created["members"][0]["id"]

        refused = await client.put(
            member,
            files={"file": ("small.csv", input_bytes([source_row()]), "text/csv")},
        )

        assert refused.status_code == 503, refused.text
        assert refused.headers["content-type"] == "application/problem+json"
        body = refused.json()
        assert body["code"] == ErrorCode.UPLOAD_STORAGE_UNAVAILABLE
        assert body["status"] == 503
        assert int(refused.headers["retry-after"]) >= 1

        status = (await client.get(batch)).json()
        assert status["uploaded_members"] == 0
        assert _member_partials(config.upload.temp_dir, UUID(created["id"])) == []
        assert await _stored_compressed_bytes(maker, UUID(created["id"])) == [None]

    async def test_active_reserve_still_admits_valid_managed_work(
        self,
        api_case,  # noqa: F811 - imported fixture
        monkeypatch: pytest.MonkeyPatch,  # noqa: F811 - imported fixture
    ) -> None:
        """An active reserve does not disturb a member that fits above it."""
        client, base, case = api_case
        _, _, _, config = case
        config.upload.data_volume_reserve_bytes = 1 * MIB
        _patch_free_bytes(monkeypatch, 64 * MIB)

        created = await _create_one(client, base)
        batch = base + "/ingestion-batches/" + created["id"]
        member = batch + "/members/" + created["members"][0]["id"]

        accepted = await client.put(
            member,
            files={"file": ("small.csv", input_bytes([source_row()]), "text/csv")},
        )

        assert accepted.status_code == 200, accepted.text
        assert accepted.json()["uploaded_members"] == 1
        assert _member_partials(config.upload.temp_dir, UUID(created["id"])) == []


class TestMemberPartialCleanup:
    """The in-flight partial is removed on every failure path, not only success."""

    async def test_failed_validation_removes_the_partial(
        self,
        api_case,  # noqa: F811 - imported fixture
        monkeypatch: pytest.MonkeyPatch,  # noqa: F811 - imported fixture
    ) -> None:
        client, base, case = api_case
        _, _, _, config = case
        _patch_free_bytes(monkeypatch, 64 * MIB)

        created = await _create_one(client, base)
        batch = base + "/ingestion-batches/" + created["id"]
        member = batch + "/members/" + created["members"][0]["id"]

        refused = await client.put(
            member, files={"file": ("empty.csv", b"", "text/csv")}
        )

        assert refused.status_code == 422, refused.text
        assert _member_partials(config.upload.temp_dir, UUID(created["id"])) == []
        assert (await client.get(batch)).json()["uploaded_members"] == 0

    async def test_publication_failure_removes_the_partial(
        self,
        api_case,  # noqa: F811 - imported fixture
        monkeypatch: pytest.MonkeyPatch,  # noqa: F811 - imported fixture
    ) -> None:
        client, base, case = api_case
        _, _, _, config = case
        _patch_free_bytes(monkeypatch, 64 * MIB)

        def _refuse_publication(*_args, **_kwargs) -> None:
            raise AppException(ErrorCode.PROCESSING_FAILED, detail="publication failed")

        monkeypatch.setattr(
            service_module.BatchStaging, "publish_partial", _refuse_publication
        )

        created = await _create_one(client, base)
        batch = base + "/ingestion-batches/" + created["id"]
        member = batch + "/members/" + created["members"][0]["id"]

        refused = await client.put(
            member,
            files={"file": ("small.csv", input_bytes([source_row()]), "text/csv")},
        )

        assert refused.status_code >= 400, refused.text
        assert _member_partials(config.upload.temp_dir, UUID(created["id"])) == []
        assert (await client.get(batch)).json()["uploaded_members"] == 0


class TestMemberBlockAdmission:
    """A block that cannot be admitted answers the one retryable capacity problem."""

    async def test_enospc_during_a_block_write_maps_to_the_capacity_problem(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _patch_free_bytes(monkeypatch, 10 * MIB)

        class _ExhaustedHandle:
            def write(self, _block: bytes) -> None:
                raise OSError(errno.ENOSPC, "No space left on device")

            def flush(self) -> None:  # pragma: no cover - never reached
                raise AssertionError("flush must not run after a failed write")

        with pytest.raises(AppException) as raised:
            await service_module._write_admitted_member_block(
                _ExhaustedHandle(), str(tmp_path), b"x" * 8, 0
            )

        assert raised.value.code is ErrorCode.UPLOAD_STORAGE_UNAVAILABLE
        assert raised.value.status_code == 503
        assert raised.value.headers is not None
        assert int(raised.value.headers["Retry-After"]) >= 1

    async def test_a_busy_volume_lock_maps_to_the_capacity_problem(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        @asynccontextmanager
        async def _busy(_root: Path, **_kwargs):
            raise staging_capacity.VolumeLockTimeout("held elsewhere")
            yield  # pragma: no cover - the acquisition never yields

        monkeypatch.setattr(staging_capacity, "async_volume_lock", _busy)

        class _UnusedHandle:  # pragma: no cover - never reached
            def write(self, _block: bytes) -> None:
                raise AssertionError("nothing may be written")

            def flush(self) -> None:
                raise AssertionError("nothing may be flushed")

        with pytest.raises(AppException) as raised:
            await service_module._write_admitted_member_block(
                _UnusedHandle(), str(tmp_path), b"x" * 8, 0
            )
        assert raised.value.code is ErrorCode.UPLOAD_STORAGE_UNAVAILABLE

        with pytest.raises(AppException) as preflight:
            await service_module._preflight_member_capacity(str(tmp_path), 8, 0)
        assert preflight.value.code is ErrorCode.UPLOAD_STORAGE_UNAVAILABLE

    def test_member_preflight_required_bytes_clamps_a_declared_size(self) -> None:
        required = service_module._member_upload_required_bytes

        assert required(None, 4096) == 4096
        assert required(1024, 4096) == 1024
        assert required(8192, 4096) == 4096
        assert required(0, 4096) == 0
        assert required(-1, 4096) == 4096


class TestWorkerIntermediateReserve:
    """A worker that cannot reserve intermediates keeps the published generation."""

    async def test_intermediate_refusal_maps_to_capacity_and_keeps_the_generation(
        self,
        managed_case,  # noqa: F811 - imported fixture
        monkeypatch: pytest.MonkeyPatch,  # noqa: F811 - imported fixture
    ) -> None:
        maker, _, _, config = managed_case
        first = await publication.run(
            managed_case, await publication.admit(managed_case, [[source_row()]])
        )
        assert first.status == State.COMPLETED, first

        before_rows, before_state, _ = await publication.snapshot(managed_case)
        assert before_rows

        # The second batch is admitted and uploaded while enforcement is still
        # disabled, so only the preparation preflight can refuse it.
        second = await publication.admit(managed_case, [[source_row(RtgPerSum="50")]])
        config.upload.data_volume_reserve_bytes = 8 * MIB
        _patch_free_bytes(monkeypatch, 1 * MIB)

        settled = await publication.run(managed_case, second)

        assert settled.status == State.FAILED, settled
        assert settled.result is None
        assert settled.error is not None
        assert settled.error.code is ErrorCode.UPLOAD_STORAGE_UNAVAILABLE

        after_rows, after_state, _ = await publication.snapshot(managed_case)
        assert after_rows == before_rows
        assert after_state == before_state

        async with maker() as db:
            member_statuses = (
                await db.scalars(
                    select(IngestionBatchMember.status).where(
                        IngestionBatchMember.batch_id == second.id
                    )
                )
            ).all()
        assert all(status != "completed" for status in member_statuses)


class TestConcurrentManagedWriters:
    """Two managed writers on one volume cannot over-commit the reserve."""

    async def test_concurrent_members_respect_the_shared_budget(
        self,
        managed_case,  # noqa: F811 - imported fixture
        monkeypatch: pytest.MonkeyPatch,  # noqa: F811 - imported fixture
    ) -> None:
        maker, service, activated, config = managed_case
        root = Path(config.upload.temp_dir)

        payload = input_bytes([source_row() for _ in range(120)])
        # Headroom admits exactly one member: one fits, two do not.
        reserve = len(payload)
        total = 2 * len(payload) + 1024
        config.upload.data_volume_reserve_bytes = reserve
        _patch_free_from_tree(monkeypatch, root, total)

        async def _create() -> UUID:
            async with maker() as db:
                status = await service.create(
                    activated.dashboard_id, _one_member_request(), db
                )
            return status.id, status.members[0].id

        first, second = await asyncio.gather(_create(), _create())

        async def _upload(batch_id: UUID, member_id: UUID):
            async def chunks():
                for offset in range(0, len(payload), 8192):
                    yield payload[offset : offset + 8192]

            async with maker() as db:
                return await service.upload_member(
                    activated.dashboard_id,
                    batch_id,
                    member_id,
                    chunks(),
                    "text/csv",
                    db,
                    declared_size=len(payload),
                )

        results = await asyncio.gather(
            _upload(*first), _upload(*second), return_exceptions=True
        )

        accepted = [
            result for result in results if not isinstance(result, BaseException)
        ]
        refused = [result for result in results if isinstance(result, BaseException)]
        assert len(accepted) == 1 and len(refused) == 1, results
        assert isinstance(refused[0], AppException)
        assert refused[0].code is ErrorCode.UPLOAD_STORAGE_UNAVAILABLE

        # The reserve survived: staged bytes never crossed the headroom.
        staged = sum(
            candidate.stat().st_size
            for candidate in root.rglob("*")
            if candidate.is_file()
            and candidate.name != staging_capacity.VOLUME_LOCK_FILE_NAME
        )
        assert staged <= total - reserve

        for batch_id, _ in (first, second):
            assert _member_partials(root, batch_id) == []


def _budget_settings(root: Path, *, budget: int, attempt_cap: int = 128):
    """A minimal settings shape for the budget-aware block writer."""
    return SimpleNamespace(
        upload=SimpleNamespace(
            data_volume_budget_bytes=budget,
            data_volume_reserve_bytes=0,
            temp_dir=str(root),
            max_file_size_mb=100,
        ),
        managed_batch=SimpleNamespace(
            max_attempts=3,
            max_intermediate_bytes=attempt_cap,
            max_members=64,
        ),
        logging=SimpleNamespace(log_file=None, file_retention_bytes=0),
        per_batch_ceiling_bytes=512,
    )


async def _zero_rows() -> int:
    return 0


class TestBudgetRefusal:
    """ART-354: the aggregate budget refuses with the one retryable problem."""

    async def test_member_above_the_budget_leaves_no_partial_row_or_member(
        self,
        api_case,  # noqa: F811 - imported fixture
        monkeypatch: pytest.MonkeyPatch,  # noqa: F811 - imported fixture
    ) -> None:
        client, base, case = api_case
        _, _, _, config = case
        config.upload.data_volume_budget_bytes = 1
        _patch_free_bytes(monkeypatch, 64 * MIB)
        before = staging_capacity.capacity_observation()

        created = await _create_one(client, base)
        batch = base + "/ingestion-batches/" + created["id"]
        member = batch + "/members/" + created["members"][0]["id"]

        refused = await client.put(
            member,
            files={"file": ("small.csv", input_bytes([source_row()]), "text/csv")},
        )

        assert refused.status_code == 503, refused.text
        assert refused.json()["code"] == ErrorCode.UPLOAD_STORAGE_UNAVAILABLE
        assert int(refused.headers["retry-after"]) >= 1
        assert (await client.get(batch)).json()["uploaded_members"] == 0
        assert _member_partials(config.upload.temp_dir, UUID(created["id"])) == []
        after = staging_capacity.capacity_observation()
        assert after.budget_refusal_count == before.budget_refusal_count + 1
        assert after.refusal_count == before.refusal_count

    async def test_a_busy_probe_lock_maps_to_the_retryable_refusal(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """R-1: the probe timeout is absorbed; the locked decision answers 503."""
        config = _budget_settings(tmp_path, budget=10 * MIB)

        @contextmanager
        def _busy_sync(*_args, **_kwargs):
            raise staging_capacity.VolumeLockTimeout("held elsewhere")
            yield  # pragma: no cover - the acquisition never yields

        @asynccontextmanager
        async def _busy_async(*_args, **_kwargs):
            raise staging_capacity.VolumeLockTimeout("held elsewhere")
            yield  # pragma: no cover - the acquisition never yields

        monkeypatch.setattr(staging_capacity, "volume_lock", _busy_sync)
        monkeypatch.setattr(staging_capacity, "async_volume_lock", _busy_async)

        class _UnusedHandle:  # pragma: no cover - never reached
            def write(self, _block: bytes) -> None:
                raise AssertionError("nothing may be written")

            def flush(self) -> None:
                raise AssertionError("nothing may be flushed")

        with pytest.raises(AppException) as raised:
            await service_module._write_admitted_member_block(
                _UnusedHandle(),
                str(tmp_path),
                b"x" * 8,
                0,
                config=config,
                count_rows=_zero_rows,
            )

        assert raised.value.code is ErrorCode.UPLOAD_STORAGE_UNAVAILABLE

    async def test_early_preflight_refuses_without_reclaim_or_decrement(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The unlocked early check is refuse-only: no delete, no decrement."""
        from mkobi.api.routes import upload as upload_route

        _patch_free_bytes(monkeypatch, 64 * MIB)
        config = _budget_settings(tmp_path, budget=1)

        def _must_not_reclaim(*_args, **_kwargs):
            raise AssertionError("the early preflight must not reclaim")

        def _must_not_decrement(*_args, **_kwargs):
            raise AssertionError("the early preflight must not decrement")

        monkeypatch.setattr(
            staging_capacity, "reclaim_eligible_bytes", _must_not_reclaim
        )
        monkeypatch.setattr(staging_capacity, "decrement_staged", _must_not_decrement)

        with pytest.raises(AppException) as raised:
            await upload_route._preflight_staging_capacity(
                tmp_path, 100, 0, config=config, count_rows=_zero_rows
            )

        assert raised.value.code is ErrorCode.UPLOAD_STORAGE_UNAVAILABLE

    async def test_a_second_block_refusal_leaves_no_partial_or_member(
        self,
        managed_case,  # noqa: F811 - imported fixture
        monkeypatch: pytest.MonkeyPatch,  # noqa: F811 - imported fixture
    ) -> None:
        """F-04(e/F5): a mid-stream budget refusal is end to end clean."""
        maker, service, activated, config = managed_case
        root = Path(config.upload.temp_dir)
        config.upload.data_volume_reserve_bytes = 0
        config.upload.data_volume_budget_bytes = MIB + 1
        _patch_free_bytes(monkeypatch, 1024 * MIB)

        payload = input_bytes([source_row() for _ in range(5000)])
        assert len(payload) > MIB

        async with maker() as db:
            status = await service.create(
                activated.dashboard_id, _one_member_request(), db
            )
        member_id = status.members[0].id

        async def chunks():
            for offset in range(0, len(payload), 8192):
                yield payload[offset : offset + 8192]

        with pytest.raises(AppException) as raised:
            async with maker() as db:
                await service.upload_member(
                    activated.dashboard_id,
                    status.id,
                    member_id,
                    chunks(),
                    "text/csv",
                    db,
                    # A small declared size passes the early preflight; the
                    # second real block is what the budget refuses.
                    declared_size=1,
                )

        assert raised.value.code is ErrorCode.UPLOAD_STORAGE_UNAVAILABLE
        assert _member_partials(root, status.id) == []
        async with maker() as db:
            stored = (
                await db.execute(
                    select(IngestionBatchMember.status).where(
                        IngestionBatchMember.batch_id == status.id
                    )
                )
            ).all()
        assert stored and all(row[0] != "completed" for row in stored)
        # The first block's charge is still on disk (charge-before-write).
        assert staging_capacity.read_staged_bytes(root) >= MIB

    async def test_block_refusal_has_already_charged_the_block(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The charge is on disk before the write, so a kill only over-counts."""
        _patch_free_bytes(monkeypatch, 64 * MIB)
        config = _budget_settings(tmp_path, budget=10 * MIB)

        class _FailingHandle:
            def write(self, _block: bytes) -> None:
                raise OSError(errno.ENOSPC, "No space left on device")

            def flush(self) -> None:  # pragma: no cover - never reached
                raise AssertionError("flush must not run after a failed write")

        with pytest.raises(AppException) as raised:
            await service_module._write_admitted_member_block(
                _FailingHandle(),
                str(tmp_path),
                b"x" * 8,
                0,
                config=config,
                count_rows=_zero_rows,
            )

        assert raised.value.code is ErrorCode.UPLOAD_STORAGE_UNAVAILABLE
        assert staging_capacity.read_staged_bytes(tmp_path) == 8


class TestConcurrentBudgetedWriters:
    """The invariant holds for two managed writers against one aggregate budget."""

    async def test_concurrent_members_respect_the_aggregate_budget(
        self,
        managed_case,  # noqa: F811 - imported fixture
        monkeypatch: pytest.MonkeyPatch,  # noqa: F811 - imported fixture
    ) -> None:
        maker, service, activated, config = managed_case
        root = Path(config.upload.temp_dir)

        payload = input_bytes([source_row() for _ in range(120)])
        config.upload.data_volume_reserve_bytes = 0
        config.upload.data_volume_budget_bytes = len(payload) + 1
        _patch_free_bytes(monkeypatch, 1024 * MIB)
        before = staging_capacity.capacity_observation()

        async def _create() -> tuple[UUID, UUID]:
            async with maker() as db:
                status = await service.create(
                    activated.dashboard_id, _one_member_request(), db
                )
            return status.id, status.members[0].id

        first, second = await asyncio.gather(_create(), _create())

        async def _upload(batch_id: UUID, member_id: UUID):
            async def chunks():
                for offset in range(0, len(payload), 8192):
                    yield payload[offset : offset + 8192]

            async with maker() as db:
                return await service.upload_member(
                    activated.dashboard_id,
                    batch_id,
                    member_id,
                    chunks(),
                    "text/csv",
                    db,
                    declared_size=len(payload),
                )

        results = await asyncio.gather(
            _upload(*first), _upload(*second), return_exceptions=True
        )
        accepted = [r for r in results if not isinstance(r, BaseException)]
        refused = [r for r in results if isinstance(r, BaseException)]
        assert len(accepted) == 1 and len(refused) == 1, results
        assert isinstance(refused[0], AppException)
        assert refused[0].code is ErrorCode.UPLOAD_STORAGE_UNAVAILABLE

        counter = staging_capacity.read_staged_bytes(root)
        # R is zero while both rows are still ADMITTING; L is zero (no file log).
        assert counter + 0 + 0 <= config.upload.data_volume_budget_bytes
        after = staging_capacity.capacity_observation()
        assert after.budget_refusal_count == before.budget_refusal_count + 1
        for batch_id, _ in (first, second):
            assert _member_partials(root, batch_id) == []


class TestWorkerAttemptCharge:
    """R2: every preparation attempt is charged its cap before settlement."""

    async def test_a_successful_attempt_charges_one_cap(
        self, managed_case  # noqa: F811 - imported fixture
    ) -> None:
        _, _, _, config = managed_case
        config.upload.data_volume_budget_bytes = 10 * 1024**3
        config.managed_batch.max_intermediate_bytes = 1024 * 1024
        root = Path(config.upload.temp_dir)

        batch = await publication.admit(managed_case, [[source_row()]])
        before = staging_capacity.read_staged_bytes(root)
        result = await publication.run(managed_case, batch)
        after = staging_capacity.read_staged_bytes(root)

        assert result.status == State.COMPLETED
        assert after - before == 1024 * 1024

    async def test_a_failed_attempt_is_charged_too(
        self, managed_case, monkeypatch: pytest.MonkeyPatch  # noqa: F811
    ) -> None:
        _, _, _, config = managed_case
        config.upload.data_volume_budget_bytes = 10 * 1024**3
        config.managed_batch.max_intermediate_bytes = 1024 * 1024
        root = Path(config.upload.temp_dir)
        batch = await publication.admit(managed_case, [[source_row()]])

        def _fail(*_args, **_kwargs):
            raise RuntimeError("synthetic preparation failure")

        monkeypatch.setattr(
            "mkobi.workers.ingestion_batch_worker.prepare_batch", _fail
        )
        before = staging_capacity.read_staged_bytes(root)
        result = await publication.run(managed_case, batch)
        after = staging_capacity.read_staged_bytes(root)

        assert result.status == State.FAILED
        assert after - before == 1024 * 1024

    async def test_three_attempt_charges_accumulate(
        self, managed_case  # noqa: F811 - imported fixture
    ) -> None:
        """Each attempt contributes its own cap; generations accumulate."""
        from mkobi.workers import ingestion_batch_worker as worker_module

        _, _, _, config = managed_case
        config.upload.data_volume_budget_bytes = 10 * 1024**3
        config.managed_batch.max_intermediate_bytes = 1024 * 1024
        root = Path(config.upload.temp_dir)
        before = staging_capacity.read_staged_bytes(root)

        for _ in range(3):
            await worker_module._charge_attempt(config, 1024 * 1024)

        assert (
            staging_capacity.read_staged_bytes(root) - before == 3 * 1024 * 1024
        )

    async def test_an_uncharged_attempt_converges_at_the_next_walk(
        self, managed_case, monkeypatch: pytest.MonkeyPatch  # noqa: F811
    ) -> None:
        """A killed attempt is bounded by C_attempt and closed by the walk."""
        from mkobi.workers import ingestion_batch_worker as worker_module

        _, _, _, config = managed_case
        config.upload.data_volume_budget_bytes = 10 * 1024**3
        config.managed_batch.max_intermediate_bytes = 1024 * 1024
        root = Path(config.upload.temp_dir)

        async def _skip(_config, _amount):
            return None

        monkeypatch.setattr(worker_module, "_charge_attempt", _skip)
        batch = await publication.admit(managed_case, [[source_row()]])
        result = await publication.run(managed_case, batch)
        assert result.status == State.COMPLETED

        usage = staging_capacity.staged_usage(
            root, entry_budget=100_000, seconds_budget=10
        )
        assert usage is not None
        transient = config.managed_batch.max_attempts * (
            config.managed_batch.max_intermediate_bytes
        )
        assert (
            usage.artefact_bytes
            <= config.upload.data_volume_budget_bytes + transient
        )

        published = staging_capacity.ensure_staged_baseline(
            root, config, entry_budget=100_000, seconds_budget=10
        )
        assert published == usage.artefact_bytes


def _plant_artefact(root: Path, size: int = 100) -> Path:
    original = root / "batches" / str(UUID(int=1)) / "originals"
    original.mkdir(parents=True)
    path = original / "a.csv"
    path.write_bytes(b"z" * size)
    return path


async def _commit_preparing_row(maker, dashboard_id, uploader_id) -> UUID:
    """Insert and commit one real PREPARING row so ``count_preparing`` sees it."""
    row_id = uuid4()
    now = datetime.now(UTC)
    async with maker() as db:
        db.add(
            IngestionBatch(
                id=row_id,
                dashboard_id=dashboard_id,
                uploader_id=uploader_id,
                context={},
                expected_members=1,
                status=State.PREPARING,
                created_at=now,
                updated_at=now,
                admission_deadline=now,
                expires_at=now + timedelta(hours=1),
                generation=1,
                job_id=f"capacity-test-{row_id}",
                attempts=1,
                incoming_dates=[],
                cleanup_status=Cleanup.PENDING,
            )
        )
        await db.commit()
    return row_id


class TestNonZeroReservationInvariant:
    """F-04(a): R and L are non-zero and the invariant holds at every decision."""

    async def test_committed_preparing_row_and_log_are_in_the_invariant(
        self, managed_case, monkeypatch: pytest.MonkeyPatch  # noqa: F811
    ) -> None:
        maker, service, activated, config = managed_case
        root = Path(config.upload.temp_dir)
        config.upload.data_volume_budget_bytes = 100 * MIB
        config.managed_batch.max_intermediate_bytes = MIB
        config.managed_batch.max_attempts = 3
        config.logging.log_file = str(root / "logs" / "app.log")
        _patch_free_bytes(monkeypatch, 1024 * MIB)
        preparing_id = await _commit_preparing_row(
            maker, activated.dashboard_id, service.guard.actor_user_id
        )
        decisions: list[tuple[int, int, int, int, int]] = []
        real_require = staging_capacity.require_capacity

        def recording(path, required, reserve=0, **kwargs):
            if kwargs.get("budget_bytes", 0) > 0:
                staged = kwargs.get("staged_bytes")
                if staged is None:
                    staged = staging_capacity.read_staged_bytes(path)
                decisions.append(
                    (
                        staged,
                        kwargs.get("reservation_bytes", 0),
                        kwargs.get("log_bytes", 0),
                        required,
                        kwargs["budget_bytes"],
                    )
                )
            return real_require(path, required, reserve, **kwargs)

        monkeypatch.setattr(staging_capacity, "require_capacity", recording)
        try:
            async with maker() as db:
                status = await service.create(
                    activated.dashboard_id, _one_member_request(), db
                )
            payload = input_bytes([source_row()])

            async def chunks():
                yield payload

            async with maker() as db:
                await service.upload_member(
                    activated.dashboard_id,
                    status.id,
                    status.members[0].id,
                    chunks(),
                    "text/csv",
                    db,
                    declared_size=len(payload),
                )
        finally:
            async with maker() as db:
                await db.execute(
                    text("DELETE FROM ingestion_batches WHERE id = :id"),
                    {"id": preparing_id},
                )
                await db.commit()

        assert decisions
        assert any(reservation == 3 * MIB for _, reservation, _, _, _ in decisions)
        assert all(log == 60 * MIB for _, _, log, _, _ in decisions)
        for staged, reservation, log, required, budget in decisions:
            assert staged + reservation + log + required <= budget

        usage = staging_capacity.staged_usage(
            root, entry_budget=100_000, seconds_budget=10
        )
        assert usage is not None
        assert usage.artefact_bytes <= config.upload.data_volume_budget_bytes


async def _run_attempt(case, batch_id: UUID, generation: int):
    from mkobi.workers.ingestion_batch_worker import run_ingestion_batch

    maker, _, _, config = case
    await run_ingestion_batch(
        batch_id, generation, maker=maker, config=config
    )
    return await publication.status_of(case, batch_id)


async def _generation(maker, batch_id: UUID) -> int:
    async with maker() as db:
        batch = await db.get(IngestionBatch, batch_id)
        assert batch is not None
        return batch.generation


async def _expire_and_redeliver(maker, config, batch_id: UUID) -> None:
    """Simulate a crash between attempts, then use the real redelivery CAS."""
    from mkobi.db.repositories.ingestion_batch_repo import IngestionBatchRepository

    repo = IngestionBatchRepository()
    past = datetime.now(UTC) - timedelta(hours=1)
    token = uuid4()
    async with maker() as db:
        await db.execute(
            text(
                "UPDATE ingestion_batches SET status = 'preparing', "
                "execution_token = :token, lease_deadline = :deadline, "
                "finished_at = NULL, error = NULL WHERE id = :id"
            ),
            {"token": token, "deadline": past, "id": batch_id},
        )
        await db.commit()
        batch = await db.get(IngestionBatch, batch_id)
        assert batch is not None
        observation = RecoveryObservation(
            batch_id=batch_id,
            generation=batch.generation,
            status=State.PREPARING,
            token=token,
            lease_deadline=past,
        )
        won = await repo.revoke_and_redeliver(
            observation, config.managed_batch, db
        )
        await db.commit()
        assert won


class TestRealRetryChargesEveryAttempt:
    """F-04(c): two failed attempts and one success charge three caps."""

    async def test_two_failures_and_a_success_charge_three_caps(
        self, managed_case, monkeypatch: pytest.MonkeyPatch  # noqa: F811
    ) -> None:
        from mkobi.workers import ingestion_batch_worker as worker_module

        maker, _, _, config = managed_case
        root = Path(config.upload.temp_dir)
        config.upload.data_volume_budget_bytes = 10 * 1024**3
        config.managed_batch.max_intermediate_bytes = MIB
        config.managed_batch.max_attempts = 3
        _patch_free_bytes(monkeypatch, 1024 * MIB)

        real_prepare = worker_module.prepare_batch
        calls = {"n": 0}

        def flaky(*args, **kwargs):
            calls["n"] += 1
            if calls["n"] <= 2:
                raise RuntimeError("synthetic attempt failure")
            return real_prepare(*args, **kwargs)

        monkeypatch.setattr(worker_module, "prepare_batch", flaky)
        batch = await publication.admit(managed_case, [[source_row()]])
        before = staging_capacity.read_staged_bytes(root)

        await _run_attempt(managed_case, batch.id, batch.generation)
        await _expire_and_redeliver(maker, config, batch.id)
        generation = await _generation(maker, batch.id)
        await _run_attempt(managed_case, batch.id, generation)
        await _expire_and_redeliver(maker, config, batch.id)
        generation = await _generation(maker, batch.id)
        result = await _run_attempt(managed_case, batch.id, generation)

        after = staging_capacity.read_staged_bytes(root)
        assert calls["n"] == 3
        assert result.status == State.COMPLETED
        assert after - before == 3 * MIB


class TestMissingCounterIsRebuilt:
    """§3(b): a decision with no usable counter runs one bounded walk first."""

    async def test_locked_block_writer_rebuilds_a_deleted_counter(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _patch_free_bytes(monkeypatch, 64 * MIB)
        config = _budget_settings(tmp_path, budget=10 * MIB)
        _plant_artefact(tmp_path, size=100)
        assert not staging_capacity.counter_is_usable(tmp_path)

        written = bytearray()

        class _Handle:
            def write(self, block: bytes) -> None:
                written.extend(block)

            def flush(self) -> None:
                pass

        await service_module._write_admitted_member_block(
            _Handle(),
            str(tmp_path),
            b"x" * 8,
            0,
            config=config,
            count_rows=_zero_rows,
        )

        assert staging_capacity.counter_is_usable(tmp_path)
        assert staging_capacity.read_staged_bytes(tmp_path) == 100 + 8
        assert bytes(written) == b"x" * 8

    async def test_worker_preflight_rebuilds_a_deleted_counter(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from mkobi.workers import ingestion_batch_worker as worker_module

        _patch_free_bytes(monkeypatch, 64 * MIB)
        config = _budget_settings(tmp_path, budget=10 * MIB)
        _plant_artefact(tmp_path, size=100)
        assert not staging_capacity.counter_is_usable(tmp_path)

        worker_module._preflight_intermediate_capacity(
            config, 8, reservation_bytes=0
        )

        assert staging_capacity.counter_is_usable(tmp_path)
        assert staging_capacity.read_staged_bytes(tmp_path) == 100
