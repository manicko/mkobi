"""Observation-aware managed query results against the real stored coverage.

Every stored row here is projected by :func:`query_fixtures.observed_row`, which
independently states the reserved ``__mkobi_coverage`` object the worker writes:
an eligible fact once, a per-measure observation count, and per declared
raw/standard family a joint count with its jointly observed sums. A measure the
fact did not observe is a real JSON ``null``, exactly as a blank source cell is
aggregated.

The assertions are about the public response: the per-chart ``metric_coverage``
every readable chart carries, the typed values it explains, and the serialized
keys (never the model) that decide whether the optional object is present.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError
from sqlalchemy import delete

from mkobi.db.models.aggregated_data import AggregatedData
from mkobi.db.models.dashboard import Dashboard
from mkobi.db.models.filters import Filter
from mkobi.db.models.layout import Layout
from mkobi.db.repositories.dashboard_query_repo import RowScope
from mkobi.models.dashboard_package import DashboardPackageApplyResult
from mkobi.models.dashboard_query import (
    CoverageMetadata,
    DashboardPackageQueryRequest,
    DashboardPackageQueryResponse,
    QueryOptionControl,
)
from mkobi.models.enums import (
    DashboardQueryCoverage,
    DashboardQueryRowStatus,
    DashboardQueryValueReason,
    PackagePeriodPolicy,
)
from mkobi.models.ingestion_batch import COVERAGE_KEY
from mkobi.services.dashboard_query_service import (
    _ScopeCensus,
    _weekly_scatter_coverage,
)
from tests.dashboard_packages import query_fixtures as fx
from tests.dashboard_packages.query_fixtures import FrozenClock
from tests.dashboard_packages.test_package_lifecycle import package_env as package_env
from tests.dashboard_packages.theiss_v2_package_rollback import frozen_v1_definition

pytestmark = pytest.mark.usefixtures("setup_test_database")

REFERENCE_DATE = date(2026, 1, 18)
CURRENT_YEAR = 2026


@dataclass(frozen=True)
class _Covered:
    """An activated dashboard that a test seeds with its own stored rows."""

    maker: Any
    service: Any
    result: DashboardPackageApplyResult

    def chart(self, code: str) -> str:
        """The activated resource's chart id for a declared ``Gnn`` code."""
        return fx.chart_id_for(self.result.binding.snapshot, code)


@pytest.fixture
async def covered_env(async_session_maker, package_env):
    """Activate the packaged Theiss resource and let a test seed its own rows.

    The rows are seeded by the test, not here, because each scenario states its
    own coverage facts; the fixture only owns the actor, activation and cleanup.
    """
    maker, actor, _ = package_env
    result = await fx.activated(maker, actor)
    service = fx.build_service(maker, actor)
    service.clock = FrozenClock("Europe/Podgorica", REFERENCE_DATE)
    try:
        yield _Covered(maker, service, result)
    finally:
        async with maker() as db:
            await db.execute(
                delete(AggregatedData).where(
                    AggregatedData.dashboard_id == result.dashboard_id
                )
            )
            await db.execute(
                delete(Dashboard).where(Dashboard.id == result.dashboard_id)
            )
            await db.execute(
                delete(Filter).where(
                    Filter.name.startswith(f"pkg.{result.dashboard_id}.")
                )
            )
            await db.execute(
                delete(Layout).where(
                    Layout.name.startswith(f"pkg.{result.dashboard_id}.")
                )
            )
            await db.commit()


async def _query(
    env: _Covered, *, rows: list[dict[str, Any]] | None = None, **kwargs: Any
) -> DashboardPackageQueryResponse:
    """Seed the scenario's coverage rows, then run the public managed query."""
    if rows is not None:
        await fx.seed_observed(env.maker, env.result, rows)
    request = fx.scoped_request(
        audience=fx.AUDIENCE,
        entity_scope=fx.entity_scope(entities=["A", "B"]),
        **kwargs,
    )
    return await env.service.query(env.result.dashboard_id, request)


def _chart(response: DashboardPackageQueryResponse, env: _Covered, code: str):
    """The response's result for one declared chart code."""
    chart_id = env.chart(code)
    return next(chart for chart in response.charts if chart.chart_id == chart_id)


# --- Explicit zero is an observation ----------------------------------------


async def test_explicit_zero_is_an_observation_not_missing(covered_env: _Covered):
    """A stored zero keeps its exact chart total and reports itself observed.

    The current-profile rows are the fixture's literal bases with coverage: A
    carries ``[0, 50, 300, 90]`` on 2026-01-05 and ``[150, 150, 200, 140]`` on
    2026-01-12, B carries ``[250, 0, 500, 0]``. The zero on A is an observed
    fact, so A's ordinary annual total stays exactly 150 (``0 + 150``) and the
    coverage states two observed facts for one measure.
    """
    rows = [
        fx.observed_row(fx.with_ratings(fx.CURRENT_ROWS[0], (0.0, 50.0, 300.0, 90.0))),
        fx.observed_row(fx.CURRENT_ROWS[1]),
        fx.observed_row(fx.CURRENT_ROWS[2]),
    ]
    response = await _query(
        covered_env, rows=rows, chart_ids=[covered_env.chart("G01")]
    )
    chart = _chart(response, covered_env, "G01")
    assert chart.status == DashboardQueryRowStatus.COMPLETE
    totals = {
        (row.key["year"], row.key["group"]): row.values["value"] for row in chart.rows
    }
    a = totals[(CURRENT_YEAR, "brand:A")]
    assert a.value == 150.0 and a.reason is None
    coverage = chart.metric_coverage
    assert coverage is not None
    # Every fact behind the returned buckets was observed, and B is the pooled
    # OTHERS group, so the chart read three facts in total.
    assert coverage.observed_facts == 3
    assert coverage.measures["RtgPerSum"].observed == 3
    assert coverage.measures["RtgPerSum"].available is True
    assert coverage.unavailable_reason is None


async def test_all_missing_scope_is_unavailable_with_no_data(covered_env: _Covered):
    """Every fact of a scope missing the selected measure is unavailable, never 0.

    ``SalesRtgPerSum`` is not observed by any of the three current facts. The
    chart keeps its rows for the other measures but each value is unavailable
    with ``NO_DATA``, and the chart's coverage states the measure was never
    observed instead of presenting a zero total.
    """
    rows = [
        fx.observed_row(current, covered=("RtgPerSum", "StandRtgPerSum"))
        for current in fx.CURRENT_ROWS
    ]
    response = await _query(
        covered_env,
        rows=rows,
        measure="SalesRtgPerSum",
        chart_ids=[covered_env.chart("G01")],
    )
    chart = _chart(response, covered_env, "G01")
    assert chart.rows
    for row in chart.rows:
        assert row.values["value"].value is None
        assert row.values["value"].reason == DashboardQueryValueReason.NO_DATA
    coverage = chart.metric_coverage
    assert coverage is not None
    assert coverage.measures["SalesRtgPerSum"].observed == 0
    assert coverage.measures["SalesRtgPerSum"].available is False
    assert coverage.unavailable_reason == DashboardQueryValueReason.NO_DATA


# --- Incomplete coverage ----------------------------------------------------


async def test_incomplete_bucket_sums_observed_and_reports_coverage(
    covered_env: _Covered,
):
    """A mixed bucket keeps the observed sum and states how many source facts it covers.

    The chart reads three source facts and one ``(2026, brand:A)`` key. Every
    count beside the chart is a **source-fact** count, so the chart-wide
    denominator is 3 and the numerator is 2: only B's fact is missing
    ``RtgPerSum``. A bucket count would report 2 of 2 and state a ratio the
    backend never computed.
    """
    rows = [
        fx.observed_row(fx.CURRENT_ROWS[0]),
        fx.observed_row(fx.CURRENT_ROWS[1], covered=("StandRtgPerSum",)),
        fx.observed_row(fx.CURRENT_ROWS[2]),
    ]
    response = await _query(
        covered_env, rows=rows, chart_ids=[covered_env.chart("G01")]
    )
    chart = _chart(response, covered_env, "G01")
    values = {
        (row.key["year"], row.key["group"]): row.values["value"].value
        for row in chart.rows
    }
    # A holds two source facts, of which one observed RtgPerSum -> 100.
    assert values[(CURRENT_YEAR, "brand:A")] == 100.0
    assert values[(CURRENT_YEAR, "brand:B")] == 250.0
    coverage = chart.metric_coverage
    assert coverage is not None
    # Three source facts were read, two of them carried RtgPerSum.
    assert coverage.observed_facts == 3
    assert coverage.measures["RtgPerSum"].observed == 2
    assert coverage.unavailable_reason is None


