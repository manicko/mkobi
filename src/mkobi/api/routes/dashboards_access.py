"""Dashboard access management routes.

This module provides endpoints for granting, revoking, and listing dashboard access.
Managing access to a dashboard requires an `admin` permission on that dashboard or the `admin` role, which bypasses the per-dashboard check; an administrator who is neither owner nor grantee may manage access.
"""

import logging
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from mkobi.api.deps import (
    get_db_dependency,
    get_dashboard_service,
    require_dashboard_admin_access,
)
from mkobi.api.schemas.responses import admin_responses
from mkobi.models.access import AccessGrant, AccessGrantResponse
from mkobi.models.auth import SuccessResponse
from mkobi.models.enums import ErrorCode
from mkobi.models.user import UserRead
from mkobi.services.dashboard_service import DashboardService
from mkobi.utils.exceptions import AppException

logger = logging.getLogger(__name__)

# No prefix - this router is mounted under /dashboards
router = APIRouter(tags=["dashboards"])


@router.post(
    "/{dashboard_id}/access",
    response_model=AccessGrantResponse,
    status_code=status.HTTP_200_OK,
    summary="Grant dashboard access",
    description="Grants user access to dashboard. Managing access to a dashboard requires an `admin` permission on that dashboard or the `admin` role, which bypasses the per-dashboard check; an administrator who is neither owner nor grantee may manage access.",
    responses=admin_responses,
)
async def grant_dashboard_access_endpoint(
    dashboard_id: UUID,
    access_grant: AccessGrant,
    current_user: UserRead = Depends(require_dashboard_admin_access),
    db: AsyncSession = Depends(get_db_dependency),
    dashboard_service: DashboardService = Depends(get_dashboard_service),
) -> AccessGrantResponse:
    """Grant user access to dashboard.

    Managing access to a dashboard requires an `admin` permission on that dashboard or the `admin` role, which bypasses the per-dashboard check; an administrator who is neither owner nor grantee may manage access.

    Args:
        dashboard_id: Dashboard ID.
        access_grant: Model with access grant data.
        current_user: Current authenticated user who passed the dashboard admin-access gate.
        db: Database session.
        dashboard_service: Injected dashboard service.

    Returns:
        dict: Success message.

    Raises:
        AppException 403: If user has no access management rights.
        AppException 422: If data validation failed, including a ``permission``
            outside ``view``/``edit``/``admin``, which Pydantic's ``AccessGrant``
            model rejects before this handler runs.
        AppException 500: On database error.
    """
    logger.info(
        "Granting access: dashboard_id=%s, user_id=%s, permission=%s",
        dashboard_id,
        access_grant.user_id,
        access_grant.permission,
    )

    try:
        # Check that dashboard_id from path matches body
        if str(access_grant.dashboard_id) != str(dashboard_id):
            logger.warning(
                "Mismatch dashboard_id: path=%s, body=%s",
                dashboard_id,
                access_grant.dashboard_id,
            )
            raise AppException(
                code=ErrorCode.VALIDATION_ERROR,
                detail="dashboard_id in body doesn't match URL",
            )

        result = await dashboard_service.grant_access(
            dashboard_id=dashboard_id,
            user_id=access_grant.user_id,
            permission=access_grant.permission,
            db=db,
        )

        if result:
            logger.info(
                "Access granted: dashboard_id=%s, user_id=%s, permission=%s",
                dashboard_id,
                access_grant.user_id,
                access_grant.permission,
            )
            return AccessGrantResponse(
                message="Access granted",
                dashboard_id=str(dashboard_id),
                user_id=str(access_grant.user_id),
                permission=access_grant.permission,
            )
        else:
            raise AppException(
                code=ErrorCode.DASHBOARD_NOT_FOUND,
                detail="Dashboard not found",
            )
    except AppException:
        raise
    except Exception as e:
        logger.error(
            "Error granting access to dashboard id=%s: %s",
            dashboard_id,
            e,
        )
        raise AppException(
            code=ErrorCode.INTERNAL_ERROR,
            detail="Access grant error",
        ) from e


