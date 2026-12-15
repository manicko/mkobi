"""Closed request, generation, scope, row and option contracts for managed dashboard queries.

The managed query surface is deliberately one route returning one coherent
generation: an activated resource definition snapshot, the current published
data state and every requested chart/option page, all read inside a single
Repeatable Read snapshot. These models are the wire and internal boundary: no
unconstrained ``Any`` payload escapes, every numerical output rejects
NaN/infinity, and an unavailable value is ``null`` paired with an explicit
:class:`DashboardQueryValueReason`.

A known numerical zero is always a real ``0``; the reasons exist only for
genuinely unavailable values (no data, a zero denominator, an undefined
average, a missing ISO week). See
``.ai/problems/01_theiss_real_data_dashboard_spec.md`` for the confirmed rules.
"""

from datetime import date
from enum import StrEnum
from typing import Annotated, Literal, cast
from uuid import UUID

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
    DashboardQueryAnnotationKind,
    DashboardQueryCoverage,
    DashboardQueryDimensionMode,
    DashboardQueryGroupKind,
    DashboardQueryRowStatus,
    DashboardQueryValueReason,
    PackageBindingKind,
    PackageChartKind,
    PackageControlKind,
    PackageDefaultPolicy,
    PackageDenominator,
    PackageMeasureFamily,
    PackagePeriodPolicy,
    PackageScope,
)

# Request bounds. They mirror the accepted payload conventions: 256 characters
# per value matches ``models/data.py::MAX_FILTER_VALUE_LENGTH``; the count bounds
# cap a single request well below any realistic dashboard size.
MAX_CHART_IDS = 64
MAX_OPTION_CONTROLS = 8
MAX_SELECTION_VALUES = 10_000
MAX_VALUE_LENGTH = 256
MAX_REQUEST_BYTES = 1024 * 1024
MAX_OPTION_PAGE_LIMIT = 200
DEFAULT_OPTION_PAGE_LIMIT = 100

Finite = Annotated[float, Field(allow_inf_nan=False)]
NonNegativeFinite = Annotated[float, Field(ge=0, allow_inf_nan=False)]
BoundedValue = Annotated[str, Field(min_length=1, max_length=MAX_VALUE_LENGTH)]


class QueryContract(BaseModel):
    """Closed, frozen contract: unknown keys and coercion are refused."""

    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


class _QueryResponseContract(QueryContract):
    """Document the model fields when a wrap serializer only omits optional keys."""

    @classmethod
    def __get_pydantic_json_schema__(
        cls,
        schema: CoreSchema,
        handler: GetJsonSchemaHandler,
    ) -> JsonSchemaValue:
        documented = dict(schema)
        model = documented
        if schema["type"] == "function-after":
            # ChartResult's after-validator wraps the model schema.
            model = dict(schema["schema"])
            documented["schema"] = model
        model.pop("serialization", None)
        return handler(cast(CoreSchema, documented))


class ExpectedGeneration(QueryContract):
    """The complete generation a client expects, compared all-or-none.

    A ``None`` ``published_revision`` means "no data has been published yet",
    which is deliberately distinct from revision ``1`` (the first publication).
    The value is complete or absent; a partial object is refused by the closed
    model, so a stale client cannot accidentally match a half-filled request.
    """

    published_revision: int | None = Field(default=None, ge=1)
    reset_epoch: int = Field(ge=0)
    definition_revision: int = Field(ge=1)
    fingerprint: str = Field(min_length=1)


class QueryDateInterval(QueryContract):
    """Inclusive typed date interval; reversed or half-specified is refused."""

    start: date
    end: date

    @model_validator(mode="after")
    def ordered(self) -> "QueryDateInterval":
        if self.start > self.end:
            raise ValueError("date interval start must not be after end")
        return self


class QueryOptionControl(QueryContract):
    """One requested option page; the caller addresses a known control id."""

    model_config = ConfigDict(json_schema_mode_override="validation")

    control_id: BoundedValue
    offset: int = Field(default=0, ge=0)
    limit: int = Field(
        default=DEFAULT_OPTION_PAGE_LIMIT, ge=1, le=MAX_OPTION_PAGE_LIMIT
    )
    search: BoundedValue | None = None

    @model_serializer(mode="wrap")
    def serialize_option(
        self, handler: SerializerFunctionWrapHandler
    ) -> dict[str, object]:
        """Keep absent search out of the V1 normalized request bytes."""
        values: dict[str, object] = handler(self)
        if "search" not in self.model_fields_set:
            values.pop("search", None)
        return values