async def test_one_bucket_with_several_source_facts_counts_every_fact(
    covered_env: _Covered,
):
    """A single ``(year, group)`` key read from two source facts reports two.

    Task 124 stores ``eligible_facts`` and ``measures[m].observed`` as
    *source-fact* counts inside one stored row, so the chart-scope totals are the
    sums of those counts over its buckets. Both A facts land on the single key
    ``(2026, brand:A)``; the chart must report the two source facts, never one
    bucket.
    """
    a_first = fx.with_ratings(fx.CURRENT_ROWS[0], (100.0, 50.0, 300.0, 90.0))
    a_second = fx.with_ratings(fx.CURRENT_ROWS[1], (250.0, 150.0, 200.0, 140.0))
    rows = [fx.observed_row(a_first), fx.observed_row(a_second)]
    response = await _query(
        covered_env, rows=rows, chart_ids=[covered_env.chart("G01")]
    )
    chart = _chart(response, covered_env, "G01")
    (row,) = [row for row in chart.rows if row.key["group"] == "brand:A"]
    assert row.values["value"].value == 350.0
    coverage = chart.metric_coverage
    assert coverage is not None
    assert coverage.observed_facts == 2
    assert coverage.measures["RtgPerSum"].observed == 2


# --- Jointly observed duration ratio ----------------------------------------


async def test_source_fact_denominator_includes_unobserved_facts(covered_env: _Covered):
    """``observed_facts`` is the source-fact population, not its observed part.

    A holds two facts, one of which never observed ``RtgPerSum``; B holds the
    third fact and does observe it. The two counts must therefore differ, which
    is only possible when both are measured on the same unit: 3 facts in the
    chart's scope, 2 of which carried the measure. A bucket count would collapse
    A's two facts into one and report 2 and 2.
    """
    rows = [
        fx.observed_row(fx.CURRENT_ROWS[0]),
        fx.observed_row(fx.CURRENT_ROWS[1], covered=("StandRtgPerSum",)),
        fx.observed_row(fx.CURRENT_ROWS[2]),
    ]
    response = await _query(
        covered_env, rows=rows, chart_ids=[covered_env.chart("G01")]
    )
    coverage = _chart(response, covered_env, "G01").metric_coverage
    assert coverage is not None
    assert coverage.measures["RtgPerSum"].observed == 2
    assert coverage.observed_facts == 3
    assert coverage.observed_facts > coverage.measures["RtgPerSum"].observed


async def test_duration_average_reads_the_joint_pair_sums(covered_env: _Covered):
    """The ratio reads the stored pair sums, not the marginal measure values.

    A holds two facts on one key. The first observed only the standard member
    and the second only the raw member, so the stored marginal sums are raw 150
    and standard 50 while the jointly observed sums are the stored pair's own
    ``raw_sum = 40`` and ``standard_sum = 10``. The fixture states those pair
    sums explicitly so they *differ* from every marginal value: a reduction that
    summed ``metrics[...]`` would return ``20 * 50 / 150`` while the pair-based
    rule returns ``20 * 10 / 40``.
    """
    rows = [
        fx.observed_row(fx.CURRENT_ROWS[0], covered=("StandRtgPerSum",)),
        fx.observed_row(fx.CURRENT_ROWS[1], covered=("RtgPerSum",)),
        fx.observed_row(
            fx.CURRENT_ROWS[2],
            pair_sums={("RtgPerSum", "StandRtgPerSum"): (40.0, 10.0)},
        ),
    ]
    response = await _query(
        covered_env,
        rows=rows,
        profile_year=CURRENT_YEAR,
        chart_ids=[covered_env.chart("G05")],
    )
    chart = _chart(response, covered_env, "G05")
    averages = {annotation.key: annotation.value for annotation in chart.annotations}
    # A's own pair sums are empty, so only the explicitly paired B fact decides:
    # 20 * 10 / 40 = 5, never 20 * 50 / 150 = 6.67.
    assert averages["brand:B"].value == pytest.approx(5.0)
    assert averages["brand:B"].value != pytest.approx(20.0 * 50.0 / 150.0)
    # A's marginal sums are readable but its joint sum is empty: unavailable
    # with the unchanged zero-denominator rule, not an average of marginal data.
    assert averages["brand:A"].value is None
    assert averages["brand:A"].reason == DashboardQueryValueReason.ZERO_DENOMINATOR


async def test_jointly_observed_pair_drives_the_average(covered_env: _Covered):
    """The duration average reads only facts that observed both family members."""
    # A's first fact observes only the raw ordinary measure: it must not enter
    # the ratio, although it stays in the profile segment sum.
    rows = [
        fx.observed_row(fx.CURRENT_ROWS[0], covered=("RtgPerSum",)),
        fx.observed_row(fx.CURRENT_ROWS[1]),
        fx.observed_row(fx.CURRENT_ROWS[2]),
    ]
    response = await _query(
        covered_env,
        rows=rows,
        profile_year=CURRENT_YEAR,
        chart_ids=[covered_env.chart("G05")],
    )
    chart = _chart(response, covered_env, "G05")
    averages = {annotation.key: annotation.value for annotation in chart.annotations}
    # The paired family of A is the second fact alone: 20 * 150 / 150 = 20.
    assert averages["brand:A"].value == pytest.approx(20.0)
    assert averages["brand:A"].reason is None
    # B observed both: 20 * 0 / 250 = 0, a real value, not unavailable.
    assert averages["brand:B"].value == pytest.approx(0.0)
    assert averages["brand:B"].reason is None


async def test_duration_coverage_reports_the_joint_pair_count(covered_env: _Covered):
    """On G05, ``measures[m].observed`` is the joint count, not a marginal.

    A holds two facts on the graph's own key. The first observed only the raw
    family member and the second observed both, so the stored marginal
    observation count for ``RtgPerSum`` is two while only the second fact
    observed the raw/standard pair jointly. The chart must therefore state a
    joint ``observed`` of one — strictly below the marginal of two. A change
    that silently reported the marginal instead would make the two equal, which
    is the regression this pins.
    """
    rows = [
        fx.observed_row(fx.CURRENT_ROWS[0], covered=("RtgPerSum",)),
        fx.observed_row(fx.CURRENT_ROWS[1]),
    ]
    response = await _query(
        covered_env,
        rows=rows,
        profile_year=CURRENT_YEAR,
        chart_ids=[covered_env.chart("G05")],
    )
    coverage = _chart(response, covered_env, "G05").metric_coverage
    assert coverage is not None
    joint = coverage.measures["RtgPerSum"].observed
    marginals = 2  # both facts carried RtgPerSum, but only one carried the pair
    assert joint == 1
    assert joint < marginals
    assert joint < coverage.observed_facts
    assert coverage.observed_facts == 2


async def test_zero_denominator_average_stays_unavailable(covered_env: _Covered):
    """The unchanged zero-denominator rule survives a fully observed zero raw sum."""
    source = fx.with_ratings(fx.CURRENT_ROWS[2], (0.0, 0.0, 0.0, 0.0))
    rows = [fx.observed_row(fx.CURRENT_ROWS[1]), fx.observed_row(source)]
    response = await _query(
        covered_env,
        rows=rows,
        profile_year=CURRENT_YEAR,
        chart_ids=[covered_env.chart("G05")],
    )
    chart = _chart(response, covered_env, "G05")
    averages = {annotation.key: annotation.value for annotation in chart.annotations}
    assert averages["brand:B"].value is None
    assert averages["brand:B"].reason == DashboardQueryValueReason.ZERO_DENOMINATOR


# --- Missing numeric chart dimension ----------------------------------------


