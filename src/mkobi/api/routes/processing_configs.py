"""Routes for managing processing configuration."""

import logging
from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from mkobi.api.deps import (
    get_db_dependency,
    get_processing_config_service,
    require_dashboard_read_access,
    require_dashboard_write_access,
)
from mkobi.api.schemas.responses import (
    error_401,
    error_403,
    error_404,
    error_422,
    error_429,
    error_500,
)
from mkobi.models.enums import ErrorCode
from mkobi.models.processing_configs import (
    ProcessingConfigRead,
    ProcessingConfigUpdate,
)
from mkobi.models.user import UserRead
from mkobi.services.processing_config_service import ProcessingConfigService
from mkobi.utils.exceptions import AppException

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/processing-configs", tags=["processing_configs"])


@router.get(
    "/{dashboard_id}",
    response_model=ProcessingConfigRead,
    status_code=status.HTTP_200_OK,
    responses={
        401: error_401,
        403: error_403,
        404: error_404,
        422: error_422,
        429: error_429,
        500: error_500,
    },
)
async def get_config_endpoint(
    dashboard_id: UUID,
    current_user: UserRead = Depends(require_dashboard_read_access),
    db: AsyncSession = Depends(get_db_dependency),
    processing_config_service: ProcessingConfigService = Depends(
        get_processing_config_service
    ),
) -> ProcessingConfigRead:
    """Get processing config by dashboard ID with access control.

    Dashboard read access is enforced by the
    ``require_dashboard_read_access`` dependency before the handler runs.

    Args:
        dashboard_id: Dashboard ID to get config for.
        current_user: Current authenticated user that passed the dashboard read gate.
        db: Database session.
        processing_config_service: Injected processing config service.

    Returns:
        ProcessingConfigRead: Processing config model.

    Raises:
        AppException 403: If user has no read access to the dashboard.
        AppException 404: If processing config not found.
        AppException 500: On database error.
    """
    logger.info(
        "Requesting processing config: dashboard_id=%s, user_id=%s",
        dashboard_id,
        current_user.id,
    )

    try:
        config = await processing_config_service.get_by_dashboard_id(
            dashboard_id, db=db
        )
        if config is None:
            raise AppException(
                code=ErrorCode.PROCESSING_CONFIG_NOT_FOUND,
                detail="Processing config not found",
            )
        return config
    except AppException:
        raise
    except Exception as e:
        logger.error("Error getting processing config: %s", e)
        raise AppException(
            code=ErrorCode.INTERNAL_ERROR,
            detail="Error getting processing config",
        ) from e


@router.put(
    "/{dashboard_id}",
    response_model=ProcessingConfigRead,
    status_code=status.HTTP_200_OK,
    responses={
        401: error_401,
        403: error_403,
        404: error_404,
        422: error_422,
        429: error_429,
        500: error_500,
    },
)
async def upsert_config_endpoint(
    dashboard_id: UUID,
    config_update: ProcessingConfigUpdate,
    current_user: UserRead = Depends(require_dashboard_write_access),
    db: AsyncSession = Depends(get_db_dependency),
    processing_config_service: ProcessingConfigService = Depends(
        get_processing_config_service
    ),
) -> ProcessingConfigRead:
    """Upsert processing config with dashboard access control.

    Dashboard edit access is enforced by the
    ``require_dashboard_write_access`` dependency before the handler runs.

    Args:
        dashboard_id: Dashboard ID to upsert config for.
        config_update: Model with processing config data.
        current_user: Current authenticated user that passed the dashboard edit gate.
        db: Database session.
        processing_config_service: Injected processing config service.

    Returns:
        ProcessingConfigRead: Processing config model.

    Raises:
        AppException 403: If user has no edit access to the dashboard.
        AppException 422: If data validation failed.
        AppException 500: On database error.
    """
    logger.info(
        "Upserting processing config: dashboard_id=%s, user_id=%s",
        dashboard_id,
        current_user.id,
    )

    try:
        if config_update.settings is None:
            raise AppException(
                code=ErrorCode.MISSING_REQUIRED_FIELD,
                detail="Settings cannot be empty",
            )
        config = await processing_config_service.upsert(
            dashboard_id=dashboard_id,
            db=db,
            settings=config_update.settings,
            metric_agg=config_update.metric_agg,
        )
        return config
    except ValueError as e:
        logger.warning("Invalid processing config update: %s", e)
        raise AppException(
            code=ErrorCode.VALIDATION_ERROR,
            detail="Invalid processing config",
        ) from e
    except AppException:
        raise
    except Exception as e:
        logger.error("Error updating processing config: %s", e)
        raise AppException(
            code=ErrorCode.INTERNAL_ERROR,
            detail="Error updating processing config",
        ) from e


@router.delete(
    "/{dashboard_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        401: error_401,
        403: error_403,
        404: error_404,
        422: error_422,
        429: error_429,
        500: error_500,
    },
)
async def delete_config_endpoint(
    dashboard_id: UUID,
    current_user: UserRead = Depends(require_dashboard_write_access),
    db: AsyncSession = Depends(get_db_dependency),
    processing_config_service: ProcessingConfigService = Depends(
        get_processing_config_service
    ),
) -> None:
    """Delete processing config with dashboard access control.

    Dashboard edit access is enforced by the
    ``require_dashboard_write_access`` dependency before the handler runs.

    Args:
        dashboard_id: Dashboard ID to delete config for.
        current_user: Current authenticated user that passed the dashboard edit gate.
        db: Database session.
        processing_config_service: Injected processing config service.

    Raises:
        AppException 403: If user has no edit access to the dashboard.
        AppException 404: If processing config not found.
        AppException 500: On database error.
    """
    logger.info(
        "Deleting processing config: dashboard_id=%s, user_id=%s",
        dashboard_id,
        current_user.id,
    )

    try:
        await processing_config_service.delete(dashboard_id, db=db)
    except ValueError as e:
        logger.warning("Processing config not found on delete: %s", e)
        raise AppException(
            code=ErrorCode.PROCESSING_CONFIG_NOT_FOUND,
            detail="Processing config not found",
        ) from e
    except AppException:
        raise
    except Exception as e:
        logger.error("Error deleting processing config: %s", e)
        raise AppException(
            code=ErrorCode.INTERNAL_ERROR,
            detail="Error deleting processing config",
        ) from e
