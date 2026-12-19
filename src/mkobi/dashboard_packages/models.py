"""Portable resource contracts, separate from persisted runtime configuration."""

from typing import Annotated, Self, cast

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    GetJsonSchemaHandler,
    SerializerFunctionWrapHandler,
    field_validator,
    model_serializer,
    model_validator,
)
from pydantic.json_schema import JsonSchemaValue
from pydantic_core import CoreSchema

from mkobi.models.enums import (
    AggregationFunctionEnum,
    DashboardPackageCapability,
    OrientationEnum,
    PackageAppendPolicy,
    PackageBindingKind,
    PackageChartKind,
    PackageControlKind,
    PackageDefaultPolicy,
    PackageDenominator,
    PackageLabelMode,
    PackageMeasureFamily,
    PackageParser,
    PackagePeriodPolicy,
    PackageProcessorVersion,
    PackageScope,
    PackageSemanticTag,
    PackageSummaryKind,
)

LocalId = Annotated[str, Field(pattern=r"^[A-Za-z][A-Za-z0-9_-]*$")]
ResourceFile = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]*\.json$")]
Label = Annotated[str, Field(min_length=1)]

#: Canonical date field stored in aggregate dims and required for date-only APPEND.
PERIOD_SOURCE_FIELD = "date"

# One retained-data rule per supported version: the number never changes meaning.
_VERSION_SEMANTICS: dict[PackageProcessorVersion, PackageSemanticTag] = {
    PackageProcessorVersion.BLANK_NUMERIC_REJECTED: PackageSemanticTag.BLANK_NUMERIC_REJECTED,
    PackageProcessorVersion.BLANK_NUMERIC_IS_NULL: PackageSemanticTag.BLANK_NUMERIC_IS_NULL,
}


class ResourceModel(BaseModel):
    """Reject unknown keys and coercion in developer-authored definitions."""

    model_config = ConfigDict(extra="forbid", strict=True, validate_default=True)


class PackageResourceFiles(ResourceModel):
    """Only declarative files within the trusted package can be referenced."""

    processing: ResourceFile
    metrics: ResourceFile
    charts: ResourceFile
    filters: ResourceFile
    layout: ResourceFile

    @model_validator(mode="after")
    def unique_files(self) -> Self:
        """Prevent two document roles from sharing a resource file."""
        _unique(list(self.model_dump().values()), "resource files")
        return self


class DashboardPackageManifest(ResourceModel):
    """Resource identity, APPEND policy and explicitly declared capabilities."""

    key: LocalId
    schema_version: Annotated[int, Field(ge=1, le=1)]
    version: Annotated[str, Field(pattern=r"^\d+\.\d+\.\d+$")]
    title: Label
    processor: LocalId
    processor_version: Annotated[int, Field(ge=1)]
    #: Required on every admitted publishable release; optional only so frozen
    #: historical fixtures and pre-policy snapshots still parse.
    append_policy: PackageAppendPolicy | None = None
    required_capabilities: list[LocalId]
    files: PackageResourceFiles

    @field_validator("required_capabilities")
    @classmethod
    def validate_required_capabilities(cls, values: list[str]) -> list[str]:
        """Accept only the typed capability vocabulary without duplicates."""
        supported = {member.value for member in DashboardPackageCapability}
        unknown = sorted({item for item in values if item not in supported})
        if unknown:
            raise ValueError("Unknown required capabilities: " + ", ".join(unknown))
        _unique(values, "required capabilities")
        return values

    @field_validator("append_policy", mode="before")
    @classmethod
    def validate_append_policy(cls, value: object) -> object:
        """Resolve the admitted token and refuse the reserved full-key policy."""
        if value is None or isinstance(value, PackageAppendPolicy):
            return value
        if value == "full_key":
            raise ValueError(
                "APPEND policy 'full_key' is not supported in this release"
            )
        if isinstance(value, str):
            try:
                return PackageAppendPolicy(value)
            except ValueError:
                return value
        return value

    @model_serializer(mode="wrap")
    def serialize_manifest(
        self, handler: SerializerFunctionWrapHandler
    ) -> dict[str, object]:
        """Omit an absent policy so frozen historical manifests stay byte-stable."""
        data: dict[str, object] = handler(self)
        if self.append_policy is None:
            data.pop("append_policy", None)
        return data

    @classmethod
    def __get_pydantic_json_schema__(
        cls,
        schema: CoreSchema,
        handler: GetJsonSchemaHandler,
    ) -> JsonSchemaValue:
        """Describe the typed field even when the serializer omits an absent value."""
        documented = dict(schema)
        documented.pop("serialization", None)
        return handler(cast(CoreSchema, documented))


