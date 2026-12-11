"""Bound on concurrent multipart parser slots at admission (PA-ING-06, task 295).

FastAPI parses a form/multipart body inside the generated route handler, before
the endpoint and before any ``Depends`` resolves, so the bound cannot live in
the two handler bodies: it is carried by ``MultipartSpoolSlotRoute``
(``mkobi.api.multipart_spool_slots``), which takes a slot before the body is
read. These tests drive real admissions through both multipart routes and prove
the bound at ``MultiPartParser.parse`` itself -- the point where Starlette spools
an oversized part -- rather than at a handler entry.

Lane: container (``test-select``). The import graph reaches
``services/file_processing.py``, which needs ``libmagic``; the Windows host
cannot collect this module.
"""

from __future__ import annotations

import asyncio
import tempfile
from collections.abc import Callable, Coroutine, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient, Response
from starlette.datastructures import FormData
from starlette.formparsers import MultiPartParser

from mkobi.api.deps import (
    get_data_service,
    get_db_dependency,
    get_ingestion_batch_service,
    require_editor_role,
)
from mkobi.api.multipart_spool_slots import (
    STATE_ATTRIBUTE,
    MultipartSpoolSlotLimiter,
    MultipartSpoolSlotRoute,
)
from mkobi.api.routes import ingestion_batches, upload
from mkobi.config import get_config
from mkobi.models.data import UploadResponse
from mkobi.models.enums import (
    ErrorCode,
    IngestionBatchStatus,
    IngestionCleanupStatus,
    ProcessingStatus,
    UserRole,
)
from mkobi.models.ingestion_batch import BatchStatus
from mkobi.models.user import UserRead
from mkobi.utils import staging_capacity
from mkobi.utils.exceptions import AppException, add_exception_handlers

#: Slots this module configures. Two is the shipped default and the smallest
#: count that still distinguishes "one admission at a time" from the bound.
SLOTS = 2

