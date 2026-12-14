"""HISTORICAL FIXTURE ORACLE for legacy Theiss V2 chart IDs; not the current gate.

This helper recomputes every number it publishes in plain grouped Python
arithmetic, independently of the production reduction path. It is a
**historical fixture oracle**: its chart vocabulary (``G01``-``G11`` with
synthesized ``chart-gNN`` ids) and its flat scatter shape predate the current
query contract and are kept to defend the historical arithmetic only. It is
NOT the current ``G-REAL-DATA`` gate: current captures carry resolved UUID
chart ids and a nested ``ProfileScatter`` payload, which this helper reports as
unsupported rather than translating.

Independence is structural, not stylistic:

* it never imports ``mkobi.services`` (the query service), ``mkobi.db`` (the
  repositories), ``mkobi.data``, or ``mkobi.api``;
* it does not call ``theiss_v1/preprocessing.py``; the projection is written
  here with its own Polars expressions;
* the only production imports are pure vocabulary types — the enum families and
  the closed ``TypedValue`` / ``DashboardPackageQueryResponse`` contract — which
  state *what* a published number means, never how it is computed.

``ALLOWED_IMPORT_ROOTS`` is the exact import allow-list and the independence
test asserts it against the module's own source.

``main`` is the historical fixture CLI. It reads a captured API response, a
projected slice (CSV) and a query context (JSON) as explicit inputs and writes
a bounded numeric report. It never connects to a database and never reads
credentials. Any comparison it cannot verify (scatter points, summaries,
centres, current UUID chart ids, nested ``ProfileScatter``) is reported as
unsupported, so the report is never ``ok`` for those charts and the CLI exits
nonzero.
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import sys
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import polars as pl

from mkobi.models.dashboard_query import (
    ChartResult,
    DashboardPackageQueryResponse,
    TypedValue,
)
from mkobi.models.enums import (
    DashboardQueryValueReason,
    PackageMeasureFamily,
    PackagePeriodPolicy,
)

logger = logging.getLogger(__name__)

#: Documented import allow-list, asserted by ``test_oracle_imports...``.
ALLOWED_IMPORT_ROOTS: frozenset[str] = frozenset({
    "__future__",
    "argparse",
    "collections",
    "csv",
    "dataclasses",
    "datetime",
    "json",
    "logging",
    "pathlib",
    "sys",
    "typing",
    "polars",
    "mkobi.models.dashboard_query",
    "mkobi.models.enums",
})

ENTITY_MODE_BRAND = "brand"
ENTITY_MODE_ADVERTISER = "advertiser"
OTHERS_ID = "others"
MEASURES: tuple[str, ...] = (
    "RtgPerSum",
    "StandRtgPerSum",
    "SalesRtgPerSum",
    "StandSalesRtgPerSum",
)
FAMILIES: dict[PackageMeasureFamily, tuple[str, str]] = {
    PackageMeasureFamily.ORDINARY: ("RtgPerSum", "StandRtgPerSum"),
    PackageMeasureFamily.SALES: ("SalesRtgPerSum", "StandSalesRtgPerSum"),
}
SEGMENTS: tuple[str, ...] = (
    "duration_seconds",
    "ad_type",
    "distribution",
    "prime_status",
    "position",
    "channel",
)

#: The frozen Theiss V2 chart vocabulary the oracle understands, keyed by code.
STANDARD_CHARTS: dict[str, dict[str, Any]] = {
    "G01": {"code": "G01", "period": "calendar_year", "segment": None},
    "G02": {"code": "G02", "period": "calendar_year", "segment": None},
    "G03": {"code": "G03", "period": "comparable_ytd", "segment": None},
    "G04": {"code": "G04", "period": "iso_week_previous_year", "segment": None},
    "G05": {"code": "G05", "period": "profile_year", "segment": "duration_seconds"},
    "G06": {"code": "G06", "period": "profile_year", "segment": "ad_type"},
    "G07": {"code": "G07", "period": "profile_year", "segment": "distribution"},
    "G08": {"code": "G08", "period": "profile_year", "segment": "prime_status"},
    "G09": {"code": "G09", "period": "profile_year", "segment": "position"},
    "G10": {"code": "G10", "period": "profile_year", "segment": "channel"},
    "G11": {"code": "G11", "period": "profile_year", "segment": None},
}

#: The analytical projection the oracle computes for itself; canonical name -> kind.
PROJECTION: dict[str, str] = {
    "date": "date",
    "audience": "text",
    "category": "text",
    "advertiser": "text",
    "brand": "text",
    "ad_type": "text",
    "distribution": "text",
    "prime_status": "text",
    "position": "text",
    "source_channel": "text",
    "RtgPerSum": "measure",
    "StandRtgPerSum": "measure",
    "SalesRtgPerSum": "measure",
    "StandSalesRtgPerSum": "measure",
    "duration_seconds": "number",
    "iso_year": "int",
    "iso_week": "int",
    "channel": "text",
}
NUMERIC_RATINGS: tuple[str, ...] = (*MEASURES, "duration_seconds")


# --- Source projection --------------------------------------------------------


def project_source(frame: pl.DataFrame) -> pl.DataFrame:
    """Project a raw eligible Theiss slice into the oracle's own canonical columns.

    The input already carries the canonical column names; the oracle recomputes
    the ISO parts, the display channel and the typed numeric columns itself so
    no production projection helper is involved.
    """
    required = tuple(
        name for name in PROJECTION if name not in {"iso_year", "iso_week", "channel"}
    )
    absent = sorted(set(required) - set(frame.columns))
    if absent:
        raise ValueError(f"source slice is missing columns: {', '.join(absent)}")
    typed = frame.select([
        pl.col("date").cast(pl.Date).alias("date"),
        *(
            pl.col(name).cast(pl.String).alias(name)
            for name, kind in PROJECTION.items()
            if kind == "text" and name not in {"channel"}
        ),
        *(pl.col(name).cast(pl.Float64).alias(name) for name in NUMERIC_RATINGS),
    ])
    return typed.with_columns(
        pl.col("date").dt.iso_year().cast(pl.Int32).alias("iso_year"),
        pl.col("date").dt.week().cast(pl.Int32).alias("iso_week"),
        pl.col("source_channel").str.split(" (").list.first().alias("channel"),
    )


def raw_to_source(frame: pl.DataFrame) -> pl.DataFrame:
    """Project raw export rows into the oracle's slice, folding eligibility by hand."""
    competitors = [
        str(value).strip().lower() for value in frame["Competitor"].to_list()
    ]
    rows: list[dict[str, Any]] = []
    for index, row in enumerate(frame.iter_rows(named=True)):
        if competitors[index] != "yes":
            continue
        rows.append({
            "date": row["researchDate"],
            "audience": _text(row["targetAudience"]),
            "category": _text(row["articleLevel4Name_clean"]),
            "advertiser": _text(row["advertiserName_clean"]),
            "brand": _text(row["brandName_clean"]),
            "ad_type": _text(row["adTypeName"]),
            "distribution": _text(row["adDistributionTypeName"]),
            "prime_status": _text(row["adPrimeTimeStatusName"]),
            "position": _text(row["adPositionTypeName"]),
            "source_channel": str(row["tvCompanyName"]),
            "RtgPerSum": _number(row["RtgPerSum"]),
            "StandRtgPerSum": _number(row["StandRtgPerSum"]),
            "SalesRtgPerSum": _number(row["SalesRtgPerSum"]),
            "StandSalesRtgPerSum": _number(row["StandSalesRtgPerSum"]),
            "duration_seconds": _number(row["adStandardDuration"]),
        })
    typed = pl.DataFrame(
        rows,
        schema={
            "date": pl.String,
            "audience": pl.String,
            "category": pl.String,
            "advertiser": pl.String,
            "brand": pl.String,
            "ad_type": pl.String,
            "distribution": pl.String,
            "prime_status": pl.String,
            "position": pl.String,
            "source_channel": pl.String,
            "RtgPerSum": pl.Float64,
            "StandRtgPerSum": pl.Float64,
            "SalesRtgPerSum": pl.Float64,
            "StandSalesRtgPerSum": pl.Float64,
            "duration_seconds": pl.Float64,
        },
        orient="row",
    ).with_columns(pl.col("date").str.strptime(pl.Date, "%Y-%m-%d", strict=True))
    return project_source(typed)