class QueryEntityScope(QueryContract):
    """V2 market categories and display selection in one real entity dimension."""

    dimension_mode: DashboardQueryDimensionMode
    category_ids: list[BoundedValue] = Field(
        default_factory=list, max_length=MAX_SELECTION_VALUES
    )
    entity_ids: list[BoundedValue] = Field(
        default_factory=list, max_length=MAX_SELECTION_VALUES
    )

    @field_validator("category_ids", "entity_ids")
    @classmethod
    def unique_values(cls, values: list[str]) -> list[str]:
        """Keep exact canonical values while treating each selection as a set."""
        return list(dict.fromkeys(values))


class DashboardPackageQueryRequest(QueryContract):
    """One bounded request for charts and/or contextual option discovery.

    ``chart_ids`` omitted means "all charts"; an empty list means "no charts"
    (an options-only discovery request). ``audience`` is required for any chart
    query and may be omitted only for an options-only request. Every other field
    is optional and resolves to the frozen resource default.
    """

    model_config = ConfigDict(json_schema_mode_override="validation")

    chart_ids: list[BoundedValue] | None = Field(default=None, max_length=MAX_CHART_IDS)
    measure: BoundedValue | None = None
    audience: BoundedValue | None = None
    category: BoundedValue | None = None
    advertisers: list[BoundedValue] = Field(
        default_factory=list, max_length=MAX_SELECTION_VALUES
    )
    date_interval: QueryDateInterval | None = None
    display_brands: list[BoundedValue] = Field(
        default_factory=list, max_length=MAX_SELECTION_VALUES
    )
    profile_year: int | None = None
    all_profile_years: bool = False
    active_week_threshold: NonNegativeFinite | None = None
    options: list[QueryOptionControl] = Field(
        default_factory=list, max_length=MAX_OPTION_CONTROLS
    )
    expected_generation: ExpectedGeneration | None = None
    entity_scope: QueryEntityScope | None = None

    @model_serializer(mode="wrap")
    def serialize_request(
        self, handler: SerializerFunctionWrapHandler
    ) -> dict[str, object]:
        """Keep the original V1 defaults and omit only the absent V2 scope."""
        values: dict[str, object] = handler(self)
        if "entity_scope" not in self.model_fields_set:
            values.pop("entity_scope", None)
        if not self.all_profile_years:
            values.pop("all_profile_years", None)
        return values

    @model_validator(mode="after")
    def unique_references(self) -> "DashboardPackageQueryRequest":
        """Reject duplicate chart/control references and half-query requests."""
        if self.chart_ids is not None and len(self.chart_ids) != len(
            set(self.chart_ids)
        ):
            raise ValueError("chart_ids must not repeat")
        if len(self.options) != len({item.control_id for item in self.options}):
            raise ValueError("option control ids must not repeat")
        if self.all_profile_years:
            if self.profile_year is not None:
                raise ValueError(
                    "all_profile_years cannot be combined with profile_year"
                )
            if self.chart_ids == []:
                raise ValueError(
                    "all_profile_years requires at least one structure chart"
                )
            if self.options:
                raise ValueError("all_profile_years cannot be combined with options")
        charts_requested = self.chart_ids is None or bool(self.chart_ids)
        if charts_requested and self.audience is None:
            raise ValueError("audience is required for any chart query")
        if len(self.model_dump_json().encode("utf-8")) > MAX_REQUEST_BYTES:
            raise ValueError("normalized query exceeds maximum request bytes")
        return self


class QueryChartSelection(QueryContract):
    """Resolved single chart selection shared by the plan and the response."""

    chart_id: str
    code: str
    title: str
    kind: PackageChartKind
    period: PackagePeriodPolicy
    denominator: PackageDenominator
    segment_field: str | None = None


