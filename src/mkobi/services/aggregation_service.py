"""Aggregation service for per-chart Polars GROUP BY operations.

Provides data aggregation logic for dashboard graphs using Polars DataFrames.
Performs GROUP BY with graph dimensions and dashboard filter dimensions.
"""

import logging
import math
from typing import Any

import polars as pl

from mkobi.data.processing.aggregate_transforms import AGG_FUNC_MAP
from mkobi.models.enums import AggregationFunctionEnum, ErrorCode
from mkobi.models.graph import GraphRead
from mkobi.models.filters import FilterRead
from mkobi.utils.exceptions import AppException

logger = logging.getLogger(__name__)


def _resolve_metric_agg(metric_agg: AggregationFunctionEnum | str) -> AggregationFunctionEnum:
    """Normalise and validate an aggregation function name.

    Accepts either an :class:`AggregationFunctionEnum` member or the stored
    string. The string is normalised (``strip()`` + ``lower()``) and resolved
    against the enum. An unrecognised name **fails loudly** with
    :class:`AppException` and ``VALIDATION_ERROR`` rather than silently falling
    back to ``sum`` under the requested name (DP-018).

    Args:
        metric_agg: Aggregation function as an enum member or a string.

    Returns:
        The matching AggregationFunctionEnum member.

    Raises:
        AppException: If the name is not a member of AggregationFunctionEnum.
    """
    if isinstance(metric_agg, AggregationFunctionEnum):
        return metric_agg
    normalised = str(metric_agg).strip().lower()
    try:
        return AggregationFunctionEnum(normalised)
    except ValueError:
        raise AppException(
            code=ErrorCode.VALIDATION_ERROR,
            detail=f"Unsupported aggregation function: '{metric_agg}'",
        ) from None


def _coerce_dim_value(value: Any) -> str | int | float | bool | None:
    """Convert a Polars value to a JSON-safe native Python type.

    Converts date/datetime types to ISO format strings, leaves native scalars
    (int, float, bool) as-is, and maps a missing or non-finite value to
    ``None`` -- i.e. a real JSON ``null``, kept **distinct** from the empty
    string ``""`` (DP-103). Collapsing ``None`` and ``""`` onto one value made
    the stored row identity non-injective: two logically distinct categories
    shared one row, so an APPEND upsert silently replaced one group's aggregate
    with the other's. A non-finite float (``nan``, ``inf``, ``-inf``) is not a
    meaningful dimension and is collapsed to the same ``null`` identity rather
    than falling through to the string ``"nan"`` (which would collide with a
    literal ``"nan"`` text dimension).

    Native scalars are preserved **here** because this layer builds the
    aggregate record; the stored-row identity is enforced one layer down, in
    ``data/storage/manager.py::_canonicalize_dims``, which maps every scalar
    dimension value to its canonical stored form at the write path. That
    canonical form is the shared rule in
    ``utils/dimension_identity.py::render_dimension_scalar`` -- the same
    function the read path applies to a filter value (DP-205) -- and this
    function deliberately does **not** apply it: rendering here would replace
    the native number the aggregate record is built from with text, and the
    storage layer stays the only placement where the rendered value and the
    ``((dims)::text)`` conflict target are provably identical. Chart order does
    NOT depend on these native types: it is set upstream by
    :meth:`_apply_chart_sorting` on the Polars frame, before coercion, and no
    frontend code sorts on a dim value.
    """
    if value is None:
        return None
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, (int, float, bool)):
        return value
    if hasattr(value, "isoformat"):
        return str(value.isoformat())
    return str(value)


# Bounds for the declared-field preflight detail. The durable column is
# ``processing_logs.detail`` (``String(1000)``); both the chart list and each
# chart's field list are capped so the composed detail stays small before the
# write-time cap.
_MAX_MISSING_CHART_NAMES = 20
_MAX_MISSING_FIELD_NAMES_PER_GRAPH = 10


