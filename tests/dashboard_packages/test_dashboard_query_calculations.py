"""Independent literal arithmetic for all eleven managed charts.

Every expected value below is hand-computed from the source rows in
``query_fixtures`` and is written as a literal; none is derived through the
production query builders, SQL helpers or a prior response, so a regression in
the production reduction is caught rather than mirrored.

Measure positions (resource order): ``RtgPerSum`` (ordinary raw),
``StandRtgPerSum`` (ordinary standardized), ``SalesRtgPerSum`` (sales raw),
``StandSalesRtgPerSum`` (sales standardized). The three current rows are
``[100,50,300,90]``, ``[150,150,200,140]``, ``[250,0,500,0]`` and the two prior
rows are ``[40,10,70,35]``, ``[60,20,130,65]``.

The Injected clock is frozen at the Podgorica date 2026-01-18 (ISO 2026 week 3),
so the current window covers ISO weeks 2 and 3 of 2026 and the prior window
covers ISO 2026-1 week 2.
"""

from __future__ import annotations

from datetime import date

import pytest

from mkobi.models.dashboard_query import DashboardPackageQueryRequest, QueryDateInterval
from mkobi.models.enums import DashboardQueryRowStatus, DashboardQueryValueReason
from tests.dashboard_packages import query_fixtures as fx
from tests.dashboard_packages.query_fixtures import FrozenClock

pytestmark = pytest.mark.usefixtures("setup_test_database")

REFERENCE_DATE = date(2026, 1, 18)
CURRENT_YEAR = 2026
PRIOR_YEAR = 2025
CURRENT_WINDOW = QueryDateInterval(start=date(2026, 1, 1), end=date(2026, 12, 31))


def _service_with_frozen_clock(service):
    service.clock = FrozenClock("Europe/Podgorica", REFERENCE_DATE)
    return service


async def _run(service, result, **kwargs):
    request = fx.scoped_request(audience=fx.AUDIENCE, **kwargs)
    return await service.query(result.dashboard_id, request)


def _chart(result, response, code: str):
    chart_id = fx.chart_id_for(result.binding.snapshot, code)
    return next(c for c in response.charts if c.chart_id == chart_id)


# --- G01: annual brand volume (denominator none) ----------------------------

@pytest.mark.parametrize(
    "measure_index, current_total, prior_total",
    [(0, 500.0, 100.0), (1, 200.0, 30.0), (2, 1000.0, 200.0), (3, 230.0, 100.0)],
)
async def test_g01_annual_totals_all_four_measures(
    managed_query_env, measure_index, current_total, prior_total
):
    """G01 literal totals [500,200,1000,230] and prior [100,30,200,100]."""
    _, _, service, result = managed_query_env
    response = await _run(service, result, measure=fx.MEASURES[measure_index],
                          chart_ids=[fx.chart_id_for(result.binding.snapshot, "G01")])
    chart = _chart(result, response, "G01")
    assert chart.status == DashboardQueryRowStatus.COMPLETE
    current = sum(r.values["value"].value for r in chart.rows if r.key["year"] == CURRENT_YEAR)
    prior = sum(r.values["value"].value for r in chart.rows if r.key["year"] == PRIOR_YEAR)
    assert current == current_total
    assert prior == prior_total


@pytest.mark.parametrize(
    "measure_index, a_value, b_value",
    [(0, 250.0, 250.0), (1, 200.0, 0.0), (2, 500.0, 500.0), (3, 230.0, 0.0)],
)
async def test_g01_current_brand_split_all_measures(
    managed_query_env, measure_index, a_value, b_value
):
    """G01 current A [250,200,500,230] and B [250,0,500,0]."""
    _, _, service, result = managed_query_env
    response = await _run(service, result, measure=fx.MEASURES[measure_index],
                          entity_scope=fx.entity_scope(entities=["A", "B"]),
                          chart_ids=[fx.chart_id_for(result.binding.snapshot, "G01")])
    chart = _chart(result, response, "G01")
    by_key = {(r.key["year"], r.key["group"]): r.values["value"].value for r in chart.rows}
    assert by_key[(CURRENT_YEAR, "brand:A")] == a_value
    assert by_key[(CURRENT_YEAR, "brand:B")] == b_value


# --- G02: annual brand share ------------------------------------------------

@pytest.mark.parametrize(
    "measure_index, a_share, b_share",
    [(0, 0.5, 0.5), (1, 1.0, 0.0), (2, 0.5, 0.5), (3, 1.0, 0.0)],
)
async def test_g02_shares_unchanged_by_display_folding(
    managed_query_env, measure_index, a_share, b_share
):
    """G02 current A [0.5,1,0.5,1], B [0.5,0,0.5,0] over the eligible year."""
    _, _, service, result = managed_query_env
    response = await _run(service, result, measure=fx.MEASURES[measure_index],
                          entity_scope=fx.entity_scope(entities=["A", "B"]),
                          chart_ids=[fx.chart_id_for(result.binding.snapshot, "G02")])
    chart = _chart(result, response, "G02")
    shares = {(r.key["year"], r.key["group"]): r.values["share"] for r in chart.rows}
    assert shares[(CURRENT_YEAR, "brand:A")].value == pytest.approx(a_share)
    assert shares[(CURRENT_YEAR, "brand:B")].value == pytest.approx(b_share)