class TypedValue(QueryContract):
    """A nullable finite number paired with the reason it is unavailable.

    ``value`` is set only when a number could be calculated (including a real
    known ``0``). When ``value`` is ``None``, ``reason`` names the condition.
    The two are mutually exclusive by construction.
    """

    value: Finite | None = None
    reason: DashboardQueryValueReason | None = None

    @model_validator(mode="after")
    def value_xor_reason(self) -> "TypedValue":
        has_value = self.value is not None
        has_reason = self.reason is not None
        if has_value and has_reason:
            raise ValueError("a typed value cannot carry both value and reason")
        if not has_value and not has_reason:
            raise ValueError("a typed value requires a value or an unavailable reason")
        return self

    @classmethod
    def of(cls, value: float | None) -> "TypedValue":
        """Build a present value or an unavailable one with a reason."""
        if value is None:
            return cls(reason=DashboardQueryValueReason.NO_DATA)
        return cls(value=value)

    @classmethod
    def unavailable(cls, reason: DashboardQueryValueReason) -> "TypedValue":
        """Build an explicitly unavailable value."""
        return cls(reason=reason)


class GroupIdentity(QueryContract):
    """Collision-free display group identity.

    ``id`` is ``brand:<exact name>`` or ``advertiser:<exact name>`` for a real
    entity and ``others`` for the single pooled group. A real label ``OTHERS``
    retains its exact value and real-entity identity.
    """

    kind: DashboardQueryGroupKind
    value: str | None = None
    id: str
    label: str

    @model_validator(mode="after")
    def consistent_identity(self) -> "GroupIdentity":
        is_pool = self.kind == DashboardQueryGroupKind.OTHERS
        expected_id = "others" if is_pool else f"{self.kind.value}:{self.value}"
        if self.id != expected_id:
            raise ValueError("group identity id does not match kind/value")
        if is_pool != (self.value is None):
            raise ValueError("only the pooled others group must have a null value")
        return self

    @classmethod
    def others(cls, label: str) -> "GroupIdentity":
        """The single pooled unselected-brand group."""
        return cls(
            kind=DashboardQueryGroupKind.OTHERS, value=None, id="others", label=label
        )

    @classmethod
    def brand(cls, value: str) -> "GroupIdentity":
        """A separately displayed selected brand, keyed by its exact value."""
        return cls(
            kind=DashboardQueryGroupKind.BRAND,
            value=value,
            id=f"brand:{value}",
            label=value,
        )


class TypedRow(QueryContract):
    """One calculated output row: a dimension key plus typed numerical values."""

    key: dict[str, str | int | None] = Field(default_factory=dict)
    values: dict[str, TypedValue] = Field(default_factory=dict)


class ComparisonLine(QueryContract):
    """A prior-period comparison value attached to one displayed row."""

    key: dict[str, str | int | None] = Field(default_factory=dict)
    values: dict[str, TypedValue] = Field(default_factory=dict)


class ChartAnnotation(QueryContract):
    """A bounded per-chart annotation (for example a duration average)."""

    key: str
    value: TypedValue
    kind: DashboardQueryAnnotationKind
    dimensions: dict[str, str | int | None]


class ScatterPoint(QueryContract):
    """One displayed group's year-specific scatter endpoint.

    ``x`` (qualifying weeks) and ``y`` (average weekly weight) are nullable; an
    undefined AWW has no numerical ``y`` at all, so no point is fabricated at
    zero. ``active_weeks`` stays a known count even when AWW is undefined.
    """

    group: GroupIdentity
    iso_year: int
    x: TypedValue
    y: TypedValue
    active_weeks: TypedValue


class ScatterSummary(QueryContract):
    """One per-year arithmetic-mean summary over displayed groups."""

    iso_year: int
    mean_aww: TypedValue
    mean_active_weeks: TypedValue


class ProfileScatterPoint(QueryContract):
    """One real entity's rating volume and observed airing weeks."""

    group: GroupIdentity
    total_rating: Finite
    observed_weeks: int = Field(gt=0)
    aww: Finite


class ProfileScatter(QueryContract):
    """Visible points and full-market centres within one calendar year."""

    year: int = Field(ge=1, le=9999)
    points: list[ProfileScatterPoint]
    x_center: TypedValue
    y_center: TypedValue