def _missing_declared_fields_detail(
    missing_by_graph: list[tuple[str, list[str]]],
) -> str:
    """Build the failure detail for charts whose declared fields are absent.

    A declared graph dimension or metric that does not exist in the
    post-transform frame is a configuration/data mismatch: the chart cannot be
    built from this upload as it is configured. The run fails before either
    write table is cleared, so the previously published aggregate rows and
    filter options are preserved, and this detail names every affected chart and
    the fields each one is missing. It carries identifiers only -- never file
    contents.

    The output is deterministic: charts are listed in sorted name order and each
    chart's fields are sorted. Both lists are bounded so the composed detail
    fits ``processing_logs.detail`` (``String(1000)``).

    Args:
        missing_by_graph: ``(graph_name, missing_field_names)`` pairs, one per
            chart that declares at least one absent field.

    Returns:
        A bounded, human-readable detail naming the affected charts and fields.
    """
    ordered = sorted(missing_by_graph, key=lambda item: item[0])
    shown_charts = ordered[:_MAX_MISSING_CHART_NAMES]
    parts: list[str] = []
    for graph_name, fields in shown_charts:
        ordered_fields = sorted(fields)
        shown_fields = ordered_fields[:_MAX_MISSING_FIELD_NAMES_PER_GRAPH]
        field_text = ", ".join(f"'{name}'" for name in shown_fields)
        remaining_fields = len(ordered_fields) - len(shown_fields)
        if remaining_fields > 0:
            field_text = f"{field_text}, and {remaining_fields} more"
        parts.append(f"chart '{graph_name}' is missing {field_text}")
    summary = "; ".join(parts)
    remaining_charts = len(ordered) - len(shown_charts)
    if remaining_charts > 0:
        summary = f"{summary}; and {remaining_charts} more chart(s)"
    return (
        "Declared chart fields are absent from the transformed data: "
        f"{summary}. The upload was not applied; existing data was kept."
    )


