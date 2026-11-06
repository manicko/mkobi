"""Commit-free SQLAlchemy reductions for managed dashboard queries.

This repository is the calculation surface for the managed package-query route.
It owns SQLAlchemy expression/CTE helpers that reduce exactly one frozen mapped
graph per chart: typed-cast canonical date and numeric duration/metrics from the
stored JSONB strings, row filtering, selected-brand versus pooled-OTHERS
grouping, denominators and additive weekly/period totals. Complete final
relations are counted before bounded transfer. The service calculates shares,
duration averages, AWW and population means from those complete bounded inputs.

Two deliberate exclusions:

* The legacy unmanaged read path in ``aggregated_data_repo.py`` is never called
  here (no ``_graph_filter_conditions``, no capped daily-row reads).
* Every JSONB key is a server-allowlisted identifier and every client value is
  bound; no client-supplied field path or SQL string is interpolated.

The repository neither opens nor commits sessions; the caller owns the
transaction and the request-wide Repeatable Read snapshot.
"""

from collections.abc import Sequence
from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy import (
    Date,
    Float,
    Select,
    String,
    any_,
    bindparam,
    Row,
    and_,
    case,
    cast,
    distinct,
    extract,
    func,
    literal,
    or_,
    select,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from mkobi.db.models import aggregated_data as model_module
from mkobi.models.dashboard_query import QueryEntityScope
from mkobi.models.enums import DashboardQueryDimensionMode, DashboardQueryGroupKind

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
        entity_scope: QueryEntityScope | None = None,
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
        self.entity_scope = entity_scope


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

    @staticmethod
    def _bound_civil_date(
        value: date, *, finite: bool,
    ) -> date | ColumnElement[date]:
        # asyncpg maps the Python endpoint dates to PostgreSQL infinities.
        if finite and value in (date.min, date.max):
            return cast(literal(value.isoformat()), Date)
        return value

    def row_conditions(
        self, graph_id: UUID, dashboard_id: UUID, scope: RowScope,
        *, finite_date_bounds: bool = False,
    ) -> list[Any]:
        """Equality/list/period predicates with every client value bound.

        Audience is a single required selection for chart queries; it is omitted
        (``None``) only for options-only discovery, where every audience is
        eligible. Category and advertiser restrict eligible rows. Dates use the
        canonical stored string compared against the typed date, so the
        comparison is inclusive and typed. YTD and marked structure scopes
        retain finite endpoints even at the Python date limits.
        """
        conditions: list[Any] = [
            Model.dashboard_id == dashboard_id,
            Model.graph_id == graph_id,
        ]
        if scope.audience is not None:
            conditions.append(Model.dims[_AUDIENCE].astext == scope.audience)
        if scope.category is not None:
            conditions.append(Model.dims[_CATEGORY].astext == scope.category)
        if scope.entity_scope and scope.entity_scope.category_ids:
            conditions.append(_matches_values(Model.dims[_CATEGORY].astext, tuple(scope.entity_scope.category_ids)))
        if scope.advertisers:
            conditions.append(_matches_values(Model.dims[_ADVERTISER].astext, scope.advertisers))
        finite_date_bounds = finite_date_bounds or (
            scope.entity_scope is not None and scope.profile_year is not None
        )
        if scope.date_start is not None:
            start = self._bound_civil_date(scope.date_start, finite=finite_date_bounds)
            conditions.append(self._typed_date() >= start)
        if scope.date_end is not None:
            end = self._bound_civil_date(scope.date_end, finite=finite_date_bounds)
            conditions.append(self._typed_date() <= end)
        if scope.profile_year is not None:
            conditions.append(extract("year", self._typed_date()) == scope.profile_year)
        return conditions

    def _group_kind_column(self, scope: RowScope) -> Any:
        """The collision-free group kind: a real entity or pooled OTHERS."""
        if scope.entity_scope is not None:
            kind = literal(scope.entity_scope.dimension_mode.value)
            selected = tuple(scope.entity_scope.entity_ids)
            if not selected:
                return kind
            return case(
                (_matches_values(self._entity_value(scope.entity_scope), selected), kind),
                else_=literal(DashboardQueryGroupKind.OTHERS.value),
            )
        brand = Model.dims[_BRAND].astext
        if not scope.display_brands:
            return literal(DashboardQueryGroupKind.OTHERS.value)
        return case(
            (_matches_values(brand, scope.display_brands), literal(DashboardQueryGroupKind.BRAND.value)),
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
        key = _BRAND if scope.dimension_mode == DashboardQueryDimensionMode.BRAND else _ADVERTISER
        return Model.dims[key].astext

    def _filtered_relation(
        self, graph_id: UUID, dashboard_id: UUID, scope: RowScope,
        extra_columns: dict[str, Any] | None = None,
        *, finite_date_bounds: bool = False,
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
        conditions = self.row_conditions(
            graph_id, dashboard_id, scope, finite_date_bounds=finite_date_bounds,
        )
        return select(*columns).where(*conditions).subquery()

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

    async def _count_and_fetch(
        self, query: Select[Any], budget: int, db: AsyncSession,
    ) -> tuple[int, Sequence[Row[Any]]]:
        """Count the complete final relation, then fetch it only when it fits."""
        count = int(await db.scalar(
            select(func.count()).select_from(query.order_by(None).subquery())
        ) or 0)
        if count == 0 or count > budget:
            return count, []
        rows = (await db.execute(query.limit(budget))).all()
        if len(rows) != count:
            raise RuntimeError("Managed query count changed inside its snapshot")
        return count, rows

    async def market_entity_rank(
        self, graph_id: UUID, dashboard_id: UUID, scope: RowScope,
        budget: int, db: AsyncSession,
    ) -> tuple[int, list[str]]:
        """Count named groups and return their IDs in global volume order when bounded."""
        if scope.entity_scope is None:
            raise ValueError("Market rank requires an entity scope")
        typed = self._filtered_relation(graph_id, dashboard_id, scope)
        named_value = typed.c.group_value.collate("C")
        query = (
            select(named_value.label("group_value"))
            .where(typed.c.group_value.is_not(None))
            .group_by(named_value)
            .order_by(func.sum(typed.c.measure_value).desc(), named_value)
        )
        count, rows = await self._count_and_fetch(query, budget, db)
        mode = scope.entity_scope.dimension_mode.value
        return count, [f"{mode}:{row.group_value}" for row in rows]

    async def annual_totals(
        self, graph_id: UUID, dashboard_id: UUID, scope: RowScope,
        budget: int, db: AsyncSession,
    ) -> tuple[int, list[tuple[int, str, str | None, float]]]:
        """Count and bound the complete G01/G03 annual display-group relation."""
        relation = self._annual_relation(graph_id, dashboard_id, scope)
        count, rows = await self._count_and_fetch(
            select(relation).order_by(
                relation.c.year, relation.c.group_kind, relation.c.group_value,
            ), budget, db,
        )
        return count, [(int(r.year), r.group_kind, r.group_value, float(r.total)) for r in rows]

    async def annual_shares(
        self, graph_id: UUID, dashboard_id: UUID, scope: RowScope,
        budget: int, db: AsyncSession,
    ) -> tuple[int, list[tuple[int, str, str | None, float, float]]]:
        """Count/fetch G02 groups joined to their complete eligible-year totals."""
        annual = self._annual_relation(graph_id, dashboard_id, scope)
        eligible = self._eligible_year_relation(graph_id, dashboard_id, scope)
        query = (
            select(annual, eligible.c.year_total)
            .select_from(annual.join(eligible, annual.c.year == eligible.c.year))
            .order_by(annual.c.year, annual.c.group_kind, annual.c.group_value)
        )
        count, rows = await self._count_and_fetch(query, budget, db)
        return count, [
            (int(r.year), r.group_kind, r.group_value, float(r.total), float(r.year_total))
            for r in rows
        ]

    async def comparable_ytd_bounds(
        self, graph_id: UUID, dashboard_id: UUID, scope: RowScope, db: AsyncSession,
    ) -> tuple[date | None, date | None]:
        """Find eligible dates in the global interval before the display fold."""
        day = self._typed_date()
        conditions = self.row_conditions(graph_id, dashboard_id, scope, finite_date_bounds=True)
        bounds = (await db.execute(select(func.min(day), func.max(day)).where(*conditions))).one()
        return bounds[0], bounds[1]

    async def comparable_ytd_totals(
        self, graph_id: UUID, dashboard_id: UUID, scope: RowScope,
        first_year: int, cutoff: date, budget: int, db: AsyncSession,
    ) -> tuple[int, list[tuple[int, str, str | None, float, date, date]]]:
        """Count and bound year/group totals with each year's observed bounds."""
        window_scope = RowScope(
            audience=scope.audience, measure=scope.measure, entity_scope=scope.entity_scope,
            date_start=date(first_year, 1, 1), date_end=cutoff,
        )
        typed = self._filtered_relation(graph_id, dashboard_id, window_scope, finite_date_bounds=True)
        year = extract("year", typed.c.typed_date)
        month = extract("month", typed.c.typed_date)
        day = extract("day", typed.c.typed_date)
        grouped = (
            select(
                year.label("year"), typed.c.group_kind, typed.c.group_value,
                func.sum(typed.c.measure_value).label("total"),
                func.min(typed.c.typed_date).label("first_day"),
                func.max(typed.c.typed_date).label("last_day"),
            )
            .where(or_(month < cutoff.month, and_(month == cutoff.month, day <= cutoff.day)))
            .group_by(year, typed.c.group_kind, typed.c.group_value)
            .subquery()
        )
        query = select(
            grouped.c.year, grouped.c.group_kind, grouped.c.group_value, grouped.c.total,
            func.min(grouped.c.first_day).over(partition_by=grouped.c.year).label("observed_start"),
            func.max(grouped.c.last_day).over(partition_by=grouped.c.year).label("observed_end"),
        ).order_by(grouped.c.year, grouped.c.group_kind, grouped.c.group_value)
        count, rows = await self._count_and_fetch(query, budget, db)
        return count, [
            (
                int(row.year), row.group_kind, row.group_value, float(row.total),
                row.observed_start, row.observed_end,
            )
            for row in rows
        ]

    # --- Weekly comparison (G04) --------------------------------------------

    async def weekly_current(
        self, graph_id: UUID, dashboard_id: UUID, scope: RowScope,
        budget: int, db: AsyncSession,
    ) -> tuple[int, list[tuple[int, int, str, str | None, float]]]:
        """Count current ISO-year/week/group buckets before bounded transfer."""
        typed = self._filtered_relation(graph_id, dashboard_id, scope)
        iso_year = extract("isoyear", typed.c.typed_date)
        iso_week = extract("week", typed.c.typed_date)
        query = (
            select(
                iso_year.label("iso_year"), iso_week.label("iso_week"),
                typed.c.group_kind.label("group_kind"),
                typed.c.group_value.label("group_value"),
                func.sum(typed.c.measure_value).label("total"),
            )
            .group_by(iso_year, iso_week, typed.c.group_kind, typed.c.group_value)
            .order_by(iso_year, iso_week, typed.c.group_kind, typed.c.group_value)
        )
        count, rows = await self._count_and_fetch(query, budget, db)
        return count, [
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
            entity_scope=(scope.entity_scope.model_copy(update={"entity_ids": []})
                          if scope.entity_scope is not None else None),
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
            .limit(len(set(iso_pairs)))
        )
        return {(int(r.iso_year), int(r.iso_week)): float(r.total) for r in rows}

    # --- Profile reductions (G05-G10) ---------------------------------------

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
    ) -> tuple[int, list[tuple[str, str | None, str, float, float]]]:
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
        query = (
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
            .order_by(grouped.c.group_kind, grouped.c.group_value, grouped.c.segment)
        )
        if rank_segments:
            segment_volume = func.sum(grouped.c.segment_total).over(partition_by=grouped.c.segment)
            query = query.order_by(None).order_by(
                segment_volume.desc(), grouped.c.segment.collate("C"),
                grouped.c.group_kind, grouped.c.group_value,
            )
        count, rows = await self._count_and_fetch(query, budget, db)
        return count, [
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
        group_budget: int,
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
            .limit(group_budget)
        )
        return {
            (r.group_kind, r.group_value): (float(r.raw_total), float(r.std_total))
            for r in rows
        }

    async def latest_profile_year(
        self, graph_id: UUID, dashboard_id: UUID, scope: RowScope, db: AsyncSession,
    ) -> int | None:
        """Resolve the default year with one scalar over the complete row context."""
        year = await db.scalar(
            select(func.max(extract("year", self._typed_date())))
            .where(*self.row_conditions(
                graph_id, dashboard_id, scope, finite_date_bounds=scope.entity_scope is not None,
            ))
        )
        return int(year) if year is not None else None

    # --- Contextual options -------------------------------------------------

    async def option_page(
        self, graph_id: UUID, dashboard_id: UUID, dim_key: str, context: RowScope,
        exclude_values: tuple[str, ...], selected_values: tuple[str, ...],
        offset: int, limit: int, db: AsyncSession, *, search: str | None = None,
    ) -> tuple[int, list[str], list[str]]:
        """Return exact candidate count, SQL page and bounded selected membership."""
        if dim_key == "date":
            complete = await self._observed_bounds(graph_id, dashboard_id, context, db)
            candidates = [v for v in complete if v not in exclude_values]
            return len(candidates), candidates[offset:offset + limit], [v for v in selected_values if v in complete]
        if dim_key not in {_CATEGORY, _AUDIENCE, _ADVERTISER, _BRAND, "year"}:
            raise ValueError(f"Unsupported option dimension: {dim_key}")
        value = (
            cast(extract("year", self._typed_date()), Model.dims[_DATE].astext.type)
            if dim_key == "year" else Model.dims[dim_key].astext
        )
        conditions = self.row_conditions(
            graph_id, dashboard_id, context,
            finite_date_bounds=dim_key == "year" and context.entity_scope is not None,
        )
        complete_relation = (
            select(value.label("value")).distinct()
            .where(*conditions, value.is_not(None))
            .subquery()
        )
        candidates = select(complete_relation.c.value)
        if exclude_values:
            candidates = candidates.where(~_matches_values(complete_relation.c.value, exclude_values))
        if search is not None:
            candidates = candidates.where(complete_relation.c.value.icontains(search, autoescape=True))
        count = int(await db.scalar(select(func.count()).select_from(candidates.subquery())) or 0)
        page = (
            list(await db.scalars(candidates.order_by(complete_relation.c.value).offset(offset).limit(limit)))
            if count > offset else []
        )
        valid = (
            list(await db.scalars(
                select(complete_relation.c.value)
                .where(_matches_values(complete_relation.c.value, selected_values))
                .order_by(complete_relation.c.value).limit(len(set(selected_values)))
            )) if selected_values else []
        )
        return count, page, valid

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

    async def profile_scatter(
        self, graph_id: UUID, dashboard_id: UUID, scope: RowScope, budget: int, db: AsyncSession,
    ) -> tuple[int, tuple[int, float, int], list[tuple[str, float, int]]]:
        """Return visible count, market (entities, rating, weeks), and bounded points."""
        if (
            scope.entity_scope is None or scope.profile_year is None
            or scope.date_start is None or scope.date_end is None
        ):
            raise ValueError("Profile scatter requires a bounded structure scope")
        day = self._typed_date()
        facts = (
            select(
                self._entity_value(scope.entity_scope).label("entity"),
                extract("isoyear", day).label("iso_year"),
                extract("week", day).label("iso_week"),
                self._measure_value(scope.measure).label("rating"),
            )
            .where(*self.row_conditions(graph_id, dashboard_id, scope))
            .subquery()
        )
        weeks = (
            select(facts.c.entity, func.sum(facts.c.rating).label("week_rating"))
            .where(facts.c.entity.is_not(None))
            .group_by(facts.c.entity, facts.c.iso_year, facts.c.iso_week)
            .subquery()
        )
        entities = (
            select(
                weeks.c.entity,
                func.sum(weeks.c.week_rating).label("total_rating"),
                func.count().label("observed_weeks"),
            )
            .group_by(weeks.c.entity)
            .subquery()
        )
        selected = tuple(scope.entity_scope.entity_ids)
        visible = _matches_values(entities.c.entity, selected) if selected else literal(True)
        summary = (await db.execute(select(
            func.count().filter(visible).label("visible_count"),
            func.count().label("entity_count"),
            func.sum(entities.c.total_rating).label("market_rating"),
            func.sum(entities.c.observed_weeks).label("market_weeks"),
        ).select_from(entities))).one()
        count = int(summary.visible_count)
        market_size = int(summary.entity_count)
        market = (
            (market_size, float(summary.market_rating), int(summary.market_weeks))
            if market_size else (0, 0.0, 0)
        )
        if count == 0 or count > budget:
            return count, market, []
        rows = (await db.execute(select(entities).where(visible).limit(budget))).all()
        if len(rows) != count:
            raise RuntimeError("Managed profile scatter count changed inside its snapshot")
        return count, market, [
            (row.entity, float(row.total_rating), int(row.observed_weeks)) for row in rows
        ]

    def _scatter_window(
        self, typed: Any, iso_year: int, start: date, end: date,
    ) -> Any:
        """One ISO YTD window shared by union counting and weekly projection."""
        return and_(
            extract("isoyear", typed.c.typed_date) == iso_year,
            typed.c.typed_date >= start,
            typed.c.typed_date <= end,
        )

    async def scatter_group_count(
        self, graph_id: UUID, dashboard_id: UUID, scope: RowScope,
        windows: tuple[tuple[int, date, date], ...], db: AsyncSession,
    ) -> int:
        """Count actual distinct displayed groups across both eligible YTD windows."""
        typed = self._filtered_relation(graph_id, dashboard_id, scope)
        groups = (
            select(typed.c.group_kind, typed.c.group_value).distinct()
            .where(_any_of([self._scatter_window(typed, year, start, end) for year, start, end in windows]))
            .subquery()
        )
        return int(await db.scalar(select(func.count()).select_from(groups)) or 0)

    async def scatter_weekly(
        self, graph_id: UUID, dashboard_id: UUID, scope: RowScope,
        window_start: date, window_end: date, iso_year: int,
        weekly_budget: int, db: AsyncSession,
    ) -> list[tuple[str, str | None, int, float]]:
        """Fetch complete weekly sums, bounded by 53 times the accepted union size."""
        typed = self._filtered_relation(graph_id, dashboard_id, scope)
        iso_week = extract("week", typed.c.typed_date)
        rows = await db.execute(
            select(
                typed.c.group_kind.label("group_kind"),
                typed.c.group_value.label("group_value"),
                iso_week.label("iso_week"),
                func.sum(typed.c.measure_value).label("week_total"),
            )
            .where(self._scatter_window(typed, iso_year, window_start, window_end))
            .group_by(typed.c.group_kind, typed.c.group_value, iso_week)
            .order_by(typed.c.group_kind, typed.c.group_value, iso_week)
            .limit(weekly_budget)
        )
        return [(r.group_kind, r.group_value, int(r.iso_week), float(r.week_total)) for r in rows]


def _any_of(conditions: list[Any]) -> Any:
    """OR the given predicates, or match nothing when the list is empty."""
    from sqlalchemy import or_
    return or_(*conditions) if conditions else literal(False)


def _null_safe_eq(left: Any, right: Any) -> Any:
    """NULL-safe equality for joining on the pooled-OTHERS null group value."""
    return left.is_not_distinct_from(right)


def _matches_values(column: ColumnElement[Any], values: tuple[str, ...]) -> ColumnElement[bool]:
    """Bind a whole selection as one typed array, below the asyncpg parameter limit."""
    return column == any_(bindparam(None, list(values), type_=ARRAY(String())))