def _text(value: Any) -> str:
    return str(value).strip()


def _number(value: Any) -> float:
    return float(str(value).strip().replace(",", "."))


def display_channel(source_channel: str) -> str:
    """The display channel: text before the first ``" ("``; the raw channel stays identity."""
    head = source_channel.split(" (", 1)[0].strip()
    return head or source_channel.strip()


def iso_week_53_year(iso_year: int) -> bool:
    """An ISO year has week 53 when it starts on a Thursday, or a leap-year Wednesday."""
    jan1 = date(iso_year, 1, 1)
    return jan1.isoweekday() == 4 or (jan1.isoweekday() == 3 and is_leap(iso_year))


def is_leap(year: int) -> bool:
    """The calendar leap-year rule, stated arithmetically."""
    return (year % 4 == 0 and year % 100 != 0) or year % 400 == 0


# --- Explicit inputs ----------------------------------------------------------


@dataclass(frozen=True)
class OracleContext:
    """The query context a captured result was produced under; every field explicit."""

    audience: str
    measure: str = "RtgPerSum"
    entity_mode: str = ENTITY_MODE_BRAND
    entity_selection: tuple[str, ...] = ()
    display_brands: tuple[str, ...] = ()
    active_week_threshold: float = 0.0
    reference_date: date = date(1970, 1, 1)
    date_start: date | None = None
    date_end: date | None = None
    duration_scale_seconds: float = 20.0
    families: Mapping[PackageMeasureFamily, tuple[str, str]] = field(
        default_factory=lambda: dict(FAMILIES)
    )

    def validated(self) -> OracleContext:
        if self.measure not in MEASURES:
            raise ValueError(f"unsupported measure: {self.measure}")
        if self.entity_mode not in (ENTITY_MODE_BRAND, ENTITY_MODE_ADVERTISER):
            raise ValueError(f"unsupported entity mode: {self.entity_mode}")
        return self


# --- Typed expectations -------------------------------------------------------


@dataclass(frozen=True)
class Expectation:
    """One typed cell: a real value XOR a named absence reason."""

    value: float | None = None
    reason: DashboardQueryValueReason | None = None

    def __post_init__(self) -> None:
        if (self.value is None) == (self.reason is None):
            raise ValueError("an expectation requires exactly one of value or reason")


@dataclass(frozen=True)
class RowExpectation:
    """One expected row: its key, primary value and optional share field."""

    key: Mapping[str, str | int | None]
    value: Expectation
    share: Expectation | None = None

    @property
    def fields(self) -> tuple[str, ...]:
        return ("value", "share") if self.share is not None else ("value",)


@dataclass(frozen=True)
class ComparisonExpectation:
    """One expected prior-period comparison for a displayed weekly row."""

    key: Mapping[str, str | int | None]
    prior: Expectation


@dataclass(frozen=True)
class WindowExpectation:
    """One comparable year: its effective window and its observed bounds."""

    year: int
    start: date
    end: date
    observed_start: date
    observed_end: date


@dataclass(frozen=True)
class ScopeExpectation:
    """The chart scope metadata the result publishes for this context."""

    period: PackagePeriodPolicy
    cutoff: date | None = None
    windows: tuple[WindowExpectation, ...] = ()


@dataclass(frozen=True)
class AnnotationExpectation:
    """One expected duration-family annotation keyed by display group."""

    key: str
    value: Expectation


@dataclass(frozen=True)
class ScatterExpectation:
    """One expected weekly endpoint: pooled numerator over strictly-active weeks."""

    iso_year: int
    group: str
    numerator: float
    active_weeks: float

    @property
    def value(self) -> Expectation:
        return average(self.numerator, self.active_weeks)


@dataclass(frozen=True)
class SummaryExpectation:
    """One per-year arithmetic mean over displayed groups only."""

    iso_year: int
    mean_aww: Expectation
    mean_active_weeks: Expectation


@dataclass(frozen=True)
class CentreExpectation:
    """The full-market scatter centres, never derived from the selected marks."""

    x_center: Expectation
    y_center: Expectation