async def test_missing_duration_keeps_the_fact_for_other_charts(covered_env: _Covered):
    """A fact without a duration is excluded from the duration chart only.

    B's only fact carries no duration. It still counts for the annual chart, and
    the duration profile reports the excluded fact beside a reduced coverage
    rather than treating the missing duration as a zero-length segment.
    """
    rows = [
        fx.observed_row(fx.CURRENT_ROWS[0]),
        fx.observed_row(fx.CURRENT_ROWS[1]),
        fx.observed_row(fx.CURRENT_ROWS[2], blank=True),
    ]
    response = await _query(
        covered_env,
        rows=rows,
        profile_year=CURRENT_YEAR,
        chart_ids=[covered_env.chart("G01"), covered_env.chart("G05")],
    )
    annual = _chart(response, covered_env, "G01")
    totals = {
        (row.key["year"], row.key["group"]): row.values["value"].value
        for row in annual.rows
    }
    assert totals[(CURRENT_YEAR, "brand:B")] == 250.0

    profile = _chart(response, covered_env, "G05")
    segments = {(row.key["group"], row.key["segment"]) for row in profile.rows}
    assert ("brand:B", "0") not in segments
    assert {(group, segment) for group, segment in segments if group == "brand:A"} == {
        ("brand:A", "10"),
        ("brand:A", "20"),
    }
    coverage = profile.metric_coverage
    assert coverage is not None
    # The population is the three source facts the scope read; the duration
    # dimension places A's two and reports B's fact as the one it cannot place,
    # instead of reading the missing duration as a zero segment. B's fact stays
    # eligible for the annual chart above.
    assert coverage.observed_facts == 3
    assert coverage.applicable_facts == 2
    assert coverage.measured_facts == 2
    assert coverage.missing_dimension_facts == 1
    assert coverage.measures["RtgPerSum"].observed == 2


# --- Observed zero week versus an all-missing week --------------------------


async def test_observed_zero_week_and_missing_week_are_distinguished(
    covered_env: _Covered,
):
    """A zero-rating week is an observation; a week missing the rating is not.

    A has two observed weeks: ISO 2026-02 rated 0 and ISO 2026-03 rated 150. B
    has one observed week (ISO 2026-03) whose ``RtgPerSum`` is missing, so B has
    no observed selected rating at all and is omitted from the scatter rather
    than drawn as a false zero point. The 2026 YTD scatter reports two observed
    weeks for A against three observed facts overall, so the week count and the
    rating count differ by exactly the week the rating is missing from.
    """
    first = fx.with_ratings(fx.CURRENT_ROWS[0], (0.0, 50.0, 300.0, 90.0))
    rows = [
        fx.observed_row(first),
        fx.observed_row(fx.CURRENT_ROWS[1]),
        fx.observed_row(fx.CURRENT_ROWS[2], covered=("StandRtgPerSum",)),
    ]
    response = await _query(
        covered_env,
        rows=rows,
        profile_year=CURRENT_YEAR,
        chart_ids=[covered_env.chart("G11")],
    )
    chart = _chart(response, covered_env, "G11")
    assert chart.profile_scatter is not None
    points = {point.group.id: point for point in chart.profile_scatter.points}
    # B's only week never carried the selected rating, so it has no point.
    assert set(points) == {"brand:A"}
    assert (points["brand:A"].total_rating, points["brand:A"].observed_weeks) == (
        150.0,
        2,
    )
    # A's zero week is observed and carries an observed rating: its average uses
    # every week the rating was supplied for, so 150 / 2.
    assert points["brand:A"].aww == pytest.approx(75.0)
    coverage = chart.metric_coverage
    assert coverage is not None
    # The chart plots one point per rated entity, and ``measured_facts`` is the
    # source-fact population behind that emitted point: A's two facts. The
    # measure is observed on the weeks that carried it (A's zero week and A's
    # 150 week are two observations of three source facts), while B's observed
    # week never carried the measure and contributes no point.
    assert coverage.observed_facts == 3
    assert coverage.measured_facts == 2
    assert coverage.ratio_observed_weeks == 2
    assert coverage.measures["RtgPerSum"].observed == 2
    assert coverage.unavailable_reason is None


async def test_selection_does_not_move_the_market_centres(covered_env: _Covered):
    """Selecting one entity narrows the points but never the market centres.

    A and B both carry observed ``RtgPerSum`` (A over two weeks rated 0 and 150,
    B over one week rated 250) and C airs without ever carrying the rating.
    Selecting only A plots A alone, yet the X centre still averages the whole
    eligible market including the unrated C (total weeks 4 / three real
    entities), and the Y centre averages the market rating over its rated weeks
    only (400 / 3). Neither centre moves with the selection.
    """
    first = fx.with_ratings(fx.CURRENT_ROWS[0], (0.0, 50.0, 300.0, 90.0))
    rows = [
        fx.observed_row(first),
        fx.observed_row(fx.CURRENT_ROWS[1]),
        fx.observed_row(fx.CURRENT_ROWS[2]),
        fx.observed_row(
            replace(fx.CURRENT_ROWS[2], brand="C"), covered=("StandRtgPerSum",)
        ),
    ]
    await fx.seed_observed(covered_env.maker, covered_env.result, rows)
    request = fx.scoped_request(
        audience=fx.AUDIENCE,
        entity_scope=fx.entity_scope(entities=["A"]),
        profile_year=CURRENT_YEAR,
        chart_ids=[covered_env.chart("G11")],
    )
    response = await covered_env.service.query(covered_env.result.dashboard_id, request)
    chart = _chart(response, covered_env, "G11")
    assert chart.profile_scatter is not None
    assert [point.group.id for point in chart.profile_scatter.points] == ["brand:A"]
    # X: A 2 weeks + B 1 + unrated C 1 = 4 over three eligible entities.
    assert chart.profile_scatter.x_center.value == pytest.approx(4 / 3)
    # Y: rating 150 + 250 + C's 0 over the 3 weeks that carried the rating.
    assert chart.profile_scatter.y_center.value == pytest.approx(400 / 3)
    assert chart.profile_scatter.y_center.reason is None


async def test_genuine_zero_rating_keeps_a_point(covered_env: _Covered):
    """An entity whose every observed week is rated 0 keeps a real zero point.

    A's two weeks both carry an observed ``RtgPerSum`` of exactly 0, which is a
    genuine numerical zero with two rated weeks, never a missing observation: the
    point stays with ``total_rating == 0`` and ``aww == 0``.
    """
    rows = [
        fx.observed_row(fx.with_ratings(fx.CURRENT_ROWS[0], (0.0, 50.0, 300.0, 90.0))),
        fx.observed_row(
            fx.with_ratings(fx.CURRENT_ROWS[1], (0.0, 150.0, 200.0, 140.0))
        ),
    ]
    response = await _query(
        covered_env,
        rows=rows,
        profile_year=CURRENT_YEAR,
        chart_ids=[covered_env.chart("G11")],
    )
    chart = _chart(response, covered_env, "G11")
    assert chart.profile_scatter is not None
    points = {point.group.id: point for point in chart.profile_scatter.points}
    assert set(points) == {"brand:A"}
    assert points["brand:A"].total_rating == 0.0
    assert points["brand:A"].observed_weeks == 2
    assert points["brand:A"].aww == pytest.approx(0.0)


async def test_partly_rated_entity_counts_both_weeks_on_x_but_rated_weeks_in_aww(
    covered_env: _Covered,
):
    """A partly rated entity keeps both airing weeks on X and divides by rated weeks.

    A has two observed weeks: ISO 2026-02 rated 150 and ISO 2026-03 whose
    ``RtgPerSum`` is missing. The point's ``observed_weeks`` counts both airing
    weeks (the X metric), while its AWW is the total rating over the one week
    that carried the rating, so 150 / 1. ``ratio_observed_weeks`` counts only
    that one rated week.
    """
    first = fx.with_ratings(fx.CURRENT_ROWS[0], (150.0, 50.0, 300.0, 90.0))
    rows = [
        fx.observed_row(first),
        fx.observed_row(fx.CURRENT_ROWS[1], covered=("StandRtgPerSum",)),
    ]
    response = await _query(
        covered_env,
        rows=rows,
        profile_year=CURRENT_YEAR,
        chart_ids=[covered_env.chart("G11")],
    )
    chart = _chart(response, covered_env, "G11")
    assert chart.profile_scatter is not None
    points = {point.group.id: point for point in chart.profile_scatter.points}
    assert set(points) == {"brand:A"}
    assert points["brand:A"].observed_weeks == 2
    assert points["brand:A"].total_rating == 150.0
    assert points["brand:A"].aww == pytest.approx(150.0 / 1)
    coverage = chart.metric_coverage
    assert coverage is not None
    assert coverage.ratio_observed_weeks == 1
    assert coverage.measures["RtgPerSum"].observed == 1