class ComparableYTDWindow(QueryContract):
    """One represented calendar year with effective and observed dates."""

    year: int = Field(ge=1, le=9999)
    start: date
    end: date
    observed_start: date
    observed_end: date


class ComparableYTD(QueryContract):
    """Latest eligible cutoff and its comparable observed-year windows."""

    cutoff: date
    windows: list[ComparableYTDWindow] = Field(min_length=1)


class MeasureCoverageValue(QueryContract):
    """How many source facts behind one chart observed one measure.

    The unit is the **source fact**, exactly the unit task 124 stores in
    ``__mkobi_coverage``: one physical aggregate ``eligible_facts`` counts once
    and one ``measures[m].observed`` counts once. Two facts that land on the same
    chart key therefore count twice, never once.

    ``observed`` counts the source facts that contributed to this measure; it is
    always a part of ``observed_facts``. On a duration-family chart the
    contribution is a **joint pair observation** of the raw/standard pair on the
    graph's own dimension key (which includes ``duration_seconds`` for G05
    ``duration-mix``), so ``observed`` is the joint pair count and is legitimately
    below the marginal count for the selected measure. ``available`` is true
    exactly when ``observed`` is positive, so a value that was unavailable is
    never reported as a zero.
    """

    observed: int = Field(ge=0)
    available: bool

    @model_validator(mode="after")
    def availability_follows_observation(self) -> "MeasureCoverageValue":
        if self.available != (self.observed > 0):
            raise ValueError("A measure is available exactly when it was observed")
        return self


class MeasureCoverage(QueryContract):
    """Per-measure observation evidence attached beside one chart's values.

    This is deliberately separate from :class:`CoverageMetadata`, which reports
    only the observed eligible *date range*. Its population and observation
    counts are **source facts** in the same unit as ``__mkobi_coverage``: two
    source facts in one chart bucket count twice. ``measured_facts`` is stated in
    that same source-fact unit for every chart.

    The three states are disjoint and total:

    * **legacy** - the aggregate states no coverage, so a chart built from such
      rows carries no object at all (the field is omitted, never sent as null).
    * **covered** - ``strict`` is true: the chart's store carries the reserved
      coverage, so the counts below are real.
    * **unavailable** - a covered chart whose selected measure no fact observed:
      ``unavailable_reason`` is ``NO_DATA`` and the measure's ``observed`` is 0,
      while ``observed_facts`` still states the population the chart read. A zero
      population is exactly what this reason describes.

    ``observed_facts`` is the chart's source-fact population and
    ``applicable_facts`` the part the chart's own dimension renders in a row
    (a fact without a duration cannot be a duration segment);
    ``missing_dimension_facts`` is the facts that dimension left out. An empty
    ``applicable_facts`` with a positive ``missing_dimension_facts`` is the
    explicit state of a chart whose dimension placed none of its facts; there
    ``observed_facts`` is that excluded population, so the measure is reported
    as unavailable rather than as a zero. Otherwise
    ``observed_facts = applicable_facts + missing_dimension_facts`` holds, and
    ``measured_facts <= applicable_facts``.

    ``measured_facts`` counts, in the same **source-fact** unit, the facts the
    chart's reduction actually read. For the entity-dimension scatter it is the
    source-fact population behind the **emitted** points (the selected entities
    that are actually plotted), so it is 0 when nothing is emitted while the
    scoped population and observation counts stay stated. The drawable point
    count is reported separately as the chart's own row count, never as a fact
    count.

    ``ratio_observed_weeks`` appears only where a calculation reports two week
    counts: it is the number of observed weeks that also carried the selected
    measure, while ``observed_facts`` is every source fact.
    """

    strict: Literal[True] = True
    observed_facts: int = Field(ge=0)
    applicable_facts: int = Field(ge=0)
    measured_facts: int = Field(ge=0)
    missing_dimension_facts: int = Field(default=0, ge=0)
    ratio_observed_weeks: int | None = Field(default=None, ge=0)
    measures: dict[str, MeasureCoverageValue] = Field(default_factory=dict)
    unavailable_reason: DashboardQueryValueReason | None = None

    @model_validator(mode="after")
    def counts_share_one_population(self) -> "MeasureCoverage":
        excluded_only = self.applicable_facts == 0 and self.missing_dimension_facts > 0
        if excluded_only:
            if self.observed_facts != self.missing_dimension_facts:
                raise ValueError(
                    "A chart with no applicable fact states only its excluded facts"
                )
        elif (
            self.applicable_facts + self.missing_dimension_facts != self.observed_facts
        ):
            raise ValueError(
                "Applicable and missing-dimension facts must sum to the observed facts"
            )
        if self.measured_facts > self.applicable_facts:
            raise ValueError("Measured facts exceed the applicable facts")
        for measure in self.measures.values():
            if measure.observed > self.observed_facts:
                raise ValueError("An observed measure count exceeds the observed facts")
        if (
            self.ratio_observed_weeks is not None
            and self.ratio_observed_weeks > self.observed_facts
        ):
            raise ValueError("A ratio week count exceeds the observed facts")
        return self


