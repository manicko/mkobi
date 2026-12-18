"""Commit-free SQLAlchemy reductions for managed dashboard queries.

This repository is the calculation surface for the managed package-query route.
It owns SQLAlchemy expression/CTE helpers that reduce exactly one frozen mapped
graph per chart: typed-cast canonical date and numeric duration/metrics from the
stored JSONB strings, row filtering, selected-brand versus pooled-OTHERS
grouping, denominators and additive weekly/period totals. A complete final
relation is reduced once and carries its exact total beside the bounded page.
The service calculates shares, duration averages, AWW and population means from
those complete bounded inputs.

Observation-aware reductions

A stored row carries the reserved ``__mkobi_coverage`` object beside its
measures, so a reduction can state how many facts behind a group observed the
selected measure instead of inferring it from the values. Every group therefore
selects the measure value **and** its observation count, and the service folds
both. Each group also carries a coverage flag: a row stored before the reserved
object existed has no count, so it contributes zero observations and the group
that holds only such rows keeps exactly the legacy value-only arithmetic.

Two deliberate exclusions:

* The legacy unmanaged read path in ``aggregated_data_repo.py`` is never called
  here (no ``_graph_filter_conditions``, no capped daily-row reads).
* Every JSONB key is a server-allowlisted identifier and every client value is
  bound; no client-supplied field path or SQL string is interpolated.

The repository neither opens nor commits sessions; the caller owns the
transaction and the request-wide Repeatable Read snapshot.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy import (
    Date,
    Float,
    Integer,
    Select,
    String,
    and_,
    any_,
    bindparam,
    case,
    cast,
    distinct,
    extract,
    func,
    lateral,
    literal,
    literal_column,
    or_,
    select,
    true,
)
from sqlalchemy.dialects.postgresql import ARRAY, array
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement
from sqlalchemy.sql.functions import FunctionElement

from mkobi.db.models import aggregated_data as model_module
from mkobi.models.dashboard_query import QueryEntityScope
from mkobi.models.enums import DashboardQueryDimensionMode, DashboardQueryGroupKind
from mkobi.models.ingestion_batch import COVERAGE_KEY

Model = model_module.AggregatedData

# Allowlisted canonical keys. A client value is never a key; these constants are
# the only JSONB paths this module can reach.
_DATE = "date"
_BRAND = "brand"
_AUDIENCE = "audience"
_CATEGORY = "category"
_ADVERTISER = "advertiser"
_DURATION = "duration_seconds"
_MEASURE_KEYS = frozenset({
    "RtgPerSum",
    "StandRtgPerSum",
    "SalesRtgPerSum",
    "StandSalesRtgPerSum",
})
_PROFILE_SEGMENT_KEYS = frozenset({
    "duration_seconds",
    "ad_type",
    "distribution",
    "prime_status",
    "position",
    "channel",
})
#: The distinct-text vocabularies the grouped option pass can compute.
_OPTION_VOCABULARY_KEYS = frozenset({_CATEGORY, _AUDIENCE, _ADVERTISER, _BRAND, "year"})

#: Label of the window column a reduction carries its exact total in.
_TOTAL_ROWS = "__mkobi_total_rows__"

#: Raised when one reduced statement's page and window total cannot both hold.
_COUNT_DISAGREEMENT = "Managed query page disagrees with its window total"

#: Raised when the profile scatter's page and its window total cannot both hold.
_SCATTER_DISAGREEMENT = "Managed profile scatter page disagrees with its window total"


@dataclass(frozen=True)
class ObservedMeasure:
    """One reduced measure plus how many contributing facts observed it.

    ``observed`` is ``None`` when at least one contributing row carries no
    coverage object, so the caller can keep the legacy value-only rule.
    """

    value: float | None
    observed: int | None

    @property
    def legacy(self) -> bool:
        """Whether the reduction included a row without stored coverage."""
        return self.observed is None

    @property
    def facts(self) -> int:
        """Facts that count as an observation under either rule."""
        if self.observed is not None:
            return self.observed
        return 0 if self.value is None else 1


@dataclass(frozen=True)
class ObservedBucket:
    """One display bucket: its source-fact population and its observation.

    ``facts`` counts **source facts**, not buckets: it is the sum of the stored
    ``eligible_facts`` of the rows folded into this bucket, so two facts in one
    chart key count twice.
    """

    facts: int
    available: bool
    measure: ObservedMeasure

    @property
    def legacy(self) -> bool:
        """Whether the bucket states no coverage at all."""
        return not self.available

    @property
    def measured(self) -> int:
        """Source facts this bucket's reduction actually read."""
        if self.available:
            return self.facts
        return 0 if self.measure.value is None else 1


@dataclass(frozen=True)
class ObservedBounds:
    """Inclusive observed date bounds one chart reduction states over its scope.

    ``start`` and ``end`` are the reduction's own min/max observed day when the
    reduction can state them in the same statement; both are ``None`` when the
    reduction observed no date (or when a withheld page states none). This is
    chart-level evidence, never the query-level audience-only coverage range.
    """

    start: date | None = None
    end: date | None = None


def _scope_bounds(rows: Sequence[Any]) -> ObservedBounds:
    """Read the scope-wide observed bounds a reduction attached to its page."""
    if not rows:
        return ObservedBounds()
    values = rows[0]._mapping
    return ObservedBounds(
        start=values["scope_observed_start"],
        end=values["scope_observed_end"],
    )


@dataclass(frozen=True)
class AnnualTotal:
    row: tuple[int, str, str | None, float | None]
    coverage: ObservedBucket


@dataclass(frozen=True)
class AnnualShare:
    row: tuple[int, str, str | None, float | None, float | None]
    coverage: ObservedBucket
    denominator: ObservedBucket


@dataclass(frozen=True)
class WeeklyTotal:
    row: tuple[int, int, str, str | None, float | None]
    coverage: ObservedBucket


@dataclass(frozen=True)
class SegmentScope:
    """The scope-wide facts the retained null-segment row states (task 376).

    ``facts`` is the whole scope's source-fact population, read as every
    rendered segment's ``bucket_facts`` plus the null-segment row's; it is the
    census the separate statement used to produce. ``covered_facts`` is the part
    carried by covering buckets, ``store_covered`` whether any scope row states
    coverage, and ``missing_facts`` the null-segment facts of the groups that
    rendered no segment at all -- the same rule ``group_missing_dimension_facts``
    states, but read from the one reduction. ``facts`` stays the whole scope, so
    a group that placed some facts and left others without a segment keeps the
    census exact even though its null row is not a dimension loss.
    ``observed_start`` and ``observed_end`` are the inclusive observed dates of
    the same scope-wide reduction (both ``None`` when the scope observed no row).
    """

    facts: int
    covered_facts: int
    store_covered: bool
    missing_facts: int
    observed_start: date | None = None
    observed_end: date | None = None


@dataclass(frozen=True)
class SegmentShare:
    row: tuple[str, str | None, str, float | None, float | None]
    coverage: ObservedBucket
    group: ObservedBucket
    #: The scope-wide totals read from the same reduction (G06-G10, task 376).
    scope: SegmentScope | None = None


@dataclass(frozen=True)
class SegmentYear:
    """One calendar year's slice of the year-partitioned segment reduction.

    ``count`` is the rendered segment count for the year. ``segments`` carries
    the bounded page only when it fits ``budget``; a refused year keeps its
    exact count and transfers no page. ``scope`` carries the year's scope totals
    even when the year has rows but rendered no segment (the retained-null-row
    summary), so the service can assemble the empty-year payload and its
    coverage without a per-year fallback statement.
    """

    count: int
    segments: tuple[SegmentShare, ...]
    scope: SegmentScope | None = None


@dataclass(frozen=True)
class FamilyRatio:
    """One display group's duration family: the paired ratio and its evidence.

    ``joint_*`` are the jointly observed sums the average reads; ``facts`` and
    ``missing_dimension_facts`` are the group's eligible facts and the ones its
    numeric dimension does not carry.
    """

    raw: ObservedMeasure
    standard: ObservedMeasure
    joint_facts: int
    joint_raw: float | None
    joint_standard: float | None
    facts: int = 0
    missing_dimension_facts: int = 0


class RowScope:
    """Bound, pre-validated row/profile scope for one relationship reduction.

    Every field is either a server-derived key or a bound client value; the
    constructor validates measure and segment keys against the allowlist so an
    unsupported capability is refused before any SQL is issued.
    """

    def __init__(
        self,
        *,
        audience: str | None,
        measure: str,
        category: str | None = None,
        advertisers: tuple[str, ...] = (),
        date_start: date | None = None,
        date_end: date | None = None,
        profile_year: int | None = None,
        display_brands: tuple[str, ...] = (),
        entity_scope: QueryEntityScope | None = None,
        allowed_measures: frozenset[str] = frozenset(_MEASURE_KEYS),
    ) -> None:
        if measure not in allowed_measures:
            raise ValueError(f"Unsupported measure: {measure}")
        self.audience = audience
        self.measure = measure
        self.category = category
        self.advertisers = advertisers
        self.date_start = date_start
        self.date_end = date_end
        self.profile_year = profile_year
        self.display_brands = display_brands
        self.entity_scope = entity_scope
        self.allowed_measures = allowed_measures


@dataclass(frozen=True)
class OptionVocabularyRequest:
    """One data-derived option vocabulary sharing the group's row context.

    The caller groups vocabularies whose option context (and therefore whose row
    predicate) is identical, so one statement can serve them together.
    ``exclude_values`` are the control's own selection, withheld from its
    candidate page but still validated against the complete relation;
    ``search`` filters candidates with the same ``ILIKE`` semantics the
    single-vocabulary page uses.
    """

    dim_key: str
    offset: int
    limit: int
    exclude_values: tuple[str, ...] = ()
    selected_values: tuple[str, ...] = ()
    search: str | None = None


