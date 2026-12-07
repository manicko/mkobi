"""Concrete types to replace Any.

Contains TypedDict and Pydantic models for typing structures
that previously used dict[str, Any] or Any.
"""

from typing import Any, TypedDict

from pydantic import BaseModel, ConfigDict, Field

from mkobi.models.enums import AggregationFunctionEnum, BarmodeEnum, OrientationEnum, YoyModeEnum
from mkobi.models.transformation_configs import (
    AggregationConfig as TransformationAggregationConfig,
)
from mkobi.models.transformation_configs import (
    CustomMetricConfig,
    FilterConfig,
    ShareConfig,
    YoyConfig,
)


# ==================== Aggregated Data Types ====================


class DimensionData(TypedDict, total=False):
    """Dimension data for aggregated records."""

    year: int
    month: int
    category: str
    brand: str
    region: str
    # Additional fields may be present
    # depending on dashboard configuration


class MetricData(TypedDict, total=False):
    """Metric data for aggregated records."""

    value: float
    sum: float
    avg: float
    count: int
    min: float
    max: float
    # Additional metrics


class AggregatedRecordModel(BaseModel):
    """Pydantic model for aggregated data record."""

    dims: dict[str, int | float | str] = Field(default_factory=dict)
    metrics: dict[str, int | float | str] = Field(default_factory=dict)

    model_config = {"extra": "allow"}


# ==================== Filter Types ====================


class FilterCondition(TypedDict):
    """Data filter condition."""

    field: str
    operator: str  # ">=", "<=", "==", "!=", ">", "<"
    value: int | str | float


class ChartFilterConfig(TypedDict):
    """Filter configuration for chart."""

    year: int | None
    category: str | None
    brand: str | None
    region: str | None
    filters: dict[str, list[str | int]]  # Additional filters


# ==================== Transformation Types ====================


class TransformationConfig(TypedDict):
    """Data transformation configuration."""

    type: str  # "filter", "map", "derive", etc.
    condition: dict[str, dict[str, int | float | str]]  # Example: {"year": {"$gte": 2020}}


class AggregationConfig(TypedDict):
    """Aggregation configuration."""

    type: str  # "sum", "avg", "count", "min", "max"
    field: str


class ProcessingConfigData(TypedDict):
    """Data processing configuration."""

    transformations: list[TransformationConfig] | None
    aggregations: list[AggregationConfig] | None
    groupby: list[str] | None
    filters: list[FilterCondition] | None
    metrics: list[dict[str, str]] | None  # {"name": "...", "type": "...", "field": "..."}


# ==================== Graph Config Types ====================


class AxisConfig(TypedDict, total=False):
    """Chart axis configuration.

    The **active** axis caption key is ``title``: the client's converter reads
    it (``chartConversion.ts::toLayoutAxis`` builds ``{title, type, range}``).

    ``label`` is a **reserved compatibility field**. It is declared, validated,
    stored and returned on the wire, but the converter never reads it, so a
    stored ``label`` has no effect on the rendered axis. ``title`` already
    represents the same setting; write ``title`` to caption an axis.
    """

    title: str
    label: str  # RESERVED compatibility field: the converter reads title only
    range: list[float] | None
    type: str | None  # "linear", "log", "date", etc.


class ChartLayoutConfig(TypedDict, total=False):
    """Chart layout configuration."""

    title: str
    xaxis: AxisConfig | None
    yaxis: AxisConfig | None
    showlegend: bool
    height: int
    width: int
    template: str | None


class YoYConfig(TypedDict, total=False):
    """Year-over-year comparison settings."""

    enabled: bool
    metric: str
    mode: YoyModeEnum  # YoyModeEnum.PERCENT or YoyModeEnum.ABSOLUTE
    year_field: str


class SortConfig(TypedDict, total=False):
    """Sorting configuration for chart axes."""

    by: str  # Dimension or metric column to sort by
    direction: str  # "asc" or "desc"