async def test_entirely_unrated_entity_contributes_no_point(covered_env: _Covered):
    """An entity with no observed selected rating anywhere is omitted.

    B's only observed week never carried ``RtgPerSum``; A is fully rated. B must
    not appear as a fabricated zero point.
    """
    rows = [
        fx.observed_row(fx.CURRENT_ROWS[0]),
        fx.observed_row(fx.CURRENT_ROWS[1]),
        fx.observed_row(fx.CURRENT_ROWS[2], covered=("StandRtgPerSum",)),
    ]
    response = await _query(
        covered_env,
        rows=rows,
        profile_year=CURRENT_YEAR,
        chart_ids=[covered_env.chart("G11")],
    )
    chart = _chart(response, covered_env, "G11")
    assert chart.profile_scatter is not None
    assert {point.group.id for point in chart.profile_scatter.points} == {"brand:A"}


async def test_all_missing_scope_has_no_points_and_an_unavailable_centre(
    covered_env: _Covered,
):
    """A scope where the selected measure is unobserved is an unavailable chart.

    Every current fact omits ``SalesRtgPerSum``. There is no observed rating at
    all, so the scatter is empty, its Y centre is unavailable with ``NO_DATA``,
    and its coverage states the measure was never observed.
    """
    rows = [
        fx.observed_row(current, covered=("RtgPerSum", "StandRtgPerSum"))
        for current in fx.CURRENT_ROWS
    ]
    response = await _query(
        covered_env,
        rows=rows,
        measure="SalesRtgPerSum",
        profile_year=CURRENT_YEAR,
        chart_ids=[covered_env.chart("G11")],
    )
    chart = _chart(response, covered_env, "G11")
    assert chart.status == DashboardQueryRowStatus.EMPTY
    assert chart.profile_scatter is not None
    assert chart.profile_scatter.points == []
    coverage = chart.metric_coverage
    assert coverage is not None
    assert coverage.measured_facts == 0
    assert coverage.ratio_observed_weeks == 0
    assert coverage.measures["SalesRtgPerSum"].observed == 0
    assert coverage.measures["SalesRtgPerSum"].available is False
    assert coverage.unavailable_reason == DashboardQueryValueReason.NO_DATA
    assert chart.profile_scatter.y_center.value is None
    assert chart.profile_scatter.y_center.reason == DashboardQueryValueReason.NO_DATA


async def test_aggregate_with_mixed_source_facts_sums_observed_counts(
    covered_env: _Covered,
):
    """A partly observed aggregate reports its stored observed count, not its population.

    One stored row for brand A stands for three eligible source facts
    (``eligible_facts == 3``) but only two of them observed ``RtgPerSum``
    (``measures["RtgPerSum"].observed == 2``). The chart's measure count must be
    the summed observed count (2), never the aggregate's whole fact population,
    while the scope census stays 3.
    """
    row = fx.observed_row(
        fx.with_ratings(fx.CURRENT_ROWS[0], (150.0, 50.0, 300.0, 90.0))
    )
    row["metrics"][COVERAGE_KEY]["eligible_facts"] = 3
    row["metrics"][COVERAGE_KEY]["measures"]["RtgPerSum"]["observed"] = 2
    response = await _query(
        covered_env,
        rows=[row],
        profile_year=CURRENT_YEAR,
        chart_ids=[covered_env.chart("G11")],
    )
    chart = _chart(response, covered_env, "G11")
    assert chart.profile_scatter is not None
    points = {point.group.id: point for point in chart.profile_scatter.points}
    assert set(points) == {"brand:A"}
    coverage = chart.metric_coverage
    assert coverage is not None
    # The census is the eligible-fact population, three; the measure's own
    # observed count is the two facts that carried it, never the whole aggregate.
    assert coverage.observed_facts == 3
    assert coverage.measures["RtgPerSum"].observed == 2
    assert coverage.measured_facts == 3


async def test_scatter_budget_bounds_drawable_points_not_the_population(
    covered_env: _Covered,
):
    """The G11 row budget counts drawable rated entities, never unrated ones.

    Three real entities exist, but only two can be drawn: A is rated, B's only
    week never carried the selected rating, and C is rated. With a budget of one
    the two drawable points exceed it, so the chart is refused with its own
    drawable count (2), never the whole real-entity population (3); no partial
    payload is served and the unrated market member is a centre input, not a row.
    """
    c_row = replace(fx.CURRENT_ROWS[0], brand="C")
    rows = [
        fx.observed_row(fx.CURRENT_ROWS[0]),
        fx.observed_row(fx.CURRENT_ROWS[2], covered=("StandRtgPerSum",)),
        fx.observed_row(c_row),
    ]
    await fx.seed_observed(covered_env.maker, covered_env.result, rows)
    covered_env.service.max_rows_per_graph = covered_env.service.max_rows_total = 1
    request = fx.scoped_request(
        audience=fx.AUDIENCE,
        entity_scope=fx.entity_scope(entities=["A", "B", "C"]),
        profile_year=CURRENT_YEAR,
        chart_ids=[covered_env.chart("G11")],
    )
    response = await covered_env.service.query(covered_env.result.dashboard_id, request)
    chart = _chart(response, covered_env, "G11")
    assert chart.status == DashboardQueryRowStatus.OUTPUT_LIMIT
    # The bind counts the two drawable points, never the three-entity population.
    assert chart.true_row_count == 2
    assert chart.returned_row_count == 0
    assert chart.profile_scatter is None
    # The refusal states the limit that refused it and still carries the
    # coverage diagnostics, like every other family's refusal.
    assert chart.output_limit == 1
    coverage = chart.metric_coverage
    assert coverage is not None
    # Nothing was emitted, so no fact behind a point was measured; the scoped
    # population and observation counts stay stated.
    assert coverage.measured_facts == 0
    assert coverage.measures["RtgPerSum"].observed == 2
    assert coverage.observed_facts == 3


async def test_legacy_store_scatter_keeps_points_and_centres(covered_env: _Covered):
    """A store without the reserved object keeps the legacy scatter payload.

    The legacy bases are the repository's pre-coverage fixture: every week is a
    real value, so each entity keeps a point and the centres average the whole
    market exactly as before, with no ``metric_coverage`` key at all.
    """
    await fx.seed_bases(covered_env.maker, covered_env.result)
    request = fx.scoped_request(
        audience=fx.AUDIENCE,
        entity_scope=fx.entity_scope(entities=["A", "B"]),
        profile_year=CURRENT_YEAR,
        chart_ids=[covered_env.chart("G11")],
    )
    response = await covered_env.service.query(covered_env.result.dashboard_id, request)
    (chart,) = [
        c
        for c in response.model_dump(mode="json")["charts"]
        if c["chart_id"] == covered_env.chart("G11")
    ]
    assert "metric_coverage" not in chart
    scatter = chart["profile_scatter"]
    points = {
        (point["group"]["id"], point["total_rating"], point["observed_weeks"])
        for point in scatter["points"]
    }
    # A: 100 + 150 = 250 over two weeks; B: 250 over one week.
    assert points == {("brand:A", 250.0, 2), ("brand:B", 250.0, 1)}
    assert scatter["x_center"] == {"value": 1.5, "reason": None}
    assert scatter["y_center"]["value"] == pytest.approx(500 / 3)
    assert scatter["y_center"]["reason"] is None


# --- The scatter pair describes one selected scope ---------------------------


