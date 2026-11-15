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

from dataclasses import dataclass
from datetime import date
from typing import Any

import pytest
from sqlalchemy import delete

from mkobi.db.models.aggregated_data import AggregatedData
from mkobi.db.models.dashboard import Dashboard
from mkobi.db.models.filters import Filter
from mkobi.db.models.layout import Layout
from mkobi.models.dashboard_package import DashboardPackageApplyResult
from mkobi.models.dashboard_query import (
    DashboardPackageQueryRequest,
    DashboardPackageQueryResponse,
)
from mkobi.models.enums import DashboardQueryRowStatus, DashboardQueryValueReason
from tests.dashboard_packages import query_fixtures as fx
from tests.dashboard_packages.query_fixtures import FrozenClock
from tests.dashboard_packages.test_package_lifecycle import package_env as package_env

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
            await db.execute(delete(AggregatedData).where(
                AggregatedData.dashboard_id == result.dashboard_id))
            await db.execute(delete(Dashboard).where(Dashboard.id == result.dashboard_id))
            await db.execute(delete(Filter).where(
                Filter.name.startswith(f"pkg.{result.dashboard_id}.")))
            await db.execute(delete(Layout).where(
                Layout.name.startswith(f"pkg.{result.dashboard_id}.")))
            await db.commit()


async def _query(env: _Covered, *, rows: list[dict[str, Any]] | None = None,
                 **kwargs: Any) -> DashboardPackageQueryResponse:
    """Seed the scenario's coverage rows, then run the public managed query."""
    if rows is not None:
        await fx.seed_observed(env.maker, env.result, rows)
    request = fx.scoped_request(
        audience=fx.AUDIENCE, entity_scope=fx.entity_scope(entities=["A", "B"]), **kwargs,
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
    response = await _query(covered_env, rows=rows, chart_ids=[covered_env.chart("G01")])
    chart = _chart(response, covered_env, "G01")
    assert chart.status == DashboardQueryRowStatus.COMPLETE
    totals = {(row.key["year"], row.key["group"]): row.values["value"]
              for row in chart.rows}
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
    rows = [fx.observed_row(current, covered=("RtgPerSum", "StandRtgPerSum"))
            for current in fx.CURRENT_ROWS]
    response = await _query(covered_env, rows=rows, measure="SalesRtgPerSum",
                            chart_ids=[covered_env.chart("G01")])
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

async def test_incomplete_bucket_sums_observed_and_reports_coverage(covered_env: _Covered):
    """A mixed bucket keeps the observed sum and states how many facts it covers."""
    rows = [
        fx.observed_row(fx.CURRENT_ROWS[0]),
        fx.observed_row(fx.CURRENT_ROWS[1], covered=("StandRtgPerSum",)),
        fx.observed_row(fx.CURRENT_ROWS[2]),
    ]
    response = await _query(covered_env, rows=rows, chart_ids=[covered_env.chart("G01")])
    chart = _chart(response, covered_env, "G01")
    values = {(row.key["year"], row.key["group"]): row.values["value"].value
              for row in chart.rows}
    # A observed RtgPerSum on one of its two facts -> 100, not a partial guess.
    assert values[(CURRENT_YEAR, "brand:A")] == 100.0
    assert values[(CURRENT_YEAR, "brand:B")] == 250.0
    coverage = chart.metric_coverage
    assert coverage is not None
    # Two buckets were read: A (one of its two facts observed) and the pooled
    # OTHERS group with B's fact, whose observed RtgPerSum is exactly 0.
    assert (coverage.observed_facts, coverage.measures["RtgPerSum"].observed) == (2, 2)


# --- Jointly observed duration ratio ----------------------------------------

async def test_jointly_observed_pair_drives_the_average(covered_env: _Covered):
    """The duration average reads only facts that observed both family members."""
    # A's first fact observes only the raw ordinary measure: it must not enter
    # the ratio, although it stays in the profile segment sum.
    rows = [
        fx.observed_row(fx.CURRENT_ROWS[0], covered=("RtgPerSum",)),
        fx.observed_row(fx.CURRENT_ROWS[1]),
        fx.observed_row(fx.CURRENT_ROWS[2]),
    ]
    response = await _query(covered_env, rows=rows, profile_year=CURRENT_YEAR,
                            chart_ids=[covered_env.chart("G05")])
    chart = _chart(response, covered_env, "G05")
    averages = {annotation.key: annotation.value for annotation in chart.annotations}
    # The paired family of A is the second fact alone: 20 * 150 / 150 = 20.
    assert averages["brand:A"].value == pytest.approx(20.0)
    assert averages["brand:A"].reason is None
    # B observed both: 20 * 0 / 250 = 0, a real value, not unavailable.
    assert averages["brand:B"].value == pytest.approx(0.0)
    assert averages["brand:B"].reason is None


async def test_zero_denominator_average_stays_unavailable(covered_env: _Covered):
    """The unchanged zero-denominator rule survives a fully observed zero raw sum."""
    source = fx.with_ratings(fx.CURRENT_ROWS[2], (0.0, 0.0, 0.0, 0.0))
    rows = [fx.observed_row(fx.CURRENT_ROWS[1]), fx.observed_row(source)]
    response = await _query(covered_env, rows=rows, profile_year=CURRENT_YEAR,
                            chart_ids=[covered_env.chart("G05")])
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
        covered_env, rows=rows, profile_year=CURRENT_YEAR,
        chart_ids=[covered_env.chart("G01"), covered_env.chart("G05")],
    )
    annual = _chart(response, covered_env, "G01")
    totals = {(row.key["year"], row.key["group"]): row.values["value"].value
              for row in annual.rows}
    assert totals[(CURRENT_YEAR, "brand:B")] == 250.0

    profile = _chart(response, covered_env, "G05")
    segments = {(row.key["group"], row.key["segment"]) for row in profile.rows}
    assert ("brand:B", "0") not in segments
    assert {(group, segment) for group, segment in segments if group == "brand:A"} == {
        ("brand:A", "10"), ("brand:A", "20"),
    }
    coverage = profile.metric_coverage
    assert coverage is not None
    # The profile renders one row per group, so its observation is the chart's
    # own dimension: A's two durations were read, and B's fact, whose duration
    # is missing, is reported instead of being a zero segment.
    assert coverage.observed_facts == 2
    assert coverage.missing_dimension_facts == 1
    assert coverage.measures["RtgPerSum"].observed == 2


