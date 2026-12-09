"""Shared OpenAPI response schemas for error documentation.

Provides reusable response dictionaries for documenting common error responses
in FastAPI route decorators following RFC 9457 Problem Details format.

The generic ``error_*`` entries carry only a description and the shared
``ErrorResponse`` model. Where an operation answers a *stable* refusal code that
a client may branch on, the targeted entries below add a ``code`` example while
keeping the same RFC 9457 wire shape: a JSON ``example`` is merged beside the
``$ref`` schema, and the ``install_problem_json_openapi`` hook renames the media
type to ``application/problem+json`` at document-generation time.
"""

from typing import Any

from mkobi.models.enums import ErrorCode
from mkobi.models.error_response import ErrorResponse


def _problem_example(
    code: ErrorCode,
    detail: str,
    title: str,
    status: int,
) -> dict[str, Any]:
    """Build one RFC 9457 problem-details example for a stable error code."""
    return {
        "type": f"https://api.mkobi.com/errors/{code.value.lower()}",
        "title": title,
        "status": status,
        "detail": detail,
        "code": code.value,
    }


def _error_response(
    description: str,
    *,
    example: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a FastAPI ``responses`` entry that keeps the shared error model.

    ``model`` lets FastAPI inject the ``ErrorResponse`` ``$ref``; ``content``
    supplies the code example beside it, which the media-type hook then serves
    under ``application/problem+json``.
    """
    response: dict[str, Any] = {"description": description, "model": ErrorResponse}
    if example is not None:
        response["content"] = {"application/json": {"example": example}}
    return response


# Reusable error response schema for OpenAPI documentation
error_400 = {
    "description": "Bad Request - Invalid input data",
    "model": ErrorResponse,
}

error_401 = {
    "description": "Unauthorized - Authentication required or invalid credentials",
    "model": ErrorResponse,
}

error_403 = {
    "description": "Forbidden - Insufficient permissions",
    "model": ErrorResponse,
}

error_404 = {
    "description": "Not Found - Resource does not exist",
    "model": ErrorResponse,
}

error_409 = {
    "description": (
        "Conflict - The current resource state conflicts with the request: a "
        "duplicate, a dashboard that must be read through the package query, or "
        "a declared filter dimension that the stored rows cannot address yet "
        "pending a rebuild"
    ),
    "model": ErrorResponse,
}

error_422 = {
    "description": "Unprocessable Content - Validation error",
    "model": ErrorResponse,
}

error_429 = {
    "description": "Too Many Requests - Rate limit exceeded",
    "model": ErrorResponse,
}

error_500 = {
    "description": "Internal Server Error",
    "model": ErrorResponse,
}

error_503 = {
    "description": "Service Unavailable - Upstream dependency unreachable",
    "model": ErrorResponse,
}

# A capacity refusal is temporary: the staging volume cannot currently accept
# the declared bytes. The declared response carries the same ``Retry-After``
# header the upload routes set on the wire, so a generated client can publish a
# finite retry interval. It is deliberately distinct from ``error_503``: routes
# that only report an unreachable dependency publish no retry interval.
#
# The legacy upload route answers this same 503 entry for either retryable
# capacity refusal it can produce: ``UPLOAD_STORAGE_UNAVAILABLE`` (the staging
# volume cannot hold the bytes) or ``UPLOAD_QUEUE_UNAVAILABLE`` (the shared RQ
# queue is at its admission depth). FastAPI ``responses`` is keyed by status, so
# one entry names both codes rather than a second ``503:`` key silently
# overwriting it.
error_503_storage_unavailable = {
    "description": (
        "Service Unavailable - Upload capacity cannot currently accept the "
        "request (UPLOAD_STORAGE_UNAVAILABLE or UPLOAD_QUEUE_UNAVAILABLE); "
        "retry after the Retry-After interval"
    ),
    "model": ErrorResponse,
    "headers": {
        "Retry-After": {
            "description": "Seconds to wait before retrying the upload",
            "schema": {"type": "integer", "minimum": 1},
        },
    },
}

# The managed admission routes (finalize/load) answer the queue-pressure
# refusal only. One shared entry keeps the retry surface identical on both.
error_503_queue_unavailable = {
    "description": (
        "Service Unavailable - The shared queue is at its admission depth "
        "(UPLOAD_QUEUE_UNAVAILABLE); retry after the Retry-After interval"
    ),
    "model": ErrorResponse,
    "headers": {
        "Retry-After": {
            "description": "Seconds to wait before retrying the upload",
            "schema": {"type": "integer", "minimum": 1},
        },
    },
}

error_413 = {
    "description": "Payload Too Large - File size exceeds limit",
    "model": ErrorResponse,
}

error_415 = {
    "description": "Unsupported Media Type - Invalid file type",
    "model": ErrorResponse,
}

# Targeted 403/404 entries for operations whose refusal code is stable enough
# that a client branches on it. The status stays 403/404; only the code differs.
#
# ``error_403_insufficient_permissions`` has no layout consumer after task 290
# moved the three layout writes to ``error_403_permission_denied`` (register row
# DP-12-C). It stays exported: ``docs/08-security/error-format.md`` documents it
# as the vocabulary for the remaining role-prerequisite routes (``/admin``,
# ``/users``, dashboard create, package catalog).

error_403_insufficient_permissions = _error_response(
    "Forbidden - The caller's role does not satisfy the route prerequisite "
    "(INSUFFICIENT_PERMISSIONS)",
    example=_problem_example(
        ErrorCode.INSUFFICIENT_PERMISSIONS,
        "Admin access required",
        "Insufficient permissions",
        403,
    ),
)

error_403_permission_denied = _error_response(
    "Forbidden - Authorization policy denied the request or an administrative "
    "invariant refused the transition (PERMISSION_DENIED)",
    example=_problem_example(
        ErrorCode.PERMISSION_DENIED,
        "You do not have access to this resource",
        "Permission denied",
        403,
    ),
)

error_404_layout = _error_response(
    "Not Found - The layout does not exist, or (for a non-administrator) it is "
    "an unbound draft that must not be enumerated (LAYOUT_NOT_FOUND)",
    example=_problem_example(
        ErrorCode.LAYOUT_NOT_FOUND,
        "Layout not found",
        "Layout not found",
        404,
    ),
)

error_404_access_grant = _error_response(
    "Not Found - The dashboard does not exist, or the referenced user was "
    "removed before the grant committed (DASHBOARD_NOT_FOUND / USER_NOT_FOUND)",
    example=_problem_example(
        ErrorCode.USER_NOT_FOUND,
        "User not found",
        "User not found",
        404,
    ),
)

error_422_invalid_role = _error_response(
    "Unprocessable Content - The request body failed validation at the boundary "
    "(VALIDATION_ERROR); an invalid role is rejected here before the handler"
    " runs",
    example=_problem_example(
        ErrorCode.VALIDATION_ERROR,
        "Request validation failed",
        "Validation error",
        422,
    ),
)

# Auth endpoints - public endpoints (no auth required for some, but can return 401/422).
# Only ``POST /auth/refresh`` can answer 503 when the revocation store is
# unreachable, so that route unpacks 503 in its own decorator rather than this
# shared dict. The other public routes fail closed on a Redis fault and answer
# 429, so declaring 503 here would misdocument their OpenAPI surface.
auth_public_responses = {
    401: error_401,
    422: error_422,
    429: error_429,
    500: error_500,
}

# Auth endpoints - protected endpoints (require authentication). Every route
# behind ``get_current_user_dependency`` can now answer 503 when the revocation
# store is unreachable, so 503 is declared here too.
auth_protected_responses = {
    401: error_401,
    403: error_403,
    404: error_404,
    422: error_422,
    429: error_429,
    500: error_500,
    503: error_503,
}

# Admin endpoints
admin_responses = {
    401: error_401,
    403: error_403,
    404: error_404,
    422: error_422,
    429: error_429,
    500: error_500,
}

# Resource endpoints (CRUD with specific resources)
resource_responses = {
    400: error_400,
    401: error_401,
    403: error_403,
    404: error_404,
    409: error_409,
    422: error_422,
    429: error_429,
    500: error_500,
}

__all__ = [
    "error_400",
    "error_401",
    "error_403",
    "error_404",
    "error_409",
    "error_413",
    "error_415",
    "error_422",
    "error_429",
    "error_500",
    "error_503",
    "error_403_insufficient_permissions",
    "error_403_permission_denied",
    "error_404_layout",
    "error_404_access_grant",
    "error_422_invalid_role",
    "error_503_storage_unavailable",
    "error_503_queue_unavailable",
    "auth_public_responses",
    "auth_protected_responses",
    "admin_responses",
    "resource_responses",
]