async def test_scatter_coverage_pair_is_scoped_to_the_selection(covered_env: _Covered):
    """Under a selection, numerator and denominator describe the same scope.

    A holds four source facts in total (two stored rows, ``eligible_facts`` 2 and
    2) of which three observed ``RtgPerSum``; B adds two facts that the request
    excludes. Selecting A alone must pair A's two observations with A's four
    facts, so the coverage sentence reads ``2 of 4`` — never B's facts and never
    the whole window's six. A is the only plotted entity, so ``measured_facts``
    is the source-fact population behind that one emitted point.
    """
    rows = [
        fx.observed_row(fx.CURRENT_ROWS[0]),
        fx.observed_row(fx.CURRENT_ROWS[1]),
        fx.observed_row(fx.CURRENT_ROWS[2]),
    ]
    await fx.seed_observed(covered_env.maker, covered_env.result, rows)
    request = fx.scoped_request(
        audience=fx.AUDIENCE,
        entity_scope=fx.entity_scope(entities=["A"]),
        profile_year=CURRENT_YEAR,
        chart_ids=[covered_env.chart("G11")],
    )
    response = await covered_env.service.query(covered_env.result.dashboard_id, request)
    chart = _chart(response, covered_env, "G11")
    coverage = chart.metric_coverage
    assert coverage is not None
    # A is the selection: two rows, every one of them observed RtgPerSum.
    assert coverage.observed_facts == 2
    assert coverage.applicable_facts == 2
    assert coverage.measures["RtgPerSum"].observed == 2
    assert coverage.measured_facts == 2
    assert chart.true_row_count == 1
    assert [point.group.id for point in chart.profile_scatter.points] == ["brand:A"]


async def test_scatter_selection_pair_excludes_an_unselected_entity(
    covered_env: _Covered,
):
    """An unselected entity's facts never reach the denominator.

    A is fully rated and B is not selected at all, so the pair is A's two
    observed facts of A's two facts; the sentence reads ``2 of 2``, not ``2 of 4``.
    """
    rows = [
        fx.observed_row(fx.CURRENT_ROWS[0]),
        fx.observed_row(fx.CURRENT_ROWS[1]),
        fx.observed_row(fx.CURRENT_ROWS[2]),
    ]
    await fx.seed_observed(covered_env.maker, covered_env.result, rows)
    request = fx.scoped_request(
        audience=fx.AUDIENCE,
        entity_scope=fx.entity_scope(entities=["A"]),
        profile_year=CURRENT_YEAR,
        chart_ids=[covered_env.chart("G11")],
    )
    response = await covered_env.service.query(covered_env.result.dashboard_id, request)
    serialized = next(
        chart
        for chart in response.model_dump(mode="json")["charts"]
        if chart["chart_id"] == covered_env.chart("G11")
    )
    coverage = serialized["metric_coverage"]
    assert coverage["observed_facts"] == 2
    assert coverage["applicable_facts"] == 2
    assert coverage["measures"]["RtgPerSum"]["observed"] == 2
    assert coverage["measured_facts"] == 2


async def test_scatter_unselected_query_pairs_the_scope_population(
    covered_env: _Covered,
):
    """Without a selection the pair is the chart scope's own population.

    A (two facts, one of them unobserved) and B (one fact, observed) are both in
    scope, so the denominator is three and the numerator two — the same numbers
    the other chart types report for this scope.
    """
    rows = [
        fx.observed_row(fx.CURRENT_ROWS[0]),
        fx.observed_row(fx.CURRENT_ROWS[1], covered=("StandRtgPerSum",)),
        fx.observed_row(fx.CURRENT_ROWS[2]),
    ]
    await fx.seed_observed(covered_env.maker, covered_env.result, rows)
    request = fx.scoped_request(
        audience=fx.AUDIENCE,
        entity_scope=fx.entity_scope(),
        profile_year=CURRENT_YEAR,
        chart_ids=[covered_env.chart("G11")],
    )
    response = await covered_env.service.query(covered_env.result.dashboard_id, request)
    coverage = _chart(response, covered_env, "G11").metric_coverage
    assert coverage is not None
    assert coverage.observed_facts == 3
    assert coverage.applicable_facts == 3
    assert coverage.measures["RtgPerSum"].observed == 2
    assert coverage.measured_facts == 3


async def test_scatter_unrated_entity_stays_in_the_denominator(covered_env: _Covered):
    """An unrated entity in the selection is counted as a fact and not plotted.

    The selection is A, B and C, all airing in the profile year. A and B carry the
    selected rating; C's single fact never does, so C is a selected entity that
    contributes no point. C must still count in the denominator, so the pair is
    ``3 of 4`` with two plotted entities: the chart reports the missing
    observation instead of pretending C was never in scope. (Selecting only A and
    B would pool B into the OTHERS display key and the window census would never
    see C, so C must be a selected entity too.)
    """
    c_row = replace(fx.CURRENT_ROWS[2], day=date(2026, 2, 2), brand="C")
    rows = [
        fx.observed_row(fx.CURRENT_ROWS[0]),
        fx.observed_row(fx.CURRENT_ROWS[1]),
        fx.observed_row(fx.CURRENT_ROWS[2]),
        fx.observed_row(c_row, covered=("StandRtgPerSum",)),
    ]
    await fx.seed_observed(covered_env.maker, covered_env.result, rows)
    request = fx.scoped_request(
        audience=fx.AUDIENCE,
        entity_scope=fx.entity_scope(entities=["A", "B", "C"]),
        profile_year=CURRENT_YEAR,
        chart_ids=[covered_env.chart("G11")],
    )
    response = await covered_env.service.query(covered_env.result.dashboard_id, request)
    chart = _chart(response, covered_env, "G11")
    coverage = chart.metric_coverage
    assert coverage is not None
    # A (2 facts), B (1 fact, observed) and C (1 fact, never rated this year).
    assert coverage.observed_facts == 4
    assert coverage.applicable_facts == 4
    assert coverage.measures["RtgPerSum"].observed == 3
    # The emitted points are A and B, but ``measured_facts`` states their source
    # facts (A's two and B's one), not the drawable point count, and C's fact
    # stays in the denominator without being plotted.
    assert coverage.measured_facts == 3
    plotted = {point.group.id for point in chart.profile_scatter.points}
    assert plotted == {"brand:A", "brand:B"}
    assert coverage.measured_facts != len(plotted)


async def test_scatter_truncation_keeps_the_scoped_population(covered_env: _Covered):
    """A refused scatter still states its selected scope's population.

    Three entities are selected and rated, so three points exceed a budget of
    one. The chart refuses with no payload, and its coverage still pairs the
    selection's observations with the selection's facts (three of three), not
    with any unselected window total.
    """
    rows = [
        fx.observed_row(fx.CURRENT_ROWS[0]),
        fx.observed_row(
            fx.with_ratings(fx.CURRENT_ROWS[1], (150.0, 150.0, 200.0, 140.0))
        ),
        fx.observed_row(replace(fx.CURRENT_ROWS[0], brand="C")),
    ]
    await fx.seed_observed(covered_env.maker, covered_env.result, rows)
    covered_env.service.max_rows_per_graph = covered_env.service.max_rows_total = 1
    request = fx.scoped_request(
        audience=fx.AUDIENCE,
        entity_scope=fx.entity_scope(entities=["A", "B", "C"]),
        profile_year=CURRENT_YEAR,
        chart_ids=[covered_env.chart("G11")],
    )
    response = await covered_env.service.query(covered_env.result.dashboard_id, request)
    chart = _chart(response, covered_env, "G11")
    assert chart.status == DashboardQueryRowStatus.OUTPUT_LIMIT
    assert chart.profile_scatter is None
    coverage = chart.metric_coverage
    assert coverage is not None
    assert coverage.observed_facts == 3
    assert coverage.applicable_facts == 3
    assert coverage.measures["RtgPerSum"].observed == 3
    # No point is emitted, so no source fact was read for an emitted point.
    assert coverage.measured_facts == 0


# --- Serialized shape -------------------------------------------------------


async def test_serialized_chart_carries_metric_coverage_keys(covered_env: _Covered):
    """The wire object is present with the exact per-measure key vocabulary."""
    rows = [fx.observed_row(current) for current in fx.CURRENT_ROWS]
    request = fx.scoped_request(
        audience=fx.AUDIENCE,
        entity_scope=fx.entity_scope(entities=["A", "B"]),
        chart_ids=[covered_env.chart("G01")],
    )
    await fx.seed_observed(covered_env.maker, covered_env.result, rows)
    response = await covered_env.service.query(covered_env.result.dashboard_id, request)
    (chart,) = response.model_dump(mode="json")["charts"]
    coverage = chart["metric_coverage"]
    assert coverage == {
        "strict": True,
        "observed_facts": 3,
        "applicable_facts": 3,
        "measured_facts": 3,
        "missing_dimension_facts": 0,
        "ratio_observed_weeks": None,
        "measures": {"RtgPerSum": {"observed": 3, "available": True}},
        "unavailable_reason": None,
    }


