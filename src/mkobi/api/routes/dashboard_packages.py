"""Authenticated package preview and atomic apply boundaries."""

import logging

from fastapi import APIRouter, Depends
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from mkobi.api.deps import get_dashboard_package_service, get_db_dependency
from mkobi.api.schemas.responses import error_409
from mkobi.dashboard_packages.registry import load_dashboard_package
from mkobi.models.dashboard_package import (
    DashboardPackageApplyRequest,
    DashboardPackageApplyResult,
    DashboardPackagePreview,
    DashboardPackagePreviewRequest,
)
from mkobi.models.enums import ErrorCode
from mkobi.services.dashboard_package_service import DashboardPackageService
from mkobi.utils.exceptions import AppException

logger = logging.getLogger(__name__)

router = APIRouter(tags=["dashboards"])

_DASHBOARD_NAME_INDEX = "idx_dashboards_name"


def _applied_dashboard_name(
    package_key: str, request: DashboardPackageApplyRequest
) -> str | None:
    """Resolve the name the service inserts; a registry failure disables classification."""
    if request.name:
        return request.name
    try:
        return load_dashboard_package(package_key).manifest.title
    except Exception:  # noqa: BLE001 - the service reports the registry error itself
        return None


def _is_dashboard_name_conflict(exc: IntegrityError, applied_name: str | None) -> bool:
    """Prove the exception is the dashboards name unique index, else fail safe.

    SQLAlchemy's asyncpg dialect replaces the driver exception with its own
    ``IntegrityError`` that keeps only ``sqlstate``; ``constraint_name`` is gone
    there. The failing statement and its bound parameters survive, so they carry
    the secondary identity. The applied name is one of the bound parameters, and
    ``description`` may precede it, so membership (never position) is the test.
    Anything not proven is not a name conflict.
    """
    if applied_name is None or getattr(exc, "is_disconnect", False):
        return False
    orig = exc.orig
    if getattr(orig, "sqlstate", None) != "23505":
        return False
    constraint = getattr(orig, "constraint_name", None)
    if isinstance(constraint, str):
        return constraint == _DASHBOARD_NAME_INDEX
    statement = (exc.statement or "").lstrip().lower()
    if not statement.startswith(("insert into dashboards ", "insert into dashboards(")):
        return False
    bound: tuple[object, ...] = tuple(exc.params or ())
    return any(value == applied_name for value in bound)


@router.post("/packages/{package_key}/preview", response_model=DashboardPackagePreview)
async def preview_dashboard_package_endpoint(
    package_key: str,
    request: DashboardPackagePreviewRequest,
    db: AsyncSession = Depends(get_db_dependency),
    service: DashboardPackageService = Depends(get_dashboard_package_service),
) -> DashboardPackagePreview:
    """Inspect a trusted definition without persistent writes."""
    return await service.preview(package_key, request, db)


@router.post(
    "/packages/{package_key}/apply",
    response_model=DashboardPackageApplyResult,
    responses={409: error_409},
)
async def apply_dashboard_package_endpoint(
    package_key: str,
    request: DashboardPackageApplyRequest,
    db: AsyncSession = Depends(get_db_dependency),
    service: DashboardPackageService = Depends(get_dashboard_package_service),
) -> DashboardPackageApplyResult:
    """Own the single commit on the session autobegun by authentication."""
    applied_name = _applied_dashboard_name(package_key, request)
    try:
        result = await service.apply(package_key, request, db)
        await db.commit()
        return result
    except Exception as exc:
        # The flush failure aborted the transaction: roll back first so the
        # session is usable before the response is built.
        await db.rollback()
        if isinstance(exc, IntegrityError) and _is_dashboard_name_conflict(
            exc, applied_name
        ):
            logger.warning("Package instance name conflict name=%s", applied_name)
            raise AppException(
                code=ErrorCode.DUPLICATE_RESOURCE,
                detail="A dashboard with this name already exists",
                details={"name": applied_name},
            ) from None
        raise
