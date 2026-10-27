"""Commit-free SQLAlchemy reductions for managed dashboard queries.

This repository is the calculation surface for the managed package-query route.
It owns SQLAlchemy expression/CTE helpers that reduce exactly one frozen mapped
graph per chart: typed-cast canonical date and numeric duration/metrics from the
stored JSONB strings, row filtering, selected-brand versus pooled-OTHERS
grouping, denominators, weekly/period reductions and summary arithmetic. All of
that runs **before** any output fetch cap, so a partial ratio or population mean
can never be served.

Two deliberate exclusions:

* The legacy unmanaged read path in ``aggregated_data_repo.py`` is never called
  here (no ``_graph_filter_conditions``, no capped daily-row reads).
* Every JSONB key is a server-allowlisted identifier and every client value is
  bound; no client-supplied field path or SQL string is interpolated.

The repository neither opens nor commits sessions; the caller owns the
transaction and the request-wide Repeatable Read snapshot.
"""

from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy import (
    Date,
    Float,
    Select,
    and_,
    case,
    cast,
    distinct,
    extract,
    func,
    literal,
    select,
)
from sqlalchemy.ext.asyncio import AsyncSession

from mkobi.db.models import aggregated_data as model_module
from mkobi.models.enums import DashboardQueryGroupKind

Model = model_module.AggregatedData

