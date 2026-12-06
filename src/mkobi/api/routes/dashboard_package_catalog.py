"""Admin-authorized, bounded discovery of trusted dashboard packages.

The catalog reads manifests only. Full definitions stay lazy on the apply path,
so this route never imports package data while an admin is browsing.

This module is AdminUser-gated, unlike the sibling ``dashboard_packages``
preview/apply routes which authorize through the managed dashboard guard.
"""

from fastapi import APIRouter, Query, status

from mkobi.api.deps import AdminUser
from mkobi.api.schemas.responses import (
    error_401,
    error_403,
    error_422,
    error_429,
    error_500,
)
from mkobi.dashboard_packages.catalog import search_packages
from mkobi.models.dashboard_package_catalog import (
    DashboardPackageCatalogPage,
    DashboardPackageCatalogQuery,
)

router = APIRouter(tags=["dashboards"])


@router.get(
    "/packages",
    response_model=DashboardPackageCatalogPage,
    status_code=status.HTTP_200_OK,
    summary="Browse trusted dashboard packages (admin)",
    description=(
        "Returns a bounded page of registered package descriptors. Query is "
        "trimmed and case-folded and matched as a substring of title or key. "
        "Available only to admins; browsing reads manifests only."
    ),
    responses={
        401: error_401,
        403: error_403,
        422: error_422,
        429: error_429,
        500: error_500,
    },
)
async def list_dashboard_packages_endpoint(
    admin_user: AdminUser,
    q: str | None = Query(
        None, max_length=200, description="Case-insensitive title or key substring"
    ),
    offset: int = Query(0, ge=0, description="Descriptors to skip before this page"),
    limit: int = Query(
        20, ge=1, le=100, description="Maximum descriptors in this page"
    ),
) -> DashboardPackageCatalogPage:
    """Return one page of the manifest-only catalog; search logic stays callable."""
    query = DashboardPackageCatalogQuery(q=q, offset=offset, limit=limit)
    return search_packages(query)
