"""Storage-capacity admission on the legacy upload path (ART-204).

The legacy route streams into the configured staging root. Per-file and rate
limits bound one request but say nothing about the shared filesystem, so these
cases pin the staged admission contract end to end:

* a declared size the volume cannot hold is refused before the staging partial
  exists, with the retryable ``UPLOAD_STORAGE_UNAVAILABLE`` problem;
* an unknown-length stream is preflighted with the per-file ceiling, so it can
  never consume the reserve;
* a volume that fills between checks refuses the block that would cross the
  reserve, and ``ENOSPC`` observed while writing maps to the same problem;
* the refusal leaves no partial and no accepted row, and a retry after space is
  freed needs no manual repair.

The free-space figure is faked through ``shutil.disk_usage`` on the guard module:
a real full disk is neither portable nor safe to arrange in a test lane.
"""

from __future__ import annotations

import asyncio
import errno
from collections.abc import Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi import status
from httpx import AsyncClient
from sqlalchemy import select
from starlette import formparsers
from starlette.datastructures import UploadFile as StarletteUploadFile

from mkobi.api.routes import upload as upload_route
from mkobi.db.models.dashboard import Dashboard
from mkobi.db.models.processing_logs import ProcessingLog
from mkobi.db.repositories.access_repo import AccessRepository
from mkobi.db.repositories.dashboard_repo import DashboardRepository
from mkobi.models.enums import DashboardPermission, ErrorCode, ProcessingStatus
from mkobi.utils import staging_capacity
from mkobi.utils.exceptions import AppException
from tests.template_release_support import THEISS_RELEASE_ID

MIB = 1024 * 1024

# Ceiling the mocked route config advertises. It is deliberately far above every
# body these cases upload, so the per-file limit never explains a refusal.
MOCK_MAX_FILE_SIZE = 5 * MIB