# Allowlisted canonical keys. A client value is never a key; these constants are
# the only JSONB paths this module can reach.
_DATE = "date"
_BRAND = "brand"
_AUDIENCE = "audience"
_CATEGORY = "category"
_ADVERTISER = "advertiser"
_MEASURE_KEYS = frozenset(
    {"RtgPerSum", "StandRtgPerSum", "SalesRtgPerSum", "StandSalesRtgPerSum"}
)
_PROFILE_SEGMENT_KEYS = frozenset(
    {"duration_seconds", "ad_type", "distribution", "prime_status", "position", "channel"}
)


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
    ) -> None:
        if measure not in _MEASURE_KEYS:
            raise ValueError(f"Unsupported measure: {measure}")
        self.audience = audience
        self.measure = measure
        self.category = category
        self.advertisers = advertisers
        self.date_start = date_start
        self.date_end = date_end
        self.profile_year = profile_year
        self.display_brands = display_brands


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
    def _measure_value(measure: str) -> Any:
        """A typed numeric measure from the stored JSONB metric."""
        if measure not in _MEASURE_KEYS:
            raise ValueError(f"Unsupported measure: {measure}")
        return cast(Model.metrics[measure].astext, Float)

    @staticmethod
    def _segment_value(key: str) -> Any:
        """A typed numeric or text segment from the stored JSONB dimension."""
        if key not in _PROFILE_SEGMENT_KEYS:
            raise ValueError(f"Unsupported segment key: {key}")
        if key == "duration_seconds":
            return cast(Model.dims[key].astext, Float)
        return Model.dims[key].astext

    def row_conditions(
        self, graph_id: UUID, dashboard_id: UUID, scope: RowScope
    ) -> list[Any]:
        """Equality/list/period predicates with every client value bound.

        Audience is a single required selection for chart queries; it is omitted
        (``None``) only for options-only discovery, where every audience is
        eligible. Category and advertiser restrict eligible rows. Dates use the
        canonical stored string compared against the typed date, so the
        comparison is inclusive and typed.
        """
        conditions: list[Any] = [
            Model.dashboard_id == dashboard_id,
            Model.graph_id == graph_id,
        ]
        if scope.audience is not None:
            conditions.append(Model.dims[_AUDIENCE].astext == scope.audience)
        if scope.category is not None:
            conditions.append(Model.dims[_CATEGORY].astext == scope.category)
        if scope.advertisers:
            conditions.append(Model.dims[_ADVERTISER].astext.in_(list(scope.advertisers)))
        if scope.date_start is not None:
            conditions.append(self._typed_date() >= scope.date_start)
        if scope.date_end is not None:
            conditions.append(self._typed_date() <= scope.date_end)
        if scope.profile_year is not None:
            conditions.append(extract("year", self._typed_date()) == scope.profile_year)
        return conditions

    def _group_kind_column(self, scope: RowScope) -> Any:
        """The collision-free group kind: a real selected brand or pooled OTHERS."""
        brand = Model.dims[_BRAND].astext
        if not scope.display_brands:
            return literal(DashboardQueryGroupKind.OTHERS.value)
        return case(
            (brand.in_(list(scope.display_brands)), literal(DashboardQueryGroupKind.BRAND.value)),
            else_=literal(DashboardQueryGroupKind.OTHERS.value),
        )

    def _group_value_column(self, scope: RowScope) -> Any:
        """The exact brand value for a selected group, SQL ``NULL`` for OTHERS."""
        brand = Model.dims[_BRAND].astext
        if not scope.display_brands:
            return cast(literal(None), Model.dims[_BRAND].astext.type)
        return case(
            (brand.in_(list(scope.display_brands)), brand),
            else_=cast(literal(None), Model.dims[_BRAND].astext.type),
        )

    def _filtered_relation(
        self, graph_id: UUID, dashboard_id: UUID, scope: RowScope,
        extra_columns: dict[str, Any] | None = None,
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
        ]
        for name, expression in (extra_columns or {}).items():
            columns.append(expression.label(name))
        return (
            select(*columns)
            .where(*self.row_conditions(graph_id, dashboard_id, scope))
            .subquery()
        )

    # --- Observed coverage --------------------------------------------------

    async def observed_range(
        self, graph_id: UUID, dashboard_id: UUID, audience: str | None, db: AsyncSession
    ) -> tuple[date | None, date | None, int]:
        """Return observed start/end and distinct observed-date count for an audience.

        ``audience`` is ``None`` only for an options-only request, where the
        observed range spans every audience. Bounded scalar aggregate; it is
        evidence of rows observed, never a source-completeness claim.
        """
        value = self._typed_date()
        conditions: list[Any] = [
            Model.dashboard_id == dashboard_id,
            Model.graph_id == graph_id,
        ]
        if audience is not None:
            conditions.append(Model.dims[_AUDIENCE].astext == audience)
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
        """Grouped annual relation: calendar year x display group -> measure sum."""
        typed = self._filtered_relation(graph_id, dashboard_id, scope)
        return (
            select(
                extract("year", typed.c.typed_date).label("year"),
                typed.c.group_kind.label("group_kind"),
                typed.c.group_value.label("group_value"),
                func.sum(typed.c.measure_value).label("total"),
            )
            .group_by(
                extract("year", typed.c.typed_date),
                typed.c.group_kind,
                typed.c.group_value,
            )
            .subquery()
        )

    def _eligible_year_relation(
        self, graph_id: UUID, dashboard_id: UUID, scope: RowScope
    ) -> Any:
        """Full eligible-year denominator: calendar year -> measure sum."""
        typed = self._filtered_relation(graph_id, dashboard_id, scope)
        return (
            select(
                extract("year", typed.c.typed_date).label("year"),
                func.sum(typed.c.measure_value).label("year_total"),
            )
            .group_by(extract("year", typed.c.typed_date))
            .subquery()
        )

    async def annual_totals(
        self, graph_id: UUID, dashboard_id: UUID, scope: RowScope, db: AsyncSession
    ) -> list[tuple[int, str, str | None, float]]:
        """G01/G03: (year, group_kind, group_value, measure_sum) in stable order."""
        relation = self._annual_relation(graph_id, dashboard_id, scope)
        rows = await db.execute(
            select(
                relation.c.year, relation.c.group_kind, relation.c.group_value, relation.c.total
            ).order_by(relation.c.year, relation.c.group_kind, relation.c.group_value)
        )
        return [(int(r.year), r.group_kind, r.group_value, float(r.total)) for r in rows]

    async def annual_shares(
        self, graph_id: UUID, dashboard_id: UUID, scope: RowScope, db: AsyncSession
    ) -> list[tuple[int, str, str | None, float, float]]:
        """G02: annual group sum and the full eligible-year total (denominator).

        The denominator is the eligible-year total under the same row/date
        context, unchanged by display folding: unselected rows stay in OTHERS
        and therefore in the denominator.
        """
        annual = self._annual_relation(graph_id, dashboard_id, scope)
        eligible = self._eligible_year_relation(graph_id, dashboard_id, scope)
        rows = await db.execute(
            select(
                annual.c.year,
                annual.c.group_kind,
                annual.c.group_value,
                annual.c.total,
                eligible.c.year_total,
            )
            .select_from(annual.join(eligible, annual.c.year == eligible.c.year))
            .order_by(annual.c.year, annual.c.group_kind, annual.c.group_value)
        )
        return [
            (int(r.year), r.group_kind, r.group_value, float(r.total), float(r.year_total))
            for r in rows
        ]

    # --- Weekly comparison (G04) --------------------------------------------

    async def weekly_current(
        self, graph_id: UUID, dashboard_id: UUID, scope: RowScope, db: AsyncSession
    ) -> list[tuple[int, int, str, str | None, float]]:
        """G04 current: (iso_year, iso_week, group_kind, group_value, sum).

        Weeks are derived from ``dims.date`` only; the ISO year/week pair is
        compared, never the week number alone.
        """
        typed = self._filtered_relation(graph_id, dashboard_id, scope)
        iso_year = extract("isoyear", typed.c.typed_date)
        iso_week = extract("week", typed.c.typed_date)
        rows = await db.execute(
            select(
                iso_year.label("iso_year"),
                iso_week.label("iso_week"),
                typed.c.group_kind.label("group_kind"),
                typed.c.group_value.label("group_value"),
                func.sum(typed.c.measure_value).label("total"),
            )
            .group_by(iso_year, iso_week, typed.c.group_kind, typed.c.group_value)
            .order_by(iso_year, iso_week, typed.c.group_kind, typed.c.group_value)
        )
        return [
            (int(r.iso_year), int(r.iso_week), r.group_kind, r.group_value, float(r.total))
            for r in rows
        ]

    async def weekly_prior(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: RowScope,
        iso_pairs: tuple[tuple[int, int], ...],
        db: AsyncSession,
    ) -> dict[tuple[int, int], float]:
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
        )
        typed = self._filtered_relation(graph_id, dashboard_id, prior_scope)
        iso_year = extract("isoyear", typed.c.typed_date)
        iso_week = extract("week", typed.c.typed_date)
        wanted = [
            and_(iso_year == y, iso_week == w) for y, w in sorted(set(iso_pairs))
        ]
        rows = await db.execute(
            select(
                iso_year.label("iso_year"),
                iso_week.label("iso_week"),
                func.sum(typed.c.measure_value).label("total"),
            )
            .where(_any_of(wanted))
            .group_by(iso_year, iso_week)
        )
        return {(int(r.iso_year), int(r.iso_week)): float(r.total) for r in rows}

    # --- Profile reductions (G05-G10) ---------------------------------------

    async def profile_segments(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: RowScope,
        segment_key: str,
        db: AsyncSession,
    ) -> list[tuple[str, str | None, str, float, float]]:
        """G05-G10: (group_kind, group_value, segment, segment_sum, group_total).

        Each row's segment share is computed against the complete group total, so
        a segment can never disappear from a nonzero denominator because another
        field was grouped away. G10 merges exact raw ``source_channel`` variants
        by canonical display ``channel`` because the segment key is the derived
        display field. Duration segments order numerically in the service.
        """
        typed = self._filtered_relation(
            graph_id, dashboard_id, scope,
            extra_columns={"segment": self._segment_value(segment_key)},
        )
        grouped = (
            select(
                typed.c.group_kind.label("group_kind"),
                typed.c.group_value.label("group_value"),
                cast(typed.c.segment, Model.dims[_BRAND].astext.type).label("segment"),
                func.sum(typed.c.measure_value).label("segment_total"),
            )
            .group_by(typed.c.group_kind, typed.c.group_value, typed.c.segment)
            .subquery()
        )
        totals = (
            select(
                typed.c.group_kind.label("group_kind"),
                typed.c.group_value.label("group_value"),
                func.sum(typed.c.measure_value).label("group_total"),
            )
            .group_by(typed.c.group_kind, typed.c.group_value)
            .subquery()
        )
        rows = await db.execute(
            select(
                grouped.c.group_kind,
                grouped.c.group_value,
                grouped.c.segment,
                grouped.c.segment_total,
                totals.c.group_total,
            )
            .select_from(
                grouped.join(
                    totals,
                    and_(
                        grouped.c.group_kind == totals.c.group_kind,
                        _null_safe_eq(grouped.c.group_value, totals.c.group_value),
                    ),
                )
            )
        )
        return [
            (r.group_kind, r.group_value, str(r.segment), float(r.segment_total), float(r.group_total))
            for r in rows
        ]

    async def duration_family_totals(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: RowScope,
        raw_measure: str,
        standard_measure: str,
        db: AsyncSession,
    ) -> dict[tuple[str, str | None], tuple[float, float]]:
        """G05 family pair: per display group, (sum raw, sum standardized).

        Both members of the approved raw/standard pair are summed for the same
        group so ``20 * standard / raw`` is computed from the full family,
        including duration-zero rows. A zero raw denominator is reported as raw
        ``0.0`` and the caller returns an unavailable value.
        """
        if raw_measure not in _MEASURE_KEYS or standard_measure not in _MEASURE_KEYS:
            raise ValueError("Unsupported duration family measure")
        # Materialize the group kind/value columns once in a subquery: grouping
        # by the raw CASE expressions re-emits them with fresh bind markers, so
        # PostgreSQL cannot match them to the SELECT list and refuses the query.
        typed = (
            select(
                self._group_kind_column(scope).label("group_kind"),
                self._group_value_column(scope).label("group_value"),
                cast(Model.metrics[raw_measure].astext, Float).label("raw_value"),
                cast(Model.metrics[standard_measure].astext, Float).label("std_value"),
            )
            .where(*self.row_conditions(graph_id, dashboard_id, scope))
            .subquery()
        )
        rows = await db.execute(
            select(
                typed.c.group_kind.label("group_kind"),
                typed.c.group_value.label("group_value"),
                func.sum(typed.c.raw_value).label("raw_total"),
                func.sum(typed.c.std_value).label("std_total"),
            )
            .group_by(typed.c.group_kind, typed.c.group_value)
        )
        return {
            (r.group_kind, r.group_value): (float(r.raw_total), float(r.std_total))
            for r in rows
        }

    # --- Contextual options -------------------------------------------------

    async def option_values(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        dim_key: str,
        context: RowScope,
        exclude_values: tuple[str, ...],
        db: AsyncSession,
    ) -> list[str]:
        """Distinct eligible values for one allowlisted dimension control.

        The caller passes a context relation already scoped to the applicable
        row filters and the control's own selection(s) to exclude from the
        candidate list. Only allowlisted keys reach the JSONB path. The ``date``
        key yields the observed inclusive date-range bounds (two ISO strings)
        rather than a per-date list, because the period control is an interval
        and its own current interval is excluded by the context.
        """
        if dim_key == "date":
            return await self._observed_bounds(graph_id, dashboard_id, context, db)
        if dim_key not in {_CATEGORY, _AUDIENCE, _ADVERTISER, _BRAND} and dim_key != "year":
            raise ValueError(f"Unsupported option dimension: {dim_key}")
        if dim_key == "year":
            value = cast(extract("year", self._typed_date()), Model.dims[_DATE].astext.type)
        else:
            value = Model.dims[dim_key].astext
        query: Select[Any] = (
            select(distinct(value).label("value"))
            .where(*self.row_conditions(graph_id, dashboard_id, context))
        )
        if exclude_values:
            query = query.where(value.not_in(list(exclude_values)))
        rows = await db.execute(query)
        return sorted(str(r.value) for r in rows if r.value is not None)

    async def _observed_bounds(
        self, graph_id: UUID, dashboard_id: UUID, context: RowScope, db: AsyncSession
    ) -> list[str]:
        """Observed inclusive date-range bounds under the applicable context."""
        value = self._typed_date()
        row = (
            await db.execute(
                select(func.min(value), func.max(value)).where(
                    *self.row_conditions(graph_id, dashboard_id, context)
                )
            )
        ).one()
        return [bound.isoformat() for bound in row if bound is not None]

    # --- Scatter (G11) ------------------------------------------------------

    async def scatter_weekly(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: RowScope,
        window_start: date,
        window_end: date,
        iso_year: int,
        db: AsyncSession,
    ) -> list[tuple[str, str | None, int, float]]:
        """G11: per group and ISO week, the pooled period sum.

        SQL pools each display group by ISO week and sums all period ratings in
        one ISO year within the inclusive window. The threshold is applied by the
        caller over the complete weekly relation, never as a row predicate.
        """
        typed = self._filtered_relation(graph_id, dashboard_id, scope)
        iso_week = extract("week", typed.c.typed_date)
        rows = await db.execute(
            select(
                typed.c.group_kind.label("group_kind"),
                typed.c.group_value.label("group_value"),
                iso_week.label("iso_week"),
                func.sum(typed.c.measure_value).label("week_total"),
            )
            .where(
                extract("isoyear", typed.c.typed_date) == iso_year,
                typed.c.typed_date >= window_start,
                typed.c.typed_date <= window_end,
            )
            .group_by(typed.c.group_kind, typed.c.group_value, iso_week)
            .order_by(typed.c.group_kind, typed.c.group_value, iso_week)
        )
        return [
            (r.group_kind, r.group_value, int(r.iso_week), float(r.week_total)) for r in rows
        ]


def _any_of(conditions: list[Any]) -> Any:
    """OR the given predicates, or match nothing when the list is empty."""
    from sqlalchemy import or_
    return or_(*conditions) if conditions else literal(False)


def _null_safe_eq(left: Any, right: Any) -> Any:
    """NULL-safe equality for joining on the pooled-OTHERS null group value."""
    return left.is_not_distinct_from(right)