# --- Observed zero week versus an all-missing week --------------------------

async def test_observed_zero_week_and_missing_week_are_distinguished(covered_env: _Covered):
    """A zero-rating week is an observation; a week missing the rating is not.

    A has two observed weeks: ISO 2026-02 rated 0 and ISO 2026-03 rated 150. B
    has one observed week (ISO 2026-03) whose ``RtgPerSum`` is missing. The
    2026 YTD scatter reports two observed weeks for A against three observed
    facts overall, so the week count and the rating count differ by exactly the
    week the rating is missing from.
    """
    first = fx.with_ratings(fx.CURRENT_ROWS[0], (0.0, 50.0, 300.0, 90.0))
    rows = [
        fx.observed_row(first),
        fx.observed_row(fx.CURRENT_ROWS[1]),
        fx.observed_row(fx.CURRENT_ROWS[2], covered=("StandRtgPerSum",)),
    ]
    response = await _query(covered_env, rows=rows, profile_year=CURRENT_YEAR,
                            chart_ids=[covered_env.chart("G11")])
    chart = _chart(response, covered_env, "G11")
    assert chart.profile_scatter is not None
    points = {point.group.id: point for point in chart.profile_scatter.points}
    assert set(points) == {"brand:A", "brand:B"}
    assert (points["brand:A"].total_rating, points["brand:A"].observed_weeks) == (150.0, 2)
    assert (points["brand:B"].total_rating, points["brand:B"].observed_weeks) == (0.0, 1)
    # A's zero week is observed and carries an observed rating: its average uses
    # every week the rating was supplied for, so 150 / 2.
    assert points["brand:A"].aww == pytest.approx(75.0)
    coverage = chart.metric_coverage
    assert coverage is not None
    # Week counts are facts here: A and B each have one observed week in this
    # year, so three facts were read, two of which carried RtgPerSum (A's zero
    # week and A's 150 week).
    assert coverage.observed_facts == 3
    assert coverage.ratio_observed_weeks == 2
    assert coverage.measures["RtgPerSum"].observed == 2
    assert coverage.unavailable_reason is None