class AggregationService:
    """Service for aggregating data for dashboard graphs.

    Performs per-chart GROUP BY aggregation using Polars.
    Each unique combination of dimensions becomes one row with aggregated metrics.
    """

    def __init__(self) -> None:
        """Initialize aggregation service."""
        logger.info("AggregationService initialized")

    async def aggregate_for_dashboard(
        self,
        df: pl.DataFrame,
        graphs: list[GraphRead],
        dashboard_filters: list[FilterRead],
        metric_agg: AggregationFunctionEnum | str = "sum",
        canonical_fields: dict[str, str] | None = None,
    ) -> list[dict[str, Any]]:
        """Aggregate data for each graph in dashboard.

        Args:
            df: Polars DataFrame with source data (post-transform frame).
            graphs: List of GraphRead models for the dashboard.
            dashboard_filters: List of FilterRead models for the dashboard.
            metric_agg: Aggregation function as an AggregationFunctionEnum
                member or its string value (default: "sum").
            canonical_fields: Optional canonical filter name -> frame column map.
                Applied only to dashboard filter names when they supply the
                effective grouping; graph dimensions are never alias-mapped.

        Returns:
            List of dicts with {dashboard_id, graph_id, dims: {native types}, metrics: {}}.

        Raises:
            AppException: If ``metric_agg`` is not a recognised function, or if a
                declared graph dimension or metric is absent from ``df``. The
                latter fails with ``PROCESSING_EMPTY_SELECTION`` naming every
                affected graph and the fields it is missing, before any write.
        """
        agg_enum = _resolve_metric_agg(metric_agg)
        agg_name = agg_enum.value
        field_names = canonical_fields or {}
        dashboard_filter_dim_names = [
            field_names.get(f.name, f.name) for f in dashboard_filters
        ]

        # Preflight: every declared graph dimension and metric must exist in the
        # post-transform frame before any intersection. A declared field that is
        # absent is a configuration/data mismatch -- the chart cannot be built
        # from this upload as configured -- so the run fails here, naming every
        # affected graph and the fields it is missing, BEFORE either write table
        # is cleared. An empty declared dimension list and an empty declared
        # metric list are both valid for validation and never raise. Dashboard
        # filter names are resolved only for the effective grouping below and
        # introduce no failure class here; graph dimensions are never
        # alias-mapped.
        frame_columns = set(df.columns)
        missing_by_graph: list[tuple[str, list[str]]] = []
        for graph in graphs:
            declared = list(dict.fromkeys([*graph.dimensions, *graph.metrics]))
            missing = sorted(f for f in declared if f not in frame_columns)
            if missing:
                missing_by_graph.append((graph.name, missing))
        if missing_by_graph:
            raise AppException(
                code=ErrorCode.PROCESSING_EMPTY_SELECTION,
                detail=_missing_declared_fields_detail(missing_by_graph),
            )

        results: list[dict[str, Any]] = []

        for graph in graphs:
            # Collect columns for GROUP BY from graph dimensions and dashboard
            # filters. De-duplicate in first-seen order so a filter named like a
            # graph dimension does not repeat the key (Polars DuplicateError);
            # graph dimensions stay ahead of filter-only names.
            groupby_cols = list(
                dict.fromkeys(
                    d
                    for d in (graph.dimensions + dashboard_filter_dim_names)
                    if d in frame_columns
                )
            )

            # Collect metric columns that exist in the frame. De-duplicate in
            # first-seen order (a metric declared twice must not alias twice) but
            # never merge with the group-by list: a column may legitimately be
            # both a dimension and a metric.
            metric_cols = list(
                dict.fromkeys(m for m in graph.metrics if m in frame_columns)
            )

            # Skip the chart when the effective grouping is empty (no declared
            # dimension and no filter supplies a grain). This is not a failure
            # here: the worker guard turns a chart that produced no rows into a
            # refused run, which also covers this shape and any other empty
            # selection.
            if not groupby_cols or not metric_cols:
                logger.warning(
                    "Skipping graph %s - no valid groupby or metric columns", graph.id
                )
                continue

            # Build aggregation expressions for metrics. The function map is
            # consumed from data/processing/aggregate_transforms.py::AGG_FUNC_MAP,
            # which already implements all ten AggregationFunctionEnum members.
            # The value is keyed by the enum and called with a column name.
            agg_exprs = [
                AGG_FUNC_MAP[agg_enum](m).alias(f"{m}_{agg_name}") for m in metric_cols
            ]

            # Perform GROUP BY aggregation
            result = df.group_by(groupby_cols).agg(agg_exprs)

            # Apply sorting based on graph configuration
            result = self._apply_chart_sorting(
                result,
                x_col=graph.config.get("x") if graph.config else None,
                color_col=graph.config.get("color") if graph.config else None,
                metric_cols=metric_cols,
                metric_agg=agg_name,
            )

            # Convert each row to record dict with coerced dimensions
            for row in result.to_dicts():
                dims = {col: _coerce_dim_value(row[col]) for col in groupby_cols}
                # Exclude helper columns (like _color_total) from metrics output
                metrics = {
                    k: v for k, v in row.items()
                    if k not in groupby_cols and not k.startswith("_")
                }
                record = {
                    "dashboard_id": graph.dashboard_id,
                    "graph_id": graph.id,
                    "dims": dims,
                    "metrics": metrics,
                }
                results.append(record)

        return results

    async def extract_filter_values(
        self,
        aggregated_records: list[dict[str, Any]],
        dashboard_filter_names: list[str],
        canonical_fields: dict[str, str] | None = None,
    ) -> dict[str, list[str | int | float | bool]]:
        """Extract distinct values for each filter dimension from aggregated records.

        A ``None`` dimension value (a stored JSON ``null``, read back as Python
        ``None``) is **skipped**: it is not a meaningful filter value, and
        including it would raise ``TypeError`` in the ``sorted()`` below
        (comparing ``None`` to ``str``) and would otherwise persist the literal
        string ``"None"`` at the worker's ``str()`` step (DP-103). The null
        value is simply absent from the returned list; the declared
        ``FilterValue`` type is deliberately unchanged.

        Args:
            aggregated_records: List of aggregated data records.
            dashboard_filter_names: List of filter dimension names.

        Returns:
            Dict with {filter_name: [sorted unique values preserving native types]},
            excluding null values.
        """
        field_names = canonical_fields or {}
        # Initialize sets for each filter name
        value_sets: dict[str, set[Any]] = {
            name: set() for name in dashboard_filter_names
        }

        # Collect values from each record's dims. A JSON-null dimension (Python
        # None) is skipped so it never reaches sorted() (mixing None and str
        # raises TypeError) and never becomes the string "None".
        for record in aggregated_records:
            dims = record.get("dims", {})
            for filter_name in dashboard_filter_names:
                column = field_names.get(filter_name, filter_name)
                if column in dims:
                    value = dims[column]
                    if value is not None:
                        value_sets[filter_name].add(value)

        # Return sorted lists with native types preserved
        # Empty string ("") needs special handling for sorting
        return {
            name: sorted(list(values), key=lambda v: (isinstance(v, str), v))
            for name, values in value_sets.items()
        }

    def _apply_chart_sorting(
        self,
        df: pl.DataFrame,
        x_col: str | None,
        color_col: str | None,
        metric_cols: list[str],
        metric_agg: str,
    ) -> pl.DataFrame:
        """Apply chart-specific sorting to aggregated DataFrame.

        Sorts data for proper visualization in stacked bar charts:
        - X-axis (e.g., month_label) sorted chronologically using year/month columns
        - Color dimension (e.g., brand) sorted by total metric volume (descending)

        For stacked bar charts in Plotly, the trace order determines stacking.
        The first trace appears at the bottom. We sort by color_total descending
        first, then by x-axis ascending, so larger values appear first (bottom of stack).

        Args:
            df: Aggregated DataFrame.
            x_col: X-axis column name.
            color_col: Color dimension column name.
            metric_cols: List of metric column names.
            metric_agg: Aggregation function used.

        Returns:
            Sorted DataFrame.
        """
        if x_col is None:
            return df

        # For color dimension sorting by metric total
        # Calculate and add _color_total column for sorting
        if color_col and color_col in df.columns and metric_cols:
            primary_metric = f"{metric_cols[0]}_{metric_agg}"
            if primary_metric in df.columns:
                # Calculate total metric per color value
                color_totals = df.group_by(color_col).agg(
                    pl.col(primary_metric).sum().alias("_color_total")
                )
                # Join totals back to main dataframe
                df = df.join(color_totals, on=color_col, how="left")
                logger.debug(
                    "Applied color total calculation for sorting: %s",
                    color_col,
                )

        # Build sort columns: sort by color_total desc, then x-axis asc
        # This ensures: larger values at bottom, chronological x order within each color
        sort_columns: list[str] = []
        descending_flags: list[bool] = []

        # X-axis ascending (chronological) - year/month columns
        x_sort_cols: list[str] = []
        x_sort_desc: list[bool] = []
        if "year" in df.columns and "month" in df.columns:
            x_sort_cols.extend(["year", "month"])
            x_sort_desc.extend([False, False])
        elif x_col in df.columns:
            x_sort_cols.append(x_col)
            x_sort_desc.append(False)

        # Build final sort: color_total first (if present), then x-axis
        if "_color_total" in df.columns:
            sort_columns.append("_color_total")
            descending_flags.append(True)  # Descending for larger at bottom
            sort_columns.extend(x_sort_cols)
            descending_flags.extend(x_sort_desc)
            logger.debug(
                "Applying sort: _color_total(desc), then x-axis(asc) for color sort"
            )
        elif x_sort_cols:
            sort_columns.extend(x_sort_cols)
            descending_flags.extend(x_sort_desc)
            logger.debug("Applying x-axis sort only: %s(asc)", x_sort_cols)

        if sort_columns:
            df = df.sort(sort_columns, descending=descending_flags)

        return df