@dataclass(frozen=True)
class ChartExpectation:
    """One chart's complete expectation; ``reason`` marks an unavailable chart."""

    code: str
    measure: str
    status: str
    scope: ScopeExpectation
    rows: tuple[RowExpectation, ...] = ()
    groups: tuple[str, ...] = ()
    annotations: tuple[AnnotationExpectation, ...] = ()
    comparisons: tuple[ComparisonExpectation, ...] = ()
    scatter: tuple[ScatterExpectation, ...] = ()
    summaries: tuple[SummaryExpectation, ...] = ()
    centres: CentreExpectation | None = None
    reason: DashboardQueryValueReason | None = None


@dataclass(frozen=True)
class ChartExpectations:
    """The bounded chart expectation set, keyed by chart code."""

    charts: Mapping[str, ChartExpectation]


@dataclass(frozen=True)
class ComparisonReport:
    """The bounded comparison outcome; only aggregate evidence leaves the oracle.

    ``compared_rows`` counts the oracle rows that were actually compared against
    the capture. ``unsupported_comparisons`` counts the in-scope charts whose
    numeric payload this historical helper cannot verify; they are never added
    to ``compared_rows`` and always force ``ok`` to ``False``.
    """

    ok: bool
    compared_charts: int
    compared_rows: int
    mismatches: tuple[str, ...]
    unsupported_comparisons: int = 0


def share(numerator: float, denominator: float) -> Expectation:
    """A share, or ``zero_denominator`` when the denominator carries no weight."""
    if denominator == 0:
        return Expectation(reason=DashboardQueryValueReason.ZERO_DENOMINATOR)
    return Expectation(value=numerator / denominator)


def average(numerator: float, count: float) -> Expectation:
    """A weekly average, or ``no_qualifying_weeks`` when no week qualified."""
    if count <= 0:
        return Expectation(reason=DashboardQueryValueReason.NO_QUALIFYING_WEEKS)
    return Expectation(value=numerator / count)


# --- Facts --------------------------------------------------------------------


@dataclass(frozen=True)
class Fact:
    """One projected row as the oracle's own record; never a production DTO."""

    day: date
    entity: str
    channel: str
    segment_values: Mapping[str, str]
    measure: float
    raw: float
    standard: float


def _facts(
    source: pl.DataFrame, ctx: OracleContext, *, raw: str, standard: str
) -> list[Fact]:
    facts: list[Fact] = []
    for row in source.iter_rows(named=True):
        if row["audience"] != ctx.audience:
            continue
        if ctx.date_start is not None and row["date"] < ctx.date_start:
            continue
        if ctx.date_end is not None and row["date"] > ctx.date_end:
            continue
        entity = (
            row["brand"] if ctx.entity_mode == ENTITY_MODE_BRAND else row["advertiser"]
        )
        facts.append(
            Fact(
                day=row["date"],
                entity=entity,
                channel=row["channel"],
                segment_values={
                    segment: _segment_label(row, segment) for segment in SEGMENTS
                },
                measure=float(row[ctx.measure]),
                raw=float(row[raw]),
                standard=float(row[standard]),
            )
        )
    return facts


def _segment_label(row: Mapping[str, Any], segment: str) -> str:
    if segment == "duration_seconds":
        value = float(row["duration_seconds"])
        return str(int(value)) if value.is_integer() else str(value)
    return str(row[segment]).strip()


def fact_group(fact: Fact, ctx: OracleContext) -> str:
    """A fact's display group id: a selected entity, or the single pooled ``others``."""
    if ctx.entity_selection and fact.entity in ctx.entity_selection:
        return f"{ctx.entity_mode}:{fact.entity}"
    return OTHERS_ID


def _grouped(facts: Iterable[Fact], ctx: OracleContext) -> dict[str, list[Fact]]:
    buckets: dict[str, list[Fact]] = {}
    for fact in facts:
        buckets.setdefault(fact_group(fact, ctx), []).append(fact)
    return buckets


def _volume_rank(buckets: Mapping[str, list[Fact]]) -> list[str]:
    """Selected entities by descending volume then id; the pooled group always last."""
    named = sorted(
        (name for name in buckets if name != OTHERS_ID),
        key=lambda name: (-sum(fact.measure for fact in buckets[name]), name),
    )
    return named + ([OTHERS_ID] if OTHERS_ID in buckets else [])


def _substitute_year(day: date, cutoff: date) -> date:
    """The cutoff's month and day inside ``day``'s year, clipped to that month's length."""
    return date(
        day.year, cutoff.month, min(cutoff.day, _month_length(day.year, cutoff.month))
    )