class PackageProcessorContract(ResourceModel):
    """Declared retained-data semantics of one supported processor version.

    The contract is a fixed, trusted table entry; it selects behaviour and is
    never an executable path. ``processor`` names the key together with the
    semantics the number stands for, so a later version cannot silently reuse
    an earlier meaning.
    """

    processor: LocalId
    version: PackageProcessorVersion
    semantics: PackageSemanticTag

    @model_validator(mode="after")
    def validate_semantics(self) -> Self:
        """Keep each version bound to exactly one retained-data rule."""
        if _VERSION_SEMANTICS[self.version] != self.semantics:
            raise ValueError("Processor version and semantics disagree")
        return self


class PackageSourceField(ResourceModel):
    """Source name, canonical identity and parsing are separate concepts."""

    source: LocalId
    field: LocalId
    parser: PackageParser
    required: bool = True


class PackageProcessingDefinition(ResourceModel):
    """Projection, canonical preparation and retained daily base contract."""

    delimiter: Annotated[str, Field(min_length=1, max_length=1)]
    encoding: Label
    decimal_separator: Annotated[str, Field(min_length=1, max_length=1)]
    date_format: Label
    fields: list[PackageSourceField]
    derived_fields: list[LocalId]
    base_grain: list[LocalId]
    eligibility_field: LocalId | None = None
    eligibility_value: Label | None = None
    channel_suffix: Label | None = None
    unknown_prime_values: list[str] | None = None
    unknown_prime_label: Label | None = None
    ratings_are_supplied_sums: bool | None = None
    multiply_ratings_by_quantity: bool | None = None
    preserve_zero_duration: bool | None = None

    @model_validator(mode="after")
    def validate_fields(self) -> Self:
        """Reject ambiguous mappings and grain/eligibility references."""
        _unique([item.source for item in self.fields], "source fields")
        canonical = [item.field for item in self.fields] + self.derived_fields
        _unique(canonical, "canonical fields")
        _unique(self.base_grain, "base grain")
        _references(self.base_grain, set(canonical), "base grain")
        by_field = {item.field: item for item in self.fields}
        if (self.eligibility_field is None) != (self.eligibility_value is None):
            raise ValueError("Eligibility field and value must be declared together")
        if self.eligibility_field is not None:
            eligibility = by_field.get(self.eligibility_field)
            if eligibility is None or eligibility.parser != PackageParser.ELIGIBILITY:
                raise ValueError(
                    "Eligibility must reference a declared eligibility field"
                )
            if not eligibility.required:
                raise ValueError("Eligibility field must be required")
        return self


class PackageMeasureDefinition(ResourceModel):
    """One additive rating and its duration calculation family."""

    id: LocalId
    label: Label
    field: LocalId
    family: PackageMeasureFamily
    standardized: bool
    reduction: AggregationFunctionEnum


class PackageDurationFamily(ResourceModel):
    """Approved average duration uses supplied sums, regardless of selection."""

    family: PackageMeasureFamily
    raw_measure: LocalId
    standard_measure: LocalId