class GraphConfigDict(TypedDict, total=False):
    """Declared vocabulary of a graph's ``config`` field.

    This ``TypedDict`` is the write-boundary contract for ``config``: it is the
    set ``_DECLARED_GRAPH_CONFIG_KEYS`` refuses against, and it governs both
    ``GraphCreate`` and ``GraphUpdate``. The two readers of these keys today are
    ``services/aggregation_service.py`` (``x``, ``color``) and the client's
    ``ChartRenderer.tsx`` (``x``, ``color``, ``metrics``, ``orientation``,
    ``barmode``).

    The contract keys are ``x, y, color, metrics, orientation, barmode, title,
    showlegend``. ``x``, ``color``, ``metrics``, ``orientation`` and ``barmode``
    are read by ``ChartRenderer`` as named above. ``y`` names a single legacy
    measure column and is consulted last: the client resolves a chart's measures
    from the served measure list, then from the configured ``metrics`` observed
    on the served rows, then from ``config.y``, and only then from the literal
    ``y`` when that column is observed
    (``frontend/src/features/dashboards/ui/charts/chartStates.ts::resolveMeasureColumns``).
    ``title`` and ``showlegend`` are the config-level twins of
    ``ChartLayoutConfig.title`` / ``ChartLayoutConfig.showlegend``. They act as
    **layout fallbacks**: ``api/routes/data.py::_chart_layout`` lifts them into
    the served ``layout`` only when the corresponding nested
    ``config["layout"]`` member is genuinely absent (membership, not
    falsiness). An explicit nested value -- ``showlegend: false`` or
    ``title: ""`` -- wins, and the stored ``config`` is never mutated.

    RESERVED (adjudication ``D-16-1``): ``yoy``, ``secondary_y``, ``xaxis``,
    ``yaxis``, ``sort_x``, ``sort_color``. These keys are declared, validated at
    the request boundary, stored and returned on read, but read by nothing in
    ``src/`` or ``frontend/src/`` today. By that ruling they are deliberately
    neither deleted nor silently ignored.

    ``layout`` is the authored layout object. ``api/routes/data.py::_chart_layout``
    projects it into ``models/data.py::GraphDataResponse.layout``, which the
    client reads in ``ChartRenderer.tsx::convertChartLayoutToPlotly``.

    ``xaxis`` / ``yaxis`` stay reserved, deliberately unwired (Decision 1 of
    residual block ``R2``): the renderer reads the response's ``layout`` field
    only, nothing in this repository writes a config-level axis, and lifting
    would create a second naming path for the same value with no producer.

    The axis caption inside ``xaxis`` / ``yaxis`` is ``AxisConfig.title``; its
    sibling ``AxisConfig.label`` is a **reserved compatibility field** (see
    ``AxisConfig``), so ``title`` remains the active caption key.

    ``GraphConfigModel`` (below) mirrors this vocabulary; when one gains a key
    the other must too.
    """

    x: str | None
    y: str | None
    color: str | None
    # Metric column names for the client's trace builder; the dev seeder also
    # stores this key, so it must be declared for the read path to round-trip.
    metrics: list[str] | None
    # Bar trace orientation ("v"/"h") and bar grouping mode.
    orientation: OrientationEnum | None
    barmode: BarmodeEnum | None
    # Legend visibility at the config level (the layout twin lives on
    # ``ChartLayoutConfig.showlegend``).
    showlegend: bool | None
    xaxis: AxisConfig | None  # RESERVED: deliberately unwired (Decision 1, R2)
    yaxis: AxisConfig | None  # RESERVED: deliberately unwired (Decision 1, R2)
    title: str | None
    # Read into GraphDataResponse.layout by api/routes/data.py.
    layout: ChartLayoutConfig | None
    yoy: YoYConfig | None  # RESERVED: no consumer yet
    secondary_y: list[str] | None  # RESERVED: no consumer yet
    # Sorting configuration
    sort_x: SortConfig | None  # RESERVED: no consumer yet. Sorts x-axis values.
    sort_color: SortConfig | None  # RESERVED: no consumer yet. Sorts color values.


# ==================== Filter Config Types ====================


class FilterConfigDict(TypedDict, total=False):
    """Filter configuration (config field).

    The ``options`` and ``default`` members admit every shape this repository
    has stored: historical scalar options, the current ``{label, value}``
    entries (CHT-013) and scalar defaults including numeric zero, floats and
    booleans. The widening is internal typing/validation only -- it never
    rewrites a stored value and never refuses one that was accepted before --
    because a prepared ``FilterRead`` must tolerate a stored labeled option
    instead of raising while the projection is assembled. The normalized,
    published form of these members is ``models/dashboard.EffectiveFilters``.
    """

    field: str  # Field for filtering
    source: str  # "dims", "metrics", "custom"
    multi: bool  # Multiple selection
    type: str | None  # Declared input type ("select", "multiselect", "date").
    #   "range" is RETIRED and inert: no control renders it, no value
    #   evaluates it, and it is refused by name on both a dashboard
    #   save and the aggregate read. The FilterType.RANGE member and
    #   the filter_type PostgreSQL label remain until phase 14 (C14-17).
    options: list[str | int | float | bool | dict[str, Any]] | None
    default: str | int | float | bool | list[str | int | float | bool] | None


# ==================== Processing Settings Types ====================


# ==================== Auth Token Types ====================


class TokenData(TypedDict):
    """JWT token data."""

    user_id: str
    email: str
    role: str
    exp: int | None


class LoginResponse(TypedDict):
    """Response on successful login."""

    access_token: str
    token_type: str
    expires_in: int | None


# ==================== Metadata Types ====================


class ChartMetadata(TypedDict, total=False):
    """Chart metadata."""

    graph_id: str
    graph_name: str
    count: int
    total: float | None


