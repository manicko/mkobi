"""Routes for getting dashboard aggregated data.

This module provides endpoints for:
- Getting aggregated data for dashboards
- Getting data for specific charts
- Applying filters to data

All operations require authentication and appropriate permissions.
"""

import json
import logging
from typing import Any, cast
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from mkobi.api.deps import (
    CurrentUser,
    get_data_service,
    get_db_dependency,
    get_graph_repository,
)
from mkobi.api.schemas.responses import (
    auth_protected_responses,
    error_409,
)
from mkobi.config import get_config
from mkobi.core.permissions import DashboardPermissionError, check_dashboard_access
from mkobi.db.repositories.graph_repo import GraphRepository
from mkobi.models.data import (
    AggregatedDataResponse,
    AggregatedFiltersRequest,
    GraphDataResponse,
)
from mkobi.models.enums import DashboardPermission, ErrorCode
from mkobi.models.types import ChartLayoutConfig
from mkobi.services.data_service import DataService
from mkobi.utils.exceptions import AppException

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/data", tags=["data"])


def _chart_layout(config: dict[str, object]) -> ChartLayoutConfig | None:
    """Project the graph's served ``layout`` from its stored ``config``.

    The nested ``config["layout"]`` is authoritative. The legacy top-level
    ``config["title"]`` and ``config["showlegend"]`` are lifted into the served
    layout **only** when the corresponding nested member is genuinely absent.
    Absence is a membership test on the mapping, never a truthiness test: an
    explicit nested ``showlegend: false`` or ``title: ""`` is a value and wins.
    A top-level fallback whose value is ``None`` is not lifted, because
    ``None`` is not a layout member the ``ChartLayoutConfig`` contract declares.

    The stored ``config`` is never mutated: a fresh projection dict is built and
    returned. When the projection is empty -- no nested layout and no liftable
    fallback -- ``None`` is served.

    Member types are left to Pydantic: ``GraphDataResponse`` validates the
    returned members, and the identical stored layout value is already validated
    by ``GraphRead`` on the graph read path, so this cannot newly reject a value
    the product accepts elsewhere. The final ``cast`` is therefore a documented
    narrowing of the container, not a blind pass-through.
    """
    nested = config.get("layout")
    projected: dict[str, object] = {}
    if isinstance(nested, dict):
        projected.update(nested)

    if "title" not in projected and config.get("title") is not None:
        projected["title"] = config["title"]
    if "showlegend" not in projected and config.get("showlegend") is not None:
        projected["showlegend"] = config["showlegend"]

    if not projected:
        return None
    return cast(ChartLayoutConfig, projected)