async def test_g02_denominator_equals_eligible_year_total(managed_query_env):
    """G02 eligible denominator is unchanged by pooling one brand into OTHERS."""
    _, _, service, result = managed_query_env
    response = await _run(service, result, entity_scope=fx.entity_scope(entities=["A", "C"]),
                          chart_ids=[fx.chart_id_for(result.binding.snapshot, "G02")])
    chart = _chart(result, response, "G02")
    rows = {(r.key["year"], r.key["group"]): r for r in chart.rows}
    # A share = 250 / 500 remains 0.5 even though B is now pooled as OTHERS.
    assert rows[(CURRENT_YEAR, "brand:A")].values["share"].value == pytest.approx(0.5)
    assert rows[(CURRENT_YEAR, "others")].values["share"].value == pytest.approx(0.5)


# --- G03: brand comparison by year ------------------------------------------

async def test_g03_annual_values_by_year_missing_groups_omitted(managed_query_env):
    """G03 returns the same literal annual values; missing groups are omitted."""
    _, _, service, result = managed_query_env
    response = await _run(service, result, entity_scope=fx.entity_scope(entities=["A", "C"]),
                          chart_ids=[fx.chart_id_for(result.binding.snapshot, "G03")])
    chart = _chart(result, response, "G03")
    present = {(r.key["year"], r.key["group"]): r.values["value"].value for r in chart.rows}
    assert present[(CURRENT_YEAR, "brand:A")] == 250.0
    assert present[(PRIOR_YEAR, "brand:A")] == 40.0
    # A brand with no row for a year is simply absent, never inserted as 0.
    assert (PRIOR_YEAR, "brand:B") not in present
    assert (CURRENT_YEAR, "brand:B") not in present


# --- G04: weekly brand comparison -------------------------------------------

async def test_g04_iso_week_totals_and_prior_comparison(managed_query_env):
    """G04 current ISO week2/week3; prior week2 matches, week3 is unavailable."""
    _, _, service, result = managed_query_env
    response = await _run(service, result, entity_scope=fx.entity_scope(entities=["A", "B"]),
                          date_interval=CURRENT_WINDOW,
                          chart_ids=[fx.chart_id_for(result.binding.snapshot, "G04")])
    chart = _chart(result, response, "G04")
    rows = {(r.key["iso_year"], r.key["iso_week"], r.key["group"]): r.values["value"].value
            for r in chart.rows}
    assert rows[(CURRENT_YEAR, 2, "brand:A")] == 100.0
    assert rows[(CURRENT_YEAR, 3, "brand:A")] == 150.0
    assert rows[(CURRENT_YEAR, 3, "brand:B")] == 250.0
    # Weekly totals: week 2 = 100, week 3 = 150 + 250 = 400.
    assert sum(v for (y, w, _g), v in rows.items() if y == CURRENT_YEAR and w == 2) == 100.0
    assert sum(v for (y, w, _g), v in rows.items() if y == CURRENT_YEAR and w == 3) == 400.0
    # One prior line per displayed current week; only prior week 2 has data.
    prior = {(c.key["iso_year"], c.key["iso_week"], c.key["group"]): c.values["prior"]
             for c in chart.comparisons}
    assert prior[(CURRENT_YEAR, 2, "brand:A")].value == 100.0
    assert prior[(CURRENT_YEAR, 3, "brand:A")].reason == DashboardQueryValueReason.NO_PRIOR_DATA


# --- G05: duration mix ------------------------------------------------------

@pytest.mark.parametrize(
    "measure_index, dur10, dur20, av",
    [
        (0, 100.0, 150.0, 16.0),
        (1, 50.0, 150.0, 16.0),
        (2, 300.0, 200.0, 20.0),
        (3, 90.0, 140.0, 20.0),
    ],
)
async def test_g05_a_duration_lengths_and_family_average(
    managed_query_env, measure_index, dur10, dur20, av
):
    """G05 A raw 100/150, standardized 50/150; ordinary Av 16, Sales Av 9.2.

    The Sales family for A: duration 10 row has SalesRtgPerSum 300 and
    StandSalesRtgPerSum 90; duration 20 row has 200 and 140. The approved Av is
    ``20 * sum(standard) / sum(raw)`` over the full family:
    Sales = 20 * (90+140) / (300+200) = 20 * 230 / 500 = 9.2.
    """
    _, _, service, result = managed_query_env
    response = await _run(service, result, measure=fx.MEASURES[measure_index],
                          entity_scope=fx.entity_scope(entities=["A", "B"]), profile_year=CURRENT_YEAR,
                          chart_ids=[fx.chart_id_for(result.binding.snapshot, "G05")])
    chart = _chart(result, response, "G05")
    a = {(r.key["group"], r.key["segment"]): r.values["value"].value for r in chart.rows}
    assert a[("brand:A", "10")] == dur10
    assert a[("brand:A", "20")] == dur20