def _month_length(year: int, month: int) -> int:
    lengths = (31, 29 if is_leap(year) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
    return lengths[month - 1]


def _within_md_window(day: date, cutoff: date) -> bool:
    """Comparable YTD clips by month and day, so every year gets the same trade window."""
    return (day.month, day.day) <= (cutoff.month, cutoff.day)


# --- Chart arithmetic ---------------------------------------------------------


def expected_chart(
    spec: Mapping[str, Any],
    source: pl.DataFrame,
    ctx: OracleContext,
) -> tuple[dict[str, Any], ChartExpectation]:
    """Derive one chart expectation; returns an empty scope override and the expectation."""
    ctx = ctx.validated()
    code = str(spec["code"])
    period = PackagePeriodPolicy(str(spec["period"]))
    raw, standard = _family_pair(ctx)
    if period == PackagePeriodPolicy.COMPARABLE_YTD:
        return {}, _comparable_ytd(code, source, ctx, raw=raw, standard=standard)
    if period == PackagePeriodPolicy.ISO_WEEK_PREVIOUS_YEAR:
        return {}, _weekly(code, source, ctx, raw=raw, standard=standard)
    if period == PackagePeriodPolicy.CALENDAR_YEAR:
        return {}, _annual(
            code, source, ctx, raw=raw, standard=standard, eligible_share=code == "G02"
        )
    if code == "G11":
        return {}, _scatter(code, source, ctx, raw=raw, standard=standard)
    segment = spec["segment"]
    if segment not in SEGMENTS:
        raise ValueError(f"unsupported profile segment: {segment}")
    return {}, _profile(code, source, ctx, segment=str(segment))


def _family_pair(ctx: OracleContext) -> tuple[str, str]:
    family = _measure_family(ctx.measure)
    if family is None or family not in ctx.families:
        raise ValueError(f"no duration family for measure: {ctx.measure}")
    return ctx.families[family]


def _measure_family(measure: str) -> PackageMeasureFamily | None:
    for family, (raw, standard) in FAMILIES.items():
        if measure in (raw, standard):
            return family
    return None


def _empty(
    code: str, ctx: OracleContext, period: PackagePeriodPolicy
) -> ChartExpectation:
    return ChartExpectation(
        code=code,
        measure=ctx.measure,
        status="empty",
        scope=ScopeExpectation(period=period),
        reason=DashboardQueryValueReason.NO_DATA,
    )


def _annual(
    code: str,
    source: pl.DataFrame,
    ctx: OracleContext,
    *,
    raw: str,
    standard: str,
    eligible_share: bool,
) -> ChartExpectation:
    facts = _facts(source, ctx, raw=raw, standard=standard)
    buckets = _grouped(facts, ctx)
    year_totals: dict[int, float] = {}
    for fact in facts:
        year_totals[fact.day.year] = year_totals.get(fact.day.year, 0.0) + fact.measure
    rows: list[RowExpectation] = []
    for group in _volume_rank_year_major(buckets):
        for year, total in _year_totals(buckets[group]).items():
            rows.append(
                RowExpectation(
                    key={"year": year, "group": group},
                    value=Expectation(value=total),
                    share=share(total, year_totals[year]) if eligible_share else None,
                )
            )
    if not rows:
        return _empty(code, ctx, PackagePeriodPolicy.CALENDAR_YEAR)
    ordered = sorted(
        rows,
        key=lambda row: (
            int(row.key["year"]) if row.key["year"] is not None else 0,
            str(row.key["group"]),
        ),
    )
    return ChartExpectation(
        code=code,
        measure=ctx.measure,
        status="complete",
        scope=ScopeExpectation(period=PackagePeriodPolicy.CALENDAR_YEAR),
        rows=tuple(ordered),
        groups=tuple(_volume_rank(buckets)),
    )


def _volume_rank_year_major(buckets: Mapping[str, list[Fact]]) -> list[str]:
    return sorted(buckets, key=lambda group: (group == OTHERS_ID, group))


def _year_totals(facts: Iterable[Fact]) -> dict[int, float]:
    totals: dict[int, float] = {}
    for fact in facts:
        totals[fact.day.year] = totals.get(fact.day.year, 0.0) + fact.measure
    return dict(sorted(totals.items()))


def _comparable_ytd(
    code: str,
    source: pl.DataFrame,
    ctx: OracleContext,
    *,
    raw: str,
    standard: str,
) -> ChartExpectation:
    """Comparable YTD: the cutoff is the trade date, clipped to any explicit interval end."""
    facts = _facts(source, ctx, raw=raw, standard=standard)
    if not facts:
        return _empty(code, ctx, PackagePeriodPolicy.COMPARABLE_YTD)
    cutoff = ctx.reference_date
    if ctx.date_end is not None and ctx.date_end < cutoff:
        cutoff = ctx.date_end
    first_year = min(fact.day.year for fact in facts)
    window_facts = [
        fact
        for fact in facts
        if fact.day.year >= first_year and _within_md_window(fact.day, cutoff)
    ]
    if not window_facts:
        return _empty(code, ctx, PackagePeriodPolicy.COMPARABLE_YTD)
    buckets = _grouped(window_facts, ctx)
    windows = tuple(
        WindowExpectation(
            year=year,
            start=date(year, 1, 1),
            end=_substitute_year(date(year, 1, 1), cutoff),
            observed_start=min(
                fact.day for fact in window_facts if fact.day.year == year
            ),
            observed_end=max(
                fact.day for fact in window_facts if fact.day.year == year
            ),
        )
        for year in sorted({fact.day.year for fact in window_facts})
    )
    rows: list[RowExpectation] = []
    for group in _volume_rank_year_major(buckets):
        for year, total in _year_totals(buckets[group]).items():
            rows.append(
                RowExpectation(
                    key={"year": year, "group": group}, value=Expectation(value=total)
                )
            )
    ordered = sorted(
        rows,
        key=lambda row: (
            int(row.key["year"]) if row.key["year"] is not None else 0,
            str(row.key["group"]),
        ),
    )
    return ChartExpectation(
        code=code,
        measure=ctx.measure,
        status="complete",
        scope=ScopeExpectation(
            period=PackagePeriodPolicy.COMPARABLE_YTD, cutoff=cutoff, windows=windows
        ),
        rows=tuple(ordered),
        groups=tuple(_volume_rank(buckets)),
    )


def _weekly(
    code: str,
    source: pl.DataFrame,
    ctx: OracleContext,
    *,
    raw: str,
    standard: str,
) -> ChartExpectation:
    facts = _facts(source, ctx, raw=raw, standard=standard)
    totals: dict[tuple[int, int], float] = {}
    for fact in facts:
        iso_year, iso_week, _ = fact.day.isocalendar()
        totals[(iso_year, iso_week)] = (
            totals.get((iso_year, iso_week), 0.0) + fact.measure
        )
    if not totals:
        return _empty(code, ctx, PackagePeriodPolicy.ISO_WEEK_PREVIOUS_YEAR)
    rows: list[RowExpectation] = []
    comparisons: list[ComparisonExpectation] = []
    for (iso_year, iso_week), total in sorted(totals.items()):
        prior_year = iso_year - 1
        if (prior_year, iso_week) in totals:
            prior = Expectation(value=totals[(prior_year, iso_week)])
        elif iso_week == 53 and not iso_week_53_year(prior_year):
            prior = Expectation(reason=DashboardQueryValueReason.MISSING_ISO_WEEK)
        else:
            prior = Expectation(reason=DashboardQueryValueReason.NO_PRIOR_DATA)
        key = {"iso_year": iso_year, "iso_week": iso_week}
        rows.append(RowExpectation(key=key, value=Expectation(value=total)))
        comparisons.append(ComparisonExpectation(key=key, prior=prior))
    return ChartExpectation(
        code=code,
        measure=ctx.measure,
        status="complete",
        scope=ScopeExpectation(period=PackagePeriodPolicy.ISO_WEEK_PREVIOUS_YEAR),
        rows=tuple(rows),
        comparisons=tuple(comparisons),
        groups=tuple(_volume_rank(_grouped(facts, ctx))),
    )


def _profile(
    code: str,
    source: pl.DataFrame,
    ctx: OracleContext,
    *,
    segment: str,
) -> ChartExpectation:
    raw, standard = _family_pair(ctx)
    facts = _facts(source, ctx, raw=raw, standard=standard)
    buckets = _grouped(facts, ctx)
    rows: list[RowExpectation] = []
    annotations: list[AnnotationExpectation] = []
    for group in buckets:
        members = buckets[group]
        group_total = sum(fact.measure for fact in members)
        per_segment: dict[str, float] = {}
        for fact in members:
            label = fact.segment_values[segment]
            per_segment[label] = per_segment.get(label, 0.0) + fact.measure
        for label in sorted(per_segment, key=_segment_sort_key(segment)):
            total = per_segment[label]
            rows.append(
                RowExpectation(
                    key={"group": group, "segment": label},
                    value=Expectation(value=total),
                    share=share(total, group_total),
                )
            )
        if segment == "duration_seconds":
            annotations.append(
                AnnotationExpectation(
                    key=group,
                    value=share(
                        ctx.duration_scale_seconds * sum(f.standard for f in members),
                        sum(f.raw for f in members),
                    ),
                )
            )
    if not rows:
        return _empty(code, ctx, PackagePeriodPolicy.PROFILE_YEAR)
    return ChartExpectation(
        code=code,
        measure=ctx.measure,
        status="complete",
        scope=ScopeExpectation(period=PackagePeriodPolicy.PROFILE_YEAR),
        rows=tuple(_order_profile_rows(rows)),
        groups=tuple(_volume_rank(buckets)),
        annotations=tuple(sorted(annotations, key=lambda annotation: annotation.key)),
    )


def _segment_sort_key(segment: str):
    if segment == "duration_seconds":
        return float
    return str


def _order_profile_rows(rows: Sequence[RowExpectation]) -> list[RowExpectation]:
    """Group order first (pooled last), then numeric duration / lexical segment."""

    def key(row: RowExpectation) -> tuple[int, str, float, str]:
        group = str(row.key["group"])
        segment = str(row.key["segment"])
        numeric = float(segment) if segment.replace(".", "", 1).isdigit() else 0.0
        return (1 if group == OTHERS_ID else 0, group, numeric, segment)

    return sorted(rows, key=key)


def _scatter(
    code: str,
    source: pl.DataFrame,
    ctx: OracleContext,
    *,
    raw: str,
    standard: str,
) -> ChartExpectation:
    """G11: pooled per-group weekly weights, displayed summaries and market centres."""
    facts = _facts(source, ctx, raw=raw, standard=standard)
    current_year, current_week, _ = ctx.reference_date.isocalendar()
    prior_year = current_year - 1
    current_start = date.fromisocalendar(current_year, 1, 1)
    prior_missing = current_week == 53 and not iso_week_53_year(prior_year)
    prior_start = date.fromisocalendar(prior_year, 1, 1)
    prior_end = date.fromisocalendar(prior_year, current_week, 7)

    def in_year(fact: Fact, year: int, start: date, end: date) -> bool:
        iso_year = fact.day.isocalendar()[0]
        return iso_year == year and start <= fact.day <= end

    current = [
        f for f in facts if in_year(f, current_year, current_start, ctx.reference_date)
    ]
    prior = (
        [f for f in facts if in_year(f, prior_year, prior_start, prior_end)]
        if not prior_missing
        else []
    )
    current_pool = _weekly_pool(current, ctx)
    prior_pool = _weekly_pool(prior, ctx)
    present = set(current_pool) | set(prior_pool)
    displayed = [
        group
        for group in _volume_rank(_grouped(current + prior, ctx))
        if group in present
    ]
    scatter: list[ScatterExpectation] = []
    for year, pool in ((current_year, current_pool), (prior_year, prior_pool)):
        for group in displayed:
            stats = pool.get(group)
            if stats is not None:
                scatter.append(
                    ScatterExpectation(
                        iso_year=year,
                        group=group,
                        numerator=stats[0],
                        active_weeks=float(stats[1]),
                    )
                )
    summaries = tuple(_summary(scatter, year) for year in (current_year, prior_year))
    centres = _market_centres(
        facts,
        current_year,
        current_start,
        ctx.reference_date,
        prior_year,
        prior_start,
        prior_end,
        prior_missing,
    )
    if not scatter:
        return _empty(code, ctx, PackagePeriodPolicy.PROFILE_YEAR)
    return ChartExpectation(
        code=code,
        measure=ctx.measure,
        status="complete",
        scope=ScopeExpectation(period=PackagePeriodPolicy.PROFILE_YEAR),
        scatter=tuple(scatter),
        groups=tuple(displayed),
        summaries=summaries,
        centres=centres,
    )


def _weekly_pool(
    facts: Iterable[Fact], ctx: OracleContext
) -> dict[str, tuple[float, int]]:
    """Per display group: pooled numerator and the number of weeks strictly above the threshold."""
    weeks: dict[str, dict[int, float]] = {}
    for fact in facts:
        iso_week = fact.day.isocalendar()[1]
        group = fact_group(fact, ctx)
        bucket = weeks.setdefault(group, {})
        bucket[iso_week] = bucket.get(iso_week, 0.0) + fact.measure
    return {
        group: (
            sum(bucket.values()),
            sum(1 for total in bucket.values() if total > ctx.active_week_threshold),
        )
        for group, bucket in weeks.items()
    }


def _summary(scatter: Sequence[ScatterExpectation], year: int) -> SummaryExpectation:
    mean_aww, mean_active = _displayed_means(scatter, year)
    return SummaryExpectation(
        iso_year=year, mean_aww=mean_aww, mean_active_weeks=mean_active
    )


def _displayed_means(
    scatter: Sequence[ScatterExpectation], year: int
) -> tuple[Expectation, Expectation]:
    """Arithmetic means over displayed groups of one year; undefined AWW is excluded."""
    averages = [
        point.value.value
        for point in scatter
        if point.iso_year == year and point.value.value is not None
    ]
    actives = [point.active_weeks for point in scatter if point.iso_year == year]
    mean_aww = (
        Expectation(value=sum(averages) / len(averages))
        if averages
        else Expectation(reason=DashboardQueryValueReason.NO_DEFINED_AWW)
    )
    mean_active = (
        Expectation(value=sum(actives) / len(actives))
        if actives
        else Expectation(reason=DashboardQueryValueReason.NO_DATA)
    )
    return mean_aww, mean_active


def _market_centres(
    facts: Iterable[Fact],
    current_year: int,
    current_start: date,
    current_end: date,
    prior_year: int,
    prior_start: date,
    prior_end: date,
    prior_missing: bool,
) -> CentreExpectation:
    """x = mean observed weeks across entities, y = market AWW; both over the whole market."""
    per_entity: dict[str, dict[int, float]] = {}
    for fact in facts:
        iso_year, iso_week, _ = fact.day.isocalendar()
        in_current = (
            iso_year == current_year and current_start <= fact.day <= current_end
        )
        in_prior = (
            not prior_missing
            and iso_year == prior_year
            and prior_start <= fact.day <= prior_end
        )
        if not (in_current or in_prior):
            continue
        weeks = per_entity.setdefault(fact.entity, {})
        weeks[iso_week] = weeks.get(iso_week, 0.0) + fact.measure
    if not per_entity:
        missing = Expectation(reason=DashboardQueryValueReason.NO_DATA)
        return CentreExpectation(x_center=missing, y_center=missing)
    market_size = len(per_entity)
    market_weeks = sum(len(weeks) for weeks in per_entity.values())
    market_rating = sum(sum(weeks.values()) for weeks in per_entity.values())
    return CentreExpectation(
        x_center=average(market_weeks, market_size),
        y_center=average(market_rating, market_weeks),
    )


# --- Composition and publication ----------------------------------------------


def compose(charts: Mapping[str, ChartExpectation]) -> ChartExpectations:
    """A bounded expectation set in canonical code order."""
    return ChartExpectations(charts={code: charts[code] for code in sorted(charts)})


def chart_code_order(codes: Iterable[str]) -> list[str]:
    """Canonical resource order for the codes the oracle understands."""
    known = [code for code in STANDARD_CHARTS if code in set(codes)]
    return known + sorted(set(codes) - set(known))


def publish(expectations: ChartExpectations, *, reference_date: date) -> dict[str, Any]:
    """Build a response-shaped payload from the expectations.

    The payload carries the oracle's own numbers so the closed response contract
    validates it and the comparison path is exercised end to end. It is a wire
    shape, not an assertion about production output.
    """
    return {
        "generation": {
            "dashboard_id": "00000000-0000-0000-0000-000000000000",
            "package_key": "theiss",
            "schema_version": 1,
            "version": "2.0.0",
            "definition_revision": 1,
            "data_contract_fingerprint": "contract",
            "fingerprint": "fingerprint",
            "published_revision": 1,
            "reset_epoch": 0,
        },
        "context": {
            "measures": {
                "selected": "RtgPerSum",
                "selected_label": "Rating",
                "family": PackageMeasureFamily.ORDINARY.value,
                "standardized": False,
                "catalog": [],
            },
            "controls": [],
            "business_timezone": "UTC",
            "reference_date": reference_date.isoformat(),
        },
        "charts": [
            _published_chart(expectation)
            for expectation in expectations.charts.values()
        ],
        "options": [],
        # A wire-shape filler only. The counters are zero/absent because this
        # synthetic payload performs no coverage calculation, so the honest
        # discriminator is ``uncomputed`` - never ``observed_only`` over zeroed
        # counters, which task 372 forbids reading as "zero dates observed".
        "coverage": {
            "coverage": "uncomputed",
            "observed_start": None,
            "observed_end": None,
            "observed_date_count": 0,
            "observed_gaps": False,
        },
        "total_returned_rows": 0,
        "output_limit_reached": False,
    }


def _published_chart(expectation: ChartExpectation) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "chart_id": f"chart-{expectation.code.lower()}",
        "status": expectation.status,
        "scope": {"audience": None},
        "groups": [_group_payload(group) for group in expectation.groups],
        "rows": [
            {"key": dict(row.key), "values": _values_payload(row)}
            for row in expectation.rows
        ],
        "comparisons": [
            {
                "key": dict(prior.key),
                "values": {
                    "prior": _typed(prior.prior).model_dump(
                        mode="json", exclude_none=True
                    )
                },
            }
            for prior in expectation.comparisons
        ],
        "annotations": [
            {
                "key": annotation.key,
                "kind": "duration_average",
                "dimensions": {"group": annotation.key},
                "value": _typed(annotation.value).model_dump(
                    mode="json", exclude_none=True
                ),
            }
            for annotation in expectation.annotations
        ],
        "scatter_points": _scatter_points_payload(expectation.scatter),
        "scatter_summaries": [
            _summary_payload(summary) for summary in expectation.summaries
        ],
        "true_row_count": len(expectation.rows),
        "returned_row_count": len(expectation.rows),
    }
    if expectation.status == "empty":
        payload["unavailable_reason"] = (
            expectation.reason or DashboardQueryValueReason.NO_DATA
        ).value
    return payload