class ChartObservedRange(QueryContract):
    """One chart's inclusive observed date bounds under its own ``RowScope``.

    This is deliberately separate from :class:`CoverageMetadata`: the query-level
    block is one generation-wide, audience-only range on the first chart graph,
    while this projection is per chart (its own graph and full applied row scope:
    audience, category, entity scope, advertisers, date bounds and profile year).
    ``observed_start`` and ``observed_end`` are inclusive civil dates and are
    ``None`` only when a computed chart observed no date at all.

    ``coverage`` is required at construction so no payload can inherit a state it
    was not given: ``OBSERVED_ONLY`` states the computed bounds, while
    ``UNCOMPUTED`` states that no chart calculation was performed and therefore
    carries no bounds. A legacy payload without the field omits the key entirely.
    """

    coverage: DashboardQueryCoverage
    observed_start: date | None = None
    observed_end: date | None = None

    @model_validator(mode="after")
    def consistent_bounds(self) -> "ChartObservedRange":
        has_start = self.observed_start is not None
        has_end = self.observed_end is not None
        if has_start != has_end:
            raise ValueError("Chart observed range states both bounds or neither")
        if (
            self.observed_start is not None
            and self.observed_end is not None
            and self.observed_start > self.observed_end
        ):
            raise ValueError("Chart observed range start cannot follow its end")
        if self.coverage is DashboardQueryCoverage.UNCOMPUTED and has_start:
            raise ValueError("Uncomputed chart coverage carries no observed bounds")
        return self


class ChartResult(_QueryResponseContract):
    """One chart's complete typed result within the generation.

    A complete chart carries ``rows``; an ``OUTPUT_LIMIT`` chart carries only
    ``true_row_count`` and no rows, comparisons, annotations or summaries, so a
    partial ratio or population mean can never be served.
    """

    chart_id: str
    status: DashboardQueryRowStatus
    scope: "QueryScope"
    groups: list[GroupIdentity] = Field(default_factory=list)
    rows: list[TypedRow] = Field(default_factory=list)
    comparisons: list[ComparisonLine] = Field(default_factory=list)
    annotations: list[ChartAnnotation] = Field(default_factory=list)
    scatter_points: list[ScatterPoint] = Field(default_factory=list)
    scatter_summaries: list[ScatterSummary] = Field(default_factory=list)
    true_row_count: int = Field(default=0, ge=0)
    returned_row_count: int = Field(default=0, ge=0)
    unavailable_reason: DashboardQueryValueReason | None = None
    # The effective per-chart limit applied when this result was refused:
    # ``min(max_rows_per_graph, remaining_budget)``. It bounds grouped output
    # rows, not chart series, and the service has already computed it at every
    # refusal site, so exposing it adds no query and no count. ``None`` on a
    # result that was not refused; the key is then omitted.
    output_limit: int | None = Field(default=None, ge=0)
    comparable_ytd: ComparableYTD | None = None
    segment_order: list[str] | None = None
    profile_scatter: ProfileScatter | None = None
    # ``None`` for a legacy binding whose stored aggregates predate the
    # reserved coverage object; the key is then omitted, never sent as null.
    metric_coverage: MeasureCoverage | None = None
    # The chart's own inclusive observed date range under this result's graph
    # and full applied ``RowScope``. Absent only on a legacy payload that
    # predates the projection; the key is then omitted, never sent as null.
    observed_range: ChartObservedRange | None = None

    @model_serializer(mode="wrap")
    def serialize_chart(
        self, handler: SerializerFunctionWrapHandler
    ) -> dict[str, object]:
        """Omit absent additive metadata without changing the V1 defaults."""
        values: dict[str, object] = handler(self)
        if self.comparable_ytd is None:
            values.pop("comparable_ytd", None)
        if self.output_limit is None:
            values.pop("output_limit", None)
        if self.segment_order is None:
            values.pop("segment_order", None)
        if self.profile_scatter is None:
            values.pop("profile_scatter", None)
        if self.metric_coverage is None:
            values.pop("metric_coverage", None)
        if self.observed_range is None:
            values.pop("observed_range", None)
        return values

    @model_validator(mode="after")
    def limit_carries_no_payload(self) -> "ChartResult":
        if self.status == DashboardQueryRowStatus.OUTPUT_LIMIT:
            if (
                self.rows
                or self.comparisons
                or self.annotations
                or self.scatter_points
                or self.scatter_summaries
                or self.comparable_ytd is not None
                or self.segment_order is not None
                or self.profile_scatter is not None
            ):
                raise ValueError("an output-limited chart carries no partial payload")
            if self.unavailable_reason != DashboardQueryValueReason.OUTPUT_LIMIT:
                raise ValueError("an output-limited chart must carry OUTPUT_LIMIT")
            if self.true_row_count == 0:
                raise ValueError("an output-limited chart must carry its true count")
        return self


