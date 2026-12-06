"""Routes for managing layouts.

This module provides endpoints for CRUD operations on layouts.
Access is restricted and requires authentication.
"""

import logging
from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from mkobi.api.deps import (
    get_db_dependency,
    CurrentUser,
    get_layout_service,
    get_accessible_dashboard_ids,
)
from mkobi.api.schemas.responses import (
    auth_protected_responses,
    error_401,
    error_403,
    error_404,
    error_409,
    error_422,
    error_429,
    error_500,
)
from mkobi.core.permissions import LayoutReadability, resolve_layout_readability
from mkobi.models.enums import ErrorCode, UserRole
from mkobi.models.list_pagination import list_limit_query, list_skip_query
from mkobi.models.layout import (
    LayoutRead,
    LayoutUpdate,
    LayoutCreate,
)
from mkobi.services.layout_service import LayoutService
from mkobi.utils.exceptions import AppException

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/layouts", tags=["layouts"])


@router.post(
    "",
    response_model=LayoutRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create layout",
    description="Creates a new layout. Admin only.",
    responses={
        401: error_401,
        403: error_403,
        409: error_409,
        422: error_422,
        429: error_429,
        500: error_500,
    },
)
async def create_layout_endpoint(
    layout: LayoutCreate,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db_dependency),
    layout_service: LayoutService = Depends(get_layout_service),
) -> LayoutRead:
    """Create a new layout.

    Args:
        layout: Model with layout creation data.
        current_user: Current authenticated user.
        db: Database session.
        layout_service: Injected layout service.

    Returns:
        LayoutRead: Model of the created layout.

    Raises:
        AppException 403: If user is not an admin.
        AppException 409: If a layout with this name already exists.
        AppException 422: If data validation failed.
        AppException 500: On database error.
    """
    # Check admin permissions
    if current_user.role != UserRole.ADMIN:
        logger.warning(
            "Insufficient permissions to create layout: user_id=%s, role=%s",
            current_user.id,
            current_user.role,
        )
        raise AppException(
            code=ErrorCode.PERMISSION_DENIED,
            detail="Only admins can create layouts",
        )

    logger.info(
        "Creating layout: name=%s, user_id=%s",
        layout.name,
        current_user.id,
    )

    try:
        result = await layout_service.create_layout(
            name=layout.name,
            definition=layout.definition,
            db=db,
        )
        return result
    except AppException:
        raise
    except ValueError as e:
        logger.warning("Validation error creating layout: %s", e)
        raise AppException(
            code=ErrorCode.VALIDATION_ERROR,
            detail="Invalid layout data",
        ) from e
    except IntegrityError:
        # A flush-time integrity error leaves the transaction aborted, so the
        # next statement on this session would raise PendingRollbackError.
        await db.rollback()
        logger.error(
            "Integrity error creating layout name=%s",
            layout.name,
            exc_info=True,
        )
        raise AppException(
            code=ErrorCode.DUPLICATE_RESOURCE,
            detail="A layout with this name already exists",
            details={"name": layout.name},
        ) from None
    except Exception as e:
        logger.error(
            "Error creating layout name=%s",
            layout.name,
            exc_info=True,
        )
        raise AppException(
            code=ErrorCode.INTERNAL_ERROR,
            detail="Error creating layout",
        ) from e


@router.get(
    "",
    response_model=list[LayoutRead],
    status_code=status.HTTP_200_OK,
    summary="List layouts",
    description="Returns list of layouts. Non-admin users see layouts from accessible dashboards only.",
    responses=auth_protected_responses,
)
async def get_layouts_endpoint(
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db_dependency),
    layout_service: LayoutService = Depends(get_layout_service),
    accessible_dashboards: list[UUID] | None = Depends(
        get_accessible_dashboard_ids
    ),
    skip: int = list_skip_query(),
    limit: int = list_limit_query(),
) -> list[LayoutRead]:
    """Get list of layouts.

    Non-admin users only see layouts from dashboards they have access to.
    Admins see all layouts.

    Args:
        current_user: Current authenticated user.
        db: Database session.
        layout_service: Injected layout service.
        accessible_dashboards: Dashboard filter, or ``None`` for an admin.
        skip: Number of records to skip (offset).
        limit: Maximum number of records.

    Returns:
        list[LayoutRead]: List of layout models.

    Raises:
        AppException 500: On database error.
    """
    logger.info("Getting layout list for user_id=%s", current_user.id)

    try:
        # None means the caller holds the admin role and is unrestricted.
        # The unrestricted branch must stay get_all_layouts: a layout bound
        # to no dashboard is visible to an admin and to nobody else.
        layouts: list[LayoutRead] = (
            await layout_service.get_all_layouts(db=db, limit=limit, skip=skip)
            if accessible_dashboards is None
            else await layout_service.get_layouts_by_dashboard_ids(
                dashboard_ids=accessible_dashboards, db=db, limit=limit, skip=skip
            )
        )
        logger.info("Retrieved layouts: count=%s", len(layouts))
        return layouts
    except Exception as e:
        logger.error("Error getting layout list", exc_info=True)
        raise AppException(
            code=ErrorCode.INTERNAL_ERROR,
            detail="Error getting layout list",
        ) from e


