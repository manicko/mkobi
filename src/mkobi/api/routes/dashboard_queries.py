"""Managed dashboard package-query route.

One POST endpoint returns one coherent managed generation: every requested chart
and contextual option page, calculated inside a dedicated Repeatable Read
snapshot owned by :class:`DashboardQueryService`. The request's authenticated
actor UUID is the only thing taken from the auth request session; the managed
query never reads or commits that session's transaction.
"""

import logging
from uuid import UUID

from fastapi import APIRouter, Depends, status

from mkobi.api.deps import CurrentUser, get_dashboard_query_service
from mkobi.api.schemas.responses import auth_protected_responses
from mkobi.models.dashboard_query import (
    DashboardPackageQueryRequest,
    DashboardPackageQueryResponse,
)
from mkobi.services.dashboard_query_service import DashboardQueryService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/dashboards", tags=["dashboard-queries", "dashboards"])


@router.post(
    "/{dashboard_id}/package-query",
    response_model=DashboardPackageQueryResponse,
    status_code=status.HTTP_200_OK,
    summary="Calculate managed dashboard charts and contextual options",
    description=(
        "Returns one coherent generation of calculated charts, contextual "
        "options, coverage metadata and the shared resource/measure/control "
        "context for a managed dashboard package."
    ),
    responses=auth_protected_responses,
)
async def package_query_endpoint(
    dashboard_id: UUID,
    request: DashboardPackageQueryRequest,
    current_user: CurrentUser,
    service: DashboardQueryService = Depends(get_dashboard_query_service),
) -> DashboardPackageQueryResponse:
    """Calculate every requested chart and option page for a managed dashboard.

    The authenticated actor's UUID is the sole input taken from the request
    session; the service re-authorizes VIEW inside its own Repeatable Read
    snapshot and owns that snapshot's lifecycle. ``AppException`` propagates
    untouched so its RFC 7807 code and status (404/403/422/409/503) reach the
    client rather than being wrapped as a generic error.

    Args:
        dashboard_id: Target dashboard identifier.
        request: Closed managed package-query request.
        current_user: Authenticated actor (its UUID scopes authorization).
        service: Managed query service (dependency injection).

    Returns:
        DashboardPackageQueryResponse: One generation of chart and option results.
    """
    logger.info(
        "Managed package query: dashboard_id=%s, user_id=%s, charts=%s, options=%s",
        dashboard_id,
        current_user.id,
        request.chart_ids,
        [option.control_id for option in request.options],
    )
    # The service owns authorization and the snapshot; the route adds no logic
    # and lets AppException propagate for the registered RFC 7807 handler.
    return await service.query(dashboard_id, request)
