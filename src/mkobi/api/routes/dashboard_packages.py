"""Authenticated package preview and atomic apply boundaries."""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from mkobi.api.deps import get_dashboard_package_service, get_db_dependency
from mkobi.models.dashboard_package import (
    DashboardPackageApplyRequest,
    DashboardPackageApplyResult,
    DashboardPackagePreview,
    DashboardPackagePreviewRequest,
)
from mkobi.services.dashboard_package_service import DashboardPackageService

router = APIRouter(tags=["dashboards"])


@router.post("/packages/{package_key}/preview", response_model=DashboardPackagePreview)
async def preview_dashboard_package_endpoint(
    package_key: str,
    request: DashboardPackagePreviewRequest,
    db: AsyncSession = Depends(get_db_dependency),
    service: DashboardPackageService = Depends(get_dashboard_package_service),
) -> DashboardPackagePreview:
    """Inspect a trusted definition without persistent writes."""
    return await service.preview(package_key, request, db)


@router.post("/packages/{package_key}/apply", response_model=DashboardPackageApplyResult)
async def apply_dashboard_package_endpoint(
    package_key: str,
    request: DashboardPackageApplyRequest,
    db: AsyncSession = Depends(get_db_dependency),
    service: DashboardPackageService = Depends(get_dashboard_package_service),
) -> DashboardPackageApplyResult:
    """Own the single commit on the session autobegun by authentication."""
    try:
        result = await service.apply(package_key, request, db)
        await db.commit()
        return result
    except Exception:
        await db.rollback()
        raise