class DashboardQueryRepository:
    """Scalar/CTE reductions over one verified mapped graph. Never commits."""

    # --- Shared relation builders -------------------------------------------

    @staticmethod
    def _typed_date() -> Any:
        """The canonical stored date as a real ``Date``.

        A malformed stored value raises at execution: PostgreSQL refuses the
        text-to-date cast rather than coercing to a sentinel. That is the
        intended explicit failure, not a silent zero.
        """
        return cast(Model.dims[_DATE].astext, Date)

    @staticmethod
    def _calendar_year(typed_date: Any) -> Any:
        """The calendar-year expression shared by single-year and by-year reads."""
        return extract("year", typed_date)

    @staticmethod
    def _measure_value(measure: str) -> Any:
        """A typed numeric measure from the stored JSONB metric."""
        return cast(Model.metrics[measure].astext, Float)

    @staticmethod
    def _measure_observed(measure: str) -> Any:
        """The stored observation count of one measure, NULL on a legacy row.

        The reserved coverage object is addressed by its constant key only; a
        row stored before coverage existed has no such path, so the count is a
        genuine SQL NULL and the caller applies the value-only rule.
        """
        return cast(
            Model.metrics[COVERAGE_KEY]["measures"][measure]["observed"].astext, Integer
        )

    @staticmethod
    def _measure_coverage_available(measure: str) -> Any:
        """Whether the row carries a coverage count for one measure at all."""
        return Model.metrics[COVERAGE_KEY]["measures"][measure].is_not(None)

    def _measure_observation(self, measure: str) -> tuple[Any, Any]:
        """The measure value beside the number of facts that observed it.

        The count is exactly the stored coverage count of the row: a row stored
        before the reserved object existed has no count, so it contributes zero
        observations for every measure whatever value it carries. That is what
        keeps a legacy binding on its legacy arithmetic, because no reduction can
        mistake a legacy row for observed evidence.
        """
        value = self._measure_value(measure)
        observed = case(
            (
                self._measure_coverage_available(measure),
                self._measure_observed(measure),
            ),
            else_=literal(0),
        )
        return value, observed

    @staticmethod
    def _row_fact_count() -> Any:
        """The source facts one stored row stands for, or NULL when it is legacy.

        ``__mkobi_coverage.eligible_facts`` is the worker's own source-fact count
        for the group it aggregated, so summing it over a chart's rows is the
        chart's population in the same unit as ``measures[m].observed``. A row
        stored before coverage existed states no population at all (SQL NULL),
        which keeps its legacy arithmetic untouched.
        """
        return cast(Model.metrics[COVERAGE_KEY]["eligible_facts"].astext, Integer)

    @staticmethod
    def _audience_key() -> Any:
        """The trusted, server-derived audience dimension as text.

        The KEY is the module constant ``_AUDIENCE``, never a client value, so it
        is rendered as a SQL literal. PostgreSQL can then match the expression
        index ``idx_aggregated_data_dashboard_graph_audience`` on
        ``(dims ->> 'audience')`` even under a generic prepared plan, instead of
        filtering heap rows the ``dashboard_id, graph_id`` prefix returned. The
        audience VALUE compared against this expression stays a bind parameter.
        """
        return literal_column(f"dims ->> '{_AUDIENCE}'")

    @staticmethod
    def _date_key() -> Any:
        """The trusted, server-derived date dimension as text.

        The KEY is the module constant ``_DATE``, never a client value, so it is
        rendered as a SQL literal and PostgreSQL can match the expression index
        ``idx_aggregated_data_dashboard_graph_date`` on ``(dims ->> 'date')`` even
        under a generic prepared plan. A bound key (``dims ->> $1``) matches no
        index expression in any plan; the repository records that trap for the
        audience key in ``test_dashboard_query_generic_plan.py`` (28.09 s bound
        versus 5.93 s literal). The date VALUE stays a bind parameter.

        The stored value is always ``date.isoformat()``, so this text ordering is
        chronological ordering and a text range is the exact day range.
        """
        return literal_column(f"dims ->> '{_DATE}'")

    @staticmethod
    def _segment_value(key: str) -> Any:
        """A typed numeric or text segment from the stored JSONB dimension."""
        if key not in _PROFILE_SEGMENT_KEYS:
            raise ValueError(f"Unsupported segment key: {key}")
        if key == "duration_seconds":
            return cast(Model.dims[key].astext, Float)
        return Model.dims[key].astext

    @staticmethod
    def _bound_civil_date(
        value: date,
        *,
        finite: bool,
    ) -> date | ColumnElement[date]:
        # asyncpg maps the Python endpoint dates to PostgreSQL infinities.
        if finite and value in (date.min, date.max):
            return cast(literal(value.isoformat()), Date)
        return value

    def row_conditions(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: RowScope,
        *,
        finite_date_bounds: bool = False,
    ) -> list[Any]:
        """Equality/list/period predicates with every client value bound.

        Audience is a single required selection for chart queries; it is omitted
        (``None``) only for options-only discovery, where every audience is
        eligible. Category and advertiser restrict eligible rows. Dates use the
        canonical stored string compared against the typed date, so the
        comparison is inclusive and typed. YTD and marked structure scopes
        retain finite endpoints even at the Python date limits.

        Each typed date predicate is accompanied by its **implied** ISO-text
        bound on the same stored key, and the profile-year predicate by the
        ``[Y-01-01, Y-12-31]`` text range. The bounds are implied because the
        write path stores ``date.isoformat()``, so they cannot change the row
        set; they are emitted because only a text range on the literal
        ``dims ->> 'date'`` key is sargable against
        ``idx_aggregated_data_dashboard_graph_date``. That text bound is the
        *same* bound and not an approximation: ``YYYY-MM-DD`` ISO-8601 text
        compares lexicographically in calendar order, so a text range over the
        stored key selects exactly the days the typed comparison would. Both
        Python date limits render as text no-ops (``0001-01-01`` /
        ``9999-12-31``), and no date is ever interpolated into SQL.
        """
        conditions: list[Any] = [
            Model.dashboard_id == dashboard_id,
            Model.graph_id == graph_id,
        ]
        if scope.audience is not None:
            conditions.append(self._audience_key() == scope.audience)
        if scope.category is not None:
            conditions.append(Model.dims[_CATEGORY].astext == scope.category)
        if scope.entity_scope and scope.entity_scope.category_ids:
            conditions.append(
                _matches_values(
                    Model.dims[_CATEGORY].astext, tuple(scope.entity_scope.category_ids)
                )
            )
        if scope.advertisers:
            conditions.append(
                _matches_values(Model.dims[_ADVERTISER].astext, scope.advertisers)
            )
        finite_date_bounds = finite_date_bounds or (
            scope.entity_scope is not None and scope.profile_year is not None
        )
        if scope.date_start is not None:
            start = self._bound_civil_date(scope.date_start, finite=finite_date_bounds)
            conditions.append(self._typed_date() >= start)
            conditions.append(self._date_key() >= scope.date_start.isoformat())
        if scope.date_end is not None:
            end = self._bound_civil_date(scope.date_end, finite=finite_date_bounds)
            conditions.append(self._typed_date() <= end)
            conditions.append(self._date_key() <= scope.date_end.isoformat())
        if scope.profile_year is not None:
            conditions.append(extract("year", self._typed_date()) == scope.profile_year)
            conditions.append(
                self._date_key() >= date(scope.profile_year, 1, 1).isoformat()
            )
            conditions.append(
                self._date_key() <= date(scope.profile_year, 12, 31).isoformat()
            )
        return conditions

    def _group_kind_column(self, scope: RowScope) -> Any:
        """The collision-free group kind: a real entity or pooled OTHERS."""
        if scope.entity_scope is not None:
            kind = literal(scope.entity_scope.dimension_mode.value)
            selected = tuple(scope.entity_scope.entity_ids)
            if not selected:
                return kind
            return case(
                (
                    _matches_values(self._entity_value(scope.entity_scope), selected),
                    kind,
                ),
                else_=literal(DashboardQueryGroupKind.OTHERS.value),
            )
        brand = Model.dims[_BRAND].astext
        if not scope.display_brands:
            return literal(DashboardQueryGroupKind.OTHERS.value)
        return case(
            (
                _matches_values(brand, scope.display_brands),
                literal(DashboardQueryGroupKind.BRAND.value),
            ),
            else_=literal(DashboardQueryGroupKind.OTHERS.value),
        )

    def _group_value_column(self, scope: RowScope) -> Any:
        """The exact entity value for a real group, SQL ``NULL`` for OTHERS."""
        if scope.entity_scope is not None:
            entity = self._entity_value(scope.entity_scope)
            selected = tuple(scope.entity_scope.entity_ids)
            if not selected:
                return entity
            return case(
                (_matches_values(entity, selected), entity),
                else_=cast(literal(None), entity.type),
            )
        brand = Model.dims[_BRAND].astext
        if not scope.display_brands:
            return cast(literal(None), Model.dims[_BRAND].astext.type)
        return case(
            (_matches_values(brand, scope.display_brands), brand),
            else_=cast(literal(None), Model.dims[_BRAND].astext.type),
        )

    @staticmethod
    def _entity_value(scope: QueryEntityScope) -> Any:
        key = (
            _BRAND
            if scope.dimension_mode == DashboardQueryDimensionMode.BRAND
            else _ADVERTISER
        )
        return Model.dims[key].astext

    def _filtered_relation(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: RowScope,
        extra_columns: dict[str, Any] | None = None,
        *,
        finite_date_bounds: bool = False,
    ) -> Any:
        """Eligible rows carrying typed date, group kind/value and the measure.

        ``extra_columns`` adds named typed expressions (for example a segment or
        a second measure) to the same filtered subquery. Every downstream
        reduction reads these materialized columns, never the base table's raw
        JSONB again, so an added expression can never introduce a cross join
        against ``aggregated_data``.
        """
        columns: list[Any] = [
            self._typed_date().label("typed_date"),
            self._group_kind_column(scope).label("group_kind"),
            self._group_value_column(scope).label("group_value"),
            self._measure_value(scope.measure).label("measure_value"),
            Model.metrics[COVERAGE_KEY].is_not(None).label("row_covered"),
        ]
        for name, expression in (extra_columns or {}).items():
            columns.append(expression.label(name))
        conditions = self.row_conditions(
            graph_id,
            dashboard_id,
            scope,
            finite_date_bounds=finite_date_bounds,
        )
        return select(*columns).where(*conditions).subquery()

    # --- Observed coverage --------------------------------------------------

    async def observed_range(
        self, graph_id: UUID, dashboard_id: UUID, audience: str | None, db: AsyncSession
    ) -> tuple[date | None, date | None, int]:
        """Observed start/end and distinct observed-date count for one audience.

        Only a chart read calls this: an options-only read performs no coverage
        calculation and states ``uncomputed`` instead (task 372), so it never
        reaches this statement. ``audience`` is ``None`` when the request itself
        omitted the audience — the pre-audience discovery body today's client
        still sends — and the range then spans every audience; it is never
        ``None`` merely because the read was options-only. Bounded scalar
        aggregate; it is evidence of rows observed, never a source-completeness
        claim.
        """
        value = self._typed_date()
        conditions: list[Any] = [
            Model.dashboard_id == dashboard_id,
            Model.graph_id == graph_id,
        ]
        if audience is not None:
            conditions.append(self._audience_key() == audience)
        row = (
            await db.execute(
                select(
                    func.min(value),
                    func.max(value),
                    func.count(distinct(value)),
                ).where(*conditions)
            )
        ).one()
        return row[0], row[1], int(row[2])

    # --- Annual reductions (G01-G03) ----------------------------------------

    def _annual_relation(
        self, graph_id: UUID, dashboard_id: UUID, scope: RowScope
    ) -> Any:
        """Grouped annual relation: year x display group -> observed measure.

        A bucket states the observed sum and how many of its facts carried the
        selected measure. A bucket where every fact was unobserved sums to SQL
        ``NULL``; that is a real absence of evidence, never a zero.

        No predicate is applied beyond ``row_conditions``, so every stored row of
        the scope lands in exactly one bucket and ``bucket_facts`` is that
        bucket's ``sum(eligible_facts)``. Summing the buckets therefore states the
        scope's whole source-fact population (task 375), which is why the annual
        charts state their completeness census from this relation instead of
        re-reading the scope.
        """
        _value, observed = self._measure_observation(scope.measure)
        typed = self._filtered_relation(
            graph_id,
            dashboard_id,
            scope,
            extra_columns={
                "measure_observed": observed,
                "fact_count": self._row_fact_count(),
            },
        )
        return (
            select(
                extract("year", typed.c.typed_date).label("year"),
                typed.c.group_kind.label("group_kind"),
                typed.c.group_value.label("group_value"),
                func.sum(typed.c.measure_value).label("total"),
                func.sum(typed.c.measure_observed).label("observed_facts"),
                func.sum(typed.c.fact_count).label("bucket_facts"),
                func.bool_or(typed.c.row_covered).label("covered"),
                func.min(typed.c.typed_date).label("bucket_observed_start"),
                func.max(typed.c.typed_date).label("bucket_observed_end"),
            )
            .group_by(
                extract("year", typed.c.typed_date),
                typed.c.group_kind,
                typed.c.group_value,
            )
            .subquery()
        )

    async def _count_and_fetch(
        self,
        query: Select[Any],
        budget: int,
        db: AsyncSession,
        *,
        total: FunctionElement[int] | None = None,
        all_columns: bool = False,
        keep_refused: bool = False,
    ) -> tuple[int, Sequence[Any]]:
        """Fetch the bounded page and the reduction's exact total in one statement.

        The page relation carries the complete reduction's total as a window
        column, ``count(*) OVER ()`` by default, so one execution states both the
        page and the exact number of rows it was drawn from. The window is
        computed before ``LIMIT``, so a refusal transfers at most ``budget + 1``
        rows and costs exactly one execution of the reduction, never a second.

        ``total`` states the aggregate that defines "one row" for a caller whose
        population is narrower than the returned relation, such as a filtered
        count; it is windowed over the same partition here, so such a caller still
        needs no second statement.

        ``all_columns`` fetches a subquery's complete column list, which is how a
        reduction reads the observation counts beside its values; without it the
        bounded transfer executes the statement exactly as it was built.

        ``keep_refused`` returns the bounded refusal rows instead of discarding
        them, so a reduction that carries scope-wide observed bounds in its own
        window columns can state the chart's required cutoff facts on the
        refusal arm without a second statement. The service still serves no
        payload row for a refused chart.
        """
        aggregate = total if total is not None else func.count()
        page = query.add_columns(aggregate.over().label(_TOTAL_ROWS)).limit(budget + 1)
        result = await db.execute(page)
        fetched: Sequence[Any] = result.all() if all_columns else list(result)
        totals = {int(row._mapping[_TOTAL_ROWS]) for row in fetched}
        if len(totals) > 1:
            raise RuntimeError(_COUNT_DISAGREEMENT)
        count = totals.pop() if totals else 0
        # One statement cannot be split by a snapshot; the page and the window
        # total come from the same execution or the statement was built wrongly.
        if len(fetched) != min(count, budget + 1):
            raise RuntimeError(_COUNT_DISAGREEMENT)
        if count > budget and not keep_refused:
            return count, []
        return count, fetched

    async def market_entity_rank(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: RowScope,
        budget: int,
        db: AsyncSession,
    ) -> tuple[int, list[str]]:
        """Rank named groups and return their IDs in global volume order when bounded.

        The order is the observed selected measure over the complete market, so
        entities are ranked on the values they do have while every eligible
        entity keeps its place in the denominator. One statement states the
        complete rank total beside the bounded page.
        """
        if scope.entity_scope is None:
            raise ValueError("Market rank requires an entity scope")
        typed = self._filtered_relation(graph_id, dashboard_id, scope)
        named_value = typed.c.group_value.collate("C")
        query = (
            select(named_value.label("group_value"))
            .where(typed.c.group_value.is_not(None))
            .group_by(named_value)
            .order_by(
                func.sum(typed.c.measure_value).desc().nulls_last(),
                named_value,
            )
        )
        count, rows = await self._count_and_fetch(query, budget, db)
        mode = scope.entity_scope.dimension_mode.value
        return count, [f"{mode}:{row.group_value}" for row in rows]

    async def market_entity_rank_by_year(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: RowScope,
        budget: int,
        db: AsyncSession,
    ) -> dict[int, tuple[int, list[str]]]:
        """Rank named groups per calendar year in one execution.

        The per-year order, tie-break and budget semantics are the single-year
        ``market_entity_rank`` rules partitioned by year: each year carries its
        own ``count(*) OVER (PARTITION BY year)`` total and its own page bound of
        ``budget + 1``. A year whose named-group count exceeds ``budget`` returns
        its exact count with an empty identifier list, matching the single-year
        refusal map; no global count or limit is applied.
        """
        if scope.entity_scope is None:
            raise ValueError("Market rank requires an entity scope")
        typed = self._filtered_relation(
            graph_id,
            dashboard_id,
            scope,
            finite_date_bounds=scope.entity_scope is not None,
        )
        year = self._calendar_year(typed.c.typed_date)
        named_value = typed.c.group_value.collate("C")
        grouped = (
            select(
                year.label("year"),
                named_value.label("group_value"),
                func.sum(typed.c.measure_value).label("total"),
            )
            .where(typed.c.group_value.is_not(None))
            .group_by(year, named_value)
            .subquery()
        )
        ranked = select(
            grouped.c.year,
            grouped.c.group_value,
            func.count().over(partition_by=grouped.c.year).label(_TOTAL_ROWS),
            func
            .row_number()
            .over(
                partition_by=grouped.c.year,
                order_by=[
                    grouped.c.total.desc().nulls_last(),
                    grouped.c.group_value.collate("C"),
                ],
            )
            .label("page_rank"),
        ).subquery()
        rows = (
            await db.execute(
                select(ranked)
                .where(ranked.c.page_rank <= budget + 1)
                .order_by(ranked.c.year, ranked.c.page_rank)
            )
        ).all()
        grouped_rows: dict[int, list[Any]] = {}
        for row in rows:
            grouped_rows.setdefault(int(row.year), []).append(row)
        mode = scope.entity_scope.dimension_mode.value
        result: dict[int, tuple[int, list[str]]] = {}
        for year_value, year_rows in grouped_rows.items():
            count = int(year_rows[0]._mapping[_TOTAL_ROWS])
            if len(year_rows) != min(count, budget + 1):
                raise RuntimeError(_COUNT_DISAGREEMENT)
            ranked_ids = (
                []
                if count > budget
                else [f"{mode}:{row.group_value}" for row in year_rows]
            )
            result[year_value] = (count, ranked_ids)
        return result

    async def annual_totals(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: RowScope,
        budget: int,
        db: AsyncSession,
    ) -> tuple[int, list[AnnualTotal], ObservedBounds]:
        """Bound the complete G01/G03 annual display-group relation, stating its total.

        The reduction's own statement also carries the scope-wide inclusive
        observed bounds as window columns over the complete grouped relation, so
        a complete or refused chart states its cutoff dates from the same single
        execution and never re-reads the population.
        """
        relation = self._annual_relation(graph_id, dashboard_id, scope)
        count, rows = await self._count_and_fetch(
            select(
                relation,
                func
                .min(relation.c.bucket_observed_start)
                .over()
                .label("scope_observed_start"),
                func
                .max(relation.c.bucket_observed_end)
                .over()
                .label("scope_observed_end"),
            ).order_by(
                relation.c.year,
                relation.c.group_kind,
                relation.c.group_value,
            ),
            budget,
            db,
            all_columns=True,
            keep_refused=True,
        )
        bounds = _scope_bounds(rows)
        if count > budget:
            return count, [], bounds
        return (
            count,
            [
                AnnualTotal(
                    row=(
                        int(r.year),
                        r.group_kind,
                        r.group_value,
                        _measure_total(r.total),
                    ),
                    coverage=_observed_bucket(r),
                )
                for r in rows
            ],
            bounds,
        )

    async def annual_shares(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: RowScope,
        budget: int,
        db: AsyncSession,
    ) -> tuple[int, list[AnnualShare], ObservedBounds]:
        """Fetch G02 groups with their complete eligible-year totals and exact count.

        The year total is a ``SUM`` window over the same annual display-group rows,
        partitioned by ``year``. Every named group and the pooled OTHERS rows share
        the year partition, so the denominator still covers the complete eligible
        market - but the filtered source rows are reduced once instead of joined to
        a second, independent year reduction, and the row total rides the same
        statement as a window column. The same statement carries the scope-wide
        observed bounds for the chart-level projection.
        """
        annual = self._annual_relation(graph_id, dashboard_id, scope)
        query = select(
            annual,
            func
            .sum(annual.c.total)
            .over(partition_by=annual.c.year)
            .label("year_total"),
            func
            .sum(annual.c.observed_facts)
            .over(partition_by=annual.c.year)
            .label("year_observed"),
            func
            .min(annual.c.bucket_observed_start)
            .over()
            .label("scope_observed_start"),
            func.max(annual.c.bucket_observed_end).over().label("scope_observed_end"),
        ).order_by(annual.c.year, annual.c.group_kind, annual.c.group_value)
        count, rows = await self._count_and_fetch(
            query, budget, db, all_columns=True, keep_refused=True
        )
        bounds = _scope_bounds(rows)
        if count > budget:
            return count, [], bounds
        return (
            count,
            [
                AnnualShare(
                    row=(
                        int(r.year),
                        r.group_kind,
                        r.group_value,
                        _measure_total(r.total),
                        _measure_total(r.year_total),
                    ),
                    coverage=_observed_bucket(r),
                    denominator=_observed_bucket(
                        r,
                        observed="year_observed",
                        value="year_total",
                        facts="bucket_facts",
                    ),
                )
                for r in rows
            ],
            bounds,
        )

    async def comparable_ytd_bounds(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: RowScope,
        db: AsyncSession,
    ) -> tuple[date | None, date | None]:
        """Find eligible dates in the global interval before the display fold."""
        day = self._typed_date()
        conditions = self.row_conditions(
            graph_id, dashboard_id, scope, finite_date_bounds=True
        )
        bounds = (
            await db.execute(select(func.min(day), func.max(day)).where(*conditions))
        ).one()
        return bounds[0], bounds[1]

    async def comparable_ytd_totals(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: RowScope,
        first_year: int,
        cutoff: date,
        budget: int,
        db: AsyncSession,
    ) -> tuple[
        int, list[tuple[int, str, str | None, float | None, date, date]], ObservedBounds
    ]:
        """Bound year/group totals with each year's observed bounds and exact count.

        The statement also carries the scope-wide observed bounds of the displayed
        comparable window as window columns, so a refused comparable chart still
        states its cutoff facts from the execution that counted it.
        """
        window_scope = RowScope(
            audience=scope.audience,
            measure=scope.measure,
            entity_scope=scope.entity_scope,
            date_start=date(first_year, 1, 1),
            date_end=cutoff,
            allowed_measures=scope.allowed_measures,
        )
        typed = self._filtered_relation(
            graph_id, dashboard_id, window_scope, finite_date_bounds=True
        )
        year = extract("year", typed.c.typed_date)
        month = extract("month", typed.c.typed_date)
        day = extract("day", typed.c.typed_date)
        grouped = (
            select(
                year.label("year"),
                typed.c.group_kind,
                typed.c.group_value,
                func.sum(typed.c.measure_value).label("total"),
                func.min(typed.c.typed_date).label("first_day"),
                func.max(typed.c.typed_date).label("last_day"),
            )
            .where(
                or_(
                    month < cutoff.month, and_(month == cutoff.month, day <= cutoff.day)
                )
            )
            .group_by(year, typed.c.group_kind, typed.c.group_value)
            .subquery()
        )
        query = select(
            grouped.c.year,
            grouped.c.group_kind,
            grouped.c.group_value,
            grouped.c.total,
            func
            .min(grouped.c.first_day)
            .over(partition_by=grouped.c.year)
            .label("observed_start"),
            func
            .max(grouped.c.last_day)
            .over(partition_by=grouped.c.year)
            .label("observed_end"),
            func.min(grouped.c.first_day).over().label("scope_observed_start"),
            func.max(grouped.c.last_day).over().label("scope_observed_end"),
        ).order_by(grouped.c.year, grouped.c.group_kind, grouped.c.group_value)
        count, rows = await self._count_and_fetch(query, budget, db, keep_refused=True)
        bounds = _scope_bounds(rows)
        if count > budget:
            return count, [], bounds
        return (
            count,
            [
                (
                    int(row.year),
                    row.group_kind,
                    row.group_value,
                    _measure_total(row.total),
                    row.observed_start,
                    row.observed_end,
                )
                for row in rows
            ],
            bounds,
        )

    async def comparable_ytd_census(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: RowScope,
        first_year: int,
        cutoff: date,
        db: AsyncSession,
    ) -> tuple[int, int, bool]:
        """Source-fact census over the same comparable YTD window as the totals.

        Returns ``(facts, observed, store_covered)`` where ``facts`` is the sum of
        the stored ``eligible_facts`` and ``observed`` the sum of the stored
        per-measure observation counts, both restricted to the same per-year
        comparable cutoff predicate and emitted-market scope that
        ``comparable_ytd_totals`` reduces. One bounded aggregate row, so the
        chart's coverage stays correct when the row budget refuses the buckets.
        """
        window_scope = RowScope(
            audience=scope.audience,
            measure=scope.measure,
            entity_scope=scope.entity_scope,
            date_start=date(first_year, 1, 1),
            date_end=cutoff,
            allowed_measures=scope.allowed_measures,
        )
        _value, observed = self._measure_observation(scope.measure)
        typed = self._filtered_relation(
            graph_id,
            dashboard_id,
            window_scope,
            extra_columns={
                "measure_observed": observed,
                "fact_count": self._row_fact_count(),
            },
            finite_date_bounds=True,
        )
        month = extract("month", typed.c.typed_date)
        day = extract("day", typed.c.typed_date)
        row = (
            await db.execute(
                select(
                    func.sum(typed.c.fact_count).label("facts"),
                    func.sum(typed.c.measure_observed).label("observed"),
                    func.bool_or(typed.c.row_covered).label("covered"),
                    func.count().label("rows"),
                ).where(
                    or_(
                        month < cutoff.month,
                        and_(month == cutoff.month, day <= cutoff.day),
                    )
                )
            )
        ).one()
        covered_rows = (
            bool(row.covered)
            if int(row.rows or 0) > 0
            else await self._graph_is_covered(dashboard_id, graph_id, db)
        )
        return int(row.facts or 0), int(row.observed or 0), covered_rows

    # --- Weekly comparison (G04) --------------------------------------------

    async def weekly_current(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: RowScope,
        budget: int,
        db: AsyncSession,
    ) -> tuple[int, list[WeeklyTotal], ObservedBounds]:
        """Reduce current ISO-year/week/group buckets with their exact total.

        The grouping keys are the chart's own display keys and no predicate is
        applied beyond ``row_conditions``, so the current buckets partition the
        weekly scope's rows and ``bucket_facts`` is each bucket's
        ``sum(eligible_facts)``. Their sum is the chart's completeness census
        (task 375), read here instead of by a second statement over the scope.
        The same statement carries the scope-wide observed bounds as window
        columns for the chart-level projection.
        """
        _value, observed = self._measure_observation(scope.measure)
        typed = self._filtered_relation(
            graph_id,
            dashboard_id,
            scope,
            extra_columns={
                "measure_observed": observed,
                "fact_count": self._row_fact_count(),
            },
        )
        iso_year = extract("isoyear", typed.c.typed_date)
        iso_week = extract("week", typed.c.typed_date)
        grouped = (
            select(
                iso_year.label("iso_year"),
                iso_week.label("iso_week"),
                typed.c.group_kind.label("group_kind"),
                typed.c.group_value.label("group_value"),
                func.sum(typed.c.measure_value).label("total"),
                func.sum(typed.c.measure_observed).label("observed_facts"),
                func.sum(typed.c.fact_count).label("bucket_facts"),
                func.bool_or(typed.c.row_covered).label("covered"),
                func.min(typed.c.typed_date).label("bucket_observed_start"),
                func.max(typed.c.typed_date).label("bucket_observed_end"),
            )
            .group_by(iso_year, iso_week, typed.c.group_kind, typed.c.group_value)
            .subquery()
        )
        query = select(
            grouped,
            func
            .min(grouped.c.bucket_observed_start)
            .over()
            .label("scope_observed_start"),
            func.max(grouped.c.bucket_observed_end).over().label("scope_observed_end"),
        ).order_by(
            grouped.c.iso_year,
            grouped.c.iso_week,
            grouped.c.group_kind,
            grouped.c.group_value,
        )
        count, rows = await self._count_and_fetch(
            query, budget, db, all_columns=True, keep_refused=True
        )
        bounds = _scope_bounds(rows)
        if count > budget:
            return count, [], bounds
        return (
            count,
            [
                WeeklyTotal(
                    row=(
                        int(r.iso_year),
                        int(r.iso_week),
                        r.group_kind,
                        r.group_value,
                        _measure_total(r.total),
                    ),
                    coverage=_observed_bucket(r),
                )
                for r in rows
            ],
            bounds,
        )

    async def weekly_prior(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: RowScope,
        iso_pairs: tuple[tuple[int, int], ...],
        db: AsyncSession,
    ) -> dict[tuple[int, int], float | None]:
        """G04 prior: absolute total per requested prior ISO year/week.

        The baseline keeps category/advertiser/audience but does not inherit the
        current date bounds: it is a separate reduction over the requested ISO
        (year, week) pairs.
        """
        if not iso_pairs:
            return {}
        prior_scope = RowScope(
            audience=scope.audience,
            measure=scope.measure,
            category=scope.category,
            advertisers=scope.advertisers,
            profile_year=None,
            entity_scope=(
                scope.entity_scope.model_copy(update={"entity_ids": []})
                if scope.entity_scope is not None
                else None
            ),
            allowed_measures=scope.allowed_measures,
        )
        typed = self._filtered_relation(graph_id, dashboard_id, prior_scope)
        iso_year = extract("isoyear", typed.c.typed_date)
        iso_week = extract("week", typed.c.typed_date)
        wanted = [and_(iso_year == y, iso_week == w) for y, w in sorted(set(iso_pairs))]
        rows = await db.execute(
            select(
                iso_year.label("iso_year"),
                iso_week.label("iso_week"),
                func.sum(typed.c.measure_value).label("total"),
            )
            .where(_any_of(wanted))
            .group_by(iso_year, iso_week)
            .limit(len(set(iso_pairs)))
        )
        return {
            (int(r.iso_year), int(r.iso_week)): _measure_total(r.total) for r in rows
        }

    # --- Profile reductions (G05-G10) ---------------------------------------

    def _profile_segments_relation(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: RowScope,
        segment_key: str,
        *,
        by_year: bool = False,
        finite_date_bounds: bool = False,
    ) -> Any:
        """Build the retained-null-row segment relation, optionally per year.

        The single-year and all-years reductions share this one builder: adding
        ``by_year`` only adds the calendar-year key to every grouping and every
        partition, so the scope totals, group totals and missing-fact rules stay
        identical per year instead of being re-expressed in a second query. The
        scope-wide observed date bounds ride the same reduction so a chart's
        cutoff facts need no second statement.
        """
        if segment_key not in _PROFILE_SEGMENT_KEYS:
            raise ValueError(f"Unsupported segment key: {segment_key}")
        _value, observed = self._measure_observation(scope.measure)
        typed = self._filtered_relation(
            graph_id,
            dashboard_id,
            scope,
            extra_columns={
                "segment": self._segment_value(segment_key),
                "measure_observed": observed,
                "fact_count": self._row_fact_count(),
            },
            finite_date_bounds=finite_date_bounds,
        )
        year = self._calendar_year(typed.c.typed_date) if by_year else None
        grouped_keys: list[Any] = [
            typed.c.group_kind,
            typed.c.group_value,
            typed.c.segment,
        ]
        grouped_columns: list[Any] = []
        if year is not None:
            grouped_keys = [year, *grouped_keys]
            grouped_columns.append(year.label("year"))
        grouped_columns.extend([
            typed.c.group_kind.label("group_kind"),
            typed.c.group_value.label("group_value"),
            cast(typed.c.segment, Model.dims[_BRAND].astext.type).label("segment"),
            func.sum(typed.c.measure_value).label("segment_total"),
            func.sum(typed.c.measure_observed).label("observed_facts"),
            func.sum(typed.c.fact_count).label("bucket_facts"),
            func.bool_or(typed.c.row_covered).label("covered"),
            func.min(typed.c.typed_date).label("bucket_observed_start"),
            func.max(typed.c.typed_date).label("bucket_observed_end"),
        ])
        grouped = select(*grouped_columns).group_by(*grouped_keys).subquery()
        group_partition: list[Any] = [grouped.c.group_kind, grouped.c.group_value]
        scope_partition: list[Any] | None = None
        if by_year:
            group_partition = [grouped.c.year, *group_partition]
            scope_partition = [grouped.c.year]
        rendered = grouped.c.segment.is_not(None)
        # First pass: the year/scope totals and, per row, whether its group
        # placed any segment. Both read the retained null row, so the census and
        # the "rendered no segment" test need no second statement.
        flagged_columns: list[Any] = []
        if by_year:
            flagged_columns.append(grouped.c.year)
        flagged_columns.extend([
            grouped.c.group_kind,
            grouped.c.group_value,
            grouped.c.segment,
            grouped.c.segment_total,
            grouped.c.observed_facts,
            grouped.c.bucket_facts,
            grouped.c.covered,
            func
            .bool_or(rendered)
            .over(partition_by=group_partition)
            .label("group_rendered"),
            _window_over(func.sum(grouped.c.bucket_facts), scope_partition).label(
                "scope_facts"
            ),
            _window_over(
                func.sum(
                    case((grouped.c.covered, grouped.c.bucket_facts), else_=literal(0))
                ),
                scope_partition,
            ).label("scope_covering_facts"),
            _window_over(func.bool_or(grouped.c.covered), scope_partition).label(
                "scope_covered"
            ),
            _window_over(
                func.min(grouped.c.bucket_observed_start), scope_partition
            ).label("scope_observed_start"),
            _window_over(
                func.max(grouped.c.bucket_observed_end), scope_partition
            ).label("scope_observed_end"),
        ])
        flagged = select(*flagged_columns).subquery()
        # Second pass: the null facts of a group that placed nothing are the
        # missing-dimension facts; every group window filters the retained row out.
        null_only = and_(
            flagged.c.segment.is_(None),
            ~flagged.c.group_rendered,
        )
        flagged_partition: list[Any] = [flagged.c.group_kind, flagged.c.group_value]
        flagged_scope_partition: list[Any] | None = None
        if by_year:
            flagged_partition = [flagged.c.year, *flagged_partition]
            flagged_scope_partition = [flagged.c.year]
        scoped_columns: list[Any] = []
        if by_year:
            scoped_columns.append(flagged.c.year)
        scoped_columns.extend([
            flagged.c.group_kind,
            flagged.c.group_value,
            flagged.c.segment,
            flagged.c.segment_total,
            flagged.c.observed_facts,
            flagged.c.bucket_facts,
            flagged.c.covered,
            flagged.c.scope_facts,
            flagged.c.scope_covering_facts,
            flagged.c.scope_covered,
            flagged.c.scope_observed_start,
            flagged.c.scope_observed_end,
            _window_over(
                func.sum(case((null_only, flagged.c.bucket_facts), else_=literal(0))),
                flagged_scope_partition,
            ).label("scope_missing_facts"),
            func
            .sum(flagged.c.segment_total)
            .filter(flagged.c.segment.is_not(None))
            .over(partition_by=flagged_partition)
            .label("group_total"),
            func
            .sum(flagged.c.observed_facts)
            .filter(flagged.c.segment.is_not(None))
            .over(partition_by=flagged_partition)
            .label("group_observed"),
            func
            .sum(flagged.c.bucket_facts)
            .filter(flagged.c.segment.is_not(None))
            .over(partition_by=flagged_partition)
            .label("group_facts"),
            func
            .bool_or(flagged.c.covered)
            .filter(flagged.c.segment.is_not(None))
            .over(partition_by=flagged_partition)
            .label("group_covered"),
        ])
        return select(*scoped_columns).subquery()

    async def profile_segments(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: RowScope,
        segment_key: str,
        budget: int,
        db: AsyncSession,
        *,
        rank_segments: bool = False,
    ) -> tuple[int, list[SegmentShare], ObservedBounds]:
        """G05-G10: one segment row with its segment and group observation evidence.

        Each row's segment share is computed against the complete group total, so
        a segment can never disappear from a nonzero denominator because another
        field was grouped away. G10 merges exact raw ``source_channel`` variants
        by canonical display ``channel`` because the segment key is the derived
        display field. Duration segments order numerically in the service.

        The null-segment row is **retained** in the grouping so the scope's rows
        partition into rendered segments plus one null row per group, and every
        group window is narrowed with ``FILTER (WHERE segment IS NOT NULL)`` so
        that row reaches no segment list, no group total and no share denominator.
        The same reduction then states the whole scope's facts
        (``scope.facts``), the null-segment facts of the groups that rendered no
        segment (``scope.missing_facts``) and its own coverage state, which is why
        G06-G10 no longer issue a separate census or missing-dimension statement.
        The rendered total is counted with ``count(*) FILTER (WHERE segment IS NOT
        NULL)`` so the retained row never states ``true_row_count``.

        A row whose segment is missing (a blank numeric duration) is never folded
        in as a zero segment: when its group placed no fact it is a
        ``missing_dimension_fact``, and when the group placed some it stays in the
        census only. G05 keeps its separate census and missing statements because
        ``duration_family_totals`` is limit-bounded (see the service exception).
        The returned ``ObservedBounds`` are the scope-wide inclusive observed
        dates carried by the same reduction, including on a refused page.
        """
        scoped = self._profile_segments_relation(
            graph_id,
            dashboard_id,
            scope,
            segment_key,
            by_year=False,
        )
        query = (
            select(scoped)
            .where(scoped.c.segment.is_not(None))
            .order_by(scoped.c.group_kind, scoped.c.group_value, scoped.c.segment)
        )
        if rank_segments:
            segment_volume = func.sum(scoped.c.segment_total).over(
                partition_by=scoped.c.segment
            )
            query = query.order_by(None).order_by(
                segment_volume.desc().nulls_last(),
                scoped.c.segment.collate("C"),
                scoped.c.group_kind,
                scoped.c.group_value,
            )
        count, rows = await self._count_and_fetch(
            query,
            budget,
            db,
            total=func.count().filter(scoped.c.segment.is_not(None)),
            keep_refused=True,
        )
        bounds = _scope_bounds(rows)
        if count > budget:
            return count, [], bounds
        return count, [_segment_share(r) for r in rows], bounds

    async def profile_segments_by_year(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: RowScope,
        segment_key: str,
        budget: int,
        db: AsyncSession,
        *,
        rank_segments: bool = False,
    ) -> dict[int, SegmentYear]:
        """G05-G10: one year-partitioned execution of the segment reduction.

        Every year carries its own rendered count window and bounded page of
        ``budget + 1`` rows; a year whose rows all have a null segment still
        transfers one year-level summary row carrying the scope totals, so that
        year's empty payload and coverage are assembled from this one execution
        rather than a per-year fallback statement.
        """
        scoped = self._profile_segments_relation(
            graph_id,
            dashboard_id,
            scope,
            segment_key,
            by_year=True,
            finite_date_bounds=scope.entity_scope is not None,
        )
        source = select(scoped)
        if rank_segments:
            segment_volume = func.sum(scoped.c.segment_total).over(
                partition_by=[scoped.c.year, scoped.c.segment]
            )
            source = select(scoped, segment_volume.label("segment_volume"))
        source_rows = source.subquery()
        rendered_flag = case(
            (source_rows.c.segment.is_not(None), 0),
            else_=literal(1),
        )
        order_keys: list[Any] = [rendered_flag]
        if rank_segments:
            order_keys.extend([
                source_rows.c.segment_volume.desc().nulls_last(),
                source_rows.c.segment.collate("C"),
                source_rows.c.group_kind,
                source_rows.c.group_value,
            ])
        else:
            order_keys.extend([
                source_rows.c.group_kind,
                source_rows.c.group_value,
                source_rows.c.segment,
            ])
        ranked = select(
            source_rows,
            func
            .count()
            .filter(source_rows.c.segment.is_not(None))
            .over(partition_by=source_rows.c.year)
            .label("year_rendered_count"),
            func
            .row_number()
            .over(partition_by=source_rows.c.year, order_by=order_keys)
            .label("page_rank"),
        ).subquery()
        keep = or_(
            and_(
                ranked.c.segment.is_not(None),
                ranked.c.page_rank <= budget + 1,
            ),
            and_(
                ranked.c.segment.is_(None),
                ranked.c.year_rendered_count == 0,
                ranked.c.page_rank == 1,
            ),
        )
        rows = (
            await db.execute(
                select(ranked).where(keep).order_by(ranked.c.year, ranked.c.page_rank)
            )
        ).all()
        grouped_rows: dict[int, list[Any]] = {}
        for row in rows:
            grouped_rows.setdefault(int(row.year), []).append(row)
        result: dict[int, SegmentYear] = {}
        for year_value, year_rows in grouped_rows.items():
            count = int(year_rows[0]._mapping["year_rendered_count"])
            rendered_rows = [row for row in year_rows if row.segment is not None]
            if len(rendered_rows) != min(count, budget + 1):
                raise RuntimeError(_COUNT_DISAGREEMENT)
            result[year_value] = SegmentYear(
                count=count,
                segments=(
                    ()
                    if count > budget
                    else tuple(_segment_share(row) for row in rendered_rows)
                ),
                scope=_segment_scope(year_rows[0]),
            )
        return result

    def _group_missing_dimension_facts_query(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: RowScope,
        segment_key: str,
        *,
        by_year: bool = False,
        finite_date_bounds: bool = False,
    ) -> Select[Any]:
        if segment_key not in _PROFILE_SEGMENT_KEYS:
            raise ValueError(f"Unsupported segment key: {segment_key}")
        typed = self._filtered_relation(
            graph_id,
            dashboard_id,
            scope,
            extra_columns={
                "segment": self._segment_value(segment_key),
                "fact_count": self._row_fact_count(),
            },
            finite_date_bounds=finite_date_bounds,
        )
        segmented = func.count().filter(typed.c.segment.is_not(None))
        columns: list[Any] = []
        group_keys: list[Any] = []
        if by_year:
            year = self._calendar_year(typed.c.typed_date)
            columns.append(year.label("year"))
            group_keys.append(year)
        columns.extend([
            typed.c.group_kind.label("group_kind"),
            typed.c.group_value.label("group_value"),
            func.sum(
                case(
                    (typed.c.segment.is_(None), typed.c.fact_count),
                    else_=literal(0),
                ),
            ).label("missing_facts"),
            segmented.label("rendered_segments"),
        ])
        group_keys.extend([typed.c.group_kind, typed.c.group_value])
        return select(*columns).group_by(*group_keys)

    async def group_missing_dimension_facts(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: RowScope,
        segment_key: str,
        db: AsyncSession,
    ) -> dict[tuple[str, str | None], int]:
        """Source facts per display group that its segment dimension cannot place.

        A group that renders at least one segment still renders the fact, because
        the fact belongs to the group; only a group with no segment at all is
        genuinely unable to place its facts, and those facts are reported here
        instead of being read as a zero segment. The count is the same source
        fact as every other coverage count.
        """
        rows = await db.execute(
            self._group_missing_dimension_facts_query(
                graph_id,
                dashboard_id,
                scope,
                segment_key,
                by_year=False,
            )
        )
        return {
            (r.group_kind, r.group_value): int(r.missing_facts or 0)
            for r in rows
            if int(r.missing_facts or 0) > 0 and int(r.rendered_segments) == 0
        }

    async def group_missing_dimension_facts_by_year(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: RowScope,
        segment_key: str,
        db: AsyncSession,
    ) -> dict[int, dict[tuple[str, str | None], int]]:
        """The missing-dimension facts of every calendar year in one execution."""
        rows = await db.execute(
            self._group_missing_dimension_facts_query(
                graph_id,
                dashboard_id,
                scope,
                segment_key,
                by_year=True,
                finite_date_bounds=scope.entity_scope is not None,
            )
        )
        result: dict[int, dict[tuple[str, str | None], int]] = {}
        for r in rows:
            missing = int(r.missing_facts or 0)
            if missing > 0 and int(r.rendered_segments) == 0:
                result.setdefault(int(r.year), {})[(r.group_kind, r.group_value)] = (
                    missing
                )
        return result

    def _duration_family_relation(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: RowScope,
        raw_measure: str,
        standard_measure: str,
        *,
        by_year: bool = False,
        finite_date_bounds: bool = False,
    ) -> Any:
        if (
            raw_measure not in scope.allowed_measures
            or standard_measure not in scope.allowed_measures
        ):
            raise ValueError("Unsupported duration family measure")
        raw_observed = self._measure_observed(raw_measure)
        standard_observed = self._measure_observed(standard_measure)
        pair = Model.metrics[COVERAGE_KEY]["pairs"][
            _pair_key(raw_measure, standard_measure)
        ]
        # Materialize the group kind/value columns once in a subquery: grouping
        # by the raw CASE expressions re-emits them with fresh bind markers, so
        # PostgreSQL cannot match them to the SELECT list and refuses the query.
        columns: list[Any] = [
            self._group_kind_column(scope).label("group_kind"),
            self._group_value_column(scope).label("group_value"),
            cast(Model.metrics[raw_measure].astext, Float).label("raw_value"),
            cast(Model.metrics[standard_measure].astext, Float).label("std_value"),
            raw_observed.label("raw_observed"),
            standard_observed.label("std_observed"),
            cast(pair["joint_observed"].astext, Integer).label("joint_observed"),
            cast(pair["raw_sum"].astext, Float).label("joint_raw"),
            cast(pair["standard_sum"].astext, Float).label("joint_standard"),
            cast(Model.dims[_DURATION].astext, Float).label("duration"),
            self._row_fact_count().label("fact_count"),
            Model.metrics[COVERAGE_KEY].is_not(None).label("covered"),
        ]
        if by_year:
            columns.append(self._calendar_year(self._typed_date()).label("year"))
        return (
            select(*columns)
            .where(
                *self.row_conditions(
                    graph_id,
                    dashboard_id,
                    scope,
                    finite_date_bounds=finite_date_bounds,
                )
            )
            .subquery()
        )

    def _duration_family_group_query(self, typed: Any, *, by_year: bool) -> Select[Any]:
        columns: list[Any] = []
        group_keys: list[Any] = []
        if by_year:
            columns.append(typed.c.year.label("year"))
            group_keys.append(typed.c.year)
        columns.extend([
            typed.c.group_kind.label("group_kind"),
            typed.c.group_value.label("group_value"),
            func.sum(typed.c.raw_value).label("raw_total"),
            func.sum(typed.c.std_value).label("std_total"),
            func.sum(typed.c.raw_observed).label("raw_observed"),
            func.sum(typed.c.std_observed).label("std_observed"),
            func.sum(typed.c.joint_observed).label("joint_observed"),
            func.sum(typed.c.joint_raw).label("joint_raw"),
            func.sum(typed.c.joint_standard).label("joint_standard"),
            func.sum(typed.c.fact_count).label("facts"),
            # A fact the family's own numeric dimension does not carry
            # (a blank duration) is excluded from this ratio only.
            func.sum(
                case(
                    (typed.c.duration.is_(None), typed.c.fact_count),
                    else_=literal(0),
                ),
            ).label("missing_dimension"),
            func.bool_or(typed.c.covered).label("covered"),
        ])
        group_keys.extend([typed.c.group_kind, typed.c.group_value])
        return select(*columns).group_by(*group_keys)

    async def duration_family_totals(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: RowScope,
        raw_measure: str,
        standard_measure: str,
        group_budget: int,
        db: AsyncSession,
    ) -> dict[tuple[str, str | None], FamilyRatio]:
        """G05 family pair: per display group, the paired ratio and its evidence.

        Both members of the approved raw/standard pair are taken from the same
        group so the family average covers the full family, including
        duration-zero rows. The ratio reads the stored joint count and the
        jointly observed sums, so only a fact that observed *both* members moves
        it: a fact that observed neither, or only one, can neither add to the
        ratio nor stand in for an observation. The group's facts and the facts
        the family's own numeric dimension left out are reported beside it. A
        zero raw denominator still returns an unavailable value.
        """
        typed = self._duration_family_relation(
            graph_id,
            dashboard_id,
            scope,
            raw_measure,
            standard_measure,
            by_year=False,
        )
        rows = (
            await db.execute(
                self._duration_family_group_query(typed, by_year=False).limit(
                    group_budget
                )
            )
        ).all()
        return {(r.group_kind, r.group_value): _family_ratio(r) for r in rows}

    async def duration_family_totals_by_year(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: RowScope,
        raw_measure: str,
        standard_measure: str,
        group_budgets: dict[int, int],
        db: AsyncSession,
    ) -> dict[int, dict[tuple[str, str | None], FamilyRatio]]:
        """G05 family pairs for every calendar year in one execution.

        Each year applies its own group budget (the number of distinct groups on
        that year's returned segment page), never one global limit, and keeps the
        single-year grouping/selection semantics.
        """
        typed = self._duration_family_relation(
            graph_id,
            dashboard_id,
            scope,
            raw_measure,
            standard_measure,
            by_year=True,
            finite_date_bounds=scope.entity_scope is not None,
        )
        grouped = self._duration_family_group_query(typed, by_year=True).subquery()
        ranked = select(
            grouped,
            func.row_number().over(partition_by=grouped.c.year).label("page_rank"),
        ).subquery()
        budget_case = (
            case(
                *(
                    (ranked.c.year == year, budget)
                    for year, budget in group_budgets.items()
                ),
                else_=literal(0),
            )
            if group_budgets
            else literal(0)
        )
        rows = (
            await db.execute(
                select(ranked)
                .where(ranked.c.page_rank <= budget_case)
                .order_by(ranked.c.year, ranked.c.page_rank)
            )
        ).all()
        result: dict[int, dict[tuple[str, str | None], FamilyRatio]] = {}
        for r in rows:
            result.setdefault(int(r.year), {})[(r.group_kind, r.group_value)] = (
                _family_ratio(r)
            )
        return result

    async def latest_profile_year(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: RowScope,
        db: AsyncSession,
    ) -> int | None:
        """Resolve the default year with one scalar over the complete row context."""
        year = await db.scalar(
            select(func.max(extract("year", self._typed_date()))).where(
                *self.row_conditions(
                    graph_id,
                    dashboard_id,
                    scope,
                    finite_date_bounds=scope.entity_scope is not None,
                )
            )
        )
        return int(year) if year is not None else None

    async def profile_years(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: RowScope,
        db: AsyncSession,
    ) -> list[int]:
        """The available calendar years over the complete rank row context.

        Uses the same row context as ``latest_profile_year`` (audience, category
        selection, date interval and measure), returning the sorted distinct
        years in one statement.
        """
        year = self._calendar_year(self._typed_date())
        rows = await db.execute(
            select(year)
            .where(
                *self.row_conditions(
                    graph_id,
                    dashboard_id,
                    scope,
                    finite_date_bounds=scope.entity_scope is not None,
                )
            )
            .group_by(year)
            .order_by(year)
        )
        return [int(row[0]) for row in rows]

    def _scope_census_query(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: RowScope | None,
        *,
        date_start: date | None = None,
        date_end: date | None = None,
        by_year: bool = False,
        finite_date_bounds: bool = False,
    ) -> Select[Any]:
        if scope is not None:
            conditions = self.row_conditions(
                graph_id,
                dashboard_id,
                scope,
                finite_date_bounds=finite_date_bounds,
            )
        else:
            conditions = [
                Model.dashboard_id == dashboard_id,
                Model.graph_id == graph_id,
            ]
            typed_day = self._typed_date()
            if date_start is not None:
                start: Any = (
                    cast(literal(date_start.isoformat()), Date)
                    if date_start in (date.min, date.max)
                    else date_start
                )
                conditions.append(typed_day >= start)
            if date_end is not None:
                end: Any = (
                    cast(literal(date_end.isoformat()), Date)
                    if date_end in (date.min, date.max)
                    else date_end
                )
                conditions.append(typed_day <= end)
        covered = Model.metrics[COVERAGE_KEY].is_not(None)
        columns: list[Any] = [
            func.sum(self._row_fact_count()).label("facts"),
            func.sum(
                case((covered, self._row_fact_count()), else_=literal(0)),
            ).label("covered_facts"),
            func.count().label("rows"),
            func.min(self._typed_date()).label("scope_observed_start"),
            func.max(self._typed_date()).label("scope_observed_end"),
        ]
        if scope is not None:
            _value, observed_expr = self._measure_observation(scope.measure)
            columns.append(func.sum(observed_expr).label("observed"))
        if by_year:
            year = self._calendar_year(self._typed_date())
            return (
                select(year.label("year"), *columns)
                .where(*conditions)
                .group_by(year)
                .order_by(year)
            )
        return select(*columns).where(*conditions)

    async def scope_census(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: RowScope | None,
        db: AsyncSession,
        *,
        date_start: date | None = None,
        date_end: date | None = None,
    ) -> tuple[int, int, bool, int | None, ObservedBounds]:
        """The chart scope's source-fact population and its coverage state.

        Returns ``(facts, covered_facts, store_covered, observed_facts, bounds)``
        where ``facts`` is the
        source-fact population of the rows the chart scopes (the stored
        ``eligible_facts``, the same unit as every chart count and as the
        measure's own ``observed`` count), ``covered_facts`` the part of it
        carried by rows that state coverage, ``store_covered`` whether the
        store holds any covered row at all, and ``bounds`` the inclusive observed
        dates of the same row scope.

        ``scope`` is the chart's own frozen scope, so the population carries the
        request's audience/category/advertiser, entity selection and profile
        year exactly like the buckets it is paired with. Passing ``None`` with an
        explicit ``date_start``/``date_end`` keeps the date-window census used by
        an aggregate that has no other scope predicate.

        The third value is what makes the states total. A graph with no covered
        row is **legacy** (nothing can be claimed) even though ``0 == 0`` would
        otherwise look like complete coverage; a graph with a covered row yields
        a covered chart even when the window itself reads no row.

        The annual and weekly charts no longer call this for a non-empty scope:
        their own reduction sums the same facts from its buckets (task 375), and
        they fall back to this statement only when the scope folded no bucket,
        because then no row is left to state the store's coverage. The profile
        chart (G05) and the entity scatter (G11) still read their census here.
        """
        row = (
            await db.execute(
                self._scope_census_query(
                    graph_id,
                    dashboard_id,
                    scope,
                    date_start=date_start,
                    date_end=date_end,
                )
            )
        ).one()
        covered_rows = (
            int(row.covered_facts or 0) > 0
            if int(row.rows or 0) > 0
            else await self._graph_is_covered(dashboard_id, graph_id, db)
        )
        observed = int(row.observed or 0) if scope is not None else None
        return (
            int(row.facts or 0),
            int(row.covered_facts or 0),
            covered_rows,
            observed,
            ObservedBounds(start=row.scope_observed_start, end=row.scope_observed_end),
        )

    async def scope_census_by_year(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: RowScope,
        db: AsyncSession,
    ) -> dict[int, tuple[int, int, bool, int, ObservedBounds]]:
        """The chart scope's census per calendar year in one execution.

        Only years that contain matching rows appear in the result; a year with
        no row is decided by the graph's single covered-state probe in the
        service, never by a per-year statement here. Each year's tuple carries
        the inclusive observed dates of that year's row scope beside the census
        values.
        """
        rows = (
            await db.execute(
                self._scope_census_query(
                    graph_id,
                    dashboard_id,
                    scope,
                    by_year=True,
                    finite_date_bounds=scope.entity_scope is not None,
                )
            )
        ).all()
        return {
            int(row.year): (
                int(row.facts or 0),
                int(row.covered_facts or 0),
                int(row.covered_facts or 0) > 0,
                int(row.observed or 0),
                ObservedBounds(
                    start=row.scope_observed_start,
                    end=row.scope_observed_end,
                ),
            )
            for row in rows
        }

    async def scope_census_with_missing(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: RowScope,
        segment_key: str,
        db: AsyncSession,
    ) -> tuple[int, int, bool, int, int]:
        """One grouped pass for a profile chart's census and missing-dimension facts.

        Returns ``(facts, covered_facts, store_covered, missing_dimension_facts,
        observed_facts)``. It reads the chart's filtered relation exactly once and
        derives, per display group, the source-fact population, its covered part,
        the facts the group's segment dimension cannot place, and the selected
        measure's observation count. The census values replace the separate census
        and missing-dimension scans: ``facts``/``covered_facts``/``observed_facts``
        are summed over every group, and ``missing_dimension_facts`` keeps only a
        group that has a missing segment and no rendered segment at all.
        """
        if segment_key not in _PROFILE_SEGMENT_KEYS:
            raise ValueError(f"Unsupported segment key: {segment_key}")
        _value, observed_expr = self._measure_observation(scope.measure)
        typed = self._filtered_relation(
            graph_id,
            dashboard_id,
            scope,
            extra_columns={
                "segment": self._segment_value(segment_key),
                "fact_count": self._row_fact_count(),
                "measure_observed": observed_expr,
            },
        )
        rows = (
            await db.execute(
                select(
                    typed.c.group_kind.label("group_kind"),
                    typed.c.group_value.label("group_value"),
                    func.sum(typed.c.fact_count).label("facts"),
                    func.sum(
                        case(
                            (typed.c.row_covered, typed.c.fact_count), else_=literal(0)
                        ),
                    ).label("covered_facts"),
                    func.sum(
                        case(
                            (typed.c.segment.is_(None), typed.c.fact_count),
                            else_=literal(0),
                        ),
                    ).label("missing_facts"),
                    func.sum(typed.c.measure_observed).label("observed_facts"),
                    func
                    .count()
                    .filter(typed.c.segment.is_not(None))
                    .label("rendered_segments"),
                    func.count().label("rows"),
                ).group_by(typed.c.group_kind, typed.c.group_value)
            )
        ).all()
        facts = sum(int(r.facts or 0) for r in rows)
        covered_facts = sum(int(r.covered_facts or 0) for r in rows)
        observed_facts = sum(int(r.observed_facts or 0) for r in rows)
        total_rows = sum(int(r.rows or 0) for r in rows)
        missing = sum(
            int(r.missing_facts or 0)
            for r in rows
            if int(r.missing_facts or 0) > 0 and int(r.rendered_segments or 0) == 0
        )
        store_covered = (
            covered_facts > 0
            if total_rows > 0
            else await self._graph_is_covered(dashboard_id, graph_id, db)
        )
        return facts, covered_facts, store_covered, missing, observed_facts

    async def _graph_is_covered(
        self,
        dashboard_id: UUID,
        graph_id: UUID,
        db: AsyncSession,
    ) -> bool:
        """Whether the graph holds at least one row that states coverage.

        Only a store whose rows all predate the reserved object is legacy, so a
        single covered row is enough to keep the null-aware contract for an
        empty window while a fully legacy store keeps its legacy payload.

        This is a bounded ``LIMIT 1`` probe and stays the one witness a chart
        with no folded row has: the annual and weekly charts derive their census
        from their own buckets, so they reach this probe only through
        ``scope_census``'s ``rows == 0`` branch, when the scope itself read
        nothing and no bucket can state whether the store carries coverage.
        """
        found = await db.scalar(
            select(literal(1))
            .select_from(Model)
            .where(
                Model.dashboard_id == dashboard_id,
                Model.graph_id == graph_id,
                Model.metrics[COVERAGE_KEY].is_not(None),
            )
            .limit(1)
        )
        return found is not None

    async def graph_is_covered(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        db: AsyncSession,
    ) -> bool:
        """Public one-row graph coverage probe for years with no census row."""
        return await self._graph_is_covered(dashboard_id, graph_id, db)

    # --- Contextual options -------------------------------------------------

    def _option_value_expression(self, dim_key: str) -> Any:
        """The allowlisted text expression one data-derived vocabulary selects."""
        if dim_key == "year":
            return cast(
                extract("year", self._typed_date()), Model.dims[_DATE].astext.type
            )
        if dim_key == _AUDIENCE:
            return self._audience_key()
        return Model.dims[dim_key].astext

    def _option_row_conditions(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        dim_key: str,
        context: RowScope,
    ) -> list[Any]:
        """The eligibility predicate of one vocabulary's own option context."""
        return self.row_conditions(
            graph_id,
            dashboard_id,
            context,
            finite_date_bounds=dim_key == "year" and context.entity_scope is not None,
        )

    async def option_page(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        dim_key: str,
        context: RowScope,
        exclude_values: tuple[str, ...],
        selected_values: tuple[str, ...],
        offset: int,
        limit: int,
        db: AsyncSession,
        *,
        search: str | None = None,
    ) -> tuple[int, list[str], list[str]]:
        """Return exact candidate count, SQL page and bounded selected membership."""
        if dim_key == "date":
            complete = await self._observed_bounds(graph_id, dashboard_id, context, db)
            candidates = [v for v in complete if v not in exclude_values]
            return (
                len(candidates),
                candidates[offset : offset + limit],
                [v for v in selected_values if v in complete],
            )
        if dim_key not in _OPTION_VOCABULARY_KEYS:
            raise ValueError(f"Unsupported option dimension: {dim_key}")
        value = self._option_value_expression(dim_key)
        conditions = self._option_row_conditions(
            graph_id, dashboard_id, dim_key, context
        )
        complete_relation = (
            select(value.label("value"))
            .distinct()
            .where(*conditions, value.is_not(None))
            .subquery()
        )
        candidates = select(complete_relation.c.value)
        if exclude_values:
            candidates = candidates.where(
                ~_matches_values(complete_relation.c.value, exclude_values)
            )
        if search is not None:
            candidates = candidates.where(
                complete_relation.c.value.icontains(search, autoescape=True)
            )
        count = int(
            await db.scalar(select(func.count()).select_from(candidates.subquery()))
            or 0
        )
        page = (
            list(
                await db.scalars(
                    candidates
                    .order_by(complete_relation.c.value)
                    .offset(offset)
                    .limit(limit)
                )
            )
            if count > offset
            else []
        )
        valid = (
            list(
                await db.scalars(
                    select(complete_relation.c.value)
                    .where(_matches_values(complete_relation.c.value, selected_values))
                    .order_by(complete_relation.c.value)
                    .limit(len(set(selected_values)))
                )
            )
            if selected_values
            else []
        )
        return count, page, valid

    async def option_vocabularies(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        context: RowScope,
        requests: Sequence[OptionVocabularyRequest],
        db: AsyncSession,
        *,
        finite_date_bounds: bool,
    ) -> list[tuple[int, list[str], list[str]]]:
        """Serve several data-derived vocabularies from one scan of the option graph.

        The caller passes only vocabularies that share the same option context,
        so one row predicate applies to all of them. Every row of the frozen
        option graph is resolved once and unpivoted into ``(control, value)``
        pairs, then the database itself deduplicates, orders, counts and bounds
        the page: ``ORDER BY``/``row_number()`` use the database collation,
        ``count(*) FILTER`` supplies ``total_count`` and the page window is a
        rank predicate. Only the page rows and the selected values (for
        complete-set validity) are transferred; nothing is sorted, searched or
        paginated in Python.

        One statement replaces a count, a page and (with a selection) a validity
        statement per control, and it runs under the connection's default
        ``work_mem``: the plan deduplicates through a hash aggregate and sorts
        only the handful of distinct rows, so no statement-local tuning is
        required.
        """
        if not requests:
            return []
        expressions: list[Any] = []
        for request in requests:
            if request.dim_key not in _OPTION_VOCABULARY_KEYS:
                raise ValueError(f"Unsupported option dimension: {request.dim_key}")
            expressions.append(self._option_value_expression(request.dim_key))
        lateral_values = lateral(
            func
            .unnest(
                array(expressions, type_=String()),
                array(
                    [literal(index) for index in range(len(requests))], type_=Integer()
                ),
            )
            .table_valued("value", "control")
            .render_derived()
        )
        conditions = self.row_conditions(
            graph_id,
            dashboard_id,
            context,
            finite_date_bounds=finite_date_bounds,
        )
        rows = (
            select(lateral_values.c.control, lateral_values.c.value)
            .select_from(Model)
            .join(lateral_values, true())
            .where(*conditions, lateral_values.c.value.is_not(None))
            .distinct()
            .subquery("option_rows")
        )
        candidate = case(
            *[
                (rows.c.control == index, self._option_candidate(rows.c.value, request))
                for index, request in enumerate(requests)
            ],
            else_=literal(False),
        )
        candidates = select(
            rows.c.control,
            rows.c.value,
            candidate.label("candidate"),
        ).subquery("option_candidates")
        windowed = select(
            candidates.c.control,
            candidates.c.value,
            candidates.c.candidate,
            func
            .count()
            .filter(candidates.c.candidate)
            .over(partition_by=candidates.c.control)
            .label("total_count"),
            func
            .row_number()
            .over(
                partition_by=[candidates.c.control, candidates.c.candidate],
                order_by=candidates.c.value,
            )
            .label("rank"),
        ).subquery("option_window")
        page = or_(*[
            and_(
                windowed.c.control == index,
                windowed.c.candidate,
                windowed.c.rank > request.offset,
                windowed.c.rank <= request.offset + request.limit,
            )
            for index, request in enumerate(requests)
        ])
        membership = [
            and_(
                windowed.c.control == index,
                _matches_values(windowed.c.value, request.selected_values),
            )
            for index, request in enumerate(requests)
            if request.selected_values
        ]
        statement = (
            select(
                windowed.c.control,
                windowed.c.value,
                windowed.c.candidate,
                windowed.c.total_count,
                windowed.c.rank,
                page.label("in_page"),
            )
            .where(or_(windowed.c.rank == 1, page, *membership))
            .order_by(windowed.c.control, windowed.c.rank)
        )
        transferred = list((await db.execute(statement)).all())
        observed: list[set[str]] = [set() for _ in requests]
        pages: list[list[str]] = [[] for _ in requests]
        totals: list[int] = [0 for _ in requests]
        for row in transferred:
            control = int(row.control)
            observed[control].add(row.value)
            totals[control] = int(row.total_count)
            if row.in_page:
                pages[control].append(row.value)
        return [
            (
                totals[index],
                pages[index],
                [
                    value
                    for value in dict.fromkeys(request.selected_values)
                    if value in observed[index]
                ],
            )
            for index, request in enumerate(requests)
        ]

    @staticmethod
    def _option_candidate(
        value: ColumnElement[Any],
        request: OptionVocabularyRequest,
    ) -> ColumnElement[bool]:
        """A value's candidate flag: not its own selection, matching any search."""
        candidate: Any = literal(True)
        if request.exclude_values:
            candidate = and_(candidate, ~_matches_values(value, request.exclude_values))
        if request.search is not None:
            candidate = and_(
                candidate, value.icontains(request.search, autoescape=True)
            )
        return candidate

    async def chart_observed_bounds(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: RowScope,
        db: AsyncSession,
    ) -> tuple[date | None, date | None]:
        """Inclusive observed date bounds of one chart's applied row scope.

        This is the same index-supported aggregate as :meth:`_observed_bounds`,
        applying the chart's complete ``row_conditions`` predicate (audience,
        category, entity scope categories, advertisers, date bounds and profile
        year). The aggregate reads the stored ISO-8601 **text** key
        (``dims ->> 'date'``, :meth:`_date_key`) and casts only the two returned
        scalars to ``date``. Text comparison is chronological comparison because
        the write path stores ``date.isoformat()``, so the text minimum/maximum is
        the same day bound a typed comparison of the same rows would give — the
        same bound, not an approximation. Reading the text key is what lets
        ``idx_aggregated_data_dashboard_graph_date`` answer this statement with an
        index scan instead of a sequential scan: the row-level
        ``(dims ->> 'date')::date`` cast is STABLE and matches no index
        expression, while the scalar cast here applies to the single aggregate
        result.

        A stored value that is not an ISO date still surfaces as an error rather
        than a silently produced bound, for the values this aggregate reads: the
        text minimum and maximum *are* cast to ``date``, so a malformed extremal
        value makes PostgreSQL refuse the cast. A malformed value that is neither
        the text minimum nor the text maximum is not inspected by this aggregate
        and so is not detected here; proving it absent would need a per-row
        predicate over the whole relation, which is exactly the scan this
        statement avoids. The stored inventory is pinned by
        ``test_dashboard_query_date_bound.test_the_inventory_contains_no_malformed_stored_date``.

        Chart families whose reduction already returns its own observed bounds
        (annual, comparable YTD, weekly, profile segments, scatter group count)
        derive them inside that statement; the structure flow uses this bounded
        aggregate only for the profile branch whose structure scope has no
        resolved year or date bounds, including the no-available-years entry,
        and ``_observed_bounds`` serves the option vocabulary.
        """
        key = self._date_key()
        row = (
            await db.execute(
                select(
                    cast(func.min(key), Date),
                    cast(func.max(key), Date),
                ).where(*self.row_conditions(graph_id, dashboard_id, scope))
            )
        ).one()
        return row[0], row[1]

    async def _observed_bounds(
        self, graph_id: UUID, dashboard_id: UUID, context: RowScope, db: AsyncSession
    ) -> list[str]:
        """Observed inclusive date-range bounds under the applicable context."""
        start, end = await self.chart_observed_bounds(
            graph_id, dashboard_id, context, db
        )
        return [bound.isoformat() for bound in (start, end) if bound is not None]

    # --- Scatter (G11) ------------------------------------------------------

    def _profile_scatter_entities(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: RowScope,
        *,
        by_year: bool = False,
        finite_date_bounds: bool = False,
    ) -> Any:
        """Build the entity totals subquery shared by both scatter reads."""
        if scope.entity_scope is None:
            raise ValueError("Profile scatter requires an entity scope")
        day = self._typed_date()
        _value, observed = self._measure_observation(scope.measure)
        fact_columns: list[Any] = [
            self._entity_value(scope.entity_scope).label("entity")
        ]
        if by_year:
            fact_columns.append(self._calendar_year(day).label("year"))
        fact_columns.extend([
            extract("isoyear", day).label("iso_year"),
            extract("week", day).label("iso_week"),
            self._measure_value(scope.measure).label("rating"),
            observed.label("rating_observed"),
            self._row_fact_count().label("fact_count"),
            (Model.metrics[COVERAGE_KEY].is_not(None)).label("row_covered"),
        ])
        facts = (
            select(*fact_columns)
            .where(
                *self.row_conditions(
                    graph_id,
                    dashboard_id,
                    scope,
                    finite_date_bounds=finite_date_bounds,
                )
            )
            .subquery()
        )
        week_keys: list[Any] = [facts.c.entity, facts.c.iso_year, facts.c.iso_week]
        week_columns: list[Any] = []
        if by_year:
            week_keys = [facts.c.year, *week_keys]
            week_columns.append(facts.c.year)
        week_columns.extend([
            facts.c.entity,
            func.sum(facts.c.rating).label("week_rating"),
            func.sum(facts.c.rating_observed).label("week_rating_observed"),
            func.sum(facts.c.fact_count).label("week_facts"),
            func.bool_or(facts.c.row_covered).label("week_covered"),
        ])
        weeks = (
            select(*week_columns)
            .where(facts.c.entity.is_not(None))
            .group_by(*week_keys)
            .subquery()
        )
        entity_keys: list[Any] = [weeks.c.entity]
        entity_columns: list[Any] = []
        if by_year:
            entity_keys = [weeks.c.year, weeks.c.entity]
            entity_columns.append(weeks.c.year)
        entity_columns.extend([
            weeks.c.entity,
            # A point's total rating is a sum of weeks that all observed it;
            # every week is observed here, so the sum is a real value and an
            # absent point (rather than a zero point) marks no observed week.
            func.coalesce(func.sum(weeks.c.week_rating), 0.0).label("total_rating"),
            func.count().label("observed_weeks"),
            func.sum(
                case(
                    (
                        and_(weeks.c.week_covered, weeks.c.week_rating_observed > 0),
                        literal(1),
                    ),
                    # A legacy week has no stored count, so its rating is an
                    # observation exactly when the week carried a value.
                    (
                        and_(~weeks.c.week_covered, weeks.c.week_rating.is_not(None)),
                        literal(1),
                    ),
                    else_=literal(0),
                )
            ).label("rating_weeks"),
            # The stored observed count of the selected measure, summed over
            # the entity's weeks: the same number as ``measures[m].observed``,
            # never the whole eligible-fact population of an aggregate.
            func.sum(weeks.c.week_rating_observed).label("rating_facts"),
            # The entity's own source-fact population (the stored
            # ``eligible_facts``), so the scoped census below can pair the
            # numerator with the same population in the same window.
            func.sum(weeks.c.week_facts).label("entity_facts"),
        ])
        return select(*entity_columns).group_by(*entity_keys).subquery()

    def _profile_scatter_windowed(
        self,
        entities: Any,
        scope: RowScope,
        *,
        by_year: bool = False,
    ) -> Any:
        """Apply selection and market/scoped window aggregates, optionally per year."""
        if scope.entity_scope is None:
            raise ValueError("Profile scatter requires an entity scope")
        selected = tuple(scope.entity_scope.entity_ids)
        visible = (
            _matches_values(entities.c.entity, selected) if selected else literal(True)
        )
        # A drawable point is a visible real entity that actually has an observed
        # selected-rating week; an entirely unrated entity is not drawn at all.
        in_scope = and_(visible, entities.c.rating_weeks > 0)
        partition: list[Any] | None = [entities.c.year] if by_year else None
        # ``visible`` is the selection, not the drawable predicate: every entity
        # the request scopes counts in the coverage population, including an
        # unrated one that contributes no point. Carrying the market aggregates
        # and the scoped pair as window columns over the **unfiltered** relation
        # states them beside the page in the same execution, so they are available
        # even when the chart truncates below.
        return select(
            entities,
            in_scope.label("in_scope"),
            _window_over(func.count().filter(in_scope), partition).label(
                "visible_count"
            ),
            _window_over(func.count(), partition).label("entity_count"),
            _window_over(func.sum(entities.c.total_rating), partition).label(
                "market_rating"
            ),
            _window_over(func.sum(entities.c.observed_weeks), partition).label(
                "market_weeks"
            ),
            _window_over(func.sum(entities.c.rating_weeks), partition).label(
                "market_rating_weeks"
            ),
            _window_over(
                func.sum(
                    case((visible, entities.c.entity_facts), else_=literal(0)),
                ),
                partition,
            ).label("scoped_facts"),
            # The numerator over the same selected entities, so the truncated
            # path can still state the exact pair without a partial payload.
            _window_over(
                func.sum(
                    case((visible, entities.c.rating_facts), else_=literal(0)),
                ),
                partition,
            ).label("scoped_observed"),
        ).subquery()

    @staticmethod
    def _scatter_points(
        rows: Sequence[Any],
    ) -> list[tuple[str, float, int, int, int, int]]:
        return [
            (
                str(row.entity),
                float(row.total_rating),
                int(row.observed_weeks),
                int(row.rating_weeks),
                0 if row.rating_facts is None else int(row.rating_facts),
                0 if row.entity_facts is None else int(row.entity_facts),
            )
            for row in rows
        ]

    @staticmethod
    def _scatter_market(
        rows: Sequence[Any],
    ) -> tuple[int, float, int, int, int, int]:
        market_size = int(rows[0].entity_count) if rows else 0
        if not market_size:
            return (0, 0.0, 0, 0, 0, 0)
        return (
            market_size,
            float(rows[0].market_rating),
            int(rows[0].market_weeks),
            int(rows[0].market_rating_weeks),
            int(rows[0].scoped_facts or 0),
            int(rows[0].scoped_observed or 0),
        )

    async def profile_scatter(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: RowScope,
        budget: int,
        db: AsyncSession,
    ) -> tuple[
        int,
        tuple[int, float, int, int, int, int],
        list[tuple[str, float, int, int, int, int]],
    ]:
        """Return visible count, market tuple, and points.

        Exactly one point per real entity **that has at least one observed
        selected-rating week**; an entirely unrated entity is omitted rather than
        served as a false zero. ``observed_weeks`` is the entity's total airing
        weeks (the X metric, including zero-rating weeks), ``rating_weeks`` the
        weeks that carried the selected rating, ``rating_facts`` the summed
        stored observed counts of the selected measure behind those weeks, and
        ``entity_facts`` the entity's own source-fact population (the stored
        ``eligible_facts`` behind the emitted point).

        The market tuple ``(entity_count, total_rating, total_weeks, rated_weeks,
        scoped_facts, scoped_observed)`` is computed over ALL real entities before
        any selection, so the centres do not move with the selected entities.
        ``scoped_facts`` and ``scoped_observed`` describe the **selected**
        entities only (unrated ones included): they are the coverage denominator
        and numerator of the same scope, and they are available even when the
        point transfer below is refused.

        The count, the market tuple and the points come from **one** execution of
        the reduction: the market aggregates and the in-scope total are window
        aggregates over the complete relation, and the page filter is applied
        outside them, so the centres never move with the selection and a refusal
        still states its coverage pair. Every returned row carries the same
        window total; a page that disagrees with it raises ``RuntimeError``,
        because that is a statement-construction defect rather than a data
        condition.
        """
        if (
            scope.entity_scope is None
            or scope.profile_year is None
            or scope.date_start is None
            or scope.date_end is None
        ):
            raise ValueError("Profile scatter requires a bounded structure scope")
        entities = self._profile_scatter_entities(
            graph_id,
            dashboard_id,
            scope,
            by_year=False,
        )
        windowed = self._profile_scatter_windowed(entities, scope, by_year=False)
        # The page filter is outside the window functions, so the centres read the
        # complete market. ``visible_count = 0`` keeps the totals reachable when
        # the scope draws no point: the transfer then rides rows that are not in
        # scope and the page stays empty. The window is computed before ``LIMIT``,
        # so a refusal transfers exactly ``budget + 1`` rows and costs one
        # execution of the reduction, never a second.
        transferred = list(
            (
                await db.execute(
                    select(windowed)
                    .where(
                        or_(windowed.c.in_scope, windowed.c.visible_count == 0),
                    )
                    .limit(budget + 1)
                )
            ).all()
        )
        totals = {int(row.visible_count) for row in transferred}
        if len(totals) > 1:
            raise RuntimeError(_SCATTER_DISAGREEMENT)
        count = totals.pop() if totals else 0
        page = [row for row in transferred if row.in_scope]
        # One statement cannot be split by a snapshot; the page and the window
        # total come from the same execution or the statement was built wrongly.
        if len(page) != min(count, budget + 1):
            raise RuntimeError(_SCATTER_DISAGREEMENT)
        market = self._scatter_market(transferred)
        if count > budget:
            return count, market, []
        return count, market, self._scatter_points(page)

    async def profile_scatter_by_year(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: RowScope,
        budget: int,
        db: AsyncSession,
    ) -> dict[
        int,
        tuple[
            int,
            tuple[int, float, int, int, int, int],
            list[tuple[str, float, int, int, int, int]],
        ],
    ]:
        """G11 entity scatter for every calendar year in one execution.

        The facts carry the calendar year, weekly and entity grouping partition
        by it, and the market/scoped window aggregates and bounded page rank are
        partitioned by year. Each year therefore states its own count, market
        centres and bounded point page; a refused year returns its exact count
        and market tuple with an empty point list.
        """
        entities = self._profile_scatter_entities(
            graph_id,
            dashboard_id,
            scope,
            by_year=True,
            finite_date_bounds=scope.entity_scope is not None,
        )
        windowed = self._profile_scatter_windowed(entities, scope, by_year=True)
        order_keys = [
            case((windowed.c.in_scope, 0), else_=literal(1)),
            windowed.c.entity,
        ]
        ranked = select(
            windowed,
            func
            .row_number()
            .over(partition_by=windowed.c.year, order_by=order_keys)
            .label("page_rank"),
        ).subquery()
        keep = or_(
            and_(ranked.c.in_scope, ranked.c.page_rank <= budget + 1),
            and_(ranked.c.visible_count == 0, ranked.c.page_rank == 1),
        )
        rows = (
            await db.execute(
                select(ranked).where(keep).order_by(ranked.c.year, ranked.c.page_rank)
            )
        ).all()
        grouped_rows: dict[int, list[Any]] = {}
        for row in rows:
            grouped_rows.setdefault(int(row.year), []).append(row)
        result: dict[
            int,
            tuple[
                int,
                tuple[int, float, int, int, int, int],
                list[tuple[str, float, int, int, int, int]],
            ],
        ] = {}
        for year_value, year_rows in grouped_rows.items():
            totals = {int(row.visible_count) for row in year_rows}
            if len(totals) > 1:
                raise RuntimeError(_SCATTER_DISAGREEMENT)
            count = totals.pop() if totals else 0
            page = [row for row in year_rows if row.in_scope]
            if len(page) != min(count, budget + 1):
                raise RuntimeError(_SCATTER_DISAGREEMENT)
            market = self._scatter_market(year_rows)
            result[year_value] = (
                count,
                market,
                [] if count > budget else self._scatter_points(page),
            )
        return result

    def _scatter_window(
        self,
        typed: Any,
        iso_year: int,
        start: date,
        end: date,
    ) -> Any:
        """One ISO YTD window shared by union counting and weekly projection."""
        return and_(
            extract("isoyear", typed.c.typed_date) == iso_year,
            typed.c.typed_date >= start,
            typed.c.typed_date <= end,
        )

    async def scatter_group_count(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: RowScope,
        windows: tuple[tuple[int, date, date], ...],
        db: AsyncSession,
    ) -> tuple[int, ObservedBounds]:
        """Count actual distinct displayed groups across both eligible YTD windows.

        The same single statement also states the inclusive observed bounds of
        the eligible rows in those windows, so a complete or refused legacy
        weekly scatters state their own cutoff facts without another statement.
        """
        typed = self._filtered_relation(graph_id, dashboard_id, scope)
        window_filter = _any_of([
            self._scatter_window(typed, year, start, end)
            for year, start, end in windows
        ])
        scoped = (
            select(
                typed.c.group_kind,
                typed.c.group_value,
                typed.c.typed_date,
            )
            .where(window_filter)
            .subquery()
        )
        groups = select(scoped.c.group_kind, scoped.c.group_value).distinct().subquery()
        row = (
            await db.execute(
                select(
                    select(func.count())
                    .select_from(groups)
                    .scalar_subquery()
                    .label("group_count"),
                    select(func.min(scoped.c.typed_date))
                    .scalar_subquery()
                    .label("scope_observed_start"),
                    select(func.max(scoped.c.typed_date))
                    .scalar_subquery()
                    .label("scope_observed_end"),
                )
            )
        ).one()
        return int(row.group_count or 0), ObservedBounds(
            start=row.scope_observed_start,
            end=row.scope_observed_end,
        )

    async def scatter_window_census(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: RowScope,
        windows: tuple[tuple[int, date, date], ...],
        db: AsyncSession,
    ) -> tuple[int, int, bool]:
        """Source-fact census over the union of the scatter's ISO YTD windows.

        Returns ``(facts, observed, store_covered)`` summed over the same current
        and prior ISO YTD windows and the same emitted-market scope the weekly
        projection reads, so the chart's numerator and denominator describe the
        source facts its current and prior weekly calculations used. One bounded
        aggregate row.
        """
        _value, observed = self._measure_observation(scope.measure)
        typed = self._filtered_relation(
            graph_id,
            dashboard_id,
            scope,
            extra_columns={
                "measure_observed": observed,
                "fact_count": self._row_fact_count(),
            },
        )
        row = (
            await db.execute(
                select(
                    func.sum(typed.c.fact_count).label("facts"),
                    func.sum(typed.c.measure_observed).label("observed"),
                    func.bool_or(typed.c.row_covered).label("covered"),
                    func.count().label("rows"),
                ).where(
                    _any_of([
                        self._scatter_window(typed, iso_year, start, end)
                        for iso_year, start, end in windows
                    ])
                )
            )
        ).one()
        covered_rows = (
            bool(row.covered)
            if int(row.rows or 0) > 0
            else await self._graph_is_covered(dashboard_id, graph_id, db)
        )
        return int(row.facts or 0), int(row.observed or 0), covered_rows

    async def scatter_weekly(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: RowScope,
        window_start: date,
        window_end: date,
        iso_year: int,
        weekly_budget: int,
        db: AsyncSession,
    ) -> tuple[
        list[tuple[str, str | None, int, float | None]],
        list[tuple[str, str | None, int, int]],
    ]:
        """Fetch complete weekly sums, bounded by 53 times the accepted union size.

        Returns the observed weekly buckets (the first list) and, separately per
        display group, the observed week count beside the weeks that carried an
        observed selected rating (the second list). An observed week with an
        unobserved rating contributes to the week count but not to the rating
        count, so the pooled average is never diluted by a fabricated zero.
        """
        _value, observed = self._measure_observation(scope.measure)
        typed = self._filtered_relation(
            graph_id,
            dashboard_id,
            scope,
            extra_columns={
                "measure_observed": observed,
                "fact_count": self._row_fact_count(),
            },
        )
        iso_week = extract("week", typed.c.typed_date)
        rows = (
            await db.execute(
                select(
                    typed.c.group_kind.label("group_kind"),
                    typed.c.group_value.label("group_value"),
                    iso_week.label("iso_week"),
                    func.sum(typed.c.measure_value).label("week_total"),
                    func.sum(typed.c.measure_observed).label("observed_facts"),
                    func.sum(typed.c.fact_count).label("bucket_facts"),
                    func.bool_or(typed.c.row_covered).label("covered"),
                )
                .where(self._scatter_window(typed, iso_year, window_start, window_end))
                .group_by(typed.c.group_kind, typed.c.group_value, iso_week)
                .order_by(typed.c.group_kind, typed.c.group_value, iso_week)
                .limit(weekly_budget)
            )
        ).all()
        weeks = [
            (r.group_kind, r.group_value, int(r.iso_week), _measure_total(r.week_total))
            for r in rows
            if int(r.observed_facts) > 0
        ]
        counts: list[tuple[str, str | None, int, int]] = []
        for group in dict.fromkeys((r.group_kind, r.group_value) for r in rows):
            group_rows = [r for r in rows if _same_group(r, group)]
            counts.append((
                group[0],
                group[1],
                len(group_rows),
                sum(1 for bucket in group_rows if int(bucket.observed_facts) > 0),
            ))
        return weeks, counts