def _scatter_points_payload(
    scatter: Sequence[ScatterExpectation],
) -> list[dict[str, Any]]:
    """The historical flat scatter shape; served so the refusal path sees a real payload."""
    return [
        {
            "group": _group_payload(point.group),
            "iso_year": point.iso_year,
            "x": {"value": point.active_weeks},
            "y": _typed(point.value).model_dump(mode="json", exclude_none=True),
            "active_weeks": {"value": point.active_weeks},
        }
        for point in scatter
    ]


def _summary_payload(summary: SummaryExpectation) -> dict[str, Any]:
    return {
        "iso_year": summary.iso_year,
        "mean_aww": _typed(summary.mean_aww).model_dump(mode="json", exclude_none=True),
        "mean_active_weeks": _typed(summary.mean_active_weeks).model_dump(
            mode="json", exclude_none=True
        ),
    }


def _group_payload(group_id: str) -> dict[str, Any]:
    if group_id == OTHERS_ID:
        return {"kind": "others", "value": None, "id": OTHERS_ID, "label": "OTHERS"}
    kind, _, value = group_id.partition(":")
    return {"kind": kind, "value": value, "id": group_id, "label": value}


def _values_payload(row: RowExpectation) -> dict[str, Any]:
    values = {"value": _typed(row.value).model_dump(mode="json", exclude_none=True)}
    if row.share is not None:
        values["share"] = _typed(row.share).model_dump(mode="json", exclude_none=True)
    return values


