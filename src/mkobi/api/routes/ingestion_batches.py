"""Dashboard-scoped managed ingestion; filenames never locate server artifacts."""

from collections.abc import AsyncIterator, Callable, Coroutine
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, File, Request, Response, UploadFile
from fastapi.routing import APIRoute
from sqlalchemy.ext.asyncio import AsyncSession

from mkobi.api.deps import (
    get_db_dependency,
    get_ingestion_batch_service,
    require_dashboard_write_access,
)
from mkobi.api.multipart_spool_slots import MultipartSpoolSlotRoute
from mkobi.api.schemas.responses import (
    error_503_queue_unavailable,
    error_503_storage_unavailable,
)
from mkobi.config import get_config
from mkobi.models.enums import ErrorCode
from mkobi.models.ingestion_admission_limits import admission_json_budget
from mkobi.models.ingestion_batch import (
    BatchCapabilities,
    BatchClearResult,
    BatchCreateRequest,
    BatchLoadRequest,
    BatchStatus,
)
from mkobi.models.user import UserRead
from mkobi.services.ingestion_batch_service import IngestionBatchService
from mkobi.utils.exceptions import AppException

router = APIRouter(
    prefix="/dashboards/{dashboard_id}", tags=["ingestion-batches", "dashboards"]
)

# One refusal sentence for the whole guard. It names neither the byte budget nor
# the configured member count: the guard runs before authorization, so a caller
# who has not been admitted to the dashboard must not read the policy off a
# refusal.
ADMISSION_TOO_LARGE_DETAIL = "Batch admission request exceeds the accepted size"


def _too_large() -> AppException:
    """Return the shared RFC 9457 413 raised by the admission receive guard."""
    return AppException(
        code=ErrorCode.FILE_TOO_LARGE, detail=ADMISSION_TOO_LARGE_DETAIL
    )


async def _receive_within_budget(request: Request, budget: int) -> None:
    """Count the bytes actually delivered and refuse once they exceed ``budget``.

    ``Content-Length`` is only an early-refusal hint: a client may omit it
    (chunked delivery), understate it, or announce a length it never sends. The
    accepted decision is therefore made on the delivered bytes, which are
    buffered once and pre-filled into the request, so the parser afterwards
    decodes exactly what was counted instead of re-reading the stream.

    Raises:
        AppException: 413 ``FILE_TOO_LARGE`` as soon as the declared or the
            delivered size exceeds ``budget``.
    """
    declared = request.headers.get("content-length")
    if declared is not None:
        try:
            declared_bytes: int | None = int(declared)
        except ValueError:
            declared_bytes = None
        if declared_bytes is not None and declared_bytes > budget:
            raise _too_large()
    received = bytearray()
    async for chunk in request.stream():
        received.extend(chunk)
        if len(received) > budget:
            raise _too_large()
    # The stream is now consumed and cannot be read again; pre-filling the body
    # makes the parser decode exactly the bytes that were counted here.
    request._body = bytes(received)


class AdmissionJsonGuardRoute(APIRoute):
    """An ``APIRoute`` that bounds the JSON body of one admission request.

    FastAPI decodes a JSON body *before* it solves any dependency, so a
    ``Depends`` cannot enforce a byte budget ahead of the parser. This route
    class wraps the generated handler instead: it measures the delivered body,
    refuses an oversized one with the shared 413 problem document, and only then
    hands the buffered bytes to the parser. It is attached to the create route
    alone; multipart member uploads stream file content and are not bounded here.
    """

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        """Return the parent handler wrapped by the admission byte guard."""
        handler = super().get_route_handler()

        async def guarded(request: Request) -> Response:
            budget = admission_json_budget(get_config().managed_batch.max_members)
            await _receive_within_budget(request, budget)
            return await handler(request)

        return guarded


async def create_batch(
    dashboard_id: UUID,
    request: BatchCreateRequest,
    db: AsyncSession = Depends(get_db_dependency),
    service: IngestionBatchService = Depends(get_ingestion_batch_service),
) -> BatchStatus:
    """Create a managed ingestion batch from declared member descriptors.

    The body is bounded by :class:`AdmissionJsonGuardRoute`, which refuses an
    oversized document before it is parsed. That bound is scoped to this
    process: nginx still buffers the whole request body at the edge, up to
    ``client_max_body_size`` (``512m`` by default, ``docker/docker-compose.yml``),
    so the edge -- not this guard -- is what bounds disk and bandwidth. A
    deployment that needs an end-to-end bound must lower the nginx cap too.
    """
    return await service.create(dashboard_id, request, db)