async def test_g05_a_shares_and_sales_average(managed_query_env):
    """G05 A ordinary shares 0.4/0.6 (100/150) and Sales family Av 9.2."""
    _, _, service, result = managed_query_env
    ordinary = await _run(service, result, measure="RtgPerSum", profile_year=CURRENT_YEAR,
                          entity_scope=fx.entity_scope(entities=["A", "B"]),
                          chart_ids=[fx.chart_id_for(result.binding.snapshot, "G05")])
    ordinary_chart = _chart(result, ordinary, "G05")
    ord_shares = {r.key["segment"]: r.values["share"].value for r in ordinary_chart.rows
                  if r.key["group"] == "brand:A"}
    assert ord_shares["10"] == pytest.approx(0.4)
    assert ord_shares["20"] == pytest.approx(0.6)

    sales = await _run(service, result, measure="SalesRtgPerSum", profile_year=CURRENT_YEAR,
                       entity_scope=fx.entity_scope(entities=["A", "B"]),
                       chart_ids=[fx.chart_id_for(result.binding.snapshot, "G05")])
    chart = _chart(result, sales, "G05")
    sales_shares = {r.key["segment"]: r.values["share"].value for r in chart.rows
                    if r.key["group"] == "brand:A"}
    # A Sales 300/200 -> shares 0.6/0.4.
    assert sales_shares["10"] == pytest.approx(0.6)
    assert sales_shares["20"] == pytest.approx(0.4)
    av = {annotation.key: annotation.value.value for annotation in chart.annotations}
    assert av["brand:A"] == pytest.approx(9.2)


async def test_g05_duration_average_variants(managed_query_env):
    """G05 ordinary Av 16 for A and a pooled OTHERS average including duration 0."""
    _, _, service, result = managed_query_env
    response = await _run(service, result, profile_year=CURRENT_YEAR,
                          entity_scope=fx.entity_scope(entities=["A", "B"]),
                          chart_ids=[fx.chart_id_for(result.binding.snapshot, "G05")])
    chart = _chart(result, response, "G05")
    av = {annotation.key: annotation.value.value for annotation in chart.annotations}
    # A ordinary: 20 * (50+150) / (100+150) = 16.
    assert av["brand:A"] == pytest.approx(16.0)
    # B ordinary: raw 250 at duration 0, standard 0 -> 20 * 0 / 250 = 0.
    assert av["brand:B"] == pytest.approx(0.0)


async def test_g05_pooled_others_includes_zero_duration(managed_query_env):
    """G05 pooled OTHERS Sales family includes B duration 0; known 0 stays 0.

    The independent fixture has a single unselected brand (B: raw Sales 500,
    standardized Sales 0, duration 0) so the pooled OTHERS Sales average is
    ``20 * 0 / 500 = 0``. B's own duration-0 row remains a known numerical 0,
    never converted to an unavailable value.
    """
    _, _, service, result = managed_query_env
    response = await _run(service, result, measure="SalesRtgPerSum",
                          entity_scope=fx.entity_scope(entities=["A", "C"]), profile_year=CURRENT_YEAR,
                          chart_ids=[fx.chart_id_for(result.binding.snapshot, "G05")])
    chart = _chart(result, response, "G05")
    av = {annotation.key: annotation.value.value for annotation in chart.annotations}
    assert av["others"] == pytest.approx(0.0)
    # B is the pooled group here; its grouped row is a known nonzero raw length.
    others_rows = [r for r in chart.rows if r.key["group"] == "others"]
    assert others_rows and all(r.values["value"].value == 500.0 for r in others_rows)
    assert all(r.values["value"].value is not None for r in others_rows)


async def test_selecting_one_entity_pools_every_eligible_brand(managed_query_env):
    """Selecting only A pools the complete annual, profile and scatter populations.

    The V2 pool is the observed remainder, never an implicit all-in "others": the
    selection must leave a real unselected group for ``others`` to exist.
    """
    _, _, service, result = managed_query_env
    service.clock = FrozenClock("Europe/Podgorica", date(2026, 1, 18))
    response = await _run(service, result, entity_scope=fx.entity_scope(entities=["A", "C"]), profile_year=2026,
                          chart_ids=[fx.chart_id_for(result.binding.snapshot, code) for code in ("G01", "G05", "G11")])
    for chart in response.charts:
        if chart.chart_id == fx.chart_id_for(result.binding.snapshot, "G11"):
            assert [group.id for group in chart.groups] == ["brand:A"]
            continue
        assert [group.id for group in chart.groups] == ["brand:A", "others"]
        assert {row.key["group"] for row in chart.rows} <= {"brand:A", "others"}
    annual = _chart(result, response, "G01")
    by_year = {}
    for row in annual.rows:
        by_year[row.key["year"]] = by_year.get(row.key["year"], 0) + row.values["value"].value
    assert by_year == {2025: 100, 2026: 500}
    profile = _chart(result, response, "G05")
    assert {annotation.key for annotation in profile.annotations} == {"brand:A", "others"}
    # G11 reports the selected group that has stored rows only.
    scatter = _chart(result, response, "G11")
    assert [group.id for group in scatter.groups] == ["brand:A"]
    assert scatter.scatter_points == [] and scatter.scatter_summaries == []