class QueryWeekScope(QueryContract):
    """One current ISO bucket's interval clipping and full prior-week baseline."""

    iso_year: int
    iso_week: int
    week_start: date
    week_end: date
    effective_start: date
    effective_end: date
    current_partial_week: bool
    prior_start: date | None = None
    prior_end: date | None = None
    prior_reason: DashboardQueryValueReason | None = None

    @model_validator(mode="after")
    def prior_pair(self) -> "QueryWeekScope":
        _validate_prior_period(self.prior_start, self.prior_end, self.prior_reason)
        return self


def _validate_prior_period(
    start: date | None,
    end: date | None,
    reason: DashboardQueryValueReason | None,
) -> None:
    if start is not None and end is not None and reason is None:
        return
    if (
        start is None
        and end is None
        and reason == DashboardQueryValueReason.MISSING_ISO_WEEK
    ):
        return
    raise ValueError("prior period requires both dates or MISSING_ISO_WEEK")


class QueryScope(QueryContract):
    """The effective row/profile/ISO scope one chart was calculated under."""

    audience: str | None = None
    category: str | None = None
    advertisers: list[str] = Field(default_factory=list)
    date_start: date | None = None
    date_end: date | None = None
    profile_year: int | None = None
    iso_year: int | None = None
    iso_week_start: int | None = None
    iso_week_end: int | None = None
    current_partial_week: bool = False
    active_week_threshold: float | None = None
    weekly_periods: list[QueryWeekScope] = Field(default_factory=list)
    prior_date_start: date | None = None
    prior_date_end: date | None = None
    prior_reason: DashboardQueryValueReason | None = None

    @model_validator(mode="after")
    def prior_pair(self) -> "QueryScope":
        if self.iso_year is not None or any(
            value is not None
            for value in (self.prior_date_start, self.prior_date_end, self.prior_reason)
        ):
            _validate_prior_period(
                self.prior_date_start, self.prior_date_end, self.prior_reason
            )
        return self


class CoverageMetadata(QueryContract):
    """Observed eligible-range evidence, never a source-completeness claim.

    ``coverage`` is required at construction so no payload can inherit a state
    it was not given: the counters below are only meaningful under
    ``OBSERVED_ONLY``, and an ``UNCOMPUTED`` payload states that no calculation
    was performed rather than that zero dates were observed. A response that
    omits the block entirely therefore serialises as ``uncomputed``, never as
    ``OBSERVED_ONLY`` with zeroed counters.
    """

    coverage: DashboardQueryCoverage
    observed_start: date | None = None
    observed_end: date | None = None
    observed_date_count: int = Field(default=0, ge=0)
    observed_gaps: bool = False