def _window_over(expression: Any, partition: Sequence[Any] | None) -> Any:
    """Apply an empty window or a partitioned one to an aggregate expression."""
    if partition:
        return expression.over(partition_by=list(partition))
    return expression.over()


def _measure_text(value: Any) -> str:
    """One reduced text scalar as its stored string."""
    return str(value)


def _covered_count(value: Any) -> int:
    """One reduced observation count as an integer.

    Every row contributes the stored count of its coverage object, and a legacy
    row contributes zero, so a sum over rows is never NULL. Whether the bucket
    itself held covered rows is reported separately by the service.
    """
    return 0 if value is None else int(value)


def _measure_total(value: Any) -> float | None:
    """One summed measure, or ``None`` when the bucket observed nothing.

    A bucket where every contributing fact was unobserved sums to SQL ``NULL``.
    Keeping that absence explicit is what lets the service report ``NO_DATA``
    instead of a fabricated zero.
    """
    return None if value is None else float(value)


def _observed_bucket(
    row: Any,
    *,
    observed: str = "observed_facts",
    value: str = "total",
    covered: str = "covered",
    facts: str = "bucket_facts",
) -> ObservedBucket:
    """Read one reduction bucket: its source-fact population and observation.

    ``facts`` is the bucket's source-fact population (the sum of the stored
    ``eligible_facts``), ``observed`` the number of those facts that carried the
    selected measure. Every count is in the same unit as the worker's own
    coverage object, so a bucket and its facts can never be confused. A legacy
    bucket states no coverage and keeps the value-only arithmetic.
    """
    values = row._mapping
    count = int(values[observed])
    total = _measure_total(values[value])
    covered_rows = bool(values[covered])
    population = 0 if values[facts] is None else int(values[facts])
    return ObservedBucket(
        facts=population,
        available=covered_rows,
        measure=ObservedMeasure(value=total, observed=count if covered_rows else None),
    )