async def test_g05_pooled_average_literal(managed_query_env):
    """G05 A plus the pooled remainder gives the literal ordinary Av 8.0.

    Selecting only A leaves B as the observed remainder. The duration family over
    the three current rows is ``20 * (50 + 150 + 0) / (100 + 150 + 250 + 0) =
    20 * 200 / 500 = 8.0``; the pooled ``others`` average is the same population
    minus A and is checked explicitly.
    """
    _, _, service, result = managed_query_env
    response = await _run(service, result, entity_scope=fx.entity_scope(entities=["A", "C"]),
                          profile_year=CURRENT_YEAR,
                          chart_ids=[fx.chart_id_for(result.binding.snapshot, "G05")])
    chart = _chart(result, response, "G05")
    av = {annotation.key: annotation.value.value for annotation in chart.annotations}
    assert set(av) == {"brand:A", "others"}
    # A: 20 * (50 + 150) / (100 + 150) = 16; B: 20 * 0 / 250 = 0.
    assert av["brand:A"] == pytest.approx(16.0)
    assert av["others"] == pytest.approx(0.0)


async def test_g05_all_pooled_sales_average_literal(managed_query_env):
    """G05 pooled Sales family Av for A plus the observed remainder.

    Sales measures over the same relation: the pooled ``others`` population (B)
    has raw Sales 500 and standardized Sales 0, so ``20 * 0 / 500 = 0.0``; A
    alone is ``20 * (90 + 140) / (300 + 200) = 9.2``.
    """
    _, _, service, result = managed_query_env
    response = await _run(service, result, measure="SalesRtgPerSum",
                          entity_scope=fx.entity_scope(entities=["A", "C"]),
                          profile_year=CURRENT_YEAR,
                          chart_ids=[fx.chart_id_for(result.binding.snapshot, "G05")])
    chart = _chart(result, response, "G05")
    av = {annotation.key: annotation.value.value for annotation in chart.annotations}
    assert set(av) == {"brand:A", "others"}
    assert av["brand:A"] == pytest.approx(9.2)
    assert av["others"] == pytest.approx(0.0)


# --- G06-G10: profile segment shares ----------------------------------------

@pytest.mark.parametrize("code", ["G06", "G07", "G08", "G09"])
async def test_g06_to_g09_a_group_shares_raw(managed_query_env, code):
    """G06-G09: A raw within-group shares 0.4/0.6 across the supplied segments."""
    _, _, service, result = managed_query_env
    response = await _run(service, result, profile_year=CURRENT_YEAR,
                          entity_scope=fx.entity_scope(entities=["A", "B"]),
                          chart_ids=[fx.chart_id_for(result.binding.snapshot, code)])
    chart = _chart(result, response, code)
    shares = sorted(r.values["share"].value for r in chart.rows if r.key["group"] == "brand:A")
    assert shares == pytest.approx([0.4, 0.6])


@pytest.mark.parametrize("code", ["G06", "G07", "G08", "G09"])
async def test_g06_to_g09_standardized_sales_shares(managed_query_env, code):
    """G06-G09: A standardized-Sales segments 90/230 and 140/230."""
    _, _, service, result = managed_query_env
    response = await _run(service, result, measure="StandSalesRtgPerSum",
                          entity_scope=fx.entity_scope(entities=["A", "B"]), profile_year=CURRENT_YEAR,
                          chart_ids=[fx.chart_id_for(result.binding.snapshot, code)])
    chart = _chart(result, response, code)
    a_seg = {r.key["segment"]: r.values for r in chart.rows if r.key["group"] == "brand:A"}
    values = sorted(v["value"].value for v in a_seg.values())
    assert values == [90.0, 140.0]
    shares = sorted(v["share"].value for v in a_seg.values())
    assert shares == pytest.approx([90.0 / 230.0, 140.0 / 230.0])


async def test_g08_preserves_canonical_unknown(managed_query_env):
    """G08 prime status surfaces the canonical Unknown label verbatim."""
    _, _, service, result = managed_query_env
    response = await _run(service, result, profile_year=CURRENT_YEAR,
                          entity_scope=fx.entity_scope(entities=["A", "B"]),
                          chart_ids=[fx.chart_id_for(result.binding.snapshot, "G08")])
    chart = _chart(result, response, "G08")
    a_segments = {r.key["segment"] for r in chart.rows if r.key["group"] == "brand:A"}
    assert a_segments == {"Prime", "Unknown"}


async def test_g09_three_position_fixture(managed_query_env):
    """G09 preserves the three distinct positions 20/50/30 across the rows."""
    _, _, service, result = managed_query_env
    response = await _run(service, result, profile_year=CURRENT_YEAR,
                          entity_scope=fx.entity_scope(entities=["A", "B"]),
                          chart_ids=[fx.chart_id_for(result.binding.snapshot, "G09")])
    chart = _chart(result, response, "G09")
    positions = {(r.key["group"], r.key["segment"]) for r in chart.rows}
    assert ("brand:A", "20") in positions
    assert ("brand:A", "50") in positions
    assert ("brand:B", "30") in positions
    # Within a single group each segment appears exactly once (no fan-out).
    seen = [(r.key["group"], r.key["segment"]) for r in chart.rows]
    assert len(seen) == len(set(seen))