def _typed(expectation: Expectation) -> TypedValue:
    if expectation.value is not None:
        return TypedValue(value=expectation.value)
    assert expectation.reason is not None
    return TypedValue.unavailable(expectation.reason)


# --- Comparison ---------------------------------------------------------------


#: The chart-id prefix this historical fixture oracle can resolve.
HISTORICAL_CHART_ID_PREFIX = "chart-"

#: The current nested scatter payload, never translated by this helper.
CURRENT_PROFILE_SCATTER_FIELD = "profile_scatter"


def compare_response(
    response: DashboardPackageQueryResponse,
    expectations: ChartExpectations,
) -> ComparisonReport:
    """Compare only the published chart payloads; never the generation or scope echoes.

    A chart whose numeric payload this historical helper cannot verify — scatter
    points, per-year summaries, market centres, a current UUID chart id or a
    nested ``ProfileScatter`` capture — is reported as unsupported. It is never
    silently skipped, never counted as compared arithmetic, and always forces a
    non-``ok`` report, so matching status with empty row lists cannot pass.
    """
    published = {chart.chart_id: chart for chart in response.charts}
    mismatches: list[str] = []
    compared_rows = 0
    compared_charts = 0
    unsupported = 0
    codes = list(expectations.charts)
    for chart in _current_charts(response, codes):
        mismatches.append(_unsupported_current_id(chart))
        unsupported += 1
    for code in chart_code_order(expectations.charts):
        expected = expectations.charts[code]
        chart = published.get(f"{HISTORICAL_CHART_ID_PREFIX}{code.lower()}")
        if chart is None:
            mismatches.append(f"{code}: missing from the capture")
            continue
        compared_charts += 1
        if chart.status.value != expected.status:
            mismatches.append(
                f"{code} status: published {chart.status.value}, oracle {expected.status}"
            )
            continue
        if expected.status != "complete":
            continue
        rows, row_problems = _compare_rows(code, chart, expected)
        mismatches += row_problems
        compared_rows += rows
        mismatches += _compare_comparisons(code, chart, expected)
        mismatches += _compare_annotations(code, chart, expected)
        refusal = _compare_scatter(code, chart, expected)
        if refusal is not None:
            mismatches.append(refusal)
            unsupported += 1
    return ComparisonReport(
        ok=not mismatches,
        compared_charts=compared_charts,
        compared_rows=compared_rows,
        mismatches=tuple(mismatches),
        unsupported_comparisons=unsupported,
    )