class PackageMetricsDefinition(ResourceModel):
    """Measure choices and the sufficient statistics required for duration."""

    default: LocalId
    measures: list[PackageMeasureDefinition]
    duration_scale_seconds: (
        Annotated[float, Field(gt=0, allow_inf_nan=False)] | None
    ) = None
    duration_families: list[PackageDurationFamily] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_measures(self) -> Self:
        """Require a unique default and valid raw/standard family pairs."""
        _unique([item.id for item in self.measures], "measure IDs")
        _unique([item.field for item in self.measures], "measure fields")
        _unique([item.family for item in self.duration_families], "duration families")
        by_id = {item.id: item for item in self.measures}
        _references([self.default], set(by_id), "default measure")
        for pair in self.duration_families:
            _references(
                [pair.raw_measure, pair.standard_measure],
                set(by_id),
                "duration measures",
            )
            raw, standard = by_id[pair.raw_measure], by_id[pair.standard_measure]
            if (
                raw.standardized
                or not standard.standardized
                or raw.family != pair.family
                or standard.family != pair.family
            ):
                raise ValueError(
                    "Duration requires raw and standardized measures in one family"
                )
        if any(item.reduction != AggregationFunctionEnum.SUM for item in self.measures):
            raise ValueError("Packaged rating bases must be additive sums")
        return self


class PackageScatterDefinition(ResourceModel):
    """Nonlinear calculation order and missing-value semantics for AWW."""

    threshold_filter: LocalId
    threshold_comparison: Annotated[str, Field(pattern=r"^strictly_greater$")]
    numerator: Annotated[str, Field(pattern=r"^all_period_ratings$")]
    pool_before_threshold: bool
    zero_qualifying_weeks: Annotated[str, Field(pattern=r"^undefined$")]
    summaries: list[PackageSummaryKind]
    summary_population: Annotated[str, Field(pattern=r"^display_groups$")]
    others_counted_once: bool
    exclude_undefined_aww: bool
    include_zero_week_counts: bool
    focal_highlight: bool
    business_timezone: Label
    include_current_partial_week: bool
    current_rows_through_reference_date: bool
    previous_year_through_matching_iso_week: bool
    missing_period: Annotated[str, Field(pattern=r"^unavailable$")]


class PackageChartDefinition(ResourceModel):
    """Local chart identity, retained grain and explicit presentation semantics."""

    id: LocalId
    code: Annotated[str, Field(pattern=r"^G\d{2}$")]
    stored_graph: LocalId | None = None
    title: Label
    kind: PackageChartKind
    orientation: OrientationEnum
    period: PackagePeriodPolicy
    dimensions: list[LocalId]
    measure_ids: list[LocalId]
    segment_field: LocalId | None = None
    denominator: PackageDenominator
    segment_labels: PackageLabelMode
    show_totals: bool = False
    show_duration_average: bool = False
    previous_year_total_line: bool = False
    prior_to_current_arrows: bool = False
    missing_comparison: Annotated[str, Field(pattern=r"^unavailable$")] = "unavailable"
    scatter: PackageScatterDefinition | None = None

    @property
    def stored_graph_key(self) -> str:
        """The stored graph this chart publishes into; a bare chart keeps its own id."""
        return self.stored_graph if self.stored_graph is not None else self.id

    @property
    def is_duration_profile(self) -> bool:
        return (
            self.kind == PackageChartKind.STACKED_BAR
            and self.period == PackagePeriodPolicy.PROFILE_YEAR
            and self.denominator == PackageDenominator.DISPLAY_GROUP
            and self.segment_field == "duration_seconds"
        )

    @property
    def is_observed_scatter(self) -> bool:
        return (
            self.kind == PackageChartKind.SCATTER
            and self.period == PackagePeriodPolicy.PROFILE_YEAR
            and self.denominator == PackageDenominator.OBSERVED_WEEKS
        )

    @model_validator(mode="after")
    def validate_calculation(self) -> Self:
        """Keep special calculations attached to their declared capabilities."""
        _unique(self.dimensions, "chart dimensions")
        _unique(self.measure_ids, "chart measures")
        if not self.measure_ids:
            raise ValueError("Chart must bind at least one measure")
        if self.period == PackagePeriodPolicy.COMPARABLE_YTD and (
            self.kind != PackageChartKind.GROUPED_BAR
            or self.denominator != PackageDenominator.NONE
            or self.segment_field is not None
        ):
            raise ValueError(
                "Comparable YTD requires a grouped bar without a segment or denominator"
            )
        if self.denominator == PackageDenominator.OBSERVED_WEEKS:
            if (
                not self.is_observed_scatter
                or self.segment_field is not None
                or self.scatter is not None
                or self.prior_to_current_arrows
            ):
                raise ValueError(
                    "Observed weeks require profile scatter without segments, legacy settings or arrows"
                )
        elif (self.kind == PackageChartKind.SCATTER) != (self.scatter is not None):
            raise ValueError(
                "Scatter capability and calculation must be declared together"
            )
        if self.previous_year_total_line and self.kind != PackageChartKind.BAR_LINE:
            raise ValueError("Previous-year total line requires bar_line capability")
        return self