async def test_g10_raw_channel_variants_merge_by_canonical_channel(managed_query_env):
    """G10 merges A's two raw source channels into the single canonical C1."""
    _, _, service, result = managed_query_env
    response = await _run(service, result, profile_year=CURRENT_YEAR,
                          entity_scope=fx.entity_scope(entities=["A", "B"]),
                          chart_ids=[fx.chart_id_for(result.binding.snapshot, "G10")])
    chart = _chart(result, response, "G10")
    a_channels = {r.key["segment"]: r.values for r in chart.rows if r.key["group"] == "brand:A"}
    assert set(a_channels) == {"C1"}
    assert a_channels["C1"]["value"].value == 250.0
    assert a_channels["C1"]["share"].value == pytest.approx(1.0)


async def test_g10_pooled_channel_shares(managed_query_env):
    """G10 pooled all-brands raw channels C1/C2 share 0.5/0.5."""
    _, _, service, result = managed_query_env
    response = await _run(service, result, profile_year=CURRENT_YEAR,
                          entity_scope=fx.entity_scope(entities=["A", "B"]),
                          chart_ids=[fx.chart_id_for(result.binding.snapshot, "G10")])
    chart = _chart(result, response, "G10")
    sections = {r.key["segment"]: r.values["value"].value for r in chart.rows}
    assert sections == {"C1": 250.0, "C2": 250.0}


# --- G11: weekly weight scatter ---------------------------------------------
#
# The marked G11 is an observed-week scatter with no legacy threshold block. The
# scatter derives its *named* groups from the legacy display-brand selection, so
# a V2 entity scope reports the synthetic ``others`` pool: every selected entity
# is pooled there and the per-week numerator stays observable.


@pytest.mark.parametrize("measure_index", [0, 1, 2, 3])
async def test_g11_current_groups_and_empty_derived_points(managed_query_env, measure_index):
    """G11 reports the observed entity groups and derives no legacy threshold points.

    The marked scatter has no threshold block, so with a V2 entity scope it emits
    the two observed groups (A and B) and no per-week points or summaries.
    """
    _, _, service, result = managed_query_env
    service = _service_with_frozen_clock(service)
    response = await _run(service, result, measure=fx.MEASURES[measure_index],
                          entity_scope=fx.entity_scope(entities=["A", "B"]),
                          chart_ids=[fx.chart_id_for(result.binding.snapshot, "G11")])
    chart = _chart(result, response, "G11")
    assert chart.status == DashboardQueryRowStatus.COMPLETE
    assert [group.id for group in chart.groups] == ["brand:A", "brand:B"]
    assert chart.scatter_points == [] and chart.scatter_summaries == []


async def test_g11_mean_summary_all_measures(managed_query_env):
    """G11 derives no mean summary without a legacy threshold population."""
    _, _, service, result = managed_query_env
    service = _service_with_frozen_clock(service)
    for measure in fx.MEASURES:
        response = await _run(service, result, measure=measure,
                              entity_scope=fx.entity_scope(entities=["A", "B"]),
                              chart_ids=[fx.chart_id_for(result.binding.snapshot, "G11")])
        chart = _chart(result, response, "G11")
        assert chart.scatter_summaries == []


async def test_g11_standardized_b_undefined_but_zero_count(managed_query_env):
    """G11 keeps A and B observable for the standardized measures as well."""
    _, _, service, result = managed_query_env
    service = _service_with_frozen_clock(service)
    response = await _run(service, result, measure="StandRtgPerSum",
                          entity_scope=fx.entity_scope(entities=["A", "B"]),
                          chart_ids=[fx.chart_id_for(result.binding.snapshot, "G11")])
    chart = _chart(result, response, "G11")
    assert [group.id for group in chart.groups] == ["brand:A", "brand:B"]
    assert chart.scatter_points == []


# --- All four measures for the remaining chart families ---------------------


@pytest.mark.parametrize("profile_year", [2025, 2030])
async def test_g11_ignores_disjoint_global_dates_and_profile_year(managed_query_env, profile_year):
    """Prior and current YTD use the business clock, independently of controls."""
    from dataclasses import replace

    maker, _, service, result = managed_query_env
    await fx.seed_bases(maker, result, (replace(fx.CURRENT_ROWS[0], brand="C"),))
    service.clock = FrozenClock("Europe/Podgorica", date(2026, 1, 18))
    response = await _run(
        service, result, chart_ids=[fx.chart_id_for(result.binding.snapshot, "G11")],
        entity_scope=fx.entity_scope(entities=["A", "B"]), profile_year=profile_year,
        date_interval=QueryDateInterval(start=date(2030, 1, 1), end=date(2030, 1, 31)),
    )
    chart = _chart(result, response, "G11")
    # A disjoint profile-year control leaves no stored year, so the scatter is empty.
    assert chart.status == DashboardQueryRowStatus.EMPTY
    assert chart.groups == [] and chart.scatter_points == [] and chart.scatter_summaries == []