def _current_charts(
    response: DashboardPackageQueryResponse,
    codes: Sequence[str],
) -> list[ChartResult]:
    """Captured charts whose ids this historical helper cannot resolve to a code.

    ``chart_id`` is the only key the response carries, so a chart whose id is
    not the historical ``chart-gNN`` form of an in-scope code is a current
    capture (for example a resolved UUID). It cannot be mapped onto the frozen
    ``G01``-``G11`` vocabulary without guessing, so it is returned for refusal.
    """
    historical = {f"{HISTORICAL_CHART_ID_PREFIX}{code.lower()}" for code in codes}
    return [chart for chart in response.charts if chart.chart_id not in historical]


def _unsupported_current_id(chart: ChartResult) -> str:
    nested = (
        " with a nested profile_scatter capture"
        if chart.profile_scatter is not None
        else ""
    )
    return (
        f"chart {chart.chart_id}: unsupported current chart id{nested}; "
        "the historical fixture oracle cannot map it to a G-code or verify it"
    )


def _compare_scatter(
    code: str,
    chart: ChartResult,
    expected: ChartExpectation,
) -> str | None:
    """Refuse any scatter expectation: the historical helper cannot verify its numeric payload."""
    if not (expected.scatter or expected.summaries or expected.centres is not None):
        return None
    return (
        _scatter_refusal(code, chart)
        or f"{code} scatter: unsupported historical oracle contract; "
        "the numeric payload is not verified"
    )


def _scatter_refusal(code: str, chart: ChartResult) -> str | None:
    """A concrete diagnostic when the capture's scatter payload is missing or renamed."""
    if chart.profile_scatter is not None:
        return f"{code} scatter: unsupported {CURRENT_PROFILE_SCATTER_FIELD} capture; not verified"
    if not chart.scatter_points:
        return (
            f"{code} scatter: published no point; the scatter payload is not verified"
        )
    if not chart.scatter_summaries:
        return (
            f"{code} scatter: published no summary; the scatter payload is not verified"
        )
    return None


def _compare_rows(
    code: str, chart: Any, expected: ChartExpectation
) -> tuple[int, list[str]]:
    """Compare expected rows; return how many were found and the disagreements."""
    problems: list[str] = []
    compared = 0
    found = {_key_digest(row.key): row for row in chart.rows}
    for index, row in enumerate(expected.rows):
        actual = found.get(_key_digest(row.key))
        if actual is None:
            problems.append(f"{code} {_key_text(row.key)}: missing from the capture")
            continue
        compared += 1
        for name in row.fields:
            want: Expectation = row.value if name == "value" else row.share  # type: ignore[assignment]
            if want is None:
                continue
            problems += _compare_cell(
                f"{code} rows[{index}].{name}", actual.values.get(name), want
            )
    return compared, problems