@router.get(
    "/{layout_id}",
    response_model=LayoutRead,
    status_code=status.HTTP_200_OK,
    summary="Get layout by ID",
    description="Returns layout data by ID. Requires read access to associated dashboard.",
    responses={
        401: error_401,
        403: error_403,
        404: error_404,
        422: error_422,
        429: error_429,
        500: error_500,
    },
)
async def get_layout_endpoint(
    layout_id: UUID,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db_dependency),
    layout_service: LayoutService = Depends(get_layout_service),
    accessible_dashboards: list[UUID] | None = Depends(
        get_accessible_dashboard_ids
    ),
) -> LayoutRead:
    """Get layout by ID against the layout's whole referencing set.

    The collection endpoint filters a non-admin through the accessible-dashboard
    set; this read resolves the same intersection so the two surfaces agree for
    one principal. A global administrator reads any layout, including an unbound
    draft. For everyone else an unbound layout is a ``404`` (to prevent
    enumeration) and a layout referenced only by dashboards they cannot see is a
    ``403``. The whole referencing set is read once and intersected with the
    caller's accessible dashboards, never one grant query per dashboard.

    Args:
        layout_id: Layout ID.
        current_user: Current authenticated user.
        db: Database session.
        layout_service: Injected layout service.
        accessible_dashboards: The caller's accessible dashboard ids, or ``None``
            for a global administrator.

    Returns:
        LayoutRead: Layout model.

    Raises:
        AppException 404: If the layout is missing or unbound for a non-admin.
        AppException 403: If the caller cannot read any referencing dashboard.
        AppException 500: On database error.
    """
    logger.info("Layout request: layout_id=%s, user_id=%s", layout_id, current_user.id)

    try:
        layout = await layout_service.get_layout(layout_id=layout_id, db=db)
        if layout is None:
            logger.warning("Layout not found: id=%s", layout_id)
            raise AppException(
                code=ErrorCode.LAYOUT_NOT_FOUND,
                detail="Layout not found",
            )

        referencing = await layout_service.get_referencing_dashboard_ids(
            [layout_id], db
        )
        readability = resolve_layout_readability(
            current_user.role,
            referencing.get(layout_id, []),
            accessible_dashboards or [],
        )
        if readability is LayoutReadability.UNBOUND:
            # Unbound layouts are admin-only; a non-admin must not learn they exist.
            logger.warning("Orphaned layout (no dashboard) accessed: id=%s", layout_id)
            raise AppException(
                code=ErrorCode.LAYOUT_NOT_FOUND,
                detail="Layout not found",
            )
        if readability is LayoutReadability.UNREADABLE:
            logger.warning(
                "Access denied to layout: user_id=%s, layout_id=%s",
                current_user.id,
                layout_id,
            )
            raise AppException(
                code=ErrorCode.PERMISSION_DENIED,
                detail="You do not have read access to this layout",
            )

        return layout
    except AppException:
        raise
    except Exception as e:
        logger.error("Error getting layout id=%s", layout_id, exc_info=True)
        raise AppException(
            code=ErrorCode.INTERNAL_ERROR,
            detail="Error getting layout",
        ) from e