# --- Serialized shape -------------------------------------------------------

async def test_serialized_chart_carries_metric_coverage_keys(covered_env: _Covered):
    """The wire object is present with the exact per-measure key vocabulary."""
    rows = [fx.observed_row(current) for current in fx.CURRENT_ROWS]
    request = fx.scoped_request(
        audience=fx.AUDIENCE, entity_scope=fx.entity_scope(entities=["A", "B"]),
        chart_ids=[covered_env.chart("G01")],
    )
    await fx.seed_observed(covered_env.maker, covered_env.result, rows)
    response = await covered_env.service.query(covered_env.result.dashboard_id, request)
    (chart,) = response.model_dump(mode="json")["charts"]
    coverage = chart["metric_coverage"]
    assert coverage == {
        "observed_facts": 3,
        "missing_dimension_facts": 0,
        "ratio_observed_weeks": None,
        "measures": {"RtgPerSum": {"observed": 3, "available": True}},
        "unavailable_reason": None,
    }


async def test_legacy_store_omits_metric_coverage_and_keeps_legacy_values(covered_env: _Covered):
    """A store without the reserved object keeps today's keys and numbers.

    The legacy bases are the repository's pre-coverage fixture, so the annual
    chart must reproduce the accepted literals: A totals 250 (100 + 150) and B
    250 for 2026, with 2025 kept beside them. A value-only bucket is legitimate
    legacy arithmetic and never promotes a chart into the null-aware contract,
    so the additive key must not appear at all.
    """
    await fx.seed_bases(covered_env.maker, covered_env.result)
    request = fx.scoped_request(
        audience=fx.AUDIENCE, entity_scope=fx.entity_scope(entities=["A", "B"]),
        chart_ids=[covered_env.chart("G01"), covered_env.chart("G02")],
    )
    response = await covered_env.service.query(covered_env.result.dashboard_id, request)
    payload = response.model_dump(mode="json")
    for chart in payload["charts"]:
        assert "metric_coverage" not in chart
    annual = next(c for c in payload["charts"]
                  if c["chart_id"] == covered_env.chart("G01"))
    values = {(row["key"]["year"], row["key"]["group"]): row["values"]["value"]["value"]
              for row in annual["rows"]}
    assert values == {
        (2025, "brand:A"): 40.0,
        (2025, "brand:B"): 60.0,
        (CURRENT_YEAR, "brand:A"): 250.0,
        (CURRENT_YEAR, "brand:B"): 250.0,
    }
    assert annual["status"] == "complete"
    share = next(c for c in payload["charts"]
                 if c["chart_id"] == covered_env.chart("G02"))
    shares = {(row["key"]["year"], row["key"]["group"]): row["values"]["share"]["value"]
              for row in share["rows"]}
    # The observed 2025 total is 100 (A 40 + B 60) and 2026 is 500 (250 + 250),
    # so A holds 0.4 of 2025 and 0.5 of 2026.
    assert shares[(2025, "brand:A")] == pytest.approx(0.4)
    assert shares[(2025, "brand:B")] == pytest.approx(0.6)
    assert shares[(CURRENT_YEAR, "brand:A")] == pytest.approx(0.5)


async def test_unrequested_chart_shapes_are_unchanged(covered_env: _Covered):
    """An empty chart keeps its exact empty payload and still reports coverage."""
    rows = [fx.observed_row(current) for current in fx.CURRENT_ROWS]
    response = await _query(covered_env, rows=rows, date_interval={
        "start": "2030-01-01", "end": "2030-12-31",
    }, chart_ids=[covered_env.chart("G01")])
    chart = _chart(response, covered_env, "G01")
    assert chart.status == DashboardQueryRowStatus.EMPTY
    assert chart.metric_coverage is not None
    assert chart.metric_coverage.observed_facts == 0
    assert chart.metric_coverage.unavailable_reason == DashboardQueryValueReason.NO_DATA


def test_query_request_still_validates_without_coverage(covered_env: _Covered):
    """The request contract is untouched: a plain chart query stays valid."""
    DashboardPackageQueryRequest.model_validate({
        "audience": fx.AUDIENCE, "entity_scope": fx.entity_scope(),
    })