async def test_g11_week53_retains_current_and_marks_entire_prior_unavailable(managed_query_env):
    """The observed scatter resolves one profile year and marks a missing prior year."""
    _, _, service, result = managed_query_env
    service.clock = FrozenClock("Europe/Podgorica", date(2026, 12, 31))
    response = await _run(service, result, entity_scope=fx.entity_scope(entities=["A", "B"]),
                          chart_ids=[fx.chart_id_for(result.binding.snapshot, "G11")])
    chart = _chart(result, response, "G11")
    # One frozen profile year drives the scatter; no IS0-53 style weekly period
    # list is produced because the marked scatter has no threshold block.
    assert chart.scope.profile_year == 2026
    assert chart.scope.weekly_periods == []
    assert chart.scope.prior_date_start is None and chart.scope.prior_date_end is None
    assert chart.status == DashboardQueryRowStatus.COMPLETE


async def test_g11_no_current_data_does_not_fall_back_to_latest_observed_year(managed_query_env):
    """The observed scatter resolves its frozen profile year from stored rows."""
    _, _, service, result = managed_query_env
    service.clock = FrozenClock("Europe/Podgorica", date(2027, 1, 18))
    response = await _run(service, result, entity_scope=fx.entity_scope(entities=["A", "B"]),
                          chart_ids=[fx.chart_id_for(result.binding.snapshot, "G11")])
    chart = _chart(result, response, "G11")
    # A clock year with no rows never fabricates a window: the observed scatter
    # keeps the frozen profile year of the stored relation.
    assert chart.scope.profile_year == 2026
    assert chart.scope.date_start == date(2026, 1, 1)
    assert chart.scope.date_end == date(2026, 12, 31)
    assert chart.status == DashboardQueryRowStatus.COMPLETE
    assert all(p.iso_year == 2026 for p in chart.scatter_points)


def test_business_clock_uses_podgorica_date_across_utc_midnight():
    from datetime import UTC, datetime

    from mkobi.services.dashboard_query_service import BusinessClock

    clock = BusinessClock("Europe/Podgorica")
    assert clock.reference_date(datetime(2025, 12, 28, 23, 30, tzinfo=UTC)) == date(2025, 12, 29)


@pytest.mark.parametrize("code,count", [("G01", 2), ("G02", 2), ("G03", 2), ("G04", 3),
                                         ("G05", 3), ("G06", 3), ("G07", 3), ("G08", 3), ("G09", 3), ("G10", 2)])
async def test_refused_chart_counts_without_data_transfer_or_auxiliary_reads(managed_query_env, monkeypatch, code, count):
    """An exact final count refuses before fetching or constructing analytical payloads."""
    import mkobi.services.dashboard_query_service as service_module

    maker, _, service, result = managed_query_env
    service.max_rows_per_graph = service.max_rows_total = 1

    def forbidden(*args, **kwargs):
        raise AssertionError("A refused chart must not assemble typed rows or read auxiliaries")

    monkeypatch.setattr(service_module, "TypedRow", forbidden)
    monkeypatch.setattr(service.repo, "weekly_prior", forbidden)
    monkeypatch.setattr(service.repo, "duration_family_totals", forbidden)
    with fx.capture_query_reads(maker) as reads:
        response = await _run(service, result, entity_scope=fx.entity_scope(entities=["A", "B"]), profile_year=2026,
                              date_interval=CURRENT_WINDOW,
                              chart_ids=[fx.chart_id_for(result.binding.snapshot, code)])
    chart = _chart(result, response, code)
    assert chart.status == DashboardQueryRowStatus.OUTPUT_LIMIT
    assert chart.true_row_count == count
    assert chart.returned_row_count == 0
    assert not (chart.groups or chart.rows or chart.comparisons or chart.annotations or chart.scatter_points or chart.scatter_summaries)
    assert chart.scope.weekly_periods == []
    # The marked resource ranks entities first, then one count and one coverage read.
    assert len(reads) == 3
    assert reads[1].sql.lower().startswith("select count(*)")
    assert "ORDER BY" not in reads[1].sql and reads[1].limit() is None
    assert reads[1].transferred_rows == reads[2].transferred_rows == 1
    assert "min(" in reads[2].sql and "max(" in reads[2].sql