async def test_legacy_rows_outside_the_window_do_not_cover_it(covered_env: _Covered):
    """A window holding only legacy rows is not covered, even beside covered ones.

    The store holds covered 2026 rows and legacy 2025 rows. The 2025 window reads
    only the legacy rows, so the chart has no observation evidence and keeps the
    legacy payload: the covered rows outside the window cannot vouch for it.
    """
    rows = [fx.observed_row(current) for current in fx.CURRENT_ROWS]
    await fx.seed_observed(covered_env.maker, covered_env.result, rows)
    await fx.seed_observed(
        covered_env.maker,
        covered_env.result,
        [fx.stored_row(prior) for prior in fx.PRIOR_ROWS],
    )
    request = fx.scoped_request(
        audience=fx.AUDIENCE,
        entity_scope=fx.entity_scope(entities=["A", "B"]),
        date_interval={"start": "2025-01-01", "end": "2025-12-31"},
        chart_ids=[covered_env.chart("G01")],
    )
    response = await covered_env.service.query(covered_env.result.dashboard_id, request)
    (chart,) = response.model_dump(mode="json")["charts"]
    assert "metric_coverage" not in chart


async def test_empty_window_over_a_covered_store_reports_covered(covered_env: _Covered):
    """A covered store reports the chart from its coverage prefix.

    The store's 2026 profile rows all carry coverage, while the 2030 window reads
    none of them. ``observed_facts`` is the population that window read, which
    is zero, so this is exactly the ``NO_DATA`` state the reason describes: the
    chart is covered (``strict``) and its measure was never observed.
    """
    rows = [fx.observed_row(current) for current in fx.CURRENT_ROWS]
    response = await _query(
        covered_env,
        rows=rows,
        date_interval={
            "start": "2030-01-01",
            "end": "2030-12-31",
        },
        chart_ids=[covered_env.chart("G01")],
    )
    chart = _chart(response, covered_env, "G01")
    assert chart.status == DashboardQueryRowStatus.EMPTY
    coverage = chart.metric_coverage
    assert coverage is not None
    assert coverage.strict is True
    assert coverage.observed_facts == 0
    assert coverage.measures["RtgPerSum"].observed == 0
    assert coverage.measures["RtgPerSum"].available is False
    assert coverage.unavailable_reason == DashboardQueryValueReason.NO_DATA


async def test_empty_window_over_legacy_rows_is_not_covered(covered_env: _Covered):
    """A window whose only rows are legacy must never be reported as covered.

    The chart itself observes nothing, and the store's rows in the window carry
    no reserved object, so there is no observation evidence at all: the payload
    keeps the legacy shape and omits ``metric_coverage`` entirely. A scope with
    no rows whatsoever is the other, explicit state: it is not legacy either.
    """
    await fx.seed_bases(covered_env.maker, covered_env.result)
    request = fx.scoped_request(
        audience=fx.AUDIENCE,
        entity_scope=fx.entity_scope(entities=["A", "B"]),
        date_interval={"start": "2030-01-01", "end": "2030-12-31"},
        chart_ids=[covered_env.chart("G01")],
    )
    response = await covered_env.service.query(covered_env.result.dashboard_id, request)
    (chart,) = response.model_dump(mode="json")["charts"]
    assert chart["status"] == "empty"
    assert "metric_coverage" not in chart


async def test_scope_with_no_rows_at_all_is_a_distinct_state(covered_env: _Covered):
    """A window with no stored row is neither evidence of coverage nor legacy.

    Nothing was read, so nothing can be claimed: the chart keeps the legacy
    payload (no ``metric_coverage``) rather than asserting a covered store from
    an empty census where ``0 == 0`` would otherwise look conclusive.
    """
    response = await _query(
        covered_env,
        date_interval={
            "start": "2030-01-01",
            "end": "2030-12-31",
        },
        chart_ids=[covered_env.chart("G01")],
    )
    (chart,) = response.model_dump(mode="json")["charts"]
    assert chart["status"] == "empty"
    assert "metric_coverage" not in chart


async def test_legacy_store_omits_metric_coverage_and_keeps_legacy_values(
    covered_env: _Covered,
):
    """A store without the reserved object keeps today's keys and numbers.

    The legacy bases are the repository's pre-coverage fixture, so the annual
    chart must reproduce the accepted literals: A totals 250 (100 + 150) and B
    250 for 2026, with 2025 kept beside them. A value-only bucket is legitimate
    legacy arithmetic and never promotes a chart into the null-aware contract,
    so the additive key must not appear at all.
    """
    await fx.seed_bases(covered_env.maker, covered_env.result)
    request = fx.scoped_request(
        audience=fx.AUDIENCE,
        entity_scope=fx.entity_scope(entities=["A", "B"]),
        chart_ids=[covered_env.chart("G01"), covered_env.chart("G02")],
    )
    response = await covered_env.service.query(covered_env.result.dashboard_id, request)
    payload = response.model_dump(mode="json")
    for chart in payload["charts"]:
        assert "metric_coverage" not in chart
    annual = next(
        c for c in payload["charts"] if c["chart_id"] == covered_env.chart("G01")
    )
    values = {
        (row["key"]["year"], row["key"]["group"]): row["values"]["value"]["value"]
        for row in annual["rows"]
    }
    assert values == {
        (2025, "brand:A"): 40.0,
        (2025, "brand:B"): 60.0,
        (CURRENT_YEAR, "brand:A"): 250.0,
        (CURRENT_YEAR, "brand:B"): 250.0,
    }
    assert annual["status"] == "complete"
    share = next(
        c for c in payload["charts"] if c["chart_id"] == covered_env.chart("G02")
    )
    shares = {
        (row["key"]["year"], row["key"]["group"]): row["values"]["share"]["value"]
        for row in share["rows"]
    }
    # The observed 2025 total is 100 (A 40 + B 60) and 2026 is 500 (250 + 250),
    # so A holds 0.4 of 2025 and 0.5 of 2026.
    assert shares[(2025, "brand:A")] == pytest.approx(0.4)
    assert shares[(2025, "brand:B")] == pytest.approx(0.6)
    assert shares[(CURRENT_YEAR, "brand:A")] == pytest.approx(0.5)


def test_query_request_still_validates_without_coverage(covered_env: _Covered):
    """The request contract is untouched: a plain chart query stays valid."""
    DashboardPackageQueryRequest.model_validate({
        "audience": fx.AUDIENCE,
        "entity_scope": fx.entity_scope(),
    })


# --- The legacy weekly-weight scatter (``current_iso_ytd``) ------------------
#
# The packaged resource replaces the legacy ISO-YTD weekly scatter with the
# observed-week profile scatter, so ``_scatter_chart`` is unreachable through a
# marked V2 request. Its chart definition still exists in the frozen V1 resource
# and ``_scatter_chart`` reads only the definition's period, so a direct call
# over a covered store exercises the exact production reduction whose numerator
# and denominator task 133 changes.

_FROZEN_V1_RESOURCE = Path(__file__).parent / "fixtures" / "theiss_frozen_v1"

_LEGACY_SCATTER = next(
    chart
    for chart in frozen_v1_definition(_FROZEN_V1_RESOURCE).charts
    if chart.period == PackagePeriodPolicy.CURRENT_ISO_YTD
)


async def _legacy_scatter_chart(
    env: _Covered,
    payload: list[dict[str, Any]],
    *,
    measure: str = "RtgPerSum",
    display_brands: tuple[str, ...] = ("A",),
) -> Any:
    """Seed stored rows, then run the legacy weekly scatter's real reduction."""
    await fx.seed_observed(env.maker, env.result, payload)
    graph_id = env.result.binding.runtime_ids.graphs[env.chart("G11")]
    scope_base = RowScope(
        audience=fx.AUDIENCE,
        measure=measure,
        display_brands=display_brands,
    )
    async with env.maker() as db:
        chart, _ = await env.service._scatter_chart(
            _LEGACY_SCATTER,
            graph_id,
            env.result.dashboard_id,
            scope_base,
            measure,
            0.0,
            REFERENCE_DATE,
            1000,
            db,
        )
    return chart