class PackageFilterDefinition(ResourceModel):
    """Control identity, canonical binding and exact affected chart set."""

    id: LocalId
    label: Label
    kind: PackageControlKind
    binding: PackageBindingKind
    field: LocalId | None = None
    parameter: LocalId | None = None
    scope: PackageScope
    chart_ids: list[LocalId]
    required: bool = False
    multiple: bool = False
    default: str | Annotated[float, Field(allow_inf_nan=False)] | list[str] | None = (
        None
    )
    default_policy: PackageDefaultPolicy | None = None
    minimum: Annotated[float, Field(ge=0, allow_inf_nan=False)] | None = None
    options_from_data: bool = True
    exclude_own_selection_from_options: bool = True
    empty_means_all: bool = False
    unselected_label: Label | None = None
    select_all_and_clear: bool = False
    synchronized_slider: bool = False

    @model_validator(mode="after")
    def validate_binding(self) -> Self:
        """Prevent display/parameter controls from masquerading as row filters."""
        _unique(self.chart_ids, "filter chart references")
        if not self.chart_ids:
            raise ValueError("Control must affect at least one chart")
        if self.binding in (PackageBindingKind.ROW, PackageBindingKind.DISPLAY_GROUP):
            if self.field is None or self.parameter is not None:
                raise ValueError("Row/display control requires only a canonical field")
        elif self.parameter is None or self.field is not None:
            raise ValueError("Measure/parameter control requires only a parameter")
        if self.binding == PackageBindingKind.DISPLAY_GROUP and (
            not self.multiple or self.unselected_label is None or self.empty_means_all
        ):
            raise ValueError("Display grouping must pool every unselected value")
        if self.kind == PackageControlKind.NUMBER and (
            self.binding != PackageBindingKind.PARAMETER
            or self.minimum is None
            or not isinstance(self.default, float)
            or self.default < self.minimum
        ):
            raise ValueError(
                "Numeric parameter requires a finite nonnegative default and minimum"
            )
        return self


class PackageLayoutSection(ResourceModel):
    """Ordered chart row with optional shared controls."""

    id: LocalId
    chart_ids: Annotated[list[LocalId], Field(min_length=1, max_length=2)]
    filter_ids: list[LocalId]
    heading: Label | None = None

    @model_serializer(mode="wrap")
    def serialize_section(
        self, handler: SerializerFunctionWrapHandler
    ) -> dict[str, object]:
        """Omit an absent heading from the frozen legacy layout document."""
        data: dict[str, object] = handler(self)
        if self.heading is None:
            data.pop("heading", None)
        return data

    @classmethod
    def __get_pydantic_json_schema__(
        cls,
        schema: CoreSchema,
        handler: GetJsonSchemaHandler,
    ) -> JsonSchemaValue:
        """Describe the typed fields even when the serializer omits the heading."""
        documented = dict(schema)
        documented.pop("serialization", None)
        return handler(cast(CoreSchema, documented))


class PackageLayoutDefinition(ResourceModel):
    """Desktop paired/wide rows, stacked in the same order on narrow screens."""

    top_filter_ids: list[LocalId]
    sections: list[PackageLayoutSection]
    stack_on_narrow_screens: bool