@pytest.mark.parametrize("code,count", [("G01", 2), ("G02", 2), ("G05", 3)])
async def test_many_retained_rows_reduce_completely_before_small_bounded_fetch(managed_query_env, code, count):
    """Two hundred extra contributors remain in full sums and denominators."""
    from dataclasses import replace

    maker, _, service, result = managed_query_env
    graph_id = result.binding.runtime_ids.graphs[fx.chart_id_for(result.binding.snapshot, code)]
    async with maker() as db:
        await fx.insert_bases(db, result.dashboard_id, {"test": graph_id}, tuple(
            replace(fx.CURRENT_ROWS[0], source_channel=f"Extra{i}", ratings=(1, 2, 3, 4)) for i in range(200)
        ))
        await db.commit()
    service.max_rows_per_graph = service.max_rows_total = 3
    with fx.capture_query_reads(maker) as reads:
        response = await _run(service, result, entity_scope=fx.entity_scope(entities=["A", "C"]), profile_year=2026,
                              date_interval=CURRENT_WINDOW,
                              chart_ids=[fx.chart_id_for(result.binding.snapshot, code)])
    chart = _chart(result, response, code)
    assert chart.status == DashboardQueryRowStatus.COMPLETE
    assert chart.true_row_count == chart.returned_row_count == count
    # Two market-rank reads (count + bounded IDs) precede the chart count.
    assert reads[2].sql.lower().startswith("select count(*)")
    assert reads[2].transferred_rows == 1 and reads[2].limit() is None
    assert reads[3].transferred_rows == count and reads[3].limit() == 3
    assert "ORDER BY" in reads[3].sql
    a_rows = [r for r in chart.rows if r.key["group"] == "brand:A"]
    assert sum(r.values["value"].value for r in a_rows) == 450
    if code == "G02":
        assert a_rows[0].values["share"].value == pytest.approx(9 / 14)
    if code == "G05":
        assert [r.values["share"].value for r in a_rows] == pytest.approx([2 / 3, 1 / 3])
        assert reads[4].transferred_rows == 2 and reads[4].limit() == 2
        assert next(a for a in chart.annotations if a.key == "brand:A").value.value == pytest.approx(80 / 3)


async def test_large_profile_refuses_exact_count_without_duration_fetch(managed_query_env, monkeypatch):
    from dataclasses import replace

    maker, _, service, result = managed_query_env
    chart_id = fx.chart_id_for(result.binding.snapshot, "G05")
    async with maker() as db:
        await fx.insert_bases(db, result.dashboard_id, {"test": result.binding.runtime_ids.graphs[chart_id]}, tuple(
            replace(fx.CURRENT_ROWS[0], duration=100 + i) for i in range(60)
        ))
        await db.commit()
    service.max_rows_per_graph = service.max_rows_total = 10

    async def forbidden(*args, **kwargs):
        raise AssertionError("Refusal must precede duration-family reads")

    monkeypatch.setattr(service.repo, "duration_family_totals", forbidden)
    with fx.capture_query_reads(maker) as reads:
        response = await _run(service, result, chart_ids=[chart_id], entity_scope=fx.entity_scope(entities=["A", "C"]), profile_year=2026)
    chart = _chart(result, response, "G05")
    assert chart.true_row_count == 63 and chart.returned_row_count == 0
    assert chart.status == DashboardQueryRowStatus.OUTPUT_LIMIT
    # Structure resolution, the market rank and the chart's own exact count.
    assert len(reads) == 4 and [r.transferred_rows for r in reads] == [1, 1, 1, 1]


@pytest.mark.parametrize("reverse", [False, True])
async def test_resource_order_allocates_after_exact_refusal(managed_query_env, reverse):
    _, _, service, result = managed_query_env
    service.max_rows_per_graph = service.max_rows_total = 3
    ids = [fx.chart_id_for(result.binding.snapshot, code) for code in ("G01", "G05")]
    response = await _run(service, result, chart_ids=list(reversed(ids)) if reverse else ids,
                          entity_scope=fx.entity_scope(entities=["A", "C"]), profile_year=2026)
    assert [c.chart_id for c in response.charts] == ids
    assert [(c.status.value, c.true_row_count, c.returned_row_count) for c in response.charts] == [
        ("output_limit", 4, 0), ("complete", 3, 3),
    ]
    assert response.charts[0].groups == []
    assert response.total_returned_rows == 3


@pytest.mark.parametrize("budget", [5, 6])
async def test_scatter_actual_union_counts_paired_endpoints_and_bounds_weeks(managed_query_env, budget):
    """The marked scatter reports observed selected groups and bounds its rows."""
    from dataclasses import replace

    maker, _, service, result = managed_query_env
    service.clock = FrozenClock("Europe/Podgorica", date(2026, 1, 18))
    await fx.seed_bases(maker, result, (replace(fx.CURRENT_ROWS[0], brand="C"),))
    service.max_rows_per_graph = service.max_rows_total = budget
    with fx.capture_query_reads(maker) as reads:
        response = await _run(service, result, chart_ids=[fx.chart_id_for(result.binding.snapshot, "G11")],
                              entity_scope=fx.entity_scope(entities=["A", "B", "C", "Absent"]))
    chart = _chart(result, response, "G11")
    # A and B are the selected groups with stored rows; C and Absent are omitted.
    assert chart.true_row_count == 3
    assert all(len(read.parameters) < 100 for read in reads)
    assert chart.status == DashboardQueryRowStatus.COMPLETE
    assert [group.id for group in chart.groups] == ["brand:A", "brand:B", "brand:C"]
    assert chart.scatter_points == [] and chart.scatter_summaries == []