def test_weekly_scatter_coverage_reports_source_facts_not_weeks():
    """The numerator is the passed source-fact count; rated weeks stay separate."""
    census = _ScopeCensus(facts=10, covered_facts=10, store_covered=True)
    coverage = _weekly_scatter_coverage(
        "RtgPerSum",
        [("brand", "A", 1, 1), ("brand", "B", 1, 0)],
        census,
        4,
    )
    assert coverage is not None
    assert coverage.observed_facts == 10
    assert coverage.applicable_facts == 10
    assert coverage.measured_facts == 10
    assert coverage.measures["RtgPerSum"].observed == 4
    assert coverage.measures["RtgPerSum"].available is True
    # The counts entries only carry (observed weeks, rated weeks): one rated week,
    # reported beside the four source facts the numerator states.
    assert coverage.ratio_observed_weeks == 1


def test_weekly_scatter_coverage_does_not_count_week_buckets():
    """One group-window bucket holding several facts still counts every fact."""
    census = _ScopeCensus(facts=4, covered_facts=4, store_covered=True)
    coverage = _weekly_scatter_coverage("RtgPerSum", [("brand", "A", 1, 1)], census, 4)
    assert coverage is not None
    assert coverage.measures["RtgPerSum"].observed == 4


def test_weekly_scatter_coverage_zero_observation_is_unavailable():
    """No observed rating is unavailable with NO_DATA while the population stays."""
    census = _ScopeCensus(facts=3, covered_facts=3, store_covered=True)
    coverage = _weekly_scatter_coverage("RtgPerSum", [("brand", "A", 1, 0)], census, 0)
    assert coverage is not None
    assert coverage.observed_facts == 3
    assert coverage.measures["RtgPerSum"].observed == 0
    assert coverage.measures["RtgPerSum"].available is False
    assert coverage.unavailable_reason == DashboardQueryValueReason.NO_DATA
    assert coverage.ratio_observed_weeks == 0


def test_weekly_scatter_coverage_legacy_store_is_absent():
    """A legacy store keeps the exact legacy payload: no coverage object."""
    census = _ScopeCensus(facts=0, covered_facts=0, store_covered=False)
    assert _weekly_scatter_coverage("RtgPerSum", [], census, 0) is None


async def test_legacy_scatter_counts_source_facts_across_both_windows(
    covered_env: _Covered,
):
    """Both current and prior windows contribute their stored source facts once.

    A on 2026-01-05 and 2026-01-06 (one ISO week, one group) plus B on 2026-01-12
    are the current window's three facts; A and B on 2025-01-06 are the prior
    window's two. A on 2024-06-03 falls outside both windows and must not be
    counted, so the population is five and every fact observed the rating.
    """
    payload = [
        fx.observed_row(fx.CURRENT_ROWS[0]),
        fx.observed_row(replace(fx.CURRENT_ROWS[0], day=date(2026, 1, 6))),
        fx.observed_row(fx.CURRENT_ROWS[2]),
        fx.observed_row(fx.PRIOR_ROWS[0]),
        fx.observed_row(fx.PRIOR_ROWS[1]),
        fx.observed_row(replace(fx.CURRENT_ROWS[0], day=date(2024, 6, 3))),
    ]
    chart = await _legacy_scatter_chart(covered_env, payload)
    assert chart.status == DashboardQueryRowStatus.COMPLETE
    coverage = chart.metric_coverage
    assert coverage is not None
    assert coverage.observed_facts == 5
    assert coverage.applicable_facts == 5
    assert coverage.measures["RtgPerSum"].observed == 5
    assert coverage.measures["RtgPerSum"].available is True
    # One rated week per (group, window): A and Others in each window.
    assert coverage.ratio_observed_weeks == 4


async def test_legacy_scatter_pools_selected_entities_with_others(
    covered_env: _Covered,
):
    """A non-displayed brand folding to Others still counts once in the window."""
    payload = [fx.observed_row(fx.CURRENT_ROWS[0]), fx.observed_row(fx.CURRENT_ROWS[2])]
    chart = await _legacy_scatter_chart(covered_env, payload, display_brands=("A",))
    coverage = chart.metric_coverage
    assert coverage is not None
    assert coverage.observed_facts == 2
    assert coverage.measures["RtgPerSum"].observed == 2
    assert {point.group.id for point in chart.scatter_points} == {"brand:A", "others"}


async def test_legacy_scatter_zero_is_an_observed_fact(covered_env: _Covered):
    """A stored zero is one observed source fact, never a missing one."""
    payload = [
        fx.observed_row(fx.with_ratings(fx.CURRENT_ROWS[0], (0.0, 50.0, 300.0, 90.0)))
    ]
    chart = await _legacy_scatter_chart(covered_env, payload)
    coverage = chart.metric_coverage
    assert coverage is not None
    assert coverage.observed_facts == 1
    assert coverage.measures["RtgPerSum"].observed == 1
    assert coverage.measures["RtgPerSum"].available is True


async def test_legacy_scatter_unavailable_observation_only_sizes_the_window(
    covered_env: _Covered,
):
    """A fact missing the measure adds to the denominator and not the numerator."""
    payload = [
        fx.observed_row(fx.CURRENT_ROWS[0]),
        fx.observed_row(fx.CURRENT_ROWS[2], covered=("StandRtgPerSum",)),
    ]
    chart = await _legacy_scatter_chart(covered_env, payload)
    coverage = chart.metric_coverage
    assert coverage is not None
    assert coverage.observed_facts == 2
    assert coverage.measures["RtgPerSum"].observed == 1
    assert coverage.observed_facts > coverage.measures["RtgPerSum"].observed


async def test_legacy_scatter_legacy_store_omits_coverage(covered_env: _Covered):
    """A pre-coverage store keeps the exact legacy payload with no coverage."""
    payload = [fx.stored_row(fx.CURRENT_ROWS[0]), fx.stored_row(fx.CURRENT_ROWS[2])]
    chart = await _legacy_scatter_chart(covered_env, payload)
    assert chart.metric_coverage is None


async def test_legacy_scatter_sums_every_fact_in_one_week_and_group(
    covered_env: _Covered,
):
    """Several source facts in one (week, group) bucket are counted once each.

    Three A facts air in one ISO week (2026-01-05 and 2026-01-06) and therefore
    share a single weekly bucket, which the chart renders as one point. The
    coverage numerator and denominator must still state three source facts, and
    the one fact that never carried ``RtgPerSum`` must lower the numerator to
    two: a bucket count would report ``1 of 1``.
    """
    payload = [
        fx.observed_row(fx.CURRENT_ROWS[0]),
        fx.observed_row(replace(fx.CURRENT_ROWS[0], day=date(2026, 1, 6))),
        # A distinct duration keeps a distinct stored row in the same week/group.
        fx.observed_row(
            replace(fx.CURRENT_ROWS[0], duration=30.0, position="30"),
            covered=("StandRtgPerSum",),
        ),
    ]
    chart = await _legacy_scatter_chart(covered_env, payload)
    coverage = chart.metric_coverage
    assert coverage is not None
    assert coverage.observed_facts == 3
    assert coverage.applicable_facts == 3
    assert coverage.measures["RtgPerSum"].observed == 2
    # One (group, window) bucket is one plotted point, in weeks, not facts.
    assert coverage.ratio_observed_weeks == 1


# --- The refusal payload, and where coverage rides on it ---------------------
#
# A refused chart states the limit that refused it and serves no payload. Every
# reachable family now attaches `metric_coverage` on a refusal by running its
# census *on the refusal path only* (task 365 B5): the capacity changes made that
# census cheap enough to fit `managed_query_timeout_seconds`, so a truthful
# `output_limit` still carries the population and observation counters. The
# success path is unchanged — the census still runs once, after the bounded fetch.

#: Every chart family the packaged resource reaches that has a refusal branch.
_REFUSAL_FAMILIES = ("G01", "G02", "G03", "G04", "G07", "G11")

#: Families whose refused row count is drawn from the entity scatter, which emits
#: no point and therefore states `measured_facts == 0` on refusal. Every other
#: family states the census population it could not render.
_ZERO_MEASURED_ON_REFUSAL = frozenset({"G11"})


async def _one_chart(env: _Covered, code: str, *, budget: int) -> Any:
    """Query exactly one chart at one per-chart budget."""
    env.service.max_rows_per_graph = env.service.max_rows_total = budget
    request = fx.scoped_request(
        audience=fx.AUDIENCE,
        entity_scope=fx.entity_scope(entities=["A", "B"]),
        profile_year=CURRENT_YEAR,
        chart_ids=[env.chart(code)],
    )
    response = await env.service.query(env.result.dashboard_id, request)
    return _chart(response, env, code)