class DashboardPackageDefinition(ResourceModel):
    """One fully validated package, before any runtime provisioning."""

    manifest: DashboardPackageManifest
    processing: PackageProcessingDefinition
    metrics: PackageMetricsDefinition
    charts: list[PackageChartDefinition]
    filters: list[PackageFilterDefinition]
    layout: PackageLayoutDefinition

    @model_validator(mode="after")
    def validate_references(self) -> Self:
        """Reject duplicates, dangling references and inconsistent control scopes."""
        _unique([item.id for item in self.charts], "chart IDs")
        _unique([item.code for item in self.charts], "chart codes")
        _unique([item.id for item in self.filters], "filter IDs")
        _unique([item.id for item in self.layout.sections], "layout section IDs")
        fields = {item.field for item in self.processing.fields}
        canonical = fields | set(self.processing.derived_fields)
        measures = {item.id for item in self.metrics.measures}
        charts = {item.id: item for item in self.charts}
        filters = {item.id: item for item in self.filters}
        entity_scope_v2 = (
            DashboardPackageCapability.ENTITY_SCOPE_V2
            in self.manifest.required_capabilities
        )
        for measure in self.metrics.measures:
            mapped = next(
                (
                    item
                    for item in self.processing.fields
                    if item.field == measure.field
                ),
                None,
            )
            if (
                mapped is None
                or mapped.parser != PackageParser.DECIMAL
                or not mapped.required
            ):
                raise ValueError("Measure must bind a required decimal source field")
        for chart in self.charts:
            _references(chart.dimensions, canonical, "chart dimensions")
            _references(chart.measure_ids, measures, "chart measures")
            if (
                chart.period == PackagePeriodPolicy.COMPARABLE_YTD
                and not entity_scope_v2
            ):
                raise ValueError(
                    "Comparable YTD requires the entity_scope_v2 capability"
                )
            if chart.is_observed_scatter and not entity_scope_v2:
                raise ValueError(
                    "Observed-week scatter requires the entity_scope_v2 capability"
                )
            if chart.segment_field is not None:
                _references(
                    [chart.segment_field], set(chart.dimensions), "chart segment"
                )
            if not set(self.processing.base_grain).issubset(chart.dimensions):
                raise ValueError("Every chart must retain the common daily base grain")
            if chart.scatter is not None:
                _references(
                    [chart.scatter.threshold_filter], set(filters), "scatter threshold"
                )
                threshold = filters[chart.scatter.threshold_filter]
                if (
                    threshold.kind != PackageControlKind.NUMBER
                    or chart.id not in threshold.chart_ids
                ):
                    raise ValueError(
                        "Scatter threshold requires a bound numeric control"
                    )
        for control in self.filters:
            _references(control.chart_ids, set(charts), "filter charts")
            if control.field is not None:
                _references([control.field], canonical, "filter fields")
            if control.binding == PackageBindingKind.MEASURE:
                if (
                    not isinstance(control.default, str)
                    or control.default not in measures
                ):
                    raise ValueError("Measure control default must reference a measure")
            if control.scope == PackageScope.PROFILE and any(
                charts[key].period != PackagePeriodPolicy.PROFILE_YEAR
                for key in control.chart_ids
            ):
                raise ValueError(
                    "Profile control cannot affect charts outside the profile group"
                )
        _unique(self.layout.top_filter_ids, "top controls")
        _references(self.layout.top_filter_ids, set(filters), "top controls")
        placed_charts: list[str] = []
        placed_filters = list(self.layout.top_filter_ids)
        for section in self.layout.sections:
            _references(section.chart_ids, set(charts), "layout charts")
            _references(section.filter_ids, set(filters), "layout controls")
            placed_charts.extend(section.chart_ids)
            placed_filters.extend(section.filter_ids)
        _unique(placed_charts, "chart placements")
        _unique(placed_filters, "control placements")
        if set(placed_charts) != set(charts) or set(placed_filters) != set(filters):
            raise ValueError("Layout must place every chart and control exactly once")
        validate_date_only_period_source(self)
        return self

    @model_validator(mode="after")
    def validate_stored_graph_identities(self) -> Self:
        """Charts may share one stored graph only when they declare one data identity."""
        identities: dict[
            str, tuple[bool, tuple[str, ...], tuple[str, ...], OrientationEnum]
        ] = {}
        for chart in self.charts:
            identity = stored_graph_identity(chart)
            if identities.setdefault(chart.stored_graph_key, identity) != identity:
                raise ValueError(
                    "Charts sharing a stored graph must declare one data identity"
                )
        return self