@router.get(
    "/aggregated",
    response_model=AggregatedDataResponse,
    status_code=status.HTTP_200_OK,
    summary="Get dashboard aggregated data",
    description="Returns data for all dashboard charts with applied filters.",
    responses={**auth_protected_responses, 409: error_409},
)
async def get_aggregated_data_endpoint(
    current_user: CurrentUser,
    data_service: DataService = Depends(get_data_service),
    db: AsyncSession = Depends(get_db_dependency),
    graph_repo: GraphRepository = Depends(get_graph_repository),
    dashboard_id: UUID = Query(..., description="Dashboard ID"),
    graph_id: UUID | None = Query(
        default=None,
        description="Graph ID (optional, returns all dashboard graphs if absent)",
    ),
    filters: str | None = Query(default=None, description="JSON string with filters"),
) -> AggregatedDataResponse:
    """Get aggregated data for dashboard.

    Applies filters to JSONB field dims and groups data by graph_id.

    Response format::

        {
          "graphs": [
            {
              "graph_id": "<uuid>",
              "type": "bar",
              "name": "Sales by Category",
              # Flat rows: the record's dimension and metric keys merged into
              # one dict -- there is no nested ``dims`` / ``metrics`` pair.
              "data": [{"category": "A", "revenue_sum": 1000}],
              # The POST-ALIAS keys actually present on ``data``, in first-seen
              # order. Not ``config["metrics"]``, which is the operator's
              # pre-alias input; a client applies no ``_{metric_agg}`` rule here.
              "metrics": ["revenue_sum"],
              "dimensions": ["category"],
              # Server-supplied counts. ``total_rows`` is the graph's true,
              # untruncated count; ``returned_rows`` is what landed in ``data``.
              "returned_rows": 1,
              "total_rows": 5000,
              "rows_truncated": True,
              # The graph's served layout. The stored ``config["layout"]`` is
              # authoritative; the legacy top-level ``config["title"]`` and
              # ``config["showlegend"]`` are lifted only when the nested member
              # is absent. Config-level ``xaxis`` / ``yaxis`` stay RESERVED and
              # are never lifted.
              "layout": {"title": "Sales by Category"},
              # The graph's stored ``config``, unchanged.
              "config": {"x": "category", "metrics": ["revenue"]}
            }
          ],
          # Dashboard-wide true, untruncated count; ``truncated`` is true when
          # any graph was bounded. The per-graph count is on the graph entry.
          "total_rows": 5000,
          "truncated": True
        }

    ``metrics`` and ``dimensions`` are optional with an empty default, so neither
    appears in the OpenAPI ``required`` list. A graph with no served rows serves
    ``[]`` for both and still appears, carrying its counts and an empty ``data``.

    When graph_id is provided, returns data for a single graph.
    When graph_id is absent, returns data for all graphs in the dashboard.

    Both branches share one page statement: the filtered per-chart counts and the
    bounded rows are read from the same snapshot, and each chart's rows are
    bounded by its share of ``data.max_rows_total`` in ``Graph.id`` order. A
    chart whose allocation is spent keeps its entry, its true filtered total and
    an empty ``data``; no chart is dropped.

    The all-graphs branch is bounded by ``data.max_graphs_per_dashboard``: the
    metadata read fetches at most ``ceiling + 1`` rows, and a dashboard holding
    more charts than the ceiling is refused with a ``500`` chart-limit drift
    problem before any aggregate statement. The single-graph branch is never
    ceiling-checked: it is the documented recovery path for a drifted dashboard.

    A dashboard bound to a package (`config.package_binding`) cannot be served
    by this flat projection: its rows carry a server-calculated chart result and
    a reserved coverage object the scalar `data` union has no field for. Such a
    dashboard is refused with `409 DASHBOARD_PACKAGE_QUERY_REQUIRED`, whose
    `details.use` names `POST /api/v1/dashboards/{dashboard_id}/package-query`.
    The refusal runs after authentication, filter admissibility and any supplied
    graph's ownership check, and before the first `aggregated_data` statement.

    A filtered request that selects a declared field the stored rows cannot
    address yet is refused with `409 DASHBOARD_FILTER_DIMENSION_UNAVAILABLE`
    before that package refusal. Its `details.state` is `dimension_absent` (the
    stored rows do not carry the canonical key) or `generation_mixed` (the rows
    hold both the pre-cutover bound-name key and the canonical key), the remedy
    is re-running processing, and the unfiltered read of the same dashboard is
    unaffected. A package-bound dashboard never receives it: the package refusal
    stays authoritative.

    Args:
        dashboard_id: Dashboard ID.
        graph_id: Graph ID (optional). If absent, returns all dashboard graphs.
        filters: JSON string with filters (optional). A scalar value is one
            ``->>`` equality; a list of strings is a membership union, and an
            empty list imposes no constraint.
        current_user: Current authenticated user.
        data_service: Data service (dependency injection).
        graph_repo: Graph repository for fetching graphs (dependency injection).

    Returns:
        AggregatedDataResponse: Data for charts in React (Plotly.js) format.

    Raises:
        AppException 403: If user has no read access to dashboard.
        AppException 404: If dashboard or graph not found.
        AppException 409: If the dashboard is bound to a package; the legacy
            projection cannot serve it and the package query must be used. Also
            when the selected declared filter dimension is not available in the
            stored rows yet (`DASHBOARD_FILTER_DIMENSION_UNAVAILABLE`).
        AppException 500: If the dashboard holds more charts than the configured
            chart ceiling (externally drifted data); the all-graphs read is
            refused and single-graph or graph-management access is the recovery
            path.
        AppException 422: On an invalid filters payload, or a submitted value the
            dashboard's declared filter type cannot evaluate (a stored ``range``
            is refused by name).
        AppException 500: On server error.
    """
    logger.info(
        "Aggregated data request: dashboard_id=%s, user_id=%s, filters=%s",
        dashboard_id,
        current_user.id,
        filters,
    )

    # Check that user has access to the dashboard
    if not await check_dashboard_access(
        user_id=current_user.id,
        dashboard_id=dashboard_id,
        required_permission=DashboardPermission.VIEW,
        db=db,
        role=current_user.role,
    ):
        logger.warning(
            "Access denied to dashboard: dashboard_id=%s, user_id=%s",
            dashboard_id,
            current_user.id,
        )
        raise AppException(
            code=ErrorCode.PERMISSION_DENIED,
            detail="You do not have access to this dashboard",
        )

    try:
        # Parse filters from JSON string
        parsed_filters: dict[str, Any] | None = None
        if filters:
            try:
                parsed_filters = AggregatedFiltersRequest(
                    filters=json.loads(filters)
                ).parsed
            except (json.JSONDecodeError, ValidationError) as e:
                logger.warning("Invalid filters payload")
                raise AppException(
                    code=ErrorCode.VALIDATION_ERROR,
                    detail="Invalid filters payload",
                ) from e

        caps = get_config().data

        # Read admissibility: one call covers both response shapes (with and
        # without ``graph_id``) before any branch is taken. The service holds
        # the business rule; the route keeps no logic. It runs before the
        # graph ownership check below, so an unevaluable filter answers 422
        # where a cross-dashboard ``graph_id`` would answer 404; access is
        # already checked above, so this is a disclosure ordering, not a hole.
        # The call reads the dashboard's stored config once and returns it: the
        # package-binding refusal below reuses that same value, so binding is
        # decided from one scalar projection and never from a second read.
        dashboard_config = await data_service.validate_filter_values(
            dashboard_id, parsed_filters, db
        )

        # When graph_id is provided, resolve and scope it before the managed
        # refusal, so a missing or foreign graph answers the same
        # ``GRAPH_NOT_FOUND`` for a package-bound dashboard as for any other.
        single_graph = None
        if graph_id is not None:
            # Get graph to retrieve type and name using repository
            single_graph = await graph_repo.get(id=graph_id, db=db)

            if single_graph is None:
                logger.warning("Graph not found: graph_id=%s", graph_id)
                raise AppException(
                    code=ErrorCode.GRAPH_NOT_FOUND,
                    detail="Graph not found",
                )

            # Scope the graph to the dashboard the request names. Access to the
            # parent dashboard was granted above, before this lookup, so the
            # authorization cannot be bypassed by naming another dashboard's
            # graph here. A graph that exists under a different dashboard is
            # reported as not found: to a caller who may read this dashboard it
            # must not disclose that the graph exists elsewhere, and the rows
            # read below must never cross the dashboard boundary.
            if single_graph.dashboard_id != dashboard_id:
                logger.warning(
                    "Graph does not belong to the requested dashboard: "
                    "graph_id=%s, graph_dashboard_id=%s, requested_dashboard_id=%s",
                    graph_id,
                    single_graph.dashboard_id,
                    dashboard_id,
                )
                raise AppException(
                    code=ErrorCode.GRAPH_NOT_FOUND,
                    detail="Graph not found",
                )

        # Every authentication, filter and supplied-graph answer has been given
        # above. A package-bound dashboard is refused here, before the first
        # aggregate statement: the legacy projection has no field for a managed
        # chart result or its coverage, and the refusal names the read that does
        # serve it.
        data_service.refuse_managed_legacy_read(dashboard_config)

        # One page statement serves both branches. The single-graph branch is
        # the same statement narrowed to one chart, so it allocates
        # ``LEAST(per_graph, max_total - 0)``: the per-graph cap bounded by the
        # dashboard's global ``data.max_rows_total`` budget (D1's
        # ``min(per_graph, total)``), with no per-chart consumption to
        # subtract. That is stricter than the pre-batch ``?graph_id=`` branch,
        # which passed the per-graph cap alone and let one chart exceed the
        # global budget. The branch is never chart-ceiling checked: it is the
        # documented recovery path for a drifted dashboard.
        if graph_id is not None:
            assert single_graph is not None
            pages = await data_service.get_dashboard_aggregated_page(
                dashboard_id=dashboard_id,
                db=db,
                per_graph_rows=caps.max_rows_per_graph,
                max_rows_total=caps.max_rows_total,
                filters=parsed_filters,
                graph_id=graph_id,
                config_already_validated=True,
            )
            page = pages.get(graph_id)
            data_points = page.data if page is not None else []
            total_rows = page.total_rows if page is not None else 0
            metric_keys = page.metrics if page is not None else []
            dimension_keys = page.dimensions if page is not None else []
            returned_rows = len(data_points)
            rows_truncated = total_rows > returned_rows

            logger.info(
                "Aggregated data retrieved: dashboard_id=%s, graph_id=%s, "
                "returned=%d, total=%d, truncated=%s",
                dashboard_id,
                graph_id,
                returned_rows,
                total_rows,
                rows_truncated,
            )

            # The top-level ``total_rows`` is the dashboard-wide true count on
            # both response shapes; the per-graph count stays on the graph entry.
            # Reusing the per-graph total here would label a graph count as a
            # dashboard count, since the field name is shared in the OpenAPI
            # schema (AggregatedDataResponse.total_rows).
            dashboard_total = await data_service.count_dashboard_aggregated_data(
                dashboard_id=dashboard_id,
                db=db,
                config_already_validated=True,
            )

            return AggregatedDataResponse(
                graphs=[
                    GraphDataResponse(
                        graph_id=str(graph_id),
                        type=single_graph.type,
                        name=single_graph.name,
                        data=data_points,
                        metrics=metric_keys,
                        dimensions=dimension_keys,
                        returned_rows=returned_rows,
                        total_rows=total_rows,
                        rows_truncated=rows_truncated,
                        config=single_graph.config,
                        layout=_chart_layout(single_graph.config),
                    )
                ],
                total_rows=dashboard_total,
                truncated=rows_truncated,
            )

        # When graph_id is absent, return data for all graphs in dashboard.
        # The metadata read is bounded at ``ceiling + 1`` rows so a dashboard
        # holding thousands of charts is refused without materialising them; the
        # refusal itself runs before the page statement.
        ceiling = caps.max_graphs_per_dashboard
        graphs = await graph_repo.get_by_dashboard_id(
            dashboard_id, db, limit=ceiling + 1
        )
        if len(graphs) > ceiling:
            logger.error(
                "Dashboard chart count above the configured ceiling: "
                "dashboard_id=%s, ceiling=%s",
                dashboard_id,
                ceiling,
            )
            raise AppException(
                code=ErrorCode.DASHBOARD_CHART_LIMIT_DRIFT,
                detail=(
                    f"This dashboard holds at least {ceiling + 1} charts, above "
                    f"the configured ceiling of {ceiling}. The all-graphs read is "
                    "refused for externally drifted data. Read a single chart "
                    "with ?graph_id=<graph_id> or remove charts through graph "
                    "management, then retry."
                ),
                details={
                    "observed_at_least": ceiling + 1,
                    "ceiling": ceiling,
                    "recovery": (
                        "Read one chart with ?graph_id=<graph_id>, or remove "
                        "charts through graph management, then retry the "
                        "all-graphs read."
                    ),
                },
            )

        pages = await data_service.get_dashboard_aggregated_page(
            dashboard_id=dashboard_id,
            db=db,
            per_graph_rows=caps.max_rows_per_graph,
            max_rows_total=caps.max_rows_total,
            filters=parsed_filters,
            config_already_validated=True,
        )

        graph_responses: list[GraphDataResponse] = []
        any_truncated = False
        # One entry per metadata row, always, in ``Graph.id`` order. A chart the
        # statement could not keep a row for (zero allocation or no stored rows)
        # keeps its position, its true filtered total and an empty ``data``.
        for graph_item in graphs:
            page = pages.get(graph_item.id)
            data_points = page.data if page is not None else []
            total_rows = page.total_rows if page is not None else 0
            metric_keys = page.metrics if page is not None else []
            dimension_keys = page.dimensions if page is not None else []
            returned_rows = len(data_points)
            rows_truncated = total_rows > returned_rows
            any_truncated = any_truncated or rows_truncated

            logger.info(
                "Aggregated data retrieved: dashboard_id=%s, graph_id=%s, "
                "returned=%d, total=%d, truncated=%s",
                dashboard_id,
                graph_item.id,
                returned_rows,
                total_rows,
                rows_truncated,
            )

            graph_responses.append(
                GraphDataResponse(
                    graph_id=str(graph_item.id),
                    type=graph_item.type,
                    name=graph_item.name,
                    data=data_points,
                    metrics=metric_keys,
                    dimensions=dimension_keys,
                    returned_rows=returned_rows,
                    total_rows=total_rows,
                    rows_truncated=rows_truncated,
                    config=graph_item.config,
                    layout=_chart_layout(graph_item.config),
                )
            )

        dashboard_total = await data_service.count_dashboard_aggregated_data(
            dashboard_id=dashboard_id,
            db=db,
            config_already_validated=True,
        )
        return AggregatedDataResponse(
            graphs=graph_responses,
            total_rows=dashboard_total,
            truncated=any_truncated,
        )

    except AppException:
        # Propagate application exceptions untouched so their RFC 7807 code
        # and status (e.g. VALIDATION_ERROR from an invalid filters payload)
        # reach the client instead of being wrapped as INTERNAL_ERROR. The
        # broad handler below previously swallowed this route's own
        # AppException, so an invalid filters payload answered 500.
        raise
    except ValueError as e:
        logger.warning("Error getting data: %s", e)
        raise AppException(
            code=ErrorCode.NOT_FOUND,
            detail="Requested data not found",
        ) from e
    except DashboardPermissionError as e:
        logger.warning("Access denied: %s", e)
        raise AppException(
            code=ErrorCode.PERMISSION_DENIED,
            detail="Access denied",
        ) from e
    except Exception as e:
        logger.error(
            "Error getting aggregated data for dashboard id=%s: %s",
            dashboard_id,
            e,
        )
        raise AppException(
            code=ErrorCode.INTERNAL_ERROR,
            detail="Error getting data",
        ) from e