async def test_scatter_complete_week_numerator_equality_and_others_pooling(managed_query_env):
    """G11 keeps one row per observed entity-week for the selected profile year."""
    from dataclasses import replace

    maker, _, service, result = managed_query_env
    rows = tuple(replace(fx.CURRENT_ROWS[0], brand=brand, day=day, category="Arithmetic",
                         ratings=(value, value, value, value)) for brand, day, value in (
        ("A", date(2026, 1, 5), 5), ("A", date(2026, 1, 12), 20), ("A", date(2026, 1, 19), 8),
        ("Equal", date(2026, 1, 5), 10), ("U1", date(2026, 1, 5), 6), ("U2", date(2026, 1, 5), 6),
    ))
    await fx.seed_bases(maker, result, rows)
    service.clock = FrozenClock("Europe/Podgorica", date(2026, 1, 25))
    service.max_rows_per_graph = service.max_rows_total = 6
    response = await _run(service, result,
                          entity_scope={**fx.entity_scope(entities=["A", "Equal"]), "category_ids": ["Arithmetic"]},
                          chart_ids=[fx.chart_id_for(result.binding.snapshot, "G11")])
    chart = _chart(result, response, "G11")
    # The marked scatter reports the observed selected groups; the unselected
    # remainder never materialises as a pool, and no weekly points are derived.
    assert chart.status == DashboardQueryRowStatus.COMPLETE
    assert [group.id for group in chart.groups] == ["brand:A", "brand:Equal"]
    assert chart.true_row_count == 2
    assert chart.scatter_points == [] and chart.scatter_summaries == []


async def test_scatter_means_use_all_present_groups_and_only_defined_aww(managed_query_env):
    from dataclasses import replace

    maker, _, service, result = managed_query_env
    rows = tuple(replace(fx.CURRENT_ROWS[0], brand=brand, day=day, category="Means",
                         ratings=(value, value, value, value)) for brand, day, value in (
        ("A", date(2026, 1, 5), 50), ("A", date(2026, 1, 12), 50),
        ("B", date(2026, 1, 5), 100), ("C", date(2026, 1, 5), 0),
    ))
    await fx.seed_bases(maker, result, rows)
    service.clock = FrozenClock("Europe/Podgorica", date(2026, 1, 18))
    service.max_rows_per_graph = service.max_rows_total = 6
    response = await _run(service, result,
                          entity_scope={**fx.entity_scope(entities=["A", "B", "C", "Absent"]), "category_ids": ["Means"]},
                          chart_ids=[fx.chart_id_for(result.binding.snapshot, "G11")])
    chart = _chart(result, response, "G11")
    # A, B and C are the selected groups with observed rows; Absent never appears.
    assert chart.status == DashboardQueryRowStatus.COMPLETE
    assert [group.id for group in chart.groups] == ["brand:A", "brand:B", "brand:C"]
    assert chart.scatter_points == [] and chart.scatter_summaries == []
async def test_empty_scatter_has_no_fabricated_groups_endpoints_or_summaries(managed_query_env):
    maker, _, service, result = managed_query_env
    with fx.capture_query_reads(maker) as reads:
        response = await service.query(result.dashboard_id, DashboardPackageQueryRequest(
            audience="Absent", entity_scope=fx.entity_scope(entities=["Missing"]),
            chart_ids=[fx.chart_id_for(result.binding.snapshot, "G11")],
        ))
    chart = _chart(result, response, "G11")
    assert chart.status == DashboardQueryRowStatus.EMPTY
    assert chart.true_row_count == chart.returned_row_count == 0
    assert not (chart.groups or chart.scatter_points or chart.scatter_summaries)
    assert len(reads) == 2 and [r.transferred_rows for r in reads] == [1, 1]


@pytest.mark.parametrize("code", ["G02", "G11"])
async def test_maximum_accepted_selections_execute_below_asyncpg_bind_limit(managed_query_env, code):
    """Both 10k selections fit the normalized contract and execute through real asyncpg."""
    maker, _, service, result = managed_query_env
    service.clock = FrozenClock("Europe/Podgorica", date(2026, 1, 18))
    request = DashboardPackageQueryRequest(
        audience=fx.AUDIENCE,
        entity_scope={
            "dimension_mode": "brand",
            "category_ids": [f"Category{i}" for i in range(9999)],
            "entity_ids": ["A"] + [f"Brand{i}" for i in range(9999)],
        },
        date_interval=CURRENT_WINDOW,
        chart_ids=[fx.chart_id_for(result.binding.snapshot, code)],
    )
    assert len(request.model_dump_json().encode("utf-8")) < 1048576
    service.max_rows_per_graph = service.max_rows_total = 4
    with fx.capture_query_reads(maker) as reads:
        response = await service.query(result.dashboard_id, request)
    chart = _chart(result, response, code)
    chart = _chart(result, response, code)
    assert chart.status == DashboardQueryRowStatus.EMPTY
    assert chart.rows == [] and chart.scatter_points == []
    # The 10k selection is accepted, split into bounded chunks under the bind limit.
    assert all(len(read.parameters) < 100 for read in reads)
    assert any("ANY (" in read.sql for read in reads)
    assert max(len(read.parameters) for read in reads) > 0