class ProcessingResultData(TypedDict, total=False):
    """Processing result data."""

    columns: list[str]
    rows: int
    dashboard_id: int
    preview: list[dict[str, int | float | str]] | None


# ==================== Pydantic Models for Runtime Validation ====================


class DimensionModel(BaseModel):
    """Pydantic model for dimensions."""

    year: int | None = None
    month: int | None = None
    category: str | None = None
    brand: str | None = None
    region: str | None = None

    model_config = {"extra": "allow"}


class MetricModel(BaseModel):
    """Pydantic model for metrics."""

    value: float | None = None
    sum: float | None = None
    avg: float | None = None
    count: int | None = None
    min: float | None = None
    max: float | None = None

    model_config = {"extra": "allow"}


class GraphConfigModel(BaseModel):
    """Pydantic model for chart configuration.

    Mirrors the declared vocabulary of :class:`GraphConfigDict` **including its
    RESERVED classification**; see that class for the statement. Kept in step
    with it so a runtime consumer of this model sees the same keys the request
    boundary accepts.
    """

    x: str | None = None
    y: str | None = None
    color: str | None = None
    metrics: list[str] | None = None
    orientation: OrientationEnum | None = None
    barmode: BarmodeEnum | None = None
    showlegend: bool | None = None
    xaxis: AxisConfig | None = None
    yaxis: AxisConfig | None = None
    title: str | None = None
    layout: ChartLayoutConfig | None = None
    yoy: YoYConfig | None = None
    secondary_y: list[str] | None = None
    # Sorting configuration
    sort_x: SortConfig | None = None
    sort_color: SortConfig | None = None

    model_config = {"extra": "allow"}


class FilterConfigModel(BaseModel):
    """Pydantic model for filter configuration.

    Mirrors :class:`FilterConfigDict`, including its widened ``options`` and
    ``default`` members. It is not the authority for the stored shape; it is
    referenced nowhere in ``src/`` and is kept in step only so a future reader
    of the mirror sees the same vocabulary as the ``TypedDict``.
    """

    field: str | None = None
    source: str | None = None
    multi: bool = False
    type: str | None = None
    options: list[str | int | float | bool | dict[str, Any]] | None = None
    default: str | int | float | bool | list[str | int | float | bool] | None = None

    model_config = {"extra": "allow"}


class ProcessingSettingsModel(BaseModel):
    """Pydantic model for processing settings.

    The single, strict settings boundary. Every key it declares is a processing
    setting, and an unknown key is rejected at the request boundary instead of
    being silently dropped.

    Read directly by ``workers/data_worker.py::_run_with_transaction``: the CSV
    parsing group (``separator``, ``encoding``, ``column_types``,
    ``required_columns``, ``decimal_separator``, ``date_format``), the frame
    reshaping group (``renames``, ``computed_fields``) and the aggregation
    default (``metric_agg``).

    Reached through ``ProcessingConfig(**processing_config_dict)``: the
    transformation group (``filters``, ``groupby``, ``aggregations``,
    ``sort_by``, ``descending``, ``limit``, ``yoy_config``, ``share_config``,
    ``custom_metrics``, ``metrics``).

    ``loader``, ``date_column`` and ``timezone`` are accepted compatibility
    keys with no worker behaviour: read by nothing in ``src/``, kept because the
    dev seeder writes ``date_column`` and stored payloads may carry them.
    Year-over-year configuration lives in ``yoy_config`` and reads its own
    ``year_column``/``month_column``. No default is given to ``timezone``,
    ``encoding`` or ``separator``: a default the stored column never had would
    make a read model assert something the database does not say.
    """

    # CSV parsing (worker read)
    separator: str | None = None
    encoding: str | None = None
    column_types: dict[str, str] | None = None
    required_columns: list[str] | None = None
    decimal_separator: str | None = None
    date_format: str | None = None

    # Frame reshaping (worker read)
    renames: dict[str, str] | None = None
    computed_fields: list[CustomMetricConfig] | None = None

    # Aggregation defaults (worker read)
    metric_agg: AggregationFunctionEnum | None = None

    # Transformations (reached via ProcessingConfig)
    filters: list[FilterConfig] | None = None
    groupby: list[str] | None = None
    aggregations: list[TransformationAggregationConfig] | None = None
    sort_by: list[str] | None = None
    descending: bool | None = None
    limit: int | None = None
    yoy_config: YoyConfig | None = None
    share_config: ShareConfig | None = None
    custom_metrics: list[CustomMetricConfig] | None = None
    metrics: list[dict[str, str]] | None = None

    # Declared but read by nothing in src/ (kept for the seeder's stored shape)
    loader: str | None = None
    date_column: str | None = None
    timezone: str | None = None

    model_config = ConfigDict(extra="forbid")