@router.put(
    "/{layout_id}",
    response_model=LayoutRead,
    status_code=status.HTTP_200_OK,
    summary="Update layout",
    description="Updates layout data. Admin only.",
    responses={
        401: error_401,
        403: error_403,
        404: error_404,
        409: error_409,
        422: error_422,
        429: error_429,
        500: error_500,
    },
)
async def update_layout_endpoint(
    layout_id: UUID,
    layout_update: LayoutUpdate,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db_dependency),
    layout_service: LayoutService = Depends(get_layout_service),
) -> LayoutRead:
    """Update layout.

    Admin-only operation.

    Args:
        layout_id: Layout ID to update.
        layout_update: Model with new data.
        current_user: Current authenticated user.
        db: Database session.
        layout_service: Injected layout service.

    Returns:
        LayoutRead: Model of the updated layout.

    Raises:
        AppException 403: If user is not an admin.
        AppException 404: If layout not found.
        AppException 409: If a layout with this name already exists.
        AppException 422: If data validation failed.
        AppException 500: On database error.
    """
    # Check admin permissions
    if current_user.role != UserRole.ADMIN:
        logger.warning(
            "Insufficient permissions to update layout: user_id=%s, role=%s",
            current_user.id,
            current_user.role,
        )
        raise AppException(
            code=ErrorCode.PERMISSION_DENIED,
            detail="Only admins can update layouts",
        )

    logger.info(
        "Updating layout: layout_id=%s, user_id=%s",
        layout_id,
        current_user.id,
    )

    try:
        updated = await layout_service.update_layout(
            layout_id=layout_id,
            update_data=layout_update,
            db=db,
        )
        if updated is None:
            logger.warning("Layout not found for update: id=%s", layout_id)
            raise AppException(
                code=ErrorCode.LAYOUT_NOT_FOUND,
                detail="Layout not found",
            )
        return updated
    except ValueError as e:
        logger.warning("Validation error updating layout: %s", e)
        raise AppException(
            code=ErrorCode.VALIDATION_ERROR,
            detail="Invalid layout data",
        ) from e
    except IntegrityError:
        # A flush-time integrity error leaves the transaction aborted, so the
        # next statement on this session would raise PendingRollbackError.
        await db.rollback()
        logger.error(
            "Integrity error updating layout id=%s",
            layout_id,
            exc_info=True,
        )
        raise AppException(
            code=ErrorCode.DUPLICATE_RESOURCE,
            detail="A layout with this name already exists",
            details={"name": layout_update.name},
        ) from None
    except AppException:
        raise
    except Exception as e:
        logger.error("Error updating layout id=%s", layout_id, exc_info=True)
        raise AppException(
            code=ErrorCode.INTERNAL_ERROR,
            detail="Error updating layout",
        ) from e


@router.delete(
    "/{layout_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete layout",
    description="Deletes a layout. Admin only.",
    responses={
        401: error_401,
        403: error_403,
        404: error_404,
        422: error_422,
        429: error_429,
        500: error_500,
    },
)
async def delete_layout_endpoint(
    layout_id: UUID,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db_dependency),
    layout_service: LayoutService = Depends(get_layout_service),
) -> None:
    """Delete layout.

    Admin-only operation.

    Args:
        layout_id: Layout ID to delete.
        current_user: Current authenticated user.
        db: Database session.
        layout_service: Injected layout service.

    Raises:
        AppException 403: If user is not an admin.
        AppException 404: If layout not found.
        AppException 500: On database error.
    """
    # Check admin permissions
    if current_user.role != UserRole.ADMIN:
        logger.warning(
            "Insufficient permissions to delete layout: user_id=%s, role=%s",
            current_user.id,
            current_user.role,
        )
        raise AppException(
            code=ErrorCode.PERMISSION_DENIED,
            detail="Only admins can delete layouts",
        )

    logger.info(
        "Deleting layout: layout_id=%s, user_id=%s",
        layout_id,
        current_user.id,
    )

    try:
        result = await layout_service.delete_layout(layout_id=layout_id, db=db)
        if not result:
            logger.warning("Layout not found for deletion: id=%s", layout_id)
            raise AppException(
                code=ErrorCode.LAYOUT_NOT_FOUND,
                detail="Layout not found",
            )
    except AppException:
        raise
    except Exception as e:
        logger.error("Error deleting layout id=%s", layout_id, exc_info=True)
        raise AppException(
            code=ErrorCode.INTERNAL_ERROR,
            detail="Error deleting layout",
        ) from e