router.add_api_route(
    "/ingestion-batches",
    create_batch,
    methods=["POST"],
    response_model=BatchStatus,
    status_code=201,
    route_class_override=AdmissionJsonGuardRoute,
)


@router.get("/ingestion-batches/capabilities", response_model=BatchCapabilities)
async def batch_capabilities(
    dashboard_id: UUID,
    response: Response,
    current_user: UserRead = Depends(require_dashboard_write_access),
    db: AsyncSession = Depends(get_db_dependency),
    service: IngestionBatchService = Depends(get_ingestion_batch_service),
) -> BatchCapabilities:
    """Publish the effective upload capabilities of one managed dashboard.

    Declared before the dynamic ``/ingestion-batches/{batch_id}`` route so the
    literal ``capabilities`` segment is never captured as a batch identifier.
    Write access is enforced by ``require_dashboard_write_access`` before the
    handler runs: only an editor (or admin) may read the policy an admission
    would accept. The read takes no write lock and mutates nothing, and the
    payload is dashboard/actor-scoped, so the response is marked
    ``Cache-Control: private, no-store``.
    """
    response.headers["Cache-Control"] = "private, no-store"
    return await service.capabilities(dashboard_id, db)


@router.get("/ingestion-batches/{batch_id}", response_model=BatchStatus)
async def batch_status(
    dashboard_id: UUID,
    batch_id: UUID,
    db: AsyncSession = Depends(get_db_dependency),
    service: IngestionBatchService = Depends(get_ingestion_batch_service),
) -> BatchStatus:
    return await service.status(dashboard_id, batch_id, db)


async def upload_member(
    dashboard_id: UUID,
    batch_id: UUID,
    member_id: UUID,
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db_dependency),
    service: IngestionBatchService = Depends(get_ingestion_batch_service),
) -> BatchStatus:
    async def chunks() -> AsyncIterator[bytes]:
        while chunk := await file.read(8192):
            yield chunk

    try:
        return await service.upload_member(
            dashboard_id,
            batch_id,
            member_id,
            chunks(),
            file.content_type,
            db,
            declared_size=file.size,
        )
    finally:
        await file.close()


# Registered through ``add_api_route`` instead of the decorator: only that form
# accepts ``route_class_override``, which installs the parser-slot guard ahead of
# the multipart body read. The guard holds one slot from before the body is read
# until the handler returns, so managed admissions share the legacy upload's
# ``upload.spool_parser_slots`` bound and an over-capacity admission is refused
# with the retryable storage problem. The published operation is unchanged: no
# explicit description is added, so FastAPI keeps deriving none from a docstring.
router.add_api_route(
    "/ingestion-batches/{batch_id}/members/{member_id}",
    upload_member,
    methods=["PUT"],
    response_model=BatchStatus,
    responses={503: error_503_storage_unavailable},
    route_class_override=MultipartSpoolSlotRoute,
)


@router.post(
    "/ingestion-batches/{batch_id}/finalize",
    response_model=BatchStatus,
    status_code=202,
    responses={503: error_503_queue_unavailable},
)
async def finalize_batch(
    dashboard_id: UUID,
    batch_id: UUID,
    db: AsyncSession = Depends(get_db_dependency),
    service: IngestionBatchService = Depends(get_ingestion_batch_service),
) -> BatchStatus:
    return await service.finalize(dashboard_id, batch_id, db)


@router.post(
    "/ingestion-batches/{batch_id}/load",
    response_model=BatchStatus,
    status_code=202,
    responses={503: error_503_queue_unavailable},
)
async def load_batch(
    dashboard_id: UUID,
    batch_id: UUID,
    request: BatchLoadRequest,
    db: AsyncSession = Depends(get_db_dependency),
    service: IngestionBatchService = Depends(get_ingestion_batch_service),
) -> BatchStatus:
    return await service.load(dashboard_id, batch_id, request, db)


@router.post("/ingestion-batches/{batch_id}/cancel", response_model=BatchStatus)
async def cancel_batch(
    dashboard_id: UUID,
    batch_id: UUID,
    db: AsyncSession = Depends(get_db_dependency),
    service: IngestionBatchService = Depends(get_ingestion_batch_service),
) -> BatchStatus:
    return await service.cancel(dashboard_id, batch_id, db)


@router.delete("/data", response_model=BatchClearResult)
async def clear_data(
    dashboard_id: UUID,
    db: AsyncSession = Depends(get_db_dependency),
    service: IngestionBatchService = Depends(get_ingestion_batch_service),
) -> BatchClearResult:
    return await service.clear(dashboard_id, db)
