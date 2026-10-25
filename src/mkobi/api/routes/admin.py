"""Admin routes for user management and registration requests."""

import logging
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from mkobi.api.deps import (
    AdminUser,
    get_auth_service,
    get_db_dependency,
    get_registration_request_repository,
    get_user_service,
    get_redis_client_dependency,
    get_temp_password_store,
)
from mkobi.api.schemas.responses import admin_responses, error_503
from mkobi.db.repositories.registration_request_repo import RegistrationRequestRepository
from mkobi.interfaces import IUserService
from mkobi.models.enums import ErrorCode, RegistrationStatus
from mkobi.utils.exceptions import AppException
from mkobi.models.user import UserRead, UserUpdateRequest, UserUpdateActiveRequest
from mkobi.models.auth import (
    CredentialIssuedResponse,
    RegistrationRequestItem,
    SuccessResponse,
    TempPasswordResponse,
    TempPasswordRetrievalRequest,
)
from mkobi.services.auth_service import AuthService
from mkobi.core.security import clear_user_tokens_revocation, revoke_all_user_tokens
from mkobi.core.temp_password_store import (
    TempPasswordStore,
    TempPasswordStoreUnavailableError,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/admin", tags=["admin"])


# --- User Management ---


@router.get(
    "/users",
    response_model=list[UserRead],
    status_code=status.HTTP_200_OK,
    summary="List all users (admin)",
    description="Returns list of all users. Admin only.",
    responses=admin_responses,
)
async def get_users_admin_endpoint(
    admin_user: AdminUser,
    user_service: IUserService = Depends(get_user_service),
    db: AsyncSession = Depends(get_db_dependency),
    skip: int = Query(0, ge=0, description="Number of records to skip for pagination"),
    limit: int = Query(
        100,
        ge=1,
        le=1000,
        description="Maximum number of records (max. 1000)",
    ),
) -> list[UserRead]:
    """Get all users (admin endpoint)."""
    logger.info("Admin: getting all users")
    try:
        return await user_service.get_all_users(db=db, limit=limit, skip=skip)
    except Exception as e:
        logger.error("Error getting users: %s", e)
        raise AppException(
            code=ErrorCode.INTERNAL_ERROR,
            detail="Error getting users",
        ) from e


@router.patch(
    "/users/{user_id}/role",
    response_model=UserRead,
    status_code=status.HTTP_200_OK,
    summary="Update user role (admin)",
    description="Updates user role. Admin only.",
    responses=admin_responses,
)
async def update_user_role_admin_endpoint(
    user_id: UUID,
    user_data: UserUpdateRequest,
    admin_user: AdminUser,
    user_service: IUserService = Depends(get_user_service),
    db: AsyncSession = Depends(get_db_dependency),
) -> UserRead:
    """Update user role (admin endpoint)."""
    logger.info("Admin: updating user role: id=%s, new_role=%s", user_id, user_data.role)
    try:
        updated = await user_service.update_user_role(user_id=user_id, role=user_data.role, db=db)
        if updated is None:
            raise AppException(
                code=ErrorCode.USER_NOT_FOUND,
                detail="User not found",
                details={"user_id": str(user_id)},
            )
        return updated
    except ValueError as e:
        logger.warning("Invalid user role update: %s", e)
        raise AppException(
            code=ErrorCode.VALIDATION_ERROR,
            detail="Invalid user role update",
        ) from e
    except Exception as e:
        logger.error("Error updating user role: %s", e)
        raise AppException(
            code=ErrorCode.INTERNAL_ERROR,
            detail="Error updating user role",
        ) from e


@router.delete(
    "/users/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete user (admin)",
    description="Deletes a user. Admin only.",
    responses=admin_responses,
)
async def delete_user_admin_endpoint(
    user_id: UUID,
    admin_user: AdminUser,
    user_service: Any = Depends(get_user_service),
    db: AsyncSession = Depends(get_db_dependency),
) -> None:
    """Delete user (admin endpoint)."""
    logger.info("Admin: deleting user: id=%s", user_id)
    try:
        result = await user_service.delete_user(user_id=user_id, db=db)
        if not result:
            raise AppException(
                code=ErrorCode.USER_NOT_FOUND,
                detail="User not found",
                details={"user_id": str(user_id)},
            )
    except ValueError as e:
        logger.warning("Error deleting user: %s", e)
        raise AppException(
            code=ErrorCode.ACCESS_DENIED,
            detail="User cannot be deleted",
        ) from e
    except Exception as e:
        logger.error("Error deleting user: %s", e)
        raise AppException(
            code=ErrorCode.INTERNAL_ERROR,
            detail="Error deleting user",
        ) from e


@router.patch(
    "/users/{user_id}/active",
    response_model=UserRead,
    status_code=status.HTTP_200_OK,
    summary="Update user active status (admin)",
    description="Deactivates or reactivates a user. Revokes all tokens on deactivation. Admin only.",
    responses=admin_responses,
)
async def update_user_active_admin_endpoint(
    user_id: UUID,
    user_data: UserUpdateActiveRequest,
    admin_user: AdminUser,
    user_service: IUserService = Depends(get_user_service),
    db: AsyncSession = Depends(get_db_dependency),
    redis_client: Any = Depends(get_redis_client_dependency),
) -> UserRead:
    from mkobi.config import get_config

    logger.info(
        "Admin: updating user active status: id=%s, is_active=%s",
        user_id,
        user_data.is_active,
    )
    try:
        # First update the user status in database. The service commits on success,
        # so once this returns the new is_active is durable.
        updated = await user_service.update_user_active_status(
            user_id=user_id, is_active=user_data.is_active, db=db
        )
        if updated is None:
            raise AppException(
                code=ErrorCode.USER_NOT_FOUND,
                detail="User not found",
                details={"user_id": str(user_id)},
            )

        # On deactivation, revoke all user tokens via Redis. Guarded separately:
        # a Redis fault must be reported as a committed deactivation with a failed
        # revocation, not conflated with a database error.
        if not user_data.is_active:
            settings = get_config()
            try:
                await revoke_all_user_tokens(
                    redis_client=redis_client,
                    user_id=user_id,
                    access_ttl=settings.jwt.access_token_expire_minutes * 60,
                    refresh_ttl=settings.jwt.refresh_token_expire_minutes * 60,
                )
            except Exception as revoke_error:
                logger.error(
                    "Deactivation committed but token revocation failed: id=%s: %s",
                    user_id,
                    revoke_error,
                )
                raise AppException(
                    code=ErrorCode.INTERNAL_ERROR,
                    detail=(
                        "User was deactivated successfully, but revoking the "
                        "user's tokens failed"
                    ),
                ) from revoke_error
            logger.info("All tokens revoked for deactivated user: id=%s", user_id)
        else:
            # Reactivation must undo the marker the deactivation wrote: an active
            # user whose marker survives is still refused on every credential
            # dated before it, even though the account is no longer disabled.
            # Guarded separately for the same reason as the deactivation write:
            # a Redis fault must be reported as a committed reactivation with a
            # failed marker clear, not conflated with a database error.
            try:
                await clear_user_tokens_revocation(
                    redis_client=redis_client,
                    user_id=user_id,
                )
            except Exception as clear_error:
                logger.error(
                    "Reactivation committed but clearing the revocation marker "
                    "failed: id=%s: %s",
                    user_id,
                    clear_error,
                )
                raise AppException(
                    code=ErrorCode.INTERNAL_ERROR,
                    detail=(
                        "User was reactivated successfully, but clearing the "
                        "revocation marker failed"
                    ),
                ) from clear_error
            logger.info("Revocation marker cleared for reactivated user: id=%s", user_id)

        return updated
    except AppException:
        raise
    except Exception as e:
        # This rollback can only undo work done before the service's commit. Once
        # update_user_active_status has committed, the deactivation stands and this
        # rollback cannot take it back; it is still correct for a failure inside the
        # service before that commit, where the session may need one.
        await db.rollback()
        logger.error("Error updating user active status: %s", e)
        raise AppException(
            code=ErrorCode.INTERNAL_ERROR,
            detail="Error updating user active status",
        ) from e


@router.post(
    "/users/{user_id}/reset-password",
    response_model=CredentialIssuedResponse,
    status_code=status.HTTP_200_OK,
    summary="Reset user password (admin)",
    description="Generates a temporary password, sets force_password_change flag.",
    responses=admin_responses,
)
async def reset_user_password_admin_endpoint(
    user_id: UUID,
    admin_user: AdminUser,
    db: AsyncSession = Depends(get_db_dependency),
    auth_service: AuthService = Depends(get_auth_service),
    redis_client: Any = Depends(get_redis_client_dependency),
) -> CredentialIssuedResponse:
    """Reset user password and return temporary password."""
    from mkobi.config import get_config

    logger.info(
        "Admin: resetting password for user: id=%s, admin=%s",
        user_id, admin_user.email,
    )
    try:
        result = await auth_service.reset_password_admin(
            user_id=user_id,
            admin_user_id=admin_user.id,
            db=db,
        )
        if result is None:
            raise AppException(
                code=ErrorCode.USER_NOT_FOUND,
                detail="User not found",
                details={"user_id": str(user_id)},
            )

        # The reset password is committed and durable by the time the service
        # returns, so every pre-existing token for the target is stale. Revoke
        # them unconditionally on success. This is orthogonal to
        # ``credential_stored``: the store may have failed open and the returned
        # retrieval_token may not be a working handle, but the credential change
        # itself landed either way. The marker is a non-transactional Redis write
        # placed after the commit, following
        # update_user_active_admin_endpoint.
        #
        # Guarded separately, mirroring the deactivation endpoint above: a Redis
        # fault here must be reported as a committed reset with a failed
        # revocation, not conflated with a database error. Falling through to the
        # blanket handler would claim the whole operation failed while the
        # password is already reset and the temporary credential sits in Redis
        # under a retrieval_token the administrator never received.
        settings = get_config()
        try:
            await revoke_all_user_tokens(
                redis_client=redis_client,
                user_id=user_id,
                access_ttl=settings.jwt.access_token_expire_minutes * 60,
                refresh_ttl=settings.jwt.refresh_token_expire_minutes * 60,
            )
        except Exception as revoke_error:
            logger.error(
                "Password reset committed but token revocation failed: id=%s: %s",
                user_id,
                revoke_error,
            )
            raise AppException(
                code=ErrorCode.INTERNAL_ERROR,
                detail=(
                    "Password was reset successfully, but revoking the user's "
                    "sessions failed; a second reset is required."
                ),
            ) from revoke_error
        logger.info("All tokens revoked for password-reset user: id=%s", user_id)

        return CredentialIssuedResponse(**result)
    except ValueError as exc:
        logger.warning("Invalid password reset: %s", exc)
        raise AppException(
            code=ErrorCode.VALIDATION_ERROR,
            detail="Invalid password reset",
        ) from exc
    except AppException:
        raise
    except Exception as exc:
        await db.rollback()
        logger.error("Error resetting user password: %s", exc)
        raise AppException(
            code=ErrorCode.INTERNAL_ERROR,
            detail="Error resetting user password",
        ) from exc


# --- Registration Requests ---


@router.get(
    "/registration-requests",
    response_model=list[RegistrationRequestItem],
    status_code=status.HTTP_200_OK,
    summary="List registration requests (admin)",
    description="Returns list of all registration requests. Admin only.",
    responses=admin_responses,
)
async def get_registration_requests_admin_endpoint(
    admin_user: AdminUser,
    db: AsyncSession = Depends(get_db_dependency),
    repo: RegistrationRequestRepository = Depends(get_registration_request_repository),
    skip: int = Query(0, ge=0, description="Number of records to skip for pagination"),
    limit: int = Query(
        100,
        ge=1,
        le=1000,
        description="Maximum number of records (max. 1000)",
    ),
) -> list[RegistrationRequestItem]:
    """Get all registration requests (admin endpoint)."""
    logger.info("Admin: getting registration requests")
    try:
        requests = await repo.get_all(db, limit=limit, skip=skip)
        return [RegistrationRequestItem.model_validate(req) for req in requests]
    except Exception as e:
        logger.error("Error getting registration requests: %s", e)
        raise AppException(
            code=ErrorCode.INTERNAL_ERROR,
            detail="Error getting registration requests",
        ) from e


@router.post(
    "/registration-requests/{request_id}/approve",
    response_model=CredentialIssuedResponse,
    status_code=status.HTTP_200_OK,
    summary="Approve registration request (admin)",
    description="Approves a registration request and creates user. Admin only.",
    responses=admin_responses,
)
async def approve_registration_request_admin_endpoint(
    request_id: UUID,
    admin_user: AdminUser,
    db: AsyncSession = Depends(get_db_dependency),
    auth_service: AuthService = Depends(get_auth_service),
    repo: RegistrationRequestRepository = Depends(get_registration_request_repository),
) -> CredentialIssuedResponse:
    """Approve registration request (admin endpoint)."""
    logger.info("Admin: approving registration request: id=%s", request_id)
    try:
        # Existence check distinguishes a missing request from a non-pending one,
        # preserving the endpoint's NOT_FOUND vs DUPLICATE_RESOURCE mapping.
        req = await repo.get_by_id(request_id, db)
        if not req:
            raise AppException(
                code=ErrorCode.NOT_FOUND,
                detail="Registration request not found",
                details={"request_id": str(request_id)},
            )

        if req.status != RegistrationStatus.PENDING:
            logger.warning(
                "Approve registration request rejected: not pending: id=%s status=%s",
                request_id,
                req.status,
            )
            raise AppException(
                code=ErrorCode.DUPLICATE_RESOURCE,
                detail="Registration request is not pending",
            )

        # The service owns the create -> flag -> status -> commit -> Redis write sequence.
        result = await auth_service.approve_registration_request(
            request_id=request_id,
            admin_user_id=admin_user.id,
            db=db,
        )
        if result is None:
            logger.warning(
                "Approve registration request found no pending row: id=%s", request_id
            )
            raise AppException(
                code=ErrorCode.DUPLICATE_RESOURCE,
                detail="Registration request is not pending",
            )

        return CredentialIssuedResponse(**result)
    except AppException:
        raise
    except Exception as e:
        logger.error("Error approving registration request: %s", e)
        raise AppException(
            code=ErrorCode.INTERNAL_ERROR,
            detail="Error approving registration request",
        ) from e


@router.post(
    "/registration-requests/{request_id}/reject",
    response_model=SuccessResponse,
    status_code=status.HTTP_200_OK,
    summary="Reject registration request (admin)",
    description="Rejects a registration request. Admin only.",
    responses=admin_responses,
)
async def reject_registration_request_admin_endpoint(
    request_id: UUID,
    admin_user: AdminUser,
    db: AsyncSession = Depends(get_db_dependency),
    repo: RegistrationRequestRepository = Depends(get_registration_request_repository),
) -> SuccessResponse:
    """Reject registration request (admin endpoint)."""
    logger.info("Admin: rejecting registration request: id=%s", request_id)
    try:
        req = await repo.get_by_id(request_id, db)
        if not req:
            raise AppException(
                code=ErrorCode.NOT_FOUND,
                detail="Registration request not found",
                details={"request_id": str(request_id)},
            )

        if req.status != RegistrationStatus.PENDING:
            logger.warning(
                "Reject registration request rejected: not pending: id=%s status=%s",
                request_id,
                req.status,
            )
            raise AppException(
                code=ErrorCode.DUPLICATE_RESOURCE,
                detail="Registration request is not pending",
            )

        # Update request status
        await repo.update_status(
            request_id=request_id,
            status=RegistrationStatus.REJECTED,
            db=db,
            reviewed_by=admin_user.id,
        )
        await db.commit()

        return SuccessResponse(message="Registration request rejected")
    except AppException:
        raise
    except Exception as e:
        await db.rollback()
        logger.error("Error rejecting registration request: %s", e)
        raise AppException(
            code=ErrorCode.INTERNAL_ERROR,
            detail="Error rejecting registration request",
        ) from e


# --- Temp Password Retrieval ---

# The retrieval handle used to travel in the request line. It is now a request
# body field on the POST operation below; the legacy GET path keeps serving for
# one release (removal: 1.0.9) so no caller breaks during the deprecation window.
# Both operations share one body so the 404/403/503 behaviour is identical.


async def _retrieve_temp_password(
    retrieval_token: str,
    temp_password_store: TempPasswordStore,
) -> TempPasswordResponse:
    """Retrieve a temporary password by its retrieval token (one-time, admin only).

    Shared body for the deprecated GET and the POST. The caller must already have
    passed the admin dependency.

    Only the first eight characters of the handle are logged, so the application's
    own access-log record never carries the full handle via a log line. That is a
    property of the application record only: it holds for the POST operation, where
    the handle travels in the body and never reaches the request line. The
    deprecated GET operation carries the handle in the request path, which the nginx
    edge logs as ``$uri``; the token-prefix truncation above does not cover that
    (tracked as C04-5).
    """
    logger.info("Admin: retrieving temp password: token=%s...", retrieval_token[:8])
    try:
        password = await temp_password_store.retrieve(retrieval_token)
    except TempPasswordStoreUnavailableError as exc:
        raise AppException(
            code=ErrorCode.SERVICE_UNAVAILABLE,
            detail="Temporary password store is temporarily unavailable",
        ) from exc
    if password is None:
        raise AppException(
            code=ErrorCode.NOT_FOUND,
            detail="Temporary password not found or already retrieved",
        )
    return TempPasswordResponse(temp_password=password)


@router.get(
    "/temp-passwords/{retrieval_token}",
    response_model=TempPasswordResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve temporary password (admin, deprecated)",
    description=(
        "Deprecated: the retrieval handle travels in the request line, where it "
        "can reach the access log. Use POST /admin/temp-passwords instead. Removed "
        "in release 1.0.9."
    ),
    responses={**admin_responses, 503: error_503},
    deprecated=True,
)
async def retrieve_temp_password_admin_endpoint(
    retrieval_token: str,
    admin_user: AdminUser,
    temp_password_store: TempPasswordStore = Depends(get_temp_password_store),
) -> TempPasswordResponse:
    """Retrieve a temporary password by its retrieval token (one-time, admin only).

    Deprecated: the handle is carried in the path. Removal is scheduled for
    release 1.0.9; use the POST operation, which carries the handle in the body.
    """
    return await _retrieve_temp_password(retrieval_token, temp_password_store)


@router.post(
    "/temp-passwords",
    response_model=TempPasswordResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve temporary password (admin)",
    description=(
        "Returns a one-time temporary password. Admin only. The retrieval handle "
        "is carried in the request body, so it does not appear in the request line "
        "or the application access log. The password is deleted after retrieval."
    ),
    responses={**admin_responses, 503: error_503},
)
async def retrieve_temp_password_post_admin_endpoint(
    body: TempPasswordRetrievalRequest,
    admin_user: AdminUser,
    temp_password_store: TempPasswordStore = Depends(get_temp_password_store),
) -> TempPasswordResponse:
    """Retrieve a temporary password with the handle in the request body."""
    return await _retrieve_temp_password(body.retrieval_token, temp_password_store)