def _compare_comparisons(
    code: str, chart: Any, expected: ChartExpectation
) -> list[str]:
    problems: list[str] = []
    found = {_key_digest(line.key): line for line in chart.comparisons}
    for index, comparison in enumerate(expected.comparisons):
        actual = found.get(_key_digest(comparison.key))
        if actual is None:
            problems.append(
                f"{code} {_key_text(comparison.key)}: missing prior comparison"
            )
            continue
        problems += _compare_cell(
            f"{code} comparisons[{index}].prior",
            actual.values.get("prior"),
            comparison.prior,
        )
    return problems


def _compare_annotations(
    code: str, chart: Any, expected: ChartExpectation
) -> list[str]:
    problems: list[str] = []
    found = {annotation.key: annotation for annotation in chart.annotations}
    for annotation in expected.annotations:
        actual = found.get(annotation.key)
        if actual is None:
            problems.append(
                f"{code} annotation {annotation.key}: missing from the capture"
            )
            continue
        problems += _compare_cell(
            f"{code} annotations[{annotation.key}]", actual.value, annotation.value
        )
    return problems


def _compare_cell(
    label: str, actual: TypedValue | None, expected: Expectation
) -> list[str]:
    published = _describe(actual)
    want = _describe_expectation(expected)
    if published == want:
        return []
    return [f"{label}: published {published}, oracle {want}"]


def _describe(actual: TypedValue | None) -> str:
    if actual is None:
        return "absent"
    if actual.value is not None:
        return _format(actual.value)
    return str(actual.reason.value) if actual.reason is not None else "absent"


def _describe_expectation(expected: Expectation) -> str:
    if expected.value is not None:
        return _format(expected.value)
    return str(expected.reason.value) if expected.reason is not None else "absent"


def _format(value: float) -> str:
    return repr(float(value))


def _key_digest(key: Mapping[str, str | int | None]) -> str:
    return json.dumps(dict(key), sort_keys=True)


def _key_text(key: Mapping[str, str | int | None]) -> str:
    return ", ".join(f"{name}={value}" for name, value in sorted(key.items()))


def report_payload(report: ComparisonReport) -> dict[str, Any]:
    """The bounded, numeric evidence record; never an absolute host path."""
    return {
        "ok": report.ok,
        "compared_charts": report.compared_charts,
        "compared_rows": report.compared_rows,
        "unsupported_comparisons": report.unsupported_comparisons,
        "mismatches": list(report.mismatches),
    }


# --- Historical fixture CLI ---------------------------------------------------


@dataclass(frozen=True)
class OracleInputs:
    """The three explicit files the oracle consumes; no database, no credentials."""

    slice_csv: Path
    response_json: Path
    context_json: Path


def load_context(payload: Mapping[str, Any]) -> OracleContext:
    """Read the explicit query context from its JSON payload."""
    return OracleContext(
        audience=str(payload["audience"]),
        measure=str(payload.get("measure", "RtgPerSum")),
        entity_mode=str(payload.get("entity_mode", ENTITY_MODE_BRAND)),
        entity_selection=tuple(
            str(value) for value in payload.get("entity_selection", ())
        ),
        display_brands=tuple(str(value) for value in payload.get("display_brands", ())),
        active_week_threshold=float(payload.get("active_week_threshold", 0.0)),
        reference_date=date.fromisoformat(str(payload["reference_date"])),
        date_start=(
            date.fromisoformat(str(payload["date_start"]))
            if payload.get("date_start")
            else None
        ),
        date_end=(
            date.fromisoformat(str(payload["date_end"]))
            if payload.get("date_end")
            else None
        ),
        duration_scale_seconds=float(payload.get("duration_scale_seconds", 20.0)),
    )


def read_slice(path: Path) -> pl.DataFrame:
    """Read a projected slice from CSV with explicit types; the slice is an input."""
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    return raw_to_source(pl.DataFrame(rows))


def evaluate(source: pl.DataFrame, ctx: OracleContext) -> ChartExpectations:
    """Derive every chart the oracle understands for one source slice and context."""
    charts: dict[str, ChartExpectation] = {}
    for code, spec in STANDARD_CHARTS.items():
        _, charts[code] = expected_chart(spec, source, ctx)
    return compose(charts)


def run(inputs: OracleInputs) -> ComparisonReport:
    """Read the explicit inputs, validate the capture and compare its chart values."""
    ctx = load_context(json.loads(inputs.context_json.read_text(encoding="utf-8")))
    source = read_slice(inputs.slice_csv)
    response = DashboardPackageQueryResponse.model_validate(
        json.loads(inputs.response_json.read_text(encoding="utf-8"))
    )
    return compare_response(response, evaluate(source, ctx))


def main(argv: Iterable[str] | None = None) -> int:
    """Historical fixture oracle CLI: never the current V2 ``G-REAL-DATA`` gate.

    Emits the bounded numeric report and exits 0 only when every in-scope
    comparison was actually verified. Unsupported comparisons (scatter points,
    summaries, centres, current UUID chart ids, nested ``ProfileScatter``)
    always appear in ``mismatches``, so a requested or default scope containing
    one exits 1 and is never silently omitted.
    """
    parser = argparse.ArgumentParser(
        description="HISTORICAL FIXTURE ORACLE for legacy Theiss V2 chart ids; not the G-REAL-DATA gate"
    )
    parser.add_argument("--slice", required=True, type=Path, dest="slice_csv")
    parser.add_argument("--response", required=True, type=Path, dest="response_json")
    parser.add_argument("--context", required=True, type=Path, dest="context_json")
    parser.add_argument("--out", type=Path, default=None)
    arguments = parser.parse_args(list(argv) if argv is not None else None)
    inputs = OracleInputs(
        slice_csv=arguments.slice_csv,
        response_json=arguments.response_json,
        context_json=arguments.context_json,
    )
    report = run(inputs)
    rendered = json.dumps(report_payload(report), indent=2, sort_keys=True)
    if arguments.out is not None:
        arguments.out.write_text(rendered, encoding="utf-8")
    else:
        sys.stdout.write(rendered + "\n")
    logger.info(
        "oracle compared %d charts, %d rows, %d unsupported, ok=%s",
        report.compared_charts,
        report.compared_rows,
        report.unsupported_comparisons,
        report.ok,
    )
    return 0 if report.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