def _segment_scope(row: Any) -> SegmentScope:
    """The scope-wide totals and observed bounds one retained-null row carries."""
    values = row._mapping
    return SegmentScope(
        facts=0 if values["scope_facts"] is None else int(values["scope_facts"]),
        covered_facts=(
            0
            if values["scope_covering_facts"] is None
            else int(values["scope_covering_facts"])
        ),
        store_covered=bool(values["scope_covered"]),
        missing_facts=(
            0
            if values["scope_missing_facts"] is None
            else int(values["scope_missing_facts"])
        ),
        observed_start=values["scope_observed_start"],
        observed_end=values["scope_observed_end"],
    )


def _segment_share(row: Any) -> SegmentShare:
    """Read one rendered segment row from the shared segment relation."""
    return SegmentShare(
        row=(
            row.group_kind,
            row.group_value,
            str(row.segment),
            _measure_total(row.segment_total),
            _measure_total(row.group_total),
        ),
        coverage=_observed_bucket(row, value="segment_total"),
        group=_observed_bucket(
            row,
            observed="group_observed",
            value="group_total",
            covered="group_covered",
            facts="group_facts",
        ),
        scope=_segment_scope(row),
    )


def _family_ratio(row: Any) -> FamilyRatio:
    """Read one grouped duration-family row into its typed ratio evidence."""
    return FamilyRatio(
        raw=ObservedMeasure(
            value=_measure_total(row.raw_total),
            observed=_covered_count(row.raw_observed) if row.covered else None,
        ),
        standard=ObservedMeasure(
            value=_measure_total(row.std_total),
            observed=_covered_count(row.std_observed) if row.covered else None,
        ),
        joint_facts=_covered_count(row.joint_observed),
        joint_raw=_measure_total(row.joint_raw),
        joint_standard=_measure_total(row.joint_standard),
        facts=_covered_count(row.facts),
        missing_dimension_facts=_covered_count(row.missing_dimension),
    )


def _pair_key(raw: str, standard: str) -> str:
    """The stored pair key: the raw measure then the standard one."""
    return f"{raw}__{standard}"


def _same_group(left: Any, right: tuple[str, str | None]) -> bool:
    """Whether one weekly bucket belongs to the given display group."""
    return (left.group_kind, left.group_value) == right


def _any_of(conditions: list[Any]) -> Any:
    """OR the given predicates, or match nothing when the list is empty."""
    return or_(*conditions) if conditions else literal(False)


def _matches_values(
    column: ColumnElement[Any], values: tuple[str, ...]
) -> ColumnElement[bool]:
    """Bind a whole selection as one typed array, below the asyncpg parameter limit."""
    return column == any_(bindparam(None, list(values), type_=ARRAY(String())))