async def test_refusal_states_the_limit_and_coverage_follows_the_census(
    covered_env: _Covered,
):
    """Every refusal is exact about the limit and states its census coverage.

    One covered scenario, one budget of one row: each of the six reachable
    families (annual totals, annual shares, comparable YTD, weekly, profile and
    the entity scatter) is refused with its exact grouped-row count and the
    applied limit. Every refusal now carries the census it ran on the refusal
    path; only the entity scatter, which emits no point, states zero measured
    facts.
    """
    await fx.seed_observed(
        covered_env.maker,
        covered_env.result,
        [fx.observed_row(row) for row in fx.CURRENT_ROWS + fx.PRIOR_ROWS],
    )
    for code in _REFUSAL_FAMILIES:
        chart = await _one_chart(covered_env, code, budget=1)
        assert chart.status == DashboardQueryRowStatus.OUTPUT_LIMIT, code
        assert chart.returned_row_count == 0, code
        assert chart.true_row_count > 1, code
        # No new count and no new limit: the service already computed this budget
        # to decide the refusal, so the payload states that same value.
        assert chart.output_limit == 1, code
        coverage = chart.metric_coverage
        assert coverage is not None, code
        assert coverage.measures["RtgPerSum"].observed > 0, code
        assert coverage.applicable_facts + coverage.missing_dimension_facts == (
            coverage.observed_facts
        ), code
        if code in _ZERO_MEASURED_ON_REFUSAL:
            # The entity scatter emits no point when it refuses.
            assert coverage.measured_facts == 0, code
        else:
            # A bucket family states the census population it could not render.
            assert coverage.measured_facts == coverage.applicable_facts, code


async def test_refusal_states_the_same_coverage_as_the_complete_chart(
    covered_env: _Covered,
):
    """The G03 boundary is truthful on both sides of the row cap.

    The same scope is run twice: once inside the budget, once refused by one row.
    The comparable-YTD reduction computes its coverage before the count check, so
    the refused chart states exactly the same population, applicable facts,
    per-measure observations and measured facts as the complete chart one row
    below the cap — a reader cannot see different coverage numbers just because
    the volume crossed it.
    """
    await fx.seed_observed(
        covered_env.maker,
        covered_env.result,
        [fx.observed_row(row) for row in fx.CURRENT_ROWS + fx.PRIOR_ROWS],
    )
    complete = await _one_chart(covered_env, "G03", budget=2_000)
    assert complete.status == DashboardQueryRowStatus.COMPLETE
    refused = await _one_chart(covered_env, "G03", budget=complete.true_row_count - 1)
    assert refused.status == DashboardQueryRowStatus.OUTPUT_LIMIT
    assert refused.true_row_count == complete.true_row_count
    assert refused.output_limit == complete.true_row_count - 1

    served = complete.metric_coverage
    refused_coverage = refused.metric_coverage
    assert served is not None
    assert refused_coverage is not None
    assert refused_coverage == served
    assert served.measured_facts == served.applicable_facts > 0


@pytest.mark.parametrize("code", ["G02", "G07"])
async def test_refused_and_complete_charts_state_the_same_coverage_on_one_scope(
    covered_env: _Covered, code: str
):
    """A refusal states exactly the coverage the complete chart states, same scope.

    The annual-share (G02) and profile-share (G07) families attach coverage on the
    refusal path from their census; the complete chart derives it from the rendered
    buckets. Both count the same source facts, so the two objects must be equal —
    the oracle that stops a future change from attaching a plausible but wrong
    coverage object. The entity scatter is the documented exception
    (``measured_facts == 0``) and is covered by its own test.
    """
    await fx.seed_observed(
        covered_env.maker,
        covered_env.result,
        [fx.observed_row(row) for row in fx.CURRENT_ROWS + fx.PRIOR_ROWS],
    )
    complete = await _one_chart(covered_env, code, budget=2_000)
    assert complete.status == DashboardQueryRowStatus.COMPLETE, code
    refused = await _one_chart(covered_env, code, budget=complete.true_row_count - 1)
    assert refused.status == DashboardQueryRowStatus.OUTPUT_LIMIT, code
    assert refused.true_row_count == complete.true_row_count, code

    served = complete.metric_coverage
    refused_coverage = refused.metric_coverage
    assert served is not None, code
    assert refused_coverage is not None, code
    assert refused_coverage == served, code


# --- The coverage computation boundary (task 372) -----------------------------
#
# A response must say whether its coverage counters were computed. A chart read
# computes them exactly; an options-only read computes no chart and no
# full-relation aggregate and states `uncomputed`, which is not "zero dates
# observed".


async def test_options_only_read_declares_uncomputed_coverage(
    covered_env: _Covered,
):
    """An options-only read computes nothing and states it explicitly.

    The request asks for no chart, so it pays for no chart result and no
    full-relation coverage aggregate: the coverage statement is gone from the
    read while the period control still answers with its observed bounds. The
    response's only coverage statement is the discriminator - no counter in it
    is a measurement of this request, and none may be read as an observed zero.
    """
    rows = [fx.observed_row(row) for row in fx.CURRENT_ROWS + fx.PRIOR_ROWS]
    with fx.capture_query_reads(covered_env.maker) as reads:
        response = await _query(
            covered_env,
            rows=rows,
            chart_ids=[],
            options=[QueryOptionControl(control_id="period")],
        )
    payload = response.model_dump(mode="json")
    assert payload["coverage"]["coverage"] == "uncomputed"
    assert response.coverage.coverage is DashboardQueryCoverage.UNCOMPUTED
    assert response.coverage.observed_start is None
    assert response.coverage.observed_end is None
    assert response.charts == []
    # No full-relation aggregate ran; the option statements still did.
    assert not [read for read in reads if "count(DISTINCT" in read.sql]
    assert [read for read in reads if "max(" in read.sql]
    (period,) = response.options
    days = sorted({row.day for row in fx.CURRENT_ROWS + fx.PRIOR_ROWS})
    assert [value.value for value in period.values] == [
        days[0].isoformat(),
        days[-1].isoformat(),
    ]


async def test_chart_read_keeps_observed_only_with_exact_counters(
    covered_env: _Covered,
):
    """A chart read is unchanged: observed-only, with the exact counters.

    The computation boundary does not touch the chart path. Its counters are
    measurements of the rows the audience predicate reads, so they are derived
    here from the seeded days rather than restated: start, end, distinct-date
    count and the gap flag all follow from the input.
    """
    rows = [fx.observed_row(row) for row in fx.CURRENT_ROWS + fx.PRIOR_ROWS]
    response = await _query(
        covered_env,
        rows=rows,
        chart_ids=[covered_env.chart("G01")],
    )
    days = sorted({row.day for row in fx.CURRENT_ROWS + fx.PRIOR_ROWS})
    coverage = response.coverage
    assert coverage.coverage is DashboardQueryCoverage.OBSERVED_ONLY
    assert coverage.observed_start == days[0]
    assert coverage.observed_end == days[-1]
    assert coverage.observed_date_count == len(days)
    assert coverage.observed_gaps is True
    assert response.model_dump(mode="json")["coverage"] == {
        "coverage": "observed_only",
        "observed_start": days[0].isoformat(),
        "observed_end": days[-1].isoformat(),
        "observed_date_count": len(days),
        "observed_gaps": True,
    }


def test_no_payload_can_default_to_an_observed_zero():
    """An omitted discriminator is refused; an omitted block states uncomputed.

    The pre-task trap was a ``CoverageMetadata`` default of ``observed_only``
    with zeroed counters, so omitting the block published a false "zero dates
    observed". Construction now requires the discriminator, and the response's
    own default is ``uncomputed`` — the only path by which an uncomputed read
    could be read as a measured zero is closed at the type.
    """
    with pytest.raises(ValidationError):
        CoverageMetadata()
    assert (
        CoverageMetadata(coverage=DashboardQueryCoverage.UNCOMPUTED).coverage
        is DashboardQueryCoverage.UNCOMPUTED
    )
    default = DashboardPackageQueryResponse.model_fields["coverage"].default_factory
    assert default is not None
    assert default().coverage is DashboardQueryCoverage.UNCOMPUTED