@router.get(
    "/{dashboard_id}/access",
    response_model=list[dict[str, Any]],
    status_code=status.HTTP_200_OK,
    summary="List dashboard access",
    description=(
        "Returns all access records for a dashboard. Managing access to a "
        "dashboard requires an `admin` permission on that dashboard or the "
        "`admin` role, which bypasses the per-dashboard check; an administrator "
        "who is neither owner nor grantee may manage access. A caller inside "
        "that audience always receives `200`; an empty list means this dashboard "
        "has no access rows, not that the caller may not see them. A caller "
        "outside the audience receives `403` whether or not the dashboard exists."
    ),
    responses=admin_responses,
)
async def get_dashboard_access_endpoint(
    dashboard_id: UUID,
    current_user: UserRead = Depends(require_dashboard_admin_access),
    db: AsyncSession = Depends(get_db_dependency),
    dashboard_service: DashboardService = Depends(get_dashboard_service),
    skip: int = Query(0, ge=0, description="Number of records to skip for pagination"),
    limit: int = Query(
        100,
        ge=1,
        le=1000,
        description="Maximum number of records (max. 1000)",
    ),
) -> list[dict[str, Any]]:
    """Get all access records for a dashboard.

    Args:
        dashboard_id: Dashboard ID.
        current_user: Current authenticated user who passed the dashboard admin-access gate.
        db: Database session.
        dashboard_service: Injected dashboard service.
        skip: Number of records to skip (offset).
        limit: Maximum number of records.

    Returns:
        list[dict]: List of access records.
    """
    logger.info("Getting access list for dashboard: dashboard_id=%s", dashboard_id)
    try:
        access_list = await dashboard_service.get_dashboard_access_list(
            dashboard_id=dashboard_id, db=db, limit=limit, skip=skip
        )
        return access_list
    except Exception as e:
        logger.error(
            "Error getting access list for dashboard dashboard_id=%s: %s",
            dashboard_id,
            e,
            exc_info=True,
        )
        raise AppException(
            code=ErrorCode.INTERNAL_ERROR,
            detail="Error getting dashboard access",
        ) from e


@router.delete(
    "/{dashboard_id}/access/{user_id}",
    response_model=SuccessResponse,
    status_code=status.HTTP_200_OK,
    summary="Revoke dashboard access",
    description="Revokes user's access to a dashboard. Managing access to a dashboard requires an `admin` permission on that dashboard or the `admin` role, which bypasses the per-dashboard check; an administrator who is neither owner nor grantee may manage access.",
    responses=admin_responses,
)
async def revoke_dashboard_access_endpoint(
    dashboard_id: UUID,
    user_id: UUID,
    current_user: UserRead = Depends(require_dashboard_admin_access),
    db: AsyncSession = Depends(get_db_dependency),
    dashboard_service: DashboardService = Depends(get_dashboard_service),
) -> SuccessResponse:
    """Revoke a user's access to a dashboard.

    Args:
        dashboard_id: Dashboard ID.
        user_id: User ID to revoke access from.
        current_user: Current authenticated user who passed the dashboard admin-access gate.
        db: Database session.
        dashboard_service: Injected dashboard service.

    Returns:
        dict: Success message.
    """
    logger.info("Revoking access: dashboard_id=%s, user_id=%s", dashboard_id, user_id)
    try:
        result = await dashboard_service.revoke_access(
            dashboard_id=dashboard_id, user_id=user_id, db=db
        )
        await db.commit()
        if result:
            return SuccessResponse(message="Access revoked successfully")
        else:
            # Classification: a revoke of a grant that does not exist is a
            # not-found on a sub-resource, not a refusal by permission. The two
            # are different classes and item AZ-11 only normalises same-class
            # 403s to PERMISSION_DENIED. Keeping NOT_FOUND preserves the signal
            # that the target grant was absent; folding it into the permission
            # class would tell an admitted owner the wrong thing. It is not a
            # silent idempotent 200 either: the endpoint already answers the
            # revoked case distinctly, and collapsing the two would remove the
            # only signal that nothing was removed.
            raise AppException(
                code=ErrorCode.NOT_FOUND,
                detail="Access record not found",
            )
    except AppException:
        raise
    except Exception as e:
        await db.rollback()
        logger.error(
            "Error revoking access dashboard_id=%s, user_id=%s: %s",
            dashboard_id,
            user_id,
            e,
            exc_info=True,
        )
        raise AppException(
            code=ErrorCode.INTERNAL_ERROR,
            detail="Error revoking access",
        ) from e