@pytest.fixture
def capacity_tree(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Route every staging path at one test-owned tree and return its root.

    The root stands in for ``UPLOAD__TEMP_DIR``: it is both the configured
    staging volume the guard is keyed by and the parent of the per-user tree the
    uploaded artefacts are written into. The configured root is redirected (not
    the imported helper) so the real resolver creates ``<root>/users/<uuid>``.

    What is redirected here: ``mkobi.config.get_config`` (the residence
    resolver's lazy import target). What is not: the route's own import-time
    binding. Every route-level case also requests ``route_config``, which points
    ``api.routes.upload.get_config`` at the same root -- and
    ``test_the_preflight_measures_the_configured_staging_root`` proves the
    capacity preflight receives this root rather than the real settings.
    """
    from mkobi.config import get_config

    root = tmp_path / "staging"
    real_settings = get_config()
    settings = real_settings.model_copy(
        update={
            "upload": real_settings.upload.model_copy(update={"temp_dir": str(root)})
        }
    )
    monkeypatch.setattr("mkobi.config.get_config", lambda: settings)
    return root


@pytest.fixture
def route_config(
    capacity_tree: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[SimpleNamespace]:
    """Point the route's config at the test staging root.

    A case may set ``config.upload.data_volume_reserve_bytes``; the route reads the field
    per request, so the value it holds is the reserve the next upload sees.
    """
    config = SimpleNamespace(
        max_file_size=MOCK_MAX_FILE_SIZE,
        upload=SimpleNamespace(
            max_file_size_mb=MOCK_MAX_FILE_SIZE // MIB,
            data_volume_reserve_bytes=0,
        ),
        upload_temp_dir=str(capacity_tree),
        rate_limiter_fail_closed=False,
    )
    monkeypatch.setattr(upload_route, "get_config", lambda: config)
    yield config


@pytest.fixture
async def dashboard(async_db_session) -> Dashboard:
    """A dashboard the accepted row can reference."""
    dashboard = await DashboardRepository().create(
        db=async_db_session,
        name=f"upload_capacity_{uuid4().hex[:8]}",
        description="Dashboard for upload capacity tests",
        template_release_id=THEISS_RELEASE_ID,
    )
    await async_db_session.commit()
    return dashboard


@pytest.fixture
async def editor(test_user: dict, dashboard, async_db_session) -> None:
    """Grant the authenticated test user edit access to the dashboard."""
    await AccessRepository().grant_access(
        db=async_db_session,
        user_id=test_user["id"],
        dashboard_id=dashboard.id,
        permission=DashboardPermission.EDIT,
    )
    await async_db_session.commit()


def _patch_free_bytes(monkeypatch: pytest.MonkeyPatch, free: int) -> None:
    """Report a fixed free-byte figure for every volume probe."""
    monkeypatch.setattr(
        staging_capacity.shutil,
        "disk_usage",
        lambda _path: SimpleNamespace(total=free, used=0, free=free),
    )


def _patch_free_sequence(monkeypatch: pytest.MonkeyPatch, free: list[int]) -> None:
    """Report the given figures in order, holding the last one afterwards."""
    remaining = list(free)

    def _disk_usage(_path: str | Path) -> SimpleNamespace:
        observed = remaining.pop(0) if len(remaining) > 1 else remaining[0]
        return SimpleNamespace(total=observed, used=0, free=observed)

    monkeypatch.setattr(staging_capacity.shutil, "disk_usage", _disk_usage)


def _patch_free_from_tree(
    monkeypatch: pytest.MonkeyPatch, root: Path, total: int
) -> None:
    """Simulate a volume whose free bytes shrink with the bytes on disk.

    The figure is the simulated capacity minus every byte currently staged under
    ``root``, so a write in one request is what a later probe observes -- which
    is exactly the accounting the cross-process lock exists to serialize.
    """

    def _disk_usage(_path: str | Path) -> SimpleNamespace:
        written = sum(
            candidate.stat().st_size
            for candidate in root.rglob("*")
            if candidate.is_file()
            and candidate.name != staging_capacity.VOLUME_LOCK_FILE_NAME
        )
        return SimpleNamespace(total=total, used=written, free=max(0, total - written))

    monkeypatch.setattr(staging_capacity.shutil, "disk_usage", _disk_usage)


async def _post_upload(
    client: AsyncClient,
    dashboard_id: UUID,
    content: bytes,
    *,
    filename: str = "capacity.csv",
):
    """Upload ``content`` through the legacy route."""
    return await client.post(
        f"/upload/{dashboard_id}",
        files={"file": (filename, content, "text/csv")},
    )


async def _dashboard_rows(session_maker, dashboard_id: UUID) -> list[ProcessingLog]:
    """Read this dashboard's processing rows from an independent connection."""
    async with session_maker() as independent:
        result = await independent.execute(
            select(ProcessingLog).where(ProcessingLog.dashboard_id == dashboard_id)
        )
        return list(result.scalars().all())


def _staged_partials(root: Path) -> list[Path]:
    """Every in-flight upload file the route would have left behind."""
    return [
        candidate for candidate in root.rglob("upload_*.csv*") if candidate.is_file()
    ]


class TestPreflightMeasuresTheConfiguredRoot:
    """The capacity guard is keyed by the fixture root, not the real settings."""

    async def test_the_preflight_measures_the_configured_staging_root(
        self,
        authenticated_client: AsyncClient,
        dashboard,
        editor,
        capacity_tree: Path,
        route_config: SimpleNamespace,
        valid_csv_content: bytes,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        preflighted: list[Path] = []
        real_preflight = upload_route._preflight_staging_capacity

        async def _recording_preflight(
            staging_root: Path, required_bytes: int, reserve_bytes: int, **kwargs
        ) -> None:
            preflighted.append(staging_root)
            await real_preflight(staging_root, required_bytes, reserve_bytes, **kwargs)

        monkeypatch.setattr(
            upload_route, "_preflight_staging_capacity", _recording_preflight
        )
        _patch_free_bytes(monkeypatch, 64 * MIB)

        response = await _post_upload(
            authenticated_client, dashboard.id, valid_csv_content
        )

        # The request ran past the preflight, so the recorded root is the one the
        # guard actually measured -- and it is this fixture's root.
        assert response.status_code == status.HTTP_201_CREATED
        assert preflighted == [capacity_tree]


class TestDeclaredSizeIsPreflighted:
    """A known declared size is refused before the staging partial exists."""

    async def test_upload_refused_when_free_space_cannot_hold_the_declared_size(
        self,
        authenticated_client: AsyncClient,
        async_db_session,
        async_session_maker,
        test_user: dict,
        dashboard,
        editor,
        capacity_tree: Path,
        route_config: SimpleNamespace,
        valid_csv_content: bytes,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _patch_free_bytes(monkeypatch, 256)

        response = await _post_upload(
            authenticated_client, dashboard.id, valid_csv_content
        )

        assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        body = response.json()
        assert body["code"] == ErrorCode.UPLOAD_STORAGE_UNAVAILABLE.value
        assert body["status"] == status.HTTP_503_SERVICE_UNAVAILABLE
        assert "retry-after" in response.headers
        assert int(response.headers["retry-after"]) >= 1
        # Nothing was created and nothing was accepted.
        assert _staged_partials(capacity_tree) == []
        assert await _dashboard_rows(async_session_maker, dashboard.id) == []

    async def test_upload_refused_when_the_reserve_is_the_missing_bytes(
        self,
        authenticated_client: AsyncClient,
        async_db_session,
        async_session_maker,
        test_user: dict,
        dashboard,
        editor,
        capacity_tree: Path,
        route_config: SimpleNamespace,
        valid_csv_content: bytes,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The reserve is additive: raw free space alone does not admit an upload."""
        route_config.upload.data_volume_reserve_bytes = 8 * MIB
        _patch_free_bytes(monkeypatch, 4 * MIB)

        response = await _post_upload(
            authenticated_client, dashboard.id, valid_csv_content
        )

        assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        assert response.json()["code"] == ErrorCode.UPLOAD_STORAGE_UNAVAILABLE.value
        assert _staged_partials(capacity_tree) == []
        assert await _dashboard_rows(async_session_maker, dashboard.id) == []


class TestStreamedUploadIsBounded:
    """An unknown-length stream cannot consume the reserve."""

    async def test_unknown_length_is_preflighted_with_the_per_file_ceiling(
        self,
        authenticated_client: AsyncClient,
        async_db_session,
        async_session_maker,
        test_user: dict,
        dashboard,
        editor,
        capacity_tree: Path,
        route_config: SimpleNamespace,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A part without a declared length reserves the ceiling, not its bytes."""

        class _UnknownLengthUploadFile(StarletteUploadFile):
            """The shape a chunked part has: no declared size at all."""

            def __init__(self, *args, **kwargs) -> None:
                kwargs["size"] = None
                super().__init__(*args, **kwargs)

        monkeypatch.setattr(formparsers, "UploadFile", _UnknownLengthUploadFile)
        _patch_free_bytes(monkeypatch, 1 * MIB)

        boundary = "----capacity"
        payload = b"category,sales\nA,1\n"
        body = (
            (
                f"--{boundary}\r\n"
                'Content-Disposition: form-data; name="file"; filename="stream.csv"\r\n'
                "Content-Type: text/csv\r\n\r\n"
            ).encode()
            + payload
            + f"\r\n--{boundary}--\r\n".encode()
        )

        response = await authenticated_client.post(
            f"/upload/{dashboard.id}",
            content=body,
            headers={
                "Content-Type": f"multipart/form-data; boundary={boundary}",
            },
        )

        # The body is far smaller than the free space, so only the ceiling
        # fallback (MOCK_MAX_FILE_SIZE > free) can explain the refusal.
        assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        assert response.json()["code"] == ErrorCode.UPLOAD_STORAGE_UNAVAILABLE.value
        assert _staged_partials(capacity_tree) == []
        assert await _dashboard_rows(async_session_maker, dashboard.id) == []

    async def test_stream_is_refused_when_the_volume_fills_mid_write(
        self,
        authenticated_client: AsyncClient,
        async_db_session,
        async_session_maker,
        test_user: dict,
        dashboard,
        editor,
        capacity_tree: Path,
        route_config: SimpleNamespace,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        # Preflight and the first 1 MiB block fit; the tail block does not.
        _patch_free_sequence(monkeypatch, [10 * MIB, 10 * MIB, 0])
        content = b"category,sales\n" + b"A,1\n" * 400_000
        assert MIB < len(content) < 2 * MIB

        response = await _post_upload(authenticated_client, dashboard.id, content)

        assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        assert response.json()["code"] == ErrorCode.UPLOAD_STORAGE_UNAVAILABLE.value
        assert "retry-after" in response.headers
        assert _staged_partials(capacity_tree) == []
        assert await _dashboard_rows(async_session_maker, dashboard.id) == []


class TestFilesystemExhaustionIsMapped:
    """``ENOSPC`` and a busy lock answer the same retryable capacity problem."""

    async def test_enospc_during_a_block_write_maps_to_the_capacity_problem(
        self, capacity_tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _patch_free_bytes(monkeypatch, 10 * MIB)

        class _ExhaustedHandle:
            async def write(self, _block: bytes) -> None:
                raise OSError(errno.ENOSPC, "No space left on device")

            async def flush(self) -> None:  # pragma: no cover - never reached
                raise AssertionError("flush must not run after a failed write")

        with pytest.raises(AppException) as raised:
            await upload_route._write_admitted_block(
                _ExhaustedHandle(), capacity_tree, b"x" * 8, 0
            )

        assert raised.value.code is ErrorCode.UPLOAD_STORAGE_UNAVAILABLE
        assert raised.value.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        assert raised.value.headers is not None
        assert int(raised.value.headers["Retry-After"]) >= 1

    async def test_a_different_oserror_is_not_reclassified(
        self, capacity_tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _patch_free_bytes(monkeypatch, 10 * MIB)

        class _BrokenHandle:
            async def write(self, _block: bytes) -> None:
                raise OSError(errno.EIO, "Input/output error")

        with pytest.raises(OSError) as raised:
            await upload_route._write_admitted_block(
                _BrokenHandle(), capacity_tree, b"x" * 8, 0
            )

        assert raised.value.errno == errno.EIO

    async def test_a_busy_volume_lock_maps_to_the_capacity_problem(
        self, capacity_tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        @asynccontextmanager
        async def _busy(_root: Path, **_kwargs):
            raise staging_capacity.VolumeLockTimeout("held elsewhere")
            yield  # pragma: no cover - the acquisition never yields

        monkeypatch.setattr(staging_capacity, "async_volume_lock", _busy)

        class _UnusedHandle:  # pragma: no cover - never reached
            async def write(self, _block: bytes) -> None:
                raise AssertionError("nothing may be written")

        with pytest.raises(AppException) as raised:
            await upload_route._write_admitted_block(
                _UnusedHandle(), capacity_tree, b"x" * 8, 0
            )

        assert raised.value.code is ErrorCode.UPLOAD_STORAGE_UNAVAILABLE


class TestPrimitiveChargeOrder:
    """R1: the block is charged before it is written, in the same lock."""

    async def test_the_block_is_charged_before_the_write(
        self, capacity_tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _patch_free_bytes(monkeypatch, 64 * MIB)
        config = SimpleNamespace(
            upload=SimpleNamespace(
                data_volume_budget_bytes=10 * MIB,
                data_volume_reserve_bytes=0,
                temp_dir=str(capacity_tree),
                max_file_size_mb=100,
            ),
            managed_batch=SimpleNamespace(
                max_attempts=3,
                max_intermediate_bytes=128,
                max_members=64,
            ),
            logging=SimpleNamespace(log_file=None, file_retention_bytes=0),
            per_batch_ceiling_bytes=512,
        )
        observed: list[int] = []

        class _Handle:
            async def write(self, block: bytes) -> None:
                observed.append(staging_capacity.read_staged_bytes(capacity_tree))

            async def flush(self) -> None:
                pass

        async def _zero_rows() -> int:
            return 0

        await upload_route._write_admitted_block(
            _Handle(),
            capacity_tree,
            b"x" * 8,
            0,
            config=config,
            count_rows=_zero_rows,
        )

        assert observed == [8]

    async def test_a_block_over_the_remaining_budget_is_refused(
        self, capacity_tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The legacy block refusal writes nothing and keeps the prior charge."""
        _patch_free_bytes(monkeypatch, 64 * MIB)
        config = SimpleNamespace(
            upload=SimpleNamespace(
                data_volume_budget_bytes=100,
                data_volume_reserve_bytes=0,
                temp_dir=str(capacity_tree),
                max_file_size_mb=100,
            ),
            managed_batch=SimpleNamespace(
                max_attempts=3,
                max_intermediate_bytes=128,
                max_members=64,
            ),
            logging=SimpleNamespace(log_file=None, file_retention_bytes=0),
            per_batch_ceiling_bytes=512,
        )
        staging_capacity.rewrite_staged_bytes(capacity_tree, 99)
        written: list[bytes] = []

        class _Handle:
            async def write(self, block: bytes) -> None:
                written.append(block)

            async def flush(self) -> None:
                pass

        async def _zero_rows() -> int:
            return 0

        with pytest.raises(AppException):
            await upload_route._write_admitted_block(
                _Handle(),
                capacity_tree,
                b"xx",
                0,
                config=config,
                count_rows=_zero_rows,
            )

        assert written == []
        assert staging_capacity.read_staged_bytes(capacity_tree) == 99


class TestRecoveryAndValidWork:
    """A refusal is temporary: freed space and valid work both succeed."""

    async def test_a_retry_succeeds_once_space_is_freed(
        self,
        authenticated_client: AsyncClient,
        async_db_session,
        async_session_maker,
        test_user: dict,
        dashboard,
        editor,
        capacity_tree: Path,
        route_config: SimpleNamespace,
        valid_csv_content: bytes,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        state = {"free": 256}
        monkeypatch.setattr(
            staging_capacity.shutil,
            "disk_usage",
            lambda _path: SimpleNamespace(total=64 * MIB, used=0, free=state["free"]),
        )

        refused = await _post_upload(
            authenticated_client, dashboard.id, valid_csv_content
        )
        assert refused.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        assert await _dashboard_rows(async_session_maker, dashboard.id) == []
        assert _staged_partials(capacity_tree) == []

        state["free"] = 64 * MIB
        accepted = await _post_upload(
            authenticated_client, dashboard.id, valid_csv_content
        )

        assert accepted.status_code == status.HTTP_201_CREATED
        rows = await _dashboard_rows(async_session_maker, dashboard.id)
        assert [row.status for row in rows] == [ProcessingStatus.QUEUED]
        assert _staged_partials(capacity_tree) == []

    async def test_upload_within_the_existing_quotas_still_succeeds(
        self,
        authenticated_client: AsyncClient,
        async_db_session,
        async_session_maker,
        test_user: dict,
        dashboard,
        editor,
        capacity_tree: Path,
        route_config: SimpleNamespace,
        valid_csv_content: bytes,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """An active reserve does not disturb an upload that fits above it."""
        route_config.upload.data_volume_reserve_bytes = 1 * MIB
        _patch_free_bytes(monkeypatch, 64 * MIB)

        response = await _post_upload(
            authenticated_client, dashboard.id, valid_csv_content
        )

        assert response.status_code == status.HTTP_201_CREATED
        rows = await _dashboard_rows(async_session_maker, dashboard.id)
        assert [row.status for row in rows] == [ProcessingStatus.QUEUED]
        assert _staged_partials(capacity_tree) == []


class TestConcurrentWriters:
    """Two uploads on one volume cannot over-commit the reserve."""

    async def test_concurrent_uploads_respect_the_budget(
        self,
        authenticated_client: AsyncClient,
        async_db_session,
        async_session_maker,
        test_user: dict,
        dashboard,
        editor,
        capacity_tree: Path,
        route_config: SimpleNamespace,
        monkeypatch: pytest.MonkeyPatch,
        valid_csv_content: bytes,
    ) -> None:
        # The harness hands every request the same database session, so the
        # authentication gate cannot run twice concurrently. The user is
        # resolved once here; the requests below contend on the staging volume,
        # which is what this case is about.
        from datetime import UTC, datetime

        from mkobi.api.deps import get_current_user_dependency
        from mkobi.main import app
        from mkobi.models.user import UserRead

        resolved_user = UserRead(
            id=test_user["id"],
            email=test_user["email"],
            role=test_user["role"],
            is_active=True,
            created_at=datetime.now(UTC),
        )

        async def _current_user() -> UserRead:
            return resolved_user

        app.dependency_overrides[get_current_user_dependency] = _current_user

        total = 2 * MIB
        reserve = 1 * MIB
        route_config.upload.data_volume_reserve_bytes = reserve
        _patch_free_from_tree(monkeypatch, capacity_tree, total)

        # One 512 KiB+ body fits the 1 MiB headroom; two cannot both fit it.
        content = valid_csv_content + b"B,North,1,2,2023-01-01,3\n" * 22_000
        assert 512 * 1024 < len(content) < MIB

        first, second = await asyncio.gather(
            _post_upload(authenticated_client, dashboard.id, content),
            _post_upload(authenticated_client, dashboard.id, content),
        )

        statuses = sorted([first.status_code, second.status_code])
        assert statuses == [
            status.HTTP_201_CREATED,
            status.HTTP_503_SERVICE_UNAVAILABLE,
        ]
        refused = (
            first
            if first.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
            else second
        )
        assert refused.json()["code"] == ErrorCode.UPLOAD_STORAGE_UNAVAILABLE.value

        # The reserve survived: the staged bytes never crossed the headroom.
        staged_bytes = sum(
            candidate.stat().st_size
            for candidate in capacity_tree.rglob("*")
            if candidate.is_file()
            and candidate.name != staging_capacity.VOLUME_LOCK_FILE_NAME
        )
        assert staged_bytes <= total - reserve

        rows = await _dashboard_rows(async_session_maker, dashboard.id)
        assert [row.status for row in rows] == [ProcessingStatus.QUEUED]
        assert _staged_partials(capacity_tree) == []