class OptionValue(QueryContract):
    """One option candidate with its exact stable identity."""

    value: BoundedValue
    label: str


class SelectedValueValidity(QueryContract):
    """Validity of the currently selected values against the complete relation."""

    control_id: str
    valid: list[str] = Field(default_factory=list)
    invalid: list[str] = Field(default_factory=list)


class OptionPage(QueryContract):
    """One control's bounded page plus its complete-relation totals."""

    control_id: str
    total_count: int = Field(ge=0)
    offset: int = Field(ge=0)
    limit: int = Field(ge=1)
    values: list[OptionValue] = Field(default_factory=list)
    validity: SelectedValueValidity | None = None


class OptionContextSlot(StrEnum):
    """A request slot a control's own option context can read (task 374).

    Publish the vocabulary, not a per-package transcription: ``_context`` derives
    each control's set by evaluating the same two functions the option read
    executes, so a future predicate change moves the declaration with it.
    ``category`` is the legacy V1 spelling of ``category_ids``; both exist so a
    V1 package's declaration stays truthful.
    """

    AUDIENCE = "audience"
    CATEGORY = "category"
    CATEGORY_IDS = "category_ids"
    ADVERTISERS = "advertisers"
    DISPLAY_BRANDS = "display_brands"
    DATE_INTERVAL = "date_interval"
    DIMENSION_MODE = "dimension_mode"
    ENTITY_IDS = "entity_ids"
    MEASURE = "measure"
    PROFILE_YEAR = "profile_year"


class OptionControl(QueryContract):
    """A declared control's effective context and resolved default."""

    control_id: str
    label: str
    kind: PackageControlKind
    scope: PackageScope
    binding: PackageBindingKind
    default_policy: PackageDefaultPolicy | None = None
    default: str | float | list[str] | None = None
    multiple: bool = False
    required: bool = False
    # The request slots this control's own option context reads, own slot
    # excluded. Derived by ``DashboardQueryService._option_context_slots`` and
    # never hand-written; the client builds its invalidation set from it alone.
    context_slots: tuple[OptionContextSlot, ...]


class DashboardQueryGeneration(QueryContract):
    """The one complete generation every result in a response belongs to."""

    dashboard_id: UUID
    package_key: str
    schema_version: int
    version: str
    definition_revision: int = Field(ge=1)
    data_contract_fingerprint: str
    fingerprint: str
    published_revision: int | None = Field(default=None, ge=1)
    reset_epoch: int = Field(ge=0)


class DashboardMeasures(QueryContract):
    """The frozen measure vocabulary and the resolved selection."""

    selected: str
    selected_label: str
    family: PackageMeasureFamily
    standardized: bool
    catalog: list["MeasureOption"] = Field(default_factory=list)


class MeasureOption(QueryContract):
    """One allowlisted measure choice from the frozen resource."""

    id: str
    label: str
    family: PackageMeasureFamily
    standardized: bool


class QueryContext(QueryContract):
    """Resource/measure/control defaults and context shared by all results."""

    measures: "DashboardMeasures"
    controls: list[OptionControl] = Field(default_factory=list)
    business_timezone: str
    reference_date: date


class DashboardPackageQueryResponse(_QueryResponseContract):
    """The complete managed query response: one generation, all results."""

    generation: DashboardQueryGeneration
    context: "QueryContext"
    charts: list[ChartResult] = Field(default_factory=list)
    options: list[OptionPage] = Field(default_factory=list)
    coverage: CoverageMetadata = Field(
        default_factory=lambda: CoverageMetadata(
            coverage=DashboardQueryCoverage.UNCOMPUTED
        )
    )
    total_returned_rows: int = Field(default=0, ge=0)
    output_limit_reached: bool = False
    entity_scope: QueryEntityScope | None = None
    profile_years: list[int] | None = None

    @model_serializer(mode="wrap")
    def serialize_response(
        self, handler: SerializerFunctionWrapHandler
    ) -> dict[str, object]:
        """Echo the shared market scope once, without changing V1 results."""
        values: dict[str, object] = handler(self)
        if self.entity_scope is None:
            values.pop("entity_scope", None)
        if self.profile_years is None:
            values.pop("profile_years", None)
        return values


DashboardPackageQueryResponse.model_rebuild()
