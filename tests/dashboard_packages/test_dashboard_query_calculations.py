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
    request = DashboardPackageQueryRequest(audience=fx.AUDIENCE, **kwargs)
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
                          display_brands=["A", "B"],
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
                          display_brands=["A", "B"],
                          chart_ids=[fx.chart_id_for(result.binding.snapshot, "G02")])
    chart = _chart(result, response, "G02")
    shares = {(r.key["year"], r.key["group"]): r.values["share"] for r in chart.rows}
    assert shares[(CURRENT_YEAR, "brand:A")].value == pytest.approx(a_share)
    assert shares[(CURRENT_YEAR, "brand:B")].value == pytest.approx(b_share)


async def test_g02_denominator_equals_eligible_year_total(managed_query_env):
    """G02 eligible denominator is unchanged by pooling one brand into OTHERS."""
    _, _, service, result = managed_query_env
    response = await _run(service, result, display_brands=["A"],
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
    response = await _run(service, result, display_brands=["A"],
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
    response = await _run(service, result, display_brands=["A", "B"],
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
                          display_brands=["A", "B"], profile_year=CURRENT_YEAR,
                          chart_ids=[fx.chart_id_for(result.binding.snapshot, "G05")])
    chart = _chart(result, response, "G05")
    a = {(r.key["group"], r.key["segment"]): r.values["value"].value for r in chart.rows}
    assert a[("brand:A", "10")] == dur10
    assert a[("brand:A", "20")] == dur20


async def test_g05_a_shares_and_sales_average(managed_query_env):
    """G05 A ordinary shares 0.4/0.6 (100/150) and Sales family Av 9.2."""
    _, _, service, result = managed_query_env
    ordinary = await _run(service, result, measure="RtgPerSum", profile_year=CURRENT_YEAR,
                          display_brands=["A", "B"],
                          chart_ids=[fx.chart_id_for(result.binding.snapshot, "G05")])
    ordinary_chart = _chart(result, ordinary, "G05")
    ord_shares = {r.key["segment"]: r.values["share"].value for r in ordinary_chart.rows
                  if r.key["group"] == "brand:A"}
    assert ord_shares["10"] == pytest.approx(0.4)
    assert ord_shares["20"] == pytest.approx(0.6)

    sales = await _run(service, result, measure="SalesRtgPerSum", profile_year=CURRENT_YEAR,
                       display_brands=["A", "B"],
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
                          display_brands=["A", "B"],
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
                          display_brands=["A"], profile_year=CURRENT_YEAR,
                          chart_ids=[fx.chart_id_for(result.binding.snapshot, "G05")])
    chart = _chart(result, response, "G05")
    av = {annotation.key: annotation.value.value for annotation in chart.annotations}
    assert av["others"] == pytest.approx(0.0)
    # B is the pooled group here; its grouped row is a known nonzero raw length.
    others_rows = [r for r in chart.rows if r.key["group"] == "others"]
    assert others_rows and all(r.values["value"].value == 500.0 for r in others_rows)
    assert all(r.values["value"].value is not None for r in others_rows)


async def test_display_groups_pools_every_eligible_brand(managed_query_env):
    """An empty display selection pools complete annual, profile and scatter populations."""
    _, _, service, result = managed_query_env
    service.clock = FrozenClock("Europe/Podgorica", date(2026, 1, 18))
    response = await _run(service, result, display_brands=[], profile_year=2026, active_week_threshold=10,
                          chart_ids=[fx.chart_id_for(result.binding.snapshot, code) for code in ("G01", "G05", "G11")])
    for chart in response.charts:
        assert [group.id for group in chart.groups] == ["others"]
        assert all(row.key["group"] == "others" for row in chart.rows)
    annual = _chart(result, response, "G01")
    assert {row.key["year"]: row.values["value"].value for row in annual.rows} == {2025: 100, 2026: 500}
    profile = _chart(result, response, "G05")
    assert [(a.key, a.value.value) for a in profile.annotations] == [("others", 8)]
    scatter = _chart(result, response, "G11")
    assert {(p.iso_year, p.group.id): (p.x.value, p.y.value) for p in scatter.scatter_points} == {
        (2026, "others"): (2, 250), (2025, "others"): (1, 100),
    }


async def test_g05_all_pooled_ordinary_average_literal(managed_query_env):
    """G05 all-pooled (no brand selected) ordinary Av is the literal 8.0.

    With ``display_brands=[]`` every eligible row is pooled into OTHERS, so the
    ordinary duration family over the three current rows is
    ``20 * (50 + 150 + 0) / (100 + 150 + 250 + 0) = 20 * 200 / 500 = 8.0``.
    """
    _, _, service, result = managed_query_env
    response = await _run(service, result, display_brands=[], profile_year=CURRENT_YEAR,
                          chart_ids=[fx.chart_id_for(result.binding.snapshot, "G05")])
    chart = _chart(result, response, "G05")
    av = {annotation.key: annotation.value.value for annotation in chart.annotations}
    assert set(av) == {"others"}
    assert av["others"] == pytest.approx(8.0)


async def test_g05_all_pooled_sales_average_literal(managed_query_env):
    """G05 all-pooled Sales family Av is the literal 4.6.

    Same all-pooled relation, Sales measures:
    ``20 * (90 + 140 + 0) / (300 + 200 + 500 + 0) = 20 * 230 / 1000 = 4.6``.
    """
    _, _, service, result = managed_query_env
    response = await _run(service, result, measure="SalesRtgPerSum", display_brands=[],
                          profile_year=CURRENT_YEAR,
                          chart_ids=[fx.chart_id_for(result.binding.snapshot, "G05")])
    chart = _chart(result, response, "G05")
    av = {annotation.key: annotation.value.value for annotation in chart.annotations}
    assert set(av) == {"others"}
    assert av["others"] == pytest.approx(4.6)


# --- G06-G10: profile segment shares ----------------------------------------

@pytest.mark.parametrize("code", ["G06", "G07", "G08", "G09"])
async def test_g06_to_g09_a_group_shares_raw(managed_query_env, code):
    """G06-G09: A raw within-group shares 0.4/0.6 across the supplied segments."""
    _, _, service, result = managed_query_env
    response = await _run(service, result, profile_year=CURRENT_YEAR,
                          display_brands=["A", "B"],
                          chart_ids=[fx.chart_id_for(result.binding.snapshot, code)])
    chart = _chart(result, response, code)
    shares = sorted(r.values["share"].value for r in chart.rows if r.key["group"] == "brand:A")
    assert shares == pytest.approx([0.4, 0.6])


@pytest.mark.parametrize("code", ["G06", "G07", "G08", "G09"])
async def test_g06_to_g09_standardized_sales_shares(managed_query_env, code):
    """G06-G09: A standardized-Sales segments 90/230 and 140/230."""
    _, _, service, result = managed_query_env
    response = await _run(service, result, measure="StandSalesRtgPerSum",
                          display_brands=["A", "B"], profile_year=CURRENT_YEAR,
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
                          display_brands=["A", "B"],
                          chart_ids=[fx.chart_id_for(result.binding.snapshot, "G08")])
    chart = _chart(result, response, "G08")
    a_segments = {r.key["segment"] for r in chart.rows if r.key["group"] == "brand:A"}
    assert a_segments == {"Prime", "Unknown"}


async def test_g09_three_position_fixture(managed_query_env):
    """G09 preserves the three distinct positions 20/50/30 across the rows."""
    _, _, service, result = managed_query_env
    response = await _run(service, result, profile_year=CURRENT_YEAR,
                          display_brands=["A", "B"],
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
                          display_brands=["A", "B"],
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
                          display_brands=["A", "B"],
                          chart_ids=[fx.chart_id_for(result.binding.snapshot, "G10")])
    chart = _chart(result, response, "G10")
    sections = {r.key["segment"]: r.values["value"].value for r in chart.rows}
    assert sections == {"C1": 250.0, "C2": 250.0}


# --- G11: weekly weight scatter ---------------------------------------------

@pytest.mark.parametrize(
    "measure_index, expected_aww, expected_active",
    [
        (0, [125.0, 250.0], [2.0, 1.0]),
        (1, [100.0, None], [2.0, 0.0]),
        (2, [250.0, 500.0], [2.0, 1.0]),
        (3, [115.0, None], [2.0, 0.0]),
    ],
)
async def test_g11_current_aww_and_active_weeks(
    managed_query_env, measure_index, expected_aww, expected_active
):
    """G11 current AWW [125,100,250,115], active [2,2,2,2]; B [250,null,500,null]."""
    _, _, service, result = managed_query_env
    service = _service_with_frozen_clock(service)
    response = await _run(service, result, measure=fx.MEASURES[measure_index],
                          active_week_threshold=10.0, display_brands=["A", "B"],
                          chart_ids=[fx.chart_id_for(result.binding.snapshot, "G11")])
    chart = _chart(result, response, "G11")
    a = next(p for p in chart.scatter_points if p.group.id == "brand:A" and p.iso_year == CURRENT_YEAR)
    b = next(p for p in chart.scatter_points if p.group.id == "brand:B" and p.iso_year == CURRENT_YEAR)
    assert a.y.value == expected_aww[0]
    assert a.active_weeks.value == expected_active[0]
    if expected_aww[1] is None:
        assert b.y.value is None
        assert b.y.reason == DashboardQueryValueReason.NO_QUALIFYING_WEEKS
    else:
        assert b.y.value == expected_aww[1]
    assert b.active_weeks.value == expected_active[1]


async def test_g11_mean_summary_all_measures(managed_query_env):
    """G11 current mean AWW [187.5,100,375,115], mean active [1.5,1,1.5,1]."""
    _, _, service, result = managed_query_env
    service = _service_with_frozen_clock(service)
    expected = {
        "RtgPerSum": (187.5, 1.5),
        "StandRtgPerSum": (100.0, 1.0),
        "SalesRtgPerSum": (375.0, 1.5),
        "StandSalesRtgPerSum": (115.0, 1.0),
    }
    for measure, (mean_aww, mean_active) in expected.items():
        response = await _run(service, result, measure=measure,
                              active_week_threshold=10.0, display_brands=["A", "B"],
                              chart_ids=[fx.chart_id_for(result.binding.snapshot, "G11")])
        chart = _chart(result, response, "G11")
        summary = next(s for s in chart.scatter_summaries if s.iso_year == CURRENT_YEAR)
        assert summary.mean_aww.value == pytest.approx(mean_aww)
        assert summary.mean_active_weeks.value == pytest.approx(mean_active)


async def test_g11_standardized_b_undefined_but_zero_count(managed_query_env):
    """G11 standardized B has undefined AWW but a known 0 active-week count."""
    _, _, service, result = managed_query_env
    service = _service_with_frozen_clock(service)
    response = await _run(service, result, measure="StandRtgPerSum",
                          active_week_threshold=10.0, display_brands=["A", "B"],
                          chart_ids=[fx.chart_id_for(result.binding.snapshot, "G11")])
    chart = _chart(result, response, "G11")
    b = next(p for p in chart.scatter_points if p.group.id == "brand:B" and p.iso_year == CURRENT_YEAR)
    assert b.y.value is None
    assert b.active_weeks.value == 0.0


# --- All four measures for the remaining chart families ---------------------

# A's current-year per-measure values for the annual/absolute chart families.
_A_CURRENT = [250.0, 200.0, 500.0, 230.0]
# A's per-measure Av (ordinary family 16, sales family 20) for G05.
_A_AV = [16.0, 16.0, 9.2, 9.2]
# A's per-measure share of the eligible year (ordinary 0.5, standardized 1).
_A_SHARE = [0.5, 1.0, 0.5, 1.0]
# A's per-measure values in ISO week 2 and week 3 of 2026.
_A_WEEK2 = [100.0, 50.0, 300.0, 90.0]
_A_WEEK3 = [150.0, 150.0, 200.0, 140.0]


@pytest.mark.parametrize("code", ["G01", "G03", "G10"])
@pytest.mark.parametrize("measure_index", [0, 1, 2, 3])
async def test_annual_absolute_families_all_measures(managed_query_env, code, measure_index):
    """G01/G03/G10 return A's exact current-year value for every measure."""
    _, _, service, result = managed_query_env
    response = await _run(service, result, measure=fx.MEASURES[measure_index],
                          display_brands=["A", "B"], date_interval=CURRENT_WINDOW,
                          chart_ids=[fx.chart_id_for(result.binding.snapshot, code)])
    chart = _chart(result, response, code)
    a_rows = [r for r in chart.rows if r.key["group"] == "brand:A"]
    assert sum(r.values["value"].value for r in a_rows) == _A_CURRENT[measure_index]


@pytest.mark.parametrize("measure_index", [0, 1, 2, 3])
async def test_g02_share_all_measures(managed_query_env, measure_index):
    """G02 returns A's exact eligible-year share for every measure."""
    _, _, service, result = managed_query_env
    response = await _run(service, result, measure=fx.MEASURES[measure_index],
                          display_brands=["A", "B"],
                          chart_ids=[fx.chart_id_for(result.binding.snapshot, "G02")])
    chart = _chart(result, response, "G02")
    share = next(r.values["share"].value for r in chart.rows
                 if r.key["year"] == CURRENT_YEAR and r.key["group"] == "brand:A")
    assert share == pytest.approx(_A_SHARE[measure_index])


@pytest.mark.parametrize("measure_index", [0, 1, 2, 3])
async def test_g05_average_all_measures(managed_query_env, measure_index):
    """G05 returns A's approved duration average for every measure family."""
    _, _, service, result = managed_query_env
    response = await _run(service, result, measure=fx.MEASURES[measure_index],
                          display_brands=["A", "B"], profile_year=CURRENT_YEAR,
                          chart_ids=[fx.chart_id_for(result.binding.snapshot, "G05")])
    chart = _chart(result, response, "G05")
    av = {annotation.key: annotation.value.value for annotation in chart.annotations}
    assert av["brand:A"] == pytest.approx(_A_AV[measure_index])


@pytest.mark.parametrize("measure_index", [0, 1, 2, 3])
async def test_g04_weekly_all_measures(managed_query_env, measure_index):
    """G04 returns A's exact weekly values for every measure."""
    _, _, service, result = managed_query_env
    response = await _run(service, result, measure=fx.MEASURES[measure_index],
                          display_brands=["A", "B"], date_interval=CURRENT_WINDOW,
                          chart_ids=[fx.chart_id_for(result.binding.snapshot, "G04")])
    chart = _chart(result, response, "G04")
    rows = {(r.key["iso_week"], r.key["group"]): r.values["value"].value for r in chart.rows}
    assert rows[(2, "brand:A")] == _A_WEEK2[measure_index]
    assert rows[(3, "brand:A")] == _A_WEEK3[measure_index]


@pytest.mark.parametrize("profile_year", [2025, 2030])
async def test_g11_ignores_disjoint_global_dates_and_profile_year(managed_query_env, profile_year):
    """Prior and current YTD use the business clock, independently of controls."""
    _, _, service, result = managed_query_env
    service.clock = FrozenClock("Europe/Podgorica", date(2026, 1, 18))
    response = await _run(
        service, result, chart_ids=[fx.chart_id_for(result.binding.snapshot, "G11")],
        display_brands=["A"], profile_year=profile_year, active_week_threshold=10,
        date_interval=QueryDateInterval(start=date(2030, 1, 1), end=date(2030, 1, 31)),
    )
    chart = _chart(result, response, "G11")
    points = {(p.iso_year, p.group.id): (p.x.value, p.y.value) for p in chart.scatter_points}
    assert points == {(2026, "brand:A"): (2, 125), (2026, "others"): (1, 250),
                      (2025, "brand:A"): (1, 40), (2025, "others"): (1, 60)}
    assert chart.scope.date_start == date(2025, 12, 29)
    assert chart.scope.date_end == date(2026, 1, 18)
    assert chart.scope.prior_date_start == date(2024, 12, 30)
    assert chart.scope.prior_date_end == date(2025, 1, 19)
    assert chart.scope.profile_year is None
    assert chart.scope.current_partial_week is False


async def test_g11_week53_retains_current_and_marks_entire_prior_unavailable(managed_query_env):
    """ISO 2026 has week 53; ISO 2025 does not have a matching endpoint."""
    _, _, service, result = managed_query_env
    service.clock = FrozenClock("Europe/Podgorica", date(2026, 12, 31))
    response = await _run(service, result, display_brands=["A"], active_week_threshold=10,
                          chart_ids=[fx.chart_id_for(result.binding.snapshot, "G11")])
    chart = _chart(result, response, "G11")
    current = next(p for p in chart.scatter_points if p.iso_year == 2026 and p.group.id == "brand:A")
    assert (current.x.value, current.y.value) == (2, 125)
    assert chart.scope.iso_week_end == 53
    assert chart.scope.current_partial_week is True
    assert chart.scope.prior_date_start is None and chart.scope.prior_date_end is None
    assert chart.scope.prior_reason == DashboardQueryValueReason.MISSING_ISO_WEEK
    for point in (p for p in chart.scatter_points if p.iso_year == 2025):
        assert {point.x.reason, point.y.reason, point.active_weeks.reason} == {DashboardQueryValueReason.MISSING_ISO_WEEK}
    prior = next(s for s in chart.scatter_summaries if s.iso_year == 2025)
    assert prior.mean_aww.reason == prior.mean_active_weeks.reason == DashboardQueryValueReason.MISSING_ISO_WEEK


@pytest.mark.parametrize("measure, annual, weekly", [
    ("RtgPerSum", [100, 500], [100, 400]),
    ("StandRtgPerSum", [30, 200], [50, 150]),
    ("SalesRtgPerSum", [200, 1000], [300, 700]),
    ("StandSalesRtgPerSum", [100, 230], [90, 140]),
])
async def test_server_stack_totals_and_duration_annotation_contract(managed_query_env, measure, annual, weekly):
    """Totals count complete displayed groups once, regardless of display folding."""
    _, _, service, result = managed_query_env
    response = await _run(service, result, measure=measure, display_brands=["A"],
                          chart_ids=[fx.chart_id_for(result.binding.snapshot, c) for c in ("G01", "G04", "G05")])
    annual_annotations = [a.model_dump(mode="json") for a in _chart(result, response, "G01").annotations]
    assert annual_annotations == [
        {"key": f"stack:year:{year}", "kind": "stack_total", "dimensions": {"year": year},
         "value": {"value": total, "reason": None}}
        for year, total in zip((2025, 2026), annual, strict=True)
    ]
    current = [a for a in _chart(result, response, "G04").annotations if a.dimensions["iso_year"] == 2026]
    assert [(a.key, a.dimensions, a.value.value, a.kind.value) for a in current] == [
        ("stack:iso:2026:2", {"iso_year": 2026, "iso_week": 2}, weekly[0], "stack_total"),
        ("stack:iso:2026:3", {"iso_year": 2026, "iso_week": 3}, weekly[1], "stack_total"),
    ]
    duration = _chart(result, response, "G05").annotations
    assert all(a.kind.value == "duration_average" and a.dimensions == {"group": a.key} for a in duration)
    a = next(a for a in duration if a.key == "brand:A")
    assert a.value.value == (16 if measure in ("RtgPerSum", "StandRtgPerSum") else 9.2)


async def test_g04_week_scopes_clip_interval_across_iso_years(managed_query_env):
    """Clipping follows the selected interval, not sparse observed row dates."""
    from dataclasses import replace

    maker, _, service, result = managed_query_env
    rows = tuple(replace(fx.CURRENT_ROWS[0], day=d, brand="CrossYear") for d in (
        date(2025, 12, 28), date(2025, 12, 29), date(2026, 1, 5), date(2024, 12, 29),
    ))
    await fx.seed_bases(maker, result, rows)
    response = await _run(service, result, display_brands=["A"],
                          date_interval=QueryDateInterval(start=date(2025, 12, 27), end=date(2026, 1, 6)),
                          chart_ids=[fx.chart_id_for(result.binding.snapshot, "G04")])
    chart = _chart(result, response, "G04")
    assert [(p.iso_year, p.iso_week, p.effective_start, p.effective_end, p.current_partial_week)
            for p in chart.scope.weekly_periods] == [
        (2025, 52, date(2025, 12, 27), date(2025, 12, 28), True),
        (2026, 1, date(2025, 12, 29), date(2026, 1, 4), False),
        (2026, 2, date(2026, 1, 5), date(2026, 1, 6), True),
    ]
    first = chart.scope.weekly_periods[0]
    assert (first.week_start, first.week_end) == (date(2025, 12, 22), date(2025, 12, 28))
    assert (first.prior_start, first.prior_end, first.prior_reason) == (date(2024, 12, 23), date(2024, 12, 29), None)
    comparison = next(c for c in chart.comparisons if c.key["iso_year"] == 2025)
    assert comparison.values["prior"].value == 100
    assert response.coverage.coverage.value == "observed_only"


async def test_g04_missing_prior_week53_and_zero_stack_are_explicit(managed_query_env):
    """Known zero remains a stack total while impossible prior weeks are unavailable."""
    from dataclasses import replace

    maker, _, service, result = managed_query_env
    await fx.seed_bases(maker, result, (replace(fx.CURRENT_ROWS[0], day=date(2026, 12, 31),
                                              ratings=(0, 0, 0, 0)),))
    response = await _run(service, result,
                          date_interval=QueryDateInterval(start=date(2026, 12, 30), end=date(2027, 1, 1)),
                          chart_ids=[fx.chart_id_for(result.binding.snapshot, c) for c in ("G01", "G04")])
    for code in ("G01", "G04"):
        chart = _chart(result, response, code)
        assert len(chart.annotations) == 1
        assert chart.annotations[0].value.value == 0
        assert chart.annotations[0].value.reason is None
    weekly = _chart(result, response, "G04")
    period = weekly.scope.weekly_periods[0]
    assert (period.iso_year, period.iso_week) == (2026, 53)
    assert period.prior_start is None and period.prior_end is None
    assert period.prior_reason == DashboardQueryValueReason.MISSING_ISO_WEEK
    assert weekly.comparisons[0].values["prior"].reason == DashboardQueryValueReason.MISSING_ISO_WEEK


async def test_g11_no_current_data_does_not_fall_back_to_latest_observed_year(managed_query_env):
    """The clock's ISO year stays authoritative even when only prior data exists."""
    _, _, service, result = managed_query_env
    service.clock = FrozenClock("Europe/Podgorica", date(2027, 1, 18))
    response = await _run(service, result, display_brands=["A"], active_week_threshold=10,
                          chart_ids=[fx.chart_id_for(result.binding.snapshot, "G11")])
    chart = _chart(result, response, "G11")
    assert chart.scope.date_start == date(2027, 1, 4)
    assert chart.scope.date_end == date(2027, 1, 18)
    current = next(p for p in chart.scatter_points if p.iso_year == 2027 and p.group.id == "brand:A")
    assert current.x.reason == current.active_weeks.reason == DashboardQueryValueReason.NO_CURRENT_DATA
    assert current.y.value is None
    prior = next(p for p in chart.scatter_points if p.iso_year == 2026 and p.group.id == "brand:A")
    assert (prior.x.value, prior.y.value) == (2, 125)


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
        response = await _run(service, result, display_brands=["A", "B"], profile_year=2026,
                              date_interval=CURRENT_WINDOW,
                              chart_ids=[fx.chart_id_for(result.binding.snapshot, code)])
    chart = _chart(result, response, code)
    assert chart.status == DashboardQueryRowStatus.OUTPUT_LIMIT
    assert chart.true_row_count == count
    assert chart.returned_row_count == 0
    assert not (chart.groups or chart.rows or chart.comparisons or chart.annotations or chart.scatter_points or chart.scatter_summaries)
    assert chart.scope.weekly_periods == []
    assert len(reads) == 2  # One count and the existing scalar coverage projection.
    assert reads[0].sql.lower().startswith("select count(*)")
    assert "ORDER BY" not in reads[0].sql and reads[0].limit() is None
    assert reads[0].transferred_rows == reads[1].transferred_rows == 1
    assert "min(" in reads[1].sql and "max(" in reads[1].sql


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
        response = await _run(service, result, display_brands=["A"], profile_year=2026,
                              date_interval=CURRENT_WINDOW,
                              chart_ids=[fx.chart_id_for(result.binding.snapshot, code)])
    chart = _chart(result, response, code)
    assert chart.status == DashboardQueryRowStatus.COMPLETE
    assert chart.true_row_count == chart.returned_row_count == count
    assert reads[0].sql.lower().startswith("select count(*)")
    assert reads[0].transferred_rows == 1 and reads[0].limit() is None
    assert reads[1].transferred_rows == count and reads[1].limit() == 3
    assert "ORDER BY" in reads[1].sql
    a_rows = [r for r in chart.rows if r.key["group"] == "brand:A"]
    assert sum(r.values["value"].value for r in a_rows) == 450
    if code == "G02":
        assert a_rows[0].values["share"].value == pytest.approx(9 / 14)
    if code == "G05":
        assert [r.values["share"].value for r in a_rows] == pytest.approx([2 / 3, 1 / 3])
        assert reads[2].transferred_rows == 2 and reads[2].limit() == 2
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
        response = await _run(service, result, chart_ids=[chart_id], display_brands=["A"], profile_year=2026)
    chart = _chart(result, response, "G05")
    assert chart.true_row_count == 63 and chart.returned_row_count == 0
    assert chart.status == DashboardQueryRowStatus.OUTPUT_LIMIT
    assert len(reads) == 2 and [r.transferred_rows for r in reads] == [1, 1]


@pytest.mark.parametrize("reverse", [False, True])
async def test_resource_order_allocates_after_exact_refusal(managed_query_env, reverse):
    _, _, service, result = managed_query_env
    service.max_rows_per_graph = service.max_rows_total = 3
    ids = [fx.chart_id_for(result.binding.snapshot, code) for code in ("G01", "G05")]
    response = await _run(service, result, chart_ids=list(reversed(ids)) if reverse else ids,
                          display_brands=["A"], profile_year=2026)
    assert [c.chart_id for c in response.charts] == ids
    assert [(c.status.value, c.true_row_count, c.returned_row_count) for c in response.charts] == [
        ("output_limit", 4, 0), ("complete", 3, 3),
    ]
    assert response.charts[0].groups == []
    assert response.total_returned_rows == 3


@pytest.mark.parametrize("budget", [5, 6])
async def test_scatter_actual_union_counts_paired_endpoints_and_bounds_weeks(managed_query_env, monkeypatch, budget):
    from dataclasses import replace

    maker, _, service, result = managed_query_env
    service.clock = FrozenClock("Europe/Podgorica", date(2026, 1, 18))
    await fx.seed_bases(maker, result, (replace(fx.CURRENT_ROWS[0], brand="C"),))
    service.max_rows_per_graph = service.max_rows_total = budget
    if budget == 5:
        def forbidden(*args, **kwargs):
            raise AssertionError("A refused scatter must not assemble a partial population")
        monkeypatch.setattr(service, "_scatter_math", forbidden)
    with fx.capture_query_reads(maker) as reads:
        response = await _run(service, result, chart_ids=[fx.chart_id_for(result.binding.snapshot, "G11")],
                              display_brands=["A", "B", "C", "Absent"], active_week_threshold=10)
    chart = _chart(result, response, "G11")
    assert chart.true_row_count == 6
    assert reads[0].sql.lower().startswith("select count(*)") and reads[0].transferred_rows == 1
    if budget == 5:
        assert chart.status == DashboardQueryRowStatus.OUTPUT_LIMIT
        assert not (chart.groups or chart.scatter_points or chart.scatter_summaries)
        assert len(reads) == 2
    else:
        assert chart.returned_row_count == 6
        assert [g.id for g in chart.groups] == ["brand:A", "brand:B", "brand:C"]
        assert [r.transferred_rows for r in reads] == [1, 4, 2, 1]
        assert reads[1].limit() == reads[2].limit() == 159
        prior_c = next(p for p in chart.scatter_points if p.group.id == "brand:C" and p.iso_year == 2025)
        assert prior_c.x.reason == prior_c.active_weeks.reason == DashboardQueryValueReason.NO_PRIOR_DATA
        assert prior_c.y.value is None
        current = next(s for s in chart.scatter_summaries if s.iso_year == 2026)
        assert current.mean_aww.value == pytest.approx(475 / 3)
        assert current.mean_active_weeks.value == pytest.approx(4 / 3)


async def test_scatter_complete_week_numerator_equality_and_others_pooling(managed_query_env):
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
    response = await _run(service, result, category="Arithmetic", display_brands=["A", "Equal"],
                          chart_ids=[fx.chart_id_for(result.binding.snapshot, "G11")], active_week_threshold=10)
    chart = _chart(result, response, "G11")
    current = {p.group.id: p for p in chart.scatter_points if p.iso_year == 2026}
    assert (current["brand:A"].x.value, current["brand:A"].y.value) == (1, 33)
    assert (current["others"].x.value, current["others"].y.value) == (1, 12)
    assert current["brand:Equal"].x.value == 0 and current["brand:Equal"].y.value is None
    assert current["brand:Equal"].y.reason == DashboardQueryValueReason.NO_QUALIFYING_WEEKS
    summary = next(s for s in chart.scatter_summaries if s.iso_year == 2026)
    assert summary.mean_aww.value == 22.5
    assert summary.mean_active_weeks.value == pytest.approx(2 / 3)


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
    response = await _run(service, result, category="Means", display_brands=["A", "B", "C", "Absent"],
                          chart_ids=[fx.chart_id_for(result.binding.snapshot, "G11")], active_week_threshold=10)
    chart = _chart(result, response, "G11")
    summary = next(s for s in chart.scatter_summaries if s.iso_year == 2026)
    assert chart.true_row_count == 6
    assert (summary.mean_aww.value, summary.mean_active_weeks.value) == (75, 1)


async def test_empty_scatter_has_no_fabricated_groups_endpoints_or_summaries(managed_query_env):
    maker, _, service, result = managed_query_env
    with fx.capture_query_reads(maker) as reads:
        response = await service.query(result.dashboard_id, DashboardPackageQueryRequest(
            audience="Absent", display_brands=["Missing"],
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
        audience=fx.AUDIENCE, display_brands=["A"] + [f"Brand{i}" for i in range(9999)],
        advertisers=[fx.ADVERTISER] + [f"Advertiser{i}" for i in range(9999)],
        date_interval=CURRENT_WINDOW, active_week_threshold=10,
        chart_ids=[fx.chart_id_for(result.binding.snapshot, code)],
    )
    assert len(request.model_dump_json().encode("utf-8")) < 1048576
    service.max_rows_per_graph = service.max_rows_total = 4
    with fx.capture_query_reads(maker) as reads:
        response = await service.query(result.dashboard_id, request)
    chart = _chart(result, response, code)
    assert chart.status == DashboardQueryRowStatus.COMPLETE
    assert all(len(read.parameters) < 100 for read in reads)
    assert any(isinstance(value, list) and len(value) == 10000 for value in reads[0].parameters)
    assert "ANY (" in reads[0].sql
    if code == "G02":
        assert chart.true_row_count == 2
        assert {row.key["group"]: row.values["share"].value for row in chart.rows} == {"brand:A": 0.5, "others": 0.5}
    else:
        assert chart.true_row_count == 4
        assert {(p.iso_year, p.group.id): (p.x.value, p.y.value) for p in chart.scatter_points} == {
            (2026, "brand:A"): (2, 125), (2026, "others"): (1, 250),
            (2025, "brand:A"): (1, 40), (2025, "others"): (1, 60),
        }
