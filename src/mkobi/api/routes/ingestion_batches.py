"""Dashboard-scoped managed ingestion; filenames never locate server artifacts."""

from collections.abc import AsyncIterator
from uuid import UUID

from fastapi import APIRouter, Depends, File, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from mkobi.api.deps import get_db_dependency, get_ingestion_batch_service
from mkobi.models.ingestion_batch import (
    BatchClearResult,
    BatchCreateRequest,
    BatchLoadRequest,
    BatchStatus,
)
from mkobi.services.ingestion_batch_service import IngestionBatchService

router = APIRouter(
    prefix="/dashboards/{dashboard_id}", tags=["ingestion-batches", "dashboards"]
)


@router.post("/ingestion-batches", response_model=BatchStatus, status_code=201)
async def create_batch(
    dashboard_id: UUID,
    request: BatchCreateRequest,
    db: AsyncSession = Depends(get_db_dependency),
    service: IngestionBatchService = Depends(get_ingestion_batch_service),
) -> BatchStatus:
    return await service.create(dashboard_id, request, db)


@router.get("/ingestion-batches/{batch_id}", response_model=BatchStatus)
async def batch_status(
    dashboard_id: UUID,
    batch_id: UUID,
    db: AsyncSession = Depends(get_db_dependency),
    service: IngestionBatchService = Depends(get_ingestion_batch_service),
) -> BatchStatus:
    return await service.status(dashboard_id, batch_id, db)


@router.put(
    "/ingestion-batches/{batch_id}/members/{member_id}", response_model=BatchStatus
)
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
            dashboard_id, batch_id, member_id, chunks(), file.content_type, db
        )
    finally:
        await file.close()


@router.post(
    "/ingestion-batches/{batch_id}/finalize",
    response_model=BatchStatus,
    status_code=202,
)
async def finalize_batch(
    dashboard_id: UUID,
    batch_id: UUID,
    db: AsyncSession = Depends(get_db_dependency),
    service: IngestionBatchService = Depends(get_ingestion_batch_service),
) -> BatchStatus:
    return await service.finalize(dashboard_id, batch_id, db)


@router.post(
    "/ingestion-batches/{batch_id}/load", response_model=BatchStatus, status_code=202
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
