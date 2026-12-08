"""Admin routes for user management and registration requests."""

import logging
from typing import Any, NoReturn
from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from mkobi.api.deps import (
    AdminUser,
    get_auth_service,
    get_db_dependency,
    get_redis_client_dependency,
    get_registration_request_repository,
    get_temp_password_store,
    get_user_service,
)
from mkobi.api.schemas.responses import (
    admin_responses,
    error_403_permission_denied,
    error_422_invalid_role,
    error_503,
)
from mkobi.core.security import RevocationStoreUnavailableError, revoke_all_user_tokens
from mkobi.core.temp_password_store import (
    TempPasswordStore,
    TempPasswordStoreUnavailableError,
)
from mkobi.db.repositories.registration_request_repo import (
    RegistrationRequestRepository,
)
from mkobi.interfaces import IUserService
from mkobi.interfaces.repository_interfaces import (
    RegistrationTransition,
    RegistrationTransitionOutcome,
)
from mkobi.models.auth import (
    CredentialIssuedResponse,
    RegistrationRequestItem,
    SuccessResponse,
    TempPasswordResponse,
    TempPasswordRetrievalRequest,
)
from mkobi.models.enums import ErrorCode, RegistrationStatus
from mkobi.models.list_pagination import list_limit_query, list_skip_query
from mkobi.models.user import UserRead, UserUpdateActiveRequest, UserUpdateRequest
from mkobi.services.auth_service import AuthService
from mkobi.utils.exceptions import AppException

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
    skip: int = list_skip_query(),
    limit: int = list_limit_query(),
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
    responses={
        **admin_responses,
        403: error_403_permission_denied,
        422: error_422_invalid_role,
        503: error_503,
    },
)
async def update_user_role_admin_endpoint(
    user_id: UUID,
    user_data: UserUpdateRequest,
    admin_user: AdminUser,
    user_service: IUserService = Depends(get_user_service),
    db: AsyncSession = Depends(get_db_dependency),
) -> UserRead:
    """Update user role (admin endpoint)."""
    logger.info(
        "Admin: updating user role: id=%s, new_role=%s", user_id, user_data.role
    )
    try:
        updated = await user_service.update_user_role(
            user_id=user_id, role=user_data.role, db=db
        )
        if updated is None:
            raise AppException(
                code=ErrorCode.USER_NOT_FOUND,
                detail="User not found",
                details={"user_id": str(user_id)},
            )
        return updated
    except AppException:
        # A typed business refusal (for example the last-active-admin invariant)
        # must reach the HTTP contract unchanged; the generic arms below are for
        # unexpected failures only.
        raise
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
    responses={
        **admin_responses,
        403: error_403_permission_denied,
        503: error_503,
    },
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
    except AppException:
        # O1: re-raise before the generic arm so a typed refusal (the
        # last-active-admin invariant's PERMISSION_DENIED) and the bounded-lock
        # SERVICE_UNAVAILABLE problem both reach the HTTP contract unchanged
        # instead of being re-wrapped as INTERNAL_ERROR.
        raise
    except ValueError as e:
        # A residual per-row refusal from the service must not surface as a
        # 500. Map it to the documented 403 with a fixed detail; the internal
        # value stays in the operator log.
        logger.warning("User cannot be deleted: id=%s: %s", user_id, e)
        raise AppException(
            code=ErrorCode.PERMISSION_DENIED,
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
    description=(
        "Deactivates or reactivates a user. Deactivation withdraws every "
        "existing session; reactivation requires a fresh sign-in because the "
        "withdrawal cutoff is preserved. Admin only."
    ),
    responses={
        **admin_responses,
        403: error_403_permission_denied,
        503: error_503,
    },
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
    settings = get_config()
    try:
        if user_data.is_active:
            # A true inactive-to-active transition: establish the cutoff before
            # the service commits the active state. The pre-read decides whether
            # this is a transition; an already-active account is left untouched.
            current = await user_service.get_user_by_id(user_id=user_id, db=db)
            if current is not None and current.is_active is False:
                try:
                    await revoke_all_user_tokens(
                        redis_client=redis_client,
                        user_id=user_id,
                        access_ttl=settings.jwt.access_token_expire_minutes * 60,
                        refresh_ttl=settings.jwt.refresh_token_expire_minutes * 60,
                    )
                except RevocationStoreUnavailableError as cutoff_error:
                    logger.error(
                        "Reactivation refused: withdrawal cutoff could not be "
                        "established, account left inactive: id=%s: %s",
                        user_id,
                        cutoff_error,
                    )
                    raise AppException(
                        code=ErrorCode.SERVICE_UNAVAILABLE,
                        detail=(
                            "User could not be reactivated because the token "
                            "revocation store is unavailable, so the withdrawal "
                            "cutoff could not be confirmed. The account remains "
                            "inactive; retry the activation."
                        ),
                    ) from cutoff_error

        # The service commits the new active state on success.
        updated = await user_service.update_user_active_status(
            user_id=user_id, is_active=user_data.is_active, db=db
        )
        if updated is None:
            raise AppException(
                code=ErrorCode.USER_NOT_FOUND,
                detail="User not found",
                details={"user_id": str(user_id)},
            )

        if not user_data.is_active:
            # Deactivation: the inactive state is already durable. The
            # withdrawal write is a separate, non-transactional step; its fault
            # is reported as a partial state rather than a database error, and
            # the committed deactivation stands.
            try:
                await revoke_all_user_tokens(
                    redis_client=redis_client,
                    user_id=user_id,
                    access_ttl=settings.jwt.access_token_expire_minutes * 60,
                    refresh_ttl=settings.jwt.refresh_token_expire_minutes * 60,
                )
            except RevocationStoreUnavailableError as revoke_error:
                logger.error(
                    "Deactivation committed but token revocation failed: id=%s: %s",
                    user_id,
                    revoke_error,
                )
                raise AppException(
                    code=ErrorCode.SERVICE_UNAVAILABLE,
                    detail=(
                        "User was deactivated successfully, but revoking the "
                        "user's tokens failed because the token revocation store "
                        "is unavailable. The account is inactive, but existing "
                        "sessions could not be confirmed revoked; retry the "
                        "deactivation."
                    ),
                ) from revoke_error
            logger.info("All tokens revoked for deactivated user: id=%s", user_id)

        return updated
    except AppException:
        raise
    except Exception as e:
        # This rollback can only undo work done before the service's commit. Once
        # update_user_active_status has committed, the change stands and this
        # rollback cannot take it back; it is still correct for a failure inside
        # the service before that commit, where the session may need one.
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
    responses={**admin_responses, 503: error_503},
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
        user_id,
        admin_user.email,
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
        except RevocationStoreUnavailableError as revoke_error:
            logger.error(
                "Password reset committed but token revocation failed: id=%s: %s",
                user_id,
                revoke_error,
            )
            raise AppException(
                code=ErrorCode.SERVICE_UNAVAILABLE,
                detail=(
                    "Password was reset successfully, but revoking the user's "
                    "sessions failed because the token revocation store is "
                    "unavailable; a second reset is required."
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
    skip: int = list_skip_query(),
    limit: int = list_limit_query(),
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


def _raise_for_registration_transition(
    transition: RegistrationTransition,
    request_id: UUID,
) -> NoReturn:
    """Map a non-claimed registration transition to the endpoint's refusal."""
    if transition.outcome is RegistrationTransitionOutcome.ABSENT:
        raise AppException(
            code=ErrorCode.NOT_FOUND,
            detail="Registration request not found",
            details={"request_id": str(request_id)},
        )
    raise AppException(
        code=ErrorCode.DUPLICATE_RESOURCE,
        detail="Registration request is not pending",
    )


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
) -> CredentialIssuedResponse:
    """Approve registration request (admin endpoint)."""
    logger.info("Admin: approving registration request: id=%s", request_id)
    try:
        # The service claims the pending transition before provisioning; a
        # competing decision comes back as a typed refusal instead of a second
        # read-then-write in this handler.
        result = await auth_service.approve_registration_request(
            request_id=request_id,
            admin_user_id=admin_user.id,
            db=db,
        )
        if isinstance(result, RegistrationTransition):
            await db.rollback()
            _raise_for_registration_transition(result, request_id)

        return CredentialIssuedResponse(**result)
    except AppException:
        raise
    except Exception as e:
        await db.rollback()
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
        transition = await repo.update_status(
            request_id=request_id,
            status=RegistrationStatus.REJECTED,
            db=db,
            reviewed_by=admin_user.id,
        )
        if not transition.is_claimed:
            await db.rollback()
            _raise_for_registration_transition(transition, request_id)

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
# While the GET serves, the application access log redacts its handle segment
# (``core/logging_config.py``); the edge proxy log is plan 10's to redact.


async def _retrieve_temp_password(
    retrieval_token: str,
    temp_password_store: TempPasswordStore,
    admin_user_id: UUID,
) -> TempPasswordResponse:
    """Retrieve a temporary password by its retrieval token (one-time, admin only).

    Shared body for the deprecated GET and the POST. The caller must already have
    passed the admin dependency.

    Nothing about the handle or the credential is ever logged here: not the whole
    value, not a prefix of it. The only identifiers a record may carry are the
    administrator's id and the outcome, which is enough to audit who collected a
    credential and whether that succeeded. The application access log is redacted
    separately, by a filter installed on the logging handlers, because the
    deprecated GET operation still puts the handle in the request line. That
    filter is what covers the request path; this function's own records carry no
    handle at all.
    """
    try:
        password = await temp_password_store.retrieve(retrieval_token)
    except TempPasswordStoreUnavailableError as exc:
        logger.warning(
            "Admin temp password retrieval failed: admin_user_id=%s outcome=store_unavailable",
            admin_user_id,
        )
        raise AppException(
            code=ErrorCode.SERVICE_UNAVAILABLE,
            detail="Temporary password store is temporarily unavailable",
        ) from exc
    if password is None:
        logger.info(
            "Admin temp password retrieval failed: admin_user_id=%s outcome=not_found_or_retrieved",
            admin_user_id,
        )
        raise AppException(
            code=ErrorCode.NOT_FOUND,
            detail="Temporary password not found or already retrieved",
        )
    logger.info(
        "Admin temp password retrieval succeeded: admin_user_id=%s outcome=retrieved",
        admin_user_id,
    )
    return TempPasswordResponse(temp_password=password)


@router.get(
    "/temp-passwords/{retrieval_token}",
    response_model=TempPasswordResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve temporary password (admin, deprecated)",
    description=(
        "Deprecated: the retrieval handle travels in the request line, where the "
        "edge proxy's access log can record it; the application's own access log "
        "redacts the handle. Use POST /admin/temp-passwords instead. Removed "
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
    return await _retrieve_temp_password(
        retrieval_token, temp_password_store, admin_user.id
    )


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
    return await _retrieve_temp_password(
        body.retrieval_token, temp_password_store, admin_user.id
    )