def _unique(values: list[str], context: str) -> None:
    """Reject ambiguous local identities."""
    if len(values) != len(set(values)):
        raise ValueError(f"Duplicate {context}")


def chart_matches_base_grain(
    chart: PackageChartDefinition, processing: PackageProcessingDefinition
) -> bool:
    """Return whether a chart retains exactly the processing base grain set."""
    return frozenset(chart.dimensions) == frozenset(processing.base_grain)


def chart_is_period_source(
    chart: PackageChartDefinition, definition: DashboardPackageDefinition
) -> bool:
    """Return whether a chart is an exact canonical date-only period source."""
    return (
        PERIOD_SOURCE_FIELD in definition.processing.base_grain
        and chart_matches_base_grain(chart, definition.processing)
    )


def resolve_period_source_chart(
    definition: DashboardPackageDefinition,
) -> PackageChartDefinition | None:
    """Return the first declared exact base-grain chart, or ``None``."""
    return next(
        (
            chart
            for chart in definition.charts
            if chart_is_period_source(chart, definition)
        ),
        None,
    )


def validate_date_only_period_source(definition: DashboardPackageDefinition) -> None:
    """Refuse a date-only package without one canonical resolvable period source."""
    if definition.manifest.append_policy is not PackageAppendPolicy.DATE_ONLY:
        return
    processing = definition.processing
    base_grain = list(processing.base_grain)
    chart_ids = ", ".join(chart.id for chart in definition.charts) or "<none>"
    if PERIOD_SOURCE_FIELD not in base_grain:
        raise ValueError(
            "Date-only APPEND requires the canonical date field "
            f"{PERIOD_SOURCE_FIELD!r} in the processing base grain {base_grain!r}; "
            f"chart ids: {chart_ids}"
        )
    date_source = next(
        (item for item in processing.fields if item.field == PERIOD_SOURCE_FIELD),
        None,
    )
    if (
        date_source is None
        or date_source.parser != PackageParser.DATE
        or not date_source.required
    ):
        raise ValueError(
            "Date-only APPEND requires the canonical date field "
            f"{PERIOD_SOURCE_FIELD!r} mapped to a required date parser"
        )
    if resolve_period_source_chart(definition) is None:
        summaries = (
            ", ".join(
                f"{chart.id} (dimensions={list(chart.dimensions)!r})"
                for chart in definition.charts
            )
            or "<none>"
        )
        raise ValueError(
            "Date-only APPEND requires one chart whose dimension set equals the "
            f"processing base grain {base_grain!r}; no matching chart among: "
            f"{summaries}"
        )


def stored_graph_identity(
    chart: PackageChartDefinition,
) -> tuple[bool, tuple[str, ...], tuple[str, ...], OrientationEnum]:
    """The graph identity two charts sharing one stored graph must agree on.

    These are exactly the projected host fields: the graph type (scatter or bar),
    the retained dimensions, the measured fields and the orientation. Display
    name and title are presentation, not identity.
    """
    return (
        chart.kind == PackageChartKind.SCATTER,
        tuple(chart.dimensions),
        tuple(chart.measure_ids),
        chart.orientation,
    )


def _references(values: list[str], available: set[str], context: str) -> None:
    """Validate canonical and local references before a package can be used."""
    missing = set(values) - available
    if missing:
        raise ValueError(f"Unknown {context}: {', '.join(sorted(missing))}")