#: Part size that exceeds Starlette's 1 MiB in-memory threshold, so every
#: admitted part really is spooled to a temporary file instead of being kept in
#: memory. A bound tested on in-memory parts would prove nothing about the spool.
SPOOL_LINE = b"x,y\n"
PAYLOAD = b"left,right\n" + SPOOL_LINE * ((1024 * 1024) // len(SPOOL_LINE) + 1)

#: The unpatched parser entry point. Captured at import, before any test patches
#: the class attribute, so the gate can always fall through to the real parser.
_ORIGINAL_PARSE = MultiPartParser.parse


class _ParserGate:
    """Parks every multipart parse so concurrent admissions are observable.

    A parked parse has already passed the route guard and holds its slot, which
    is exactly the state the bound is about. ``peak`` therefore measures the
    largest number of parsers that were inside the parser at the same time.
    """

    def __init__(self, slots: int) -> None:
        self._slots = slots
        self.release = asyncio.Event()
        self._full = asyncio.Event()
        self.entries = 0
        self.peak = 0
        self._inside = 0

    async def park(self) -> None:
        """Block inside the parser until the test releases the gate."""
        self._inside += 1
        self.entries += 1
        self.peak = max(self.peak, self._inside)
        if self._inside >= self._slots:
            self._full.set()
        try:
            await self.release.wait()
        finally:
            self._inside -= 1

    async def wait_until_full(self, timeout_seconds: float = 15.0) -> None:
        """Wait until ``slots`` parses are parked, failing fast otherwise."""
        await asyncio.wait_for(self._full.wait(), timeout=timeout_seconds)


@contextmanager
def _gated_parsers(gate: _ParserGate) -> Iterator[None]:
    """Route every multipart parse in this process through ``gate``."""

    async def parse(parser: MultiPartParser) -> FormData:
        await gate.park()
        return await _ORIGINAL_PARSE(parser)

    with patch.object(MultiPartParser, "parse", parse):
        yield


def _staged_files(root: Path) -> set[Path]:
    """Return every staged file below ``root``, excluding the volume lock.

    The legacy route's capacity guard creates its cross-process lock inside the
    configured staging root. That lock is a coordination file, not a staged
    upload, so it is excluded; every other file -- a leaked multipart partial
    included -- still counts.
    """
    return {
        path
        for path in root.rglob("*")
        if path.is_file() and path.name != staging_capacity.VOLUME_LOCK_FILE_NAME
    }


class _UploadService:
    """Stand-in for ``DataService`` on the legacy admission path."""

    async def process_upload(
        self,
        *,
        file_path: str,
        dashboard_id: UUID,
        user_id: UUID,
        filename: str,
        content_type: str | None,
        mode: Any,
        db: Any,
    ) -> UploadResponse:
        assert Path(file_path).is_file(), "the body must be staged before the handler"
        return UploadResponse(
            task_id=uuid4(),
            filename=filename,
            dashboard_id=dashboard_id,
            status=ProcessingStatus.UPLOADED,
            message="admitted",
            uploaded_at=datetime.now(UTC),
        )


class _MemberService:
    """Stand-in for ``IngestionBatchService`` on the managed admission path."""

    async def upload_member(
        self,
        dashboard_id: UUID,
        batch_id: UUID,
        member_id: UUID,
        chunks: Any,
        content_type: str | None,
        db: Any,
        *,
        declared_size: int | None = None,
    ) -> BatchStatus:
        return BatchStatus(
            id=batch_id,
            dashboard_id=dashboard_id,
            generation=1,
            status=IngestionBatchStatus.ADMITTING,
            members=(),
            uploaded_members=1,
            prepared_members=0,
            progress=0,
            cleanup_status=IngestionCleanupStatus.PENDING,
            server_time=datetime.now(UTC),
        )


class _AllowAllRateLimiter:
    """Replace the Redis-backed upload rate limiter with an admitting one."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        pass

    async def check_rate_limit(self, *args: Any, **kwargs: Any) -> tuple[bool, None]:
        return True, None


class Admission:
    """One multipart admission the slot bound must cover.

    Attributes:
        success_status: The status a fully admitted request answers.
    """

    def __init__(
        self,
        send: Callable[[AsyncClient, UUID, UUID, UUID], Coroutine[Any, Any, Response]],
        success_status: int,
    ) -> None:
        self._send = send
        self.success_status = success_status

    async def __call__(
        self, client: AsyncClient, dashboard_id: UUID, batch_id: UUID, member_id: UUID
    ) -> Response:
        return await self._send(client, dashboard_id, batch_id, member_id)


async def _legacy_admission(
    client: AsyncClient, dashboard_id: UUID, batch_id: UUID, member_id: UUID
) -> Response:
    return await client.post(
        f"/api/v1/upload/{dashboard_id}",
        files={"file": ("upload.csv", PAYLOAD, "text/csv")},
    )


async def _managed_admission(
    client: AsyncClient, dashboard_id: UUID, batch_id: UUID, member_id: UUID
) -> Response:
    return await client.put(
        "/api/v1/dashboards/"
        + str(dashboard_id)
        + f"/ingestion-batches/{batch_id}/members/{member_id}",
        files={"file": ("member.csv", PAYLOAD, "text/csv")},
    )


ADMISSIONS = [
    pytest.param(Admission(_legacy_admission, 201), id="legacy-upload"),
    pytest.param(Admission(_managed_admission, 200), id="managed-member"),
]


@pytest.fixture
def editor() -> UserRead:
    """The authenticated editor the legacy admission runs as."""
    return UserRead(
        id=uuid4(),
        email="slots-editor@example.com",
        role=UserRole.EDITOR,
        is_active=True,
        created_at=datetime.now(UTC),
    )


@pytest.fixture
def limiter() -> MultipartSpoolSlotLimiter:
    """The process-wide limiter this test installs on its application."""
    return MultipartSpoolSlotLimiter(slots=SLOTS)


@pytest.fixture
def staging_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Redirect the configured staging root at a test-owned tree.

    The route stages each in-flight upload under
    ``<UploadSettings.temp_dir>/users/<uuid>``. Redirecting the configured root
    -- rather than faking the imported helper -- keeps the real resolver in
    play and keeps the tree out of the host cache.

    What is redirected: ``mkobi.config.get_config`` (the resolver's lazy import
    target) and ``api.routes.upload.get_config`` (the route's capacity root and
    reserve). What is not: both services and the rate limiter are replaced by
    the ``application`` fixture, so the processing path is not exercised; the
    parser-slot installation and other infrastructure readers keep their own
    bindings and read the real settings.
    """
    from mkobi.config import get_config

    root = tmp_path / "staging"
    real_settings = get_config()
    settings = real_settings.model_copy(
        update={
            "upload": real_settings.upload.model_copy(update={"temp_dir": str(root)})
        }
    )
    for target in (
        "mkobi.config.get_config",
        "mkobi.api.routes.upload.get_config",
    ):
        monkeypatch.setattr(target, lambda: settings)
    return root


@pytest.fixture
def spool_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point Starlette's spooled temp files at a directory this test owns."""
    root = tmp_path / "spool"
    root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(tempfile, "tempdir", str(root))
    return root


@pytest.fixture
def application(
    editor: UserRead,
    limiter: MultipartSpoolSlotLimiter,
    staging_root: Path,
    spool_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[FastAPI]:
    """A real router table with both multipart admissions and no database.

    The two services and the Redis-backed upload rate limiter are replaced, and
    the database dependency yields a stand-in: these tests are about the parser
    slot bound, not about persistence.
    """
    application = FastAPI()
    add_exception_handlers(application)
    application.include_router(upload.router, prefix="/api/v1")
    application.include_router(ingestion_batches.router, prefix="/api/v1")
    setattr(application.state, STATE_ATTRIBUTE, limiter)

    async def _database() -> Any:
        yield object()

    application.dependency_overrides[get_db_dependency] = _database
    application.dependency_overrides[require_editor_role] = lambda: editor
    application.dependency_overrides[get_data_service] = _UploadService
    application.dependency_overrides[get_ingestion_batch_service] = _MemberService

    monkeypatch.setattr(
        "mkobi.api.routes.upload.AsyncRateLimiter", _AllowAllRateLimiter
    )
    yield application


def _client(application: FastAPI) -> AsyncClient:
    """Build a client that drives the application in-process."""
    return AsyncClient(transport=ASGITransport(app=application), base_url="http://test")


@pytest.mark.parametrize("admission", ADMISSIONS)
async def test_the_admission_beyond_the_slot_count_is_refused_before_the_parser(
    application: FastAPI,
    limiter: MultipartSpoolSlotLimiter,
    admission: Admission,
    staging_root: Path,
    spool_root: Path,
) -> None:
    """N concurrent admissions plus one are bounded at the parser, not the handler.

    With ``SLOTS`` admissions parked inside ``MultiPartParser.parse`` -- each
    holding a slot -- the next admission must be refused immediately, must never
    reach the parser, must leave no staged file behind, and must not consume a
    slot. Once the parked admissions complete, the slot they held is free again
    and a later admission is admitted.
    """
    ids = (uuid4(), uuid4(), uuid4())
    gate = _ParserGate(SLOTS)

    async with _client(application) as client:
        with _gated_parsers(gate):
            parked = [
                asyncio.create_task(admission(client, *ids)) for _ in range(SLOTS)
            ]
            await gate.wait_until_full()
            assert gate.peak == SLOTS

            staged_before = _staged_files(staging_root)
            try:
                refused = await asyncio.wait_for(admission(client, *ids), timeout=10)
            except TimeoutError:  # pragma: no cover - only without the bound
                pytest.fail(
                    "the admission beyond the slot count was parsed instead of "
                    "refused: the parser-slot bound is not enforced"
                )

            # The refusal is the published retryable capacity problem, rendered
            # by the central problem handler as RFC 9457.
            assert refused.status_code == 503
            assert refused.headers["content-type"].startswith(
                "application/problem+json"
            )
            problem = refused.json()
            assert problem["code"] == ErrorCode.UPLOAD_STORAGE_UNAVAILABLE.value
            assert problem["status"] == 503
            assert refused.headers["retry-after"] == "30"

            # The refusal happened before the body was read: it never entered the
            # parser, produced no spooled part and staged no file.
            assert gate.entries == SLOTS
            assert gate.peak == SLOTS
            assert _staged_files(staging_root) == staged_before
            assert list(spool_root.iterdir()) == []
            # A refused admission consumes no slot either.
            assert limiter.in_use == SLOTS

            gate.release.set()
            completed = await asyncio.gather(*parked)

        assert [response.status_code for response in completed] == [
            admission.success_status
        ] * SLOTS
        # The bounded peak never rose above the slot count, even once the gate
        # opened and the parked admissions finished.
        assert gate.peak == SLOTS

        # Every exit path returned its slot: the limiter is empty again.
        assert limiter.in_use == 0
        # A refusal leaves no staged file behind, and the finished admissions
        # cleaned up after themselves.
        assert _staged_files(staging_root) == set()
        assert list(spool_root.iterdir()) == []

        # A slot that was released is usable at once: no admission stays refused.
        later = await admission(client, *ids)
        assert later.status_code == admission.success_status
        assert limiter.in_use == 0


async def test_a_validation_refusal_returns_its_slot(
    application: FastAPI,
    limiter: MultipartSpoolSlotLimiter,
) -> None:
    """A refusal raised after the body parse still releases the held slot."""

    def _denied() -> UserRead:
        raise AppException(
            code=ErrorCode.INSUFFICIENT_PERMISSIONS,
            detail="Editor access required",
        )

    application.dependency_overrides[require_editor_role] = _denied
    async with _client(application) as client:
        response = await _legacy_admission(client, uuid4(), uuid4(), uuid4())

    assert response.status_code == 403
    assert limiter.in_use == 0


async def test_an_unhandled_failure_inside_the_handler_returns_its_slot(
    application: FastAPI,
    limiter: MultipartSpoolSlotLimiter,
) -> None:
    """An exception after the parse releases the slot through the same path."""

    class _FailingUploadService:
        async def process_upload(self, **kwargs: Any) -> UploadResponse:
            raise RuntimeError("processing exploded")

    application.dependency_overrides[get_data_service] = _FailingUploadService
    async with _client(application) as client:
        response = await _legacy_admission(client, uuid4(), uuid4(), uuid4())

    assert response.status_code == 500
    assert limiter.in_use == 0


def test_both_multipart_admissions_carry_the_guarded_route_class() -> None:
    """The bound is attached where the body is parsed, on both routes only."""
    guarded = {
        (route.path, tuple(sorted(route.methods or ())))
        for route in [*upload.router.routes, *ingestion_batches.router.routes]
        if isinstance(route, MultipartSpoolSlotRoute)
    }
    assert guarded == {
        ("/upload/{dashboard_id}", ("POST",)),
        (
            "/dashboards/{dashboard_id}/ingestion-batches/{batch_id}"
            "/members/{member_id}",
            ("PUT",),
        ),
    }


def test_create_app_installs_one_limiter_sized_from_the_setting() -> None:
    """The factory owns the process-wide limiter and sizes it from settings."""
    from mkobi.app import create_app

    application = create_app()

    limiter = getattr(application.state, STATE_ATTRIBUTE)
    assert isinstance(limiter, MultipartSpoolSlotLimiter)
    assert limiter.slots == get_config().upload.spool_parser_slots
    assert limiter.in_use == 0


def test_the_limiter_never_admits_more_than_its_slots() -> None:
    """A limiter refuses the extra acquisition and counts every release."""
    limiter = MultipartSpoolSlotLimiter(slots=SLOTS)

    taken = [limiter.try_acquire() for _ in range(SLOTS)]
    assert taken == [True] * SLOTS
    assert limiter.try_acquire() is False
    assert limiter.in_use == SLOTS

    limiter.release()
    assert limiter.try_acquire() is True
    assert limiter.in_use == SLOTS


def test_a_release_without_an_acquisition_fails_loudly() -> None:
    """A double release must not silently widen the bound."""
    limiter = MultipartSpoolSlotLimiter(slots=SLOTS)

    with pytest.raises(RuntimeError):
        limiter.release()
    with pytest.raises(ValueError):
        MultipartSpoolSlotLimiter(slots=0)


class TestMultipartSpoolSlotOccupancy:
    """The occupancy record the health surface publishes.

    The bound is covered above; these cases prove the operational record beside
    it: that saturation advances the cumulative refusal total, that the
    high-water mark is built from every acquisition and never exceeds the slot
    count, that the snapshot is the limiter's own state rather than a copy, and
    that a cancelled admission (a disconnected client) returns its slot like any
    other exit.
    """

    def test_the_snapshot_is_the_limiters_own_state(self) -> None:
        """The snapshot reports ``slots``/``in_use`` as the guard enforces them."""
        limiter = MultipartSpoolSlotLimiter(slots=SLOTS)

        empty = limiter.observation()
        assert (empty.slots, empty.in_use) == (SLOTS, 0)
        assert (empty.refusals, empty.peak_in_use) == (0, 0)
        assert empty.slots == limiter.slots

        assert [limiter.try_acquire() for _ in range(SLOTS)] == [True] * SLOTS
        held = limiter.observation()
        assert held.slots == limiter.slots == SLOTS
        assert held.in_use == limiter.in_use == SLOTS

        limiter.release()
        released = limiter.observation()
        assert released.in_use == limiter.in_use == SLOTS - 1
        # The high-water mark is what happened, not what is held right now.
        assert released.peak_in_use == SLOTS

    def test_saturation_records_the_peak_and_counts_every_refusal(self) -> None:
        """Every refused admission is counted; the peak stays at the bound."""
        limiter = MultipartSpoolSlotLimiter(slots=SLOTS)

        assert [limiter.try_acquire() for _ in range(SLOTS)] == [True] * SLOTS
        assert [limiter.try_acquire() for _ in range(3)] == [False] * 3
        observation = limiter.observation()
        assert observation.refusals == 3
        assert observation.peak_in_use == SLOTS
        assert observation.peak_in_use <= observation.slots

        # A released slot admits again without moving the peak or the refusals.
        limiter.release()
        assert limiter.try_acquire() is True
        observation = limiter.observation()
        assert observation.in_use == SLOTS
        assert observation.peak_in_use == SLOTS
        assert observation.refusals == 3

    @pytest.mark.parametrize("admission", ADMISSIONS)
    async def test_concurrent_admissions_report_a_bounded_peak(
        self,
        application: FastAPI,
        limiter: MultipartSpoolSlotLimiter,
        admission: Admission,
        staging_root: Path,
        spool_root: Path,
    ) -> None:
        """The published peak is the observed saturation, never above the bound."""
        ids = (uuid4(), uuid4(), uuid4())
        gate = _ParserGate(SLOTS)

        async with _client(application) as client:
            with _gated_parsers(gate):
                parked = [
                    asyncio.create_task(admission(client, *ids)) for _ in range(SLOTS)
                ]
                await gate.wait_until_full()

                # Saturated: the snapshot the health surface would publish shows
                # exactly the state the guard enforces, with a bounded peak.
                saturated = limiter.observation()
                assert saturated.in_use == limiter.in_use == SLOTS
                assert saturated.peak_in_use == SLOTS
                assert saturated.peak_in_use <= saturated.slots
                assert saturated.slots == limiter.slots

                refused = await admission(client, *ids)
                assert refused.status_code == 503
                assert limiter.observation().refusals == 1
                # The refused admission consumed no slot and moved no peak.
                assert limiter.in_use == SLOTS
                assert limiter.peak_in_use == SLOTS

                gate.release.set()
                completed = await asyncio.gather(*parked)

        assert [response.status_code for response in completed] == [
            admission.success_status
        ] * SLOTS
        observation = limiter.observation()
        assert observation.in_use == 0
        # Whole-run high-water mark: every acquisition was folded in, and the
        # bound held even once the gate opened.
        assert observation.peak_in_use == SLOTS
        assert observation.peak_in_use <= observation.slots
        assert observation.refusals == 1

    @pytest.mark.parametrize("admission", ADMISSIONS)
    async def test_a_cancelled_admission_returns_its_slot(
        self,
        application: FastAPI,
        limiter: MultipartSpoolSlotLimiter,
        admission: Admission,
        staging_root: Path,
        spool_root: Path,
    ) -> None:
        """A client disconnect cancels the handler; its slot returns at once."""
        ids = (uuid4(), uuid4(), uuid4())
        gate = _ParserGate(1)

        async with _client(application) as client:
            with _gated_parsers(gate):
                in_flight = asyncio.create_task(admission(client, *ids))
                await gate.wait_until_full()
                assert limiter.in_use == 1

                in_flight.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await in_flight

            # The cancellation unwound the guard's ``finally``: the slot is back
            # and the peak still records that the admission happened.
            assert limiter.in_use == 0
            observation = limiter.observation()
            assert observation.peak_in_use == 1
            assert observation.peak_in_use <= observation.slots

            # The released slot is usable at once: the cancellation neither
            # leaks a slot nor poisons the next admission.
            later = await admission(client, *ids)
            assert later.status_code == admission.success_status
            assert limiter.in_use == 0
