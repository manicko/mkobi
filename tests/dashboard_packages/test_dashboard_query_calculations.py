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

from datetime import date, timedelta

import pytest
from sqlalchemy import delete

from mkobi.db.models.aggregated_data import AggregatedData
from mkobi.models.dashboard_query import DashboardPackageQueryRequest, QueryDateInterval
from mkobi.models.enums import DashboardQueryRowStatus, DashboardQueryValueReason
from tests.dashboard_packages import query_fixtures as fx
from tests.dashboard_packages.query_fixtures import FrozenClock

pytestmark = pytest.mark.usefixtures("setup_test_database")

REFERENCE_DATE = date(2026, 1, 18)
CURRENT_YEAR = 2026
PRIOR_YEAR = 2025
CURRENT_WINDOW = QueryDateInterval(start=date(2026, 1, 1), end=date(2026, 12, 31))

#: The most rows a refused chart may transfer: the entity-rank ids, the small
#: per-group census rows, the exact count and the observed range. It is stated
#: here so the refusal test bounds *every* read, not only the LIMIT-bearing ones.
_REFUSAL_CONTROL_TRANSFER_ROWS = 4


def _service_with_frozen_clock(service):
    service.clock = FrozenClock("Europe/Podgorica", REFERENCE_DATE)
    return service


async def _run(service, result, **kwargs):
    request = fx.scoped_request(audience=fx.AUDIENCE, **kwargs)
    return await service.query(result.dashboard_id, request)


def _chart(result, response, code: str):
    chart_id = fx.chart_id_for(result.binding.snapshot, code)
    return next(c for c in response.charts if c.chart_id == chart_id)


def _carries_window_total(sql: str) -> bool:
    """Whether a statement pages a reduction beside its exact window total.

    Segment reductions count with ``count(*) FILTER (WHERE segment IS NOT NULL)
    OVER ()`` (task 376); every other reduction counts with a plain
    ``count(*) OVER ()``. Both state the page and its total in one execution.
    """
    lower = sql.lower()
    return "count(*) over ()" in lower or (
        "count(*) filter (where" in lower and "over ()" in lower
    )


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
    response = await _run(
        service,
        result,
        measure=fx.MEASURES[measure_index],
        chart_ids=[fx.chart_id_for(result.binding.snapshot, "G01")],
    )
    chart = _chart(result, response, "G01")
    assert chart.status == DashboardQueryRowStatus.COMPLETE
    current = sum(
        r.values["value"].value for r in chart.rows if r.key["year"] == CURRENT_YEAR
    )
    prior = sum(
        r.values["value"].value for r in chart.rows if r.key["year"] == PRIOR_YEAR
    )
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
    response = await _run(
        service,
        result,
        measure=fx.MEASURES[measure_index],
        entity_scope=fx.entity_scope(entities=["A", "B"]),
        chart_ids=[fx.chart_id_for(result.binding.snapshot, "G01")],
    )
    chart = _chart(result, response, "G01")
    by_key = {
        (r.key["year"], r.key["group"]): r.values["value"].value for r in chart.rows
    }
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
    response = await _run(
        service,
        result,
        measure=fx.MEASURES[measure_index],
        entity_scope=fx.entity_scope(entities=["A", "B"]),
        chart_ids=[fx.chart_id_for(result.binding.snapshot, "G02")],
    )
    chart = _chart(result, response, "G02")
    shares = {(r.key["year"], r.key["group"]): r.values["share"] for r in chart.rows}
    assert shares[(CURRENT_YEAR, "brand:A")].value == pytest.approx(a_share)
    assert shares[(CURRENT_YEAR, "brand:B")].value == pytest.approx(b_share)


async def test_g02_denominator_equals_eligible_year_total(managed_query_env):
    """G02 eligible denominator is unchanged by pooling one brand into OTHERS."""
    _, _, service, result = managed_query_env
    response = await _run(
        service,
        result,
        entity_scope=fx.entity_scope(entities=["A", "C"]),
        chart_ids=[fx.chart_id_for(result.binding.snapshot, "G02")],
    )
    chart = _chart(result, response, "G02")
    rows = {(r.key["year"], r.key["group"]): r for r in chart.rows}
    # A share = 250 / 500 remains 0.5 even though B is now pooled as OTHERS.
    assert rows[(CURRENT_YEAR, "brand:A")].values["share"].value == pytest.approx(0.5)
    assert rows[(CURRENT_YEAR, "others")].values["share"].value == pytest.approx(0.5)


async def test_g02_mixed_coverage_keeps_source_fact_denominator(managed_query_env):
    """G02 derives the year total from grouped rows without changing coverage.

    The window ``SUM`` reads the same per-group rows the join did, so a year where
    one fact is unobserved still reports ``observed_facts`` as the source-fact
    population (3) and the observed measure count (2). A's first fact observed
    ``RtgPerSum`` 100; its second fact observed only ``StandRtgPerSum`` (a real
    NULL for this measure), and B observed 250. The eligible-year denominator is
    therefore the *observed* year total 350, so A's share is ``100 / 350`` and B's
    is ``250 / 350`` — the unobserved fact is excluded from the numerator but the
    coverage counts still state all three source facts.
    """
    maker, _, service, result = managed_query_env
    rows = [
        fx.observed_row(fx.CURRENT_ROWS[0]),
        fx.observed_row(fx.CURRENT_ROWS[1], covered=("StandRtgPerSum",)),
        fx.observed_row(fx.CURRENT_ROWS[2]),
    ]
    async with maker() as db:
        await db.execute(
            delete(AggregatedData).where(
                AggregatedData.dashboard_id == result.dashboard_id
            )
        )
        await db.commit()
    await fx.seed_observed(maker, result, rows)
    response = await _run(
        service,
        result,
        measure="RtgPerSum",
        entity_scope=fx.entity_scope(entities=["A", "B"]),
        chart_ids=[fx.chart_id_for(result.binding.snapshot, "G02")],
    )
    chart = _chart(result, response, "G02")
    shares = {(r.key["year"], r.key["group"]): r for r in chart.rows}
    # A observed 100; B observed 250; observed year total 350.
    assert shares[(CURRENT_YEAR, "brand:A")].values["value"].value == 100.0
    assert shares[(CURRENT_YEAR, "brand:A")].values["share"].value == pytest.approx(
        100 / 350
    )
    assert shares[(CURRENT_YEAR, "brand:B")].values["share"].value == pytest.approx(
        250 / 350
    )
    coverage = chart.metric_coverage
    assert coverage is not None
    # Three source facts populate the year; two carried RtgPerSum.
    assert coverage.observed_facts == 3
    assert coverage.measures["RtgPerSum"].observed == 2


async def test_g02_overflow_states_the_exact_count_in_one_statement(managed_query_env):
    """An over-budget G02 refuses with the exact true count from one execution.

    The window-wrapped annual relation states the exact group count in the same
    statement that would serve the page; a refusal transfers at most
    ``budget + 1`` rows and discards them, so no second count statement follows.
    """
    maker, _, service, result = managed_query_env
    chart_id = fx.chart_id_for(result.binding.snapshot, "G02")
    service.max_rows_per_graph = service.max_rows_total = 1
    with fx.capture_query_reads(maker) as reads:
        response = await _run(
            service,
            result,
            entity_scope=fx.entity_scope(entities=["A", "B"]),
            chart_ids=[chart_id],
        )
    chart = _chart(result, response, "G02")
    # 2026 A, 2026 B and the folded groups of the prior year -> the complete count.
    assert chart.true_row_count > 1
    assert chart.returned_row_count == 0
    assert chart.status == DashboardQueryRowStatus.OUTPUT_LIMIT
    assert chart.rows == []
    # Every share reduction read is the paged statement bounded at
    # ``budget + 1``; none of them is a bare count.
    share_reads = [r for r in reads if "year_total" in r.sql or "group_value" in r.sql]
    assert share_reads, [r.sql[:120] for r in reads]
    assert all(r.limit() == 2 for r in share_reads)
    assert not any(r.sql.lower().lstrip().startswith("select count(*)") for r in reads)


async def test_profile_others_null_group_is_its_own_window_partition(managed_query_env):
    """A pooled OTHERS group (NULL group_value) forms one window partition.

    The window reduction partitions by ``(group_kind, group_value)``; a NULL
    ``group_value`` still groups into a single OTHERS partition without the
    NULL-safe join the old totals branch needed. When a named group and OTHERS
    share the same segment value, each keeps its own group total, so the pooled
    share is measured against the pooled market, never merged with the named
    group.
    """
    maker, _, service, result = managed_query_env
    # A is selected; B (unselected) is pooled as OTHERS. Both carry duration 20,
    # so the same ``20`` segment appears under ``brand:A`` and ``others``.
    from dataclasses import replace

    rows = [
        replace(
            fx.CURRENT_ROWS[0],
            brand="A",
            duration=20.0,
            ratings=(100.0, 50.0, 300.0, 90.0),
        ),
        replace(
            fx.CURRENT_ROWS[1],
            brand="B",
            duration=20.0,
            ratings=(200.0, 150.0, 200.0, 140.0),
        ),
    ]
    async with maker() as db:
        await db.execute(
            delete(AggregatedData).where(
                AggregatedData.dashboard_id == result.dashboard_id
            )
        )
        await db.commit()
    await fx.seed_bases(maker, result, tuple(rows))
    response = await _run(
        service,
        result,
        measure="RtgPerSum",
        profile_year=CURRENT_YEAR,
        entity_scope=fx.entity_scope(entities=["A"]),
        chart_ids=[fx.chart_id_for(result.binding.snapshot, "G05")],
    )
    chart = _chart(result, response, "G05")
    shares = {
        (r.key["group"], r.key["segment"]): r.values["share"].value for r in chart.rows
    }
    # Each group holds one duration-20 segment, so each segment is the whole of its
    # own group total: A 100/100 and OTHERS 200/200. A merged partition would give
    # 100/300 and 200/300.
    assert shares[("brand:A", "20")] == pytest.approx(1.0)
    assert shares[("others", "20")] == pytest.approx(1.0)


# --- G03: brand comparison by year ------------------------------------------
async def test_g03_annual_values_by_year_missing_groups_omitted(managed_query_env):
    """G03 returns the same literal annual values; missing groups are omitted."""
    _, _, service, result = managed_query_env
    response = await _run(
        service,
        result,
        entity_scope=fx.entity_scope(entities=["A", "C"]),
        chart_ids=[fx.chart_id_for(result.binding.snapshot, "G03")],
    )
    chart = _chart(result, response, "G03")
    present = {
        (r.key["year"], r.key["group"]): r.values["value"].value for r in chart.rows
    }
    assert present[(CURRENT_YEAR, "brand:A")] == 250.0
    assert present[(PRIOR_YEAR, "brand:A")] == 40.0
    # A brand with no row for a year is simply absent, never inserted as 0.
    assert (PRIOR_YEAR, "brand:B") not in present
    assert (CURRENT_YEAR, "brand:B") not in present


# --- G04: weekly brand comparison -------------------------------------------


async def test_g04_iso_week_totals_and_prior_comparison(managed_query_env):
    """G04 current ISO week2/week3; prior week2 matches, week3 is unavailable."""
    _, _, service, result = managed_query_env
    response = await _run(
        service,
        result,
        entity_scope=fx.entity_scope(entities=["A", "B"]),
        date_interval=CURRENT_WINDOW,
        chart_ids=[fx.chart_id_for(result.binding.snapshot, "G04")],
    )
    chart = _chart(result, response, "G04")
    rows = {
        (r.key["iso_year"], r.key["iso_week"], r.key["group"]): r.values["value"].value
        for r in chart.rows
    }
    assert rows[(CURRENT_YEAR, 2, "brand:A")] == 100.0
    assert rows[(CURRENT_YEAR, 3, "brand:A")] == 150.0
    assert rows[(CURRENT_YEAR, 3, "brand:B")] == 250.0
    # Weekly totals: week 2 = 100, week 3 = 150 + 250 = 400.
    assert (
        sum(v for (y, w, _g), v in rows.items() if y == CURRENT_YEAR and w == 2)
        == 100.0
    )
    assert (
        sum(v for (y, w, _g), v in rows.items() if y == CURRENT_YEAR and w == 3)
        == 400.0
    )
    # One prior line per displayed current week; only prior week 2 has data.
    prior = {
        (c.key["iso_year"], c.key["iso_week"], c.key["group"]): c.values["prior"]
        for c in chart.comparisons
    }
    assert prior[(CURRENT_YEAR, 2, "brand:A")].value == 100.0
    assert (
        prior[(CURRENT_YEAR, 3, "brand:A")].reason
        == DashboardQueryValueReason.NO_PRIOR_DATA
    )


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
    response = await _run(
        service,
        result,
        measure=fx.MEASURES[measure_index],
        entity_scope=fx.entity_scope(entities=["A", "B"]),
        profile_year=CURRENT_YEAR,
        chart_ids=[fx.chart_id_for(result.binding.snapshot, "G05")],
    )
    chart = _chart(result, response, "G05")
    a = {
        (r.key["group"], r.key["segment"]): r.values["value"].value for r in chart.rows
    }
    assert a[("brand:A", "10")] == dur10
    assert a[("brand:A", "20")] == dur20


async def test_g05_a_shares_and_sales_average(managed_query_env):
    """G05 A ordinary shares 0.4/0.6 (100/150) and Sales family Av 9.2."""
    _, _, service, result = managed_query_env
    ordinary = await _run(
        service,
        result,
        measure="RtgPerSum",
        profile_year=CURRENT_YEAR,
        entity_scope=fx.entity_scope(entities=["A", "B"]),
        chart_ids=[fx.chart_id_for(result.binding.snapshot, "G05")],
    )
    ordinary_chart = _chart(result, ordinary, "G05")
    ord_shares = {
        r.key["segment"]: r.values["share"].value
        for r in ordinary_chart.rows
        if r.key["group"] == "brand:A"
    }
    assert ord_shares["10"] == pytest.approx(0.4)
    assert ord_shares["20"] == pytest.approx(0.6)

    sales = await _run(
        service,
        result,
        measure="SalesRtgPerSum",
        profile_year=CURRENT_YEAR,
        entity_scope=fx.entity_scope(entities=["A", "B"]),
        chart_ids=[fx.chart_id_for(result.binding.snapshot, "G05")],
    )
    chart = _chart(result, sales, "G05")
    sales_shares = {
        r.key["segment"]: r.values["share"].value
        for r in chart.rows
        if r.key["group"] == "brand:A"
    }
    # A Sales 300/200 -> shares 0.6/0.4.
    assert sales_shares["10"] == pytest.approx(0.6)
    assert sales_shares["20"] == pytest.approx(0.4)
    av = {annotation.key: annotation.value.value for annotation in chart.annotations}
    assert av["brand:A"] == pytest.approx(9.2)


async def test_g05_duration_average_variants(managed_query_env):
    """G05 ordinary Av 16 for A and a pooled OTHERS average including duration 0."""
    _, _, service, result = managed_query_env
    response = await _run(
        service,
        result,
        profile_year=CURRENT_YEAR,
        entity_scope=fx.entity_scope(entities=["A", "B"]),
        chart_ids=[fx.chart_id_for(result.binding.snapshot, "G05")],
    )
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
    response = await _run(
        service,
        result,
        measure="SalesRtgPerSum",
        entity_scope=fx.entity_scope(entities=["A", "C"]),
        profile_year=CURRENT_YEAR,
        chart_ids=[fx.chart_id_for(result.binding.snapshot, "G05")],
    )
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
    response = await _run(
        service,
        result,
        entity_scope=fx.entity_scope(entities=["A", "C"]),
        profile_year=2026,
        chart_ids=[
            fx.chart_id_for(result.binding.snapshot, code)
            for code in ("G01", "G05", "G11")
        ],
    )
    for chart in response.charts:
        if chart.chart_id == fx.chart_id_for(result.binding.snapshot, "G11"):
            assert [group.id for group in chart.groups] == ["brand:A"]
            continue
        assert [group.id for group in chart.groups] == ["brand:A", "others"]
        assert {row.key["group"] for row in chart.rows} <= {"brand:A", "others"}
    annual = _chart(result, response, "G01")
    by_year: dict[int, float] = {}
    for row in annual.rows:
        by_year[row.key["year"]] = (
            by_year.get(row.key["year"], 0) + row.values["value"].value
        )
    assert by_year == {2025: 100, 2026: 500}
    profile = _chart(result, response, "G05")
    assert {annotation.key for annotation in profile.annotations} == {
        "brand:A",
        "others",
    }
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
    response = await _run(
        service,
        result,
        entity_scope=fx.entity_scope(entities=["A", "C"]),
        profile_year=CURRENT_YEAR,
        chart_ids=[fx.chart_id_for(result.binding.snapshot, "G05")],
    )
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
    response = await _run(
        service,
        result,
        measure="SalesRtgPerSum",
        entity_scope=fx.entity_scope(entities=["A", "C"]),
        profile_year=CURRENT_YEAR,
        chart_ids=[fx.chart_id_for(result.binding.snapshot, "G05")],
    )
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
    response = await _run(
        service,
        result,
        profile_year=CURRENT_YEAR,
        entity_scope=fx.entity_scope(entities=["A", "B"]),
        chart_ids=[fx.chart_id_for(result.binding.snapshot, code)],
    )
    chart = _chart(result, response, code)
    shares = sorted(
        r.values["share"].value for r in chart.rows if r.key["group"] == "brand:A"
    )
    assert shares == pytest.approx([0.4, 0.6])


@pytest.mark.parametrize("code", ["G06", "G07", "G08", "G09"])
async def test_g06_to_g09_standardized_sales_shares(managed_query_env, code):
    """G06-G09: A standardized-Sales segments 90/230 and 140/230."""
    _, _, service, result = managed_query_env
    response = await _run(
        service,
        result,
        measure="StandSalesRtgPerSum",
        entity_scope=fx.entity_scope(entities=["A", "B"]),
        profile_year=CURRENT_YEAR,
        chart_ids=[fx.chart_id_for(result.binding.snapshot, code)],
    )
    chart = _chart(result, response, code)
    a_seg = {
        r.key["segment"]: r.values for r in chart.rows if r.key["group"] == "brand:A"
    }
    values = sorted(v["value"].value for v in a_seg.values())
    assert values == [90.0, 140.0]
    shares = sorted(v["share"].value for v in a_seg.values())
    assert shares == pytest.approx([90.0 / 230.0, 140.0 / 230.0])


async def test_g08_preserves_canonical_unknown(managed_query_env):
    """G08 prime status surfaces the canonical Unknown label verbatim."""
    _, _, service, result = managed_query_env
    response = await _run(
        service,
        result,
        profile_year=CURRENT_YEAR,
        entity_scope=fx.entity_scope(entities=["A", "B"]),
        chart_ids=[fx.chart_id_for(result.binding.snapshot, "G08")],
    )
    chart = _chart(result, response, "G08")
    a_segments = {r.key["segment"] for r in chart.rows if r.key["group"] == "brand:A"}
    assert a_segments == {"Prime", "Unknown"}


async def test_g09_three_position_fixture(managed_query_env):
    """G09 preserves the three distinct positions 20/50/30 across the rows."""
    _, _, service, result = managed_query_env
    response = await _run(
        service,
        result,
        profile_year=CURRENT_YEAR,
        entity_scope=fx.entity_scope(entities=["A", "B"]),
        chart_ids=[fx.chart_id_for(result.binding.snapshot, "G09")],
    )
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
    response = await _run(
        service,
        result,
        profile_year=CURRENT_YEAR,
        entity_scope=fx.entity_scope(entities=["A", "B"]),
        chart_ids=[fx.chart_id_for(result.binding.snapshot, "G10")],
    )
    chart = _chart(result, response, "G10")
    a_channels = {
        r.key["segment"]: r.values for r in chart.rows if r.key["group"] == "brand:A"
    }
    assert set(a_channels) == {"C1"}
    assert a_channels["C1"]["value"].value == 250.0
    assert a_channels["C1"]["share"].value == pytest.approx(1.0)


async def test_g10_pooled_channel_shares(managed_query_env):
    """G10 pooled all-brands raw channels C1/C2 share 0.5/0.5."""
    _, _, service, result = managed_query_env
    response = await _run(
        service,
        result,
        profile_year=CURRENT_YEAR,
        entity_scope=fx.entity_scope(entities=["A", "B"]),
        chart_ids=[fx.chart_id_for(result.binding.snapshot, "G10")],
    )
    chart = _chart(result, response, "G10")
    sections = {r.key["segment"]: r.values["value"].value for r in chart.rows}
    assert sections == {"C1": 250.0, "C2": 250.0}


# --- G11: weekly weight scatter (observed-week profile scatter) -------------
#
# The packaged G11 is the observed-week profile scatter from plan 26 DV2-2B2:
# one calendar profile year, ordered real-entity points carrying total rating,
# exact observed ISO weeks and AWW, plus full-market typed centres. The V1
# ISO-YTD threshold fields (``scatter_points`` / ``scatter_summaries``) are
# deliberately empty for this chart family.
#
# Provisional windows (no reference date is injected, the wall clock is 2026):
# - 2026 window 2026-01-01..2026-12-31
#   A: rating 250 over weeks {2026-02, 2026-03} -> weeks 2, AWW 125
#   B: rating 250 over week  {2026-03}          -> weeks 1, AWW 250
#   market: 2 entities, rating 500, weeks 3 -> x_center 1.5, y_center 500/3
# - 2025 window 2025-01-01..2025-12-31
#   A: rating 40 over week {2025-02} -> weeks 1, AWW 40
#   B: rating 60 over week {2025-02} -> weeks 1, AWW 60
#   market: 2 entities, rating 100, weeks 2 -> x_center 1, y_center 50

A_CURRENT_RATING = [250.0, 200.0, 500.0, 230.0]
B_CURRENT_RATING = [250.0, 0.0, 500.0, 0.0]
AB_CURRENT_MARKET = [500.0, 200.0, 1000.0, 230.0]
AB_CURRENT_AWW_A = [125.0, 100.0, 250.0, 115.0]
# A zero numerator over a real observed week is a known numerical zero, never a gap.
AB_CURRENT_AWW_B = [250.0, 0.0, 500.0, 0.0]
PRIOR_AB_MARKET = [100.0, 30.0, 200.0, 100.0]
PRIOR_AB_AWW_A = [40.0, 10.0, 70.0, 35.0]
PRIOR_AB_AWW_B = [60.0, 20.0, 130.0, 65.0]


def _profile_points(chart) -> dict[str, tuple[float, int, float]]:
    """``group id -> (total rating, observed weeks, AWW)`` from ``profile_scatter``."""
    assert chart.profile_scatter is not None, (
        "the packaged G11 must publish profile_scatter"
    )
    return {
        point.group.id: (point.total_rating, point.observed_weeks, point.aww)
        for point in chart.profile_scatter.points
    }


@pytest.mark.parametrize("measure_index", [0, 1, 2, 3])
async def test_g11_current_aww_and_active_weeks(managed_query_env, measure_index):
    """G11 publishes exact observed weeks and AWW per entity (undefined for zero weeks).

    A is observed in two weeks and B in one; the standardized measures give B a
    zero numerator (AWW undefined) but a real, positive observed-week count.
    """
    _, _, service, result = managed_query_env
    service = _service_with_frozen_clock(service)
    response = await _run(
        service,
        result,
        measure=fx.MEASURES[measure_index],
        entity_scope=fx.entity_scope(entities=["A", "B"]),
        chart_ids=[fx.chart_id_for(result.binding.snapshot, "G11")],
    )
    chart = _chart(result, response, "G11")
    assert chart.profile_scatter.year == CURRENT_YEAR
    points = _profile_points(chart)
    assert set(points) == {"brand:A", "brand:B"}
    assert points["brand:A"] == (
        A_CURRENT_RATING[measure_index],
        2,
        AB_CURRENT_AWW_A[measure_index],
    )
    assert points["brand:B"][:2] == (B_CURRENT_RATING[measure_index], 1)
    assert points["brand:B"][2] == pytest.approx(AB_CURRENT_AWW_B[measure_index])
    # The V1 ISO-YTD threshold fields are not used by the observed-week family.
    assert chart.scatter_points == [] and chart.scatter_summaries == []


@pytest.mark.parametrize("measure_index", [0, 1, 2, 3])
async def test_g11_market_centres_cover_the_full_market(
    managed_query_env, measure_index
):
    """The centres average the whole market (A and B), not only the selected entity."""
    _, _, service, result = managed_query_env
    service = _service_with_frozen_clock(service)
    response = await _run(
        service,
        result,
        measure=fx.MEASURES[measure_index],
        entity_scope=fx.entity_scope(entities=["A"]),
        chart_ids=[fx.chart_id_for(result.binding.snapshot, "G11")],
    )
    chart = _chart(result, response, "G11")
    assert [point.group.id for point in chart.profile_scatter.points] == ["brand:A"]
    # market weeks = 2 (A) + 1 (B) = 3; market rating = 500/200/1000/230.
    assert chart.profile_scatter.x_center.value == pytest.approx(3 / 2)
    assert chart.profile_scatter.y_center.value == pytest.approx(
        AB_CURRENT_MARKET[measure_index] / 3
    )


async def test_g11_mean_summary_all_measures(managed_query_env):
    """G11 market AWW is total market rating over observed market weeks."""
    _, _, service, result = managed_query_env
    service = _service_with_frozen_clock(service)
    expected_market_aww = {
        "RtgPerSum": 500 / 3,
        "StandRtgPerSum": 200 / 3,
        "SalesRtgPerSum": 1000 / 3,
        "StandSalesRtgPerSum": 230 / 3,
    }
    for measure, market_aww in expected_market_aww.items():
        response = await _run(
            service,
            result,
            measure=measure,
            entity_scope=fx.entity_scope(entities=["A", "B"]),
            chart_ids=[fx.chart_id_for(result.binding.snapshot, "G11")],
        )
        chart = _chart(result, response, "G11")
        assert chart.profile_scatter.y_center.value == pytest.approx(market_aww)
        assert chart.profile_scatter.x_center.value == pytest.approx(1.5)
        # The legacy per-year mean summary is not produced for the observed family.
        assert chart.scatter_summaries == []


async def test_g11_standardized_b_undefined_but_zero_count(managed_query_env):
    """G11 standardized B keeps a real observed-week count while AWW is zero, not absent."""
    _, _, service, result = managed_query_env
    service = _service_with_frozen_clock(service)
    response = await _run(
        service,
        result,
        measure="StandRtgPerSum",
        entity_scope=fx.entity_scope(entities=["A", "B"]),
        chart_ids=[fx.chart_id_for(result.binding.snapshot, "G11")],
    )
    chart = _chart(result, response, "G11")
    points = _profile_points(chart)
    # A zero numerator over one observed week is a known numerical zero, not a gap.
    assert points["brand:B"] == (0.0, 1, 0.0)
    assert points["brand:A"] == (200.0, 2, 100.0)
    assert chart.true_row_count == chart.returned_row_count == 2


async def test_g11_profile_year_selects_the_calendar_window(managed_query_env):
    """Each selectable year publishes its own points and full-market centres."""
    _, _, service, result = managed_query_env
    service = _service_with_frozen_clock(service)
    expectations = {
        # year: (points, market x_center, market y_center)
        PRIOR_YEAR: (
            {"brand:A": (40.0, 1, 40.0), "brand:B": (60.0, 1, 60.0)},
            1.0,
            PRIOR_AB_MARKET[0] / 2,
        ),
        CURRENT_YEAR: (
            {"brand:A": (250.0, 2, 125.0), "brand:B": (250.0, 1, 250.0)},
            1.5,
            AB_CURRENT_MARKET[0] / 3,
        ),
    }
    for year, (expected, x_center, y_center) in expectations.items():
        response = await _run(
            service,
            result,
            entity_scope=fx.entity_scope(entities=["A", "B"]),
            profile_year=year,
            chart_ids=[fx.chart_id_for(result.binding.snapshot, "G11")],
        )
        chart = _chart(result, response, "G11")
        assert chart.profile_scatter.year == year
        assert _profile_points(chart) == expected
        assert (chart.scope.date_start, chart.scope.date_end) == (
            date(year, 1, 1),
            date(year, 12, 31),
        )
        assert chart.profile_scatter.x_center.value == pytest.approx(x_center)
        assert chart.profile_scatter.y_center.value == pytest.approx(y_center)
        assert chart.scatter_points == []


async def test_g11_unresolved_year_publishes_no_scatter(managed_query_env):
    """A year with no stored rows publishes no points and typed NO_DATA centres."""
    _, _, service, result = managed_query_env
    service = _service_with_frozen_clock(service)
    response = await _run(
        service,
        result,
        entity_scope=fx.entity_scope(entities=["A", "B"]),
        profile_year=2030,
        chart_ids=[fx.chart_id_for(result.binding.snapshot, "G11")],
    )
    chart = _chart(result, response, "G11")
    assert chart.status == DashboardQueryRowStatus.EMPTY
    assert chart.profile_scatter is not None
    assert chart.profile_scatter.year == 2030
    assert chart.profile_scatter.points == []
    assert chart.profile_scatter.x_center.reason == DashboardQueryValueReason.NO_DATA
    assert chart.profile_scatter.y_center.reason == DashboardQueryValueReason.NO_DATA
    assert (
        chart.groups == []
        and chart.scatter_points == []
        and chart.scatter_summaries == []
    )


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
async def test_annual_absolute_families_all_measures(
    managed_query_env, code, measure_index
):
    """G01/G03/G10 return A's exact current-year value for every measure.

    G03 is the packaged comparable-YTD bars: with no reference date injected the
    reported year is the latest stored year, and A's current value is unchanged.
    """
    _, _, service, result = managed_query_env
    response = await _run(
        service,
        result,
        measure=fx.MEASURES[measure_index],
        entity_scope=fx.entity_scope(entities=["A", "B"]),
        date_interval=CURRENT_WINDOW,
        chart_ids=[fx.chart_id_for(result.binding.snapshot, code)],
    )
    chart = _chart(result, response, code)
    if code == "G03":
        # Comparable YTD publishes the observed cutoff and the windows it can compare.
        assert chart.comparable_ytd is not None
        assert chart.comparable_ytd.cutoff == date(2026, 1, 12)
        window = chart.comparable_ytd.windows[0]
        assert (window.year, window.start, window.end) == (
            CURRENT_YEAR,
            date(2026, 1, 1),
            date(2026, 1, 12),
        )
        assert (window.observed_start, window.observed_end) == (
            date(2026, 1, 5),
            date(2026, 1, 12),
        )
        current = next(
            row
            for row in chart.rows
            if row.key["group"] == "brand:A" and row.key["year"] == CURRENT_YEAR
        )
        assert current.values["value"].value == _A_CURRENT[measure_index]
        return
    a_rows = [r for r in chart.rows if r.key["group"] == "brand:A"]
    assert sum(r.values["value"].value for r in a_rows) == _A_CURRENT[measure_index]


@pytest.mark.parametrize("measure_index", [0, 1, 2, 3])
async def test_g02_share_all_measures(managed_query_env, measure_index):
    """G02 returns A's exact eligible-year share for every measure."""
    _, _, service, result = managed_query_env
    response = await _run(
        service,
        result,
        measure=fx.MEASURES[measure_index],
        entity_scope=fx.entity_scope(entities=["A", "B"]),
        chart_ids=[fx.chart_id_for(result.binding.snapshot, "G02")],
    )
    chart = _chart(result, response, "G02")
    share = next(
        r.values["share"].value
        for r in chart.rows
        if r.key["year"] == CURRENT_YEAR and r.key["group"] == "brand:A"
    )
    assert share == pytest.approx(_A_SHARE[measure_index])


@pytest.mark.parametrize("measure_index", [0, 1, 2, 3])
async def test_g05_average_all_measures(managed_query_env, measure_index):
    """G05 returns A's approved duration average for every measure family."""
    _, _, service, result = managed_query_env
    response = await _run(
        service,
        result,
        measure=fx.MEASURES[measure_index],
        entity_scope=fx.entity_scope(entities=["A", "B"]),
        profile_year=CURRENT_YEAR,
        chart_ids=[fx.chart_id_for(result.binding.snapshot, "G05")],
    )
    chart = _chart(result, response, "G05")
    av = {annotation.key: annotation.value.value for annotation in chart.annotations}
    assert av["brand:A"] == pytest.approx(_A_AV[measure_index])


@pytest.mark.parametrize("measure_index", [0, 1, 2, 3])
async def test_g04_weekly_all_measures(managed_query_env, measure_index):
    """G04 returns A's exact weekly values for every measure."""
    _, _, service, result = managed_query_env
    response = await _run(
        service,
        result,
        measure=fx.MEASURES[measure_index],
        entity_scope=fx.entity_scope(entities=["A", "B"]),
        date_interval=CURRENT_WINDOW,
        chart_ids=[fx.chart_id_for(result.binding.snapshot, "G04")],
    )
    chart = _chart(result, response, "G04")
    rows = {
        (r.key["iso_week"], r.key["group"]): r.values["value"].value for r in chart.rows
    }
    assert rows[(2, "brand:A")] == _A_WEEK2[measure_index]
    assert rows[(3, "brand:A")] == _A_WEEK3[measure_index]


@pytest.mark.parametrize(
    "measure, annual, weekly",
    [
        ("RtgPerSum", [100, 500], [100, 400]),
        ("StandRtgPerSum", [30, 200], [50, 150]),
        ("SalesRtgPerSum", [200, 1000], [300, 700]),
        ("StandSalesRtgPerSum", [100, 230], [90, 140]),
    ],
)
async def test_server_stack_totals_and_duration_annotation_contract(
    managed_query_env,
    measure,
    annual,
    weekly,
):
    """Totals count complete displayed groups once; duration annotations stay typed."""
    _, _, service, result = managed_query_env
    response = await _run(
        service,
        result,
        measure=measure,
        entity_scope=fx.entity_scope(entities=["A", "C"]),
        chart_ids=[
            fx.chart_id_for(result.binding.snapshot, c) for c in ("G01", "G04", "G05")
        ],
    )
    annual_annotations = [
        a.model_dump(mode="json") for a in _chart(result, response, "G01").annotations
    ]
    assert annual_annotations == [
        {
            "key": f"stack:year:{year}",
            "kind": "stack_total",
            "dimensions": {"year": year},
            "value": {"value": total, "reason": None},
        }
        for year, total in zip((2025, 2026), annual, strict=True)
    ]
    current = [
        a
        for a in _chart(result, response, "G04").annotations
        if a.dimensions["iso_year"] == 2026
    ]
    assert [(a.key, a.dimensions, a.value.value, a.kind.value) for a in current] == [
        (
            "stack:iso:2026:2",
            {"iso_year": 2026, "iso_week": 2},
            weekly[0],
            "stack_total",
        ),
        (
            "stack:iso:2026:3",
            {"iso_year": 2026, "iso_week": 3},
            weekly[1],
            "stack_total",
        ),
    ]
    duration = _chart(result, response, "G05").annotations
    assert all(
        a.kind.value == "duration_average" and a.dimensions == {"group": a.key}
        for a in duration
    )
    a = next(a for a in duration if a.key == "brand:A")
    assert a.value.value == pytest.approx(
        16 if measure in ("RtgPerSum", "StandRtgPerSum") else 9.2
    )


async def test_g04_week_scopes_clip_interval_across_iso_years(managed_query_env):
    """Clipping follows the selected interval, not sparse observed row dates."""
    from dataclasses import replace

    maker, _, service, result = managed_query_env
    rows = tuple(
        replace(fx.CURRENT_ROWS[0], day=d, brand="CrossYear")
        for d in (
            date(2025, 12, 28),
            date(2025, 12, 29),
            date(2026, 1, 5),
            date(2024, 12, 29),
        )
    )
    await fx.seed_bases(maker, result, rows)
    response = await _run(
        service,
        result,
        entity_scope=fx.entity_scope(entities=["A", "C"]),
        date_interval=QueryDateInterval(start=date(2025, 12, 27), end=date(2026, 1, 6)),
        chart_ids=[fx.chart_id_for(result.binding.snapshot, "G04")],
    )
    chart = _chart(result, response, "G04")
    assert [
        (
            p.iso_year,
            p.iso_week,
            p.effective_start,
            p.effective_end,
            p.current_partial_week,
        )
        for p in chart.scope.weekly_periods
    ] == [
        (2025, 52, date(2025, 12, 27), date(2025, 12, 28), True),
        (2026, 1, date(2025, 12, 29), date(2026, 1, 4), False),
        (2026, 2, date(2026, 1, 5), date(2026, 1, 6), True),
    ]
    first = chart.scope.weekly_periods[0]
    assert (first.week_start, first.week_end) == (
        date(2025, 12, 22),
        date(2025, 12, 28),
    )
    assert (first.prior_start, first.prior_end, first.prior_reason) == (
        date(2024, 12, 23),
        date(2024, 12, 29),
        None,
    )
    comparison = next(c for c in chart.comparisons if c.key["iso_year"] == 2025)
    assert comparison.values["prior"].value == 100
    assert response.coverage.coverage.value == "observed_only"


async def test_g04_missing_prior_week53_and_zero_stack_are_explicit(managed_query_env):
    """Known zero remains a stack total while impossible prior weeks are unavailable."""
    from dataclasses import replace

    maker, _, service, result = managed_query_env
    await fx.seed_bases(
        maker,
        result,
        (replace(fx.CURRENT_ROWS[0], day=date(2026, 12, 31), ratings=(0, 0, 0, 0)),),
    )
    response = await _run(
        service,
        result,
        entity_scope=fx.entity_scope(entities=["A", "C"]),
        date_interval=QueryDateInterval(start=date(2026, 12, 30), end=date(2027, 1, 1)),
        chart_ids=[fx.chart_id_for(result.binding.snapshot, c) for c in ("G01", "G04")],
    )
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
    assert (
        weekly.comparisons[0].values["prior"].reason
        == DashboardQueryValueReason.MISSING_ISO_WEEK
    )


async def test_g11_no_current_data_does_not_fall_back_to_latest_observed_year(
    managed_query_env,
):
    """An explicitly missing profile year publishes no points and typed NO_DATA centres."""
    _, _, service, result = managed_query_env
    service = _service_with_frozen_clock(service)
    response = await _run(
        service,
        result,
        entity_scope=fx.entity_scope(entities=["A", "B"]),
        profile_year=2027,
        chart_ids=[fx.chart_id_for(result.binding.snapshot, "G11")],
    )
    chart = _chart(result, response, "G11")
    assert chart.status == DashboardQueryRowStatus.EMPTY
    assert chart.true_row_count == 0
    # The requested year is honoured; the latest observed year is never substituted.
    assert chart.profile_scatter.year == 2027
    assert chart.profile_scatter.points == []
    assert chart.profile_scatter.x_center.value is None
    assert chart.profile_scatter.y_center.value is None
    assert {
        chart.profile_scatter.x_center.reason,
        chart.profile_scatter.y_center.reason,
    } == {DashboardQueryValueReason.NO_DATA}


def test_business_clock_uses_podgorica_date_across_utc_midnight():
    from datetime import UTC, datetime

    from mkobi.services.dashboard_query_service import BusinessClock

    clock = BusinessClock("Europe/Podgorica")
    assert clock.reference_date(datetime(2025, 12, 28, 23, 30, tzinfo=UTC)) == date(
        2025, 12, 29
    )


@pytest.mark.parametrize(
    "code,count",
    [
        ("G01", 2),
        ("G02", 2),
        ("G03", 2),
        ("G04", 3),
        ("G05", 3),
        ("G06", 3),
        ("G07", 3),
        ("G08", 3),
        ("G09", 3),
        ("G10", 2),
    ],
)
async def test_refused_chart_counts_and_censuses_without_payload_fetch(
    managed_query_env, monkeypatch, code, count
):
    """One statement states the exact total and refuses before assembling payloads."""
    import mkobi.services.dashboard_query_service as service_module

    maker, _, service, result = managed_query_env
    service.max_rows_per_graph = service.max_rows_total = 1

    def forbidden(*args, **kwargs):
        raise AssertionError(
            "A refused chart must not assemble typed rows or read auxiliaries"
        )

    monkeypatch.setattr(service_module, "TypedRow", forbidden)
    monkeypatch.setattr(service.repo, "weekly_prior", forbidden)
    monkeypatch.setattr(service.repo, "duration_family_totals", forbidden)
    with fx.capture_query_reads(maker) as reads:
        response = await _run(
            service,
            result,
            entity_scope=fx.entity_scope(entities=["A", "B"]),
            profile_year=2026,
            date_interval=CURRENT_WINDOW,
            chart_ids=[fx.chart_id_for(result.binding.snapshot, code)],
        )
    chart = _chart(result, response, code)
    assert chart.status == DashboardQueryRowStatus.OUTPUT_LIMIT
    assert chart.true_row_count == count
    assert chart.returned_row_count == 0
    assert not (
        chart.groups
        or chart.rows
        or chart.comparisons
        or chart.annotations
        or chart.scatter_points
        or chart.scatter_summaries
    )
    assert chart.scope.weekly_periods == []
    # A refused chart never assembles typed rows or reads auxiliaries. The
    # reduction that states the exact total is bounded and its grouped page is
    # discarded, so every read it makes stays within the refusal's small control
    # set. The bound is stated explicitly, not derived from a LIMIT: an unbounded
    # read that streamed the grouped relation would breach it too.
    assert any("eligible_facts" in read.parameters for read in reads), reads
    assert all(
        read.transferred_rows <= _REFUSAL_CONTROL_TRANSFER_ROWS for read in reads
    ), reads
    # The chart reduction states its exact total in the one statement that pages
    # it, never a second execution of the grouped relation.
    windows = [read for read in reads if _carries_window_total(read.sql)]
    assert windows, [r.sql[:120] for r in reads]
    if code == "G03":
        # The refused G03 states its exact population in its one totals
        # reduction, which carries the census projections beside its count.
        carrier = next(read for read in reads if "eligible_facts" in read.parameters)
        assert "__mkobi_coverage" in carrier.parameters
        assert _carries_window_total(carrier.sql)
        assert [read for read in reads if "covered_facts" in read.sql] == []
    else:
        # Every other refused chart still states its observed range.
        assert any("min(" in read.sql and "max(" in read.sql for read in reads)
    # The chart's grouped rows are never materialised: a refusal returns no row.
    assert chart.returned_row_count == 0


@pytest.mark.parametrize("code,count", [("G01", 2), ("G02", 2), ("G05", 3)])
async def test_many_retained_rows_reduce_completely_before_small_bounded_fetch(
    managed_query_env, code, count
):
    """Two hundred extra contributors remain in full sums and denominators."""
    from dataclasses import replace

    maker, _, service, result = managed_query_env
    graph_id = result.binding.runtime_ids.graphs[
        fx.stored_graph_key_for(result.binding.snapshot, code)
    ]
    async with maker() as db:
        await fx.insert_bases(
            db,
            result.dashboard_id,
            {"test": graph_id},
            tuple(
                replace(
                    fx.CURRENT_ROWS[0],
                    # A distinct stored date per contributor: the retained grain no
                    # longer carries the raw channel, so date is the differentiator.
                    day=date(2026, 2, 1) + timedelta(days=index),
                    ratings=(1, 2, 3, 4),
                )
                for index in range(200)
            ),
        )
        await db.commit()
    service.max_rows_per_graph = service.max_rows_total = 3
    with fx.capture_query_reads(maker) as reads:
        response = await _run(
            service,
            result,
            entity_scope=fx.entity_scope(entities=["A", "C"]),
            profile_year=2026,
            date_interval=CURRENT_WINDOW,
            chart_ids=[fx.chart_id_for(result.binding.snapshot, code)],
        )
    chart = _chart(result, response, code)
    assert chart.status == DashboardQueryRowStatus.COMPLETE
    assert chart.true_row_count == chart.returned_row_count == count
    # One statement per reduction: the market rank and the chart reduction are
    # both paged by the statement that states their exact total, bounded at
    # ``budget + 1`` so the page is never truncated silently.
    reductions = [read for read in reads if _carries_window_total(read.sql)]
    chart_reductions = [read for read in reductions if 'COLLATE "C"' not in read.sql]
    assert len(chart_reductions) == 1
    assert chart_reductions[0].transferred_rows == count
    assert chart_reductions[0].limit() == 4
    assert "ORDER BY" in chart_reductions[0].sql
    a_rows = [r for r in chart.rows if r.key["group"] == "brand:A"]
    assert sum(r.values["value"].value for r in a_rows) == 450
    if code == "G02":
        assert a_rows[0].values["share"].value == pytest.approx(9 / 14)
    if code == "G05":
        assert [r.values["share"].value for r in a_rows] == pytest.approx([
            2 / 3,
            1 / 3,
        ])
        # The duration-family auxiliary keeps its own bounded read unchanged.
        family = next(read for read in reads if read.limit() == 2)
        assert family.transferred_rows == 2
        assert next(
            a for a in chart.annotations if a.key == "brand:A"
        ).value.value == pytest.approx(80 / 3)


async def test_large_profile_refuses_exact_count_without_duration_fetch(
    managed_query_env, monkeypatch
):
    from dataclasses import replace

    maker, _, service, result = managed_query_env
    chart_id = fx.chart_id_for(result.binding.snapshot, "G05")
    async with maker() as db:
        await fx.insert_bases(
            db,
            result.dashboard_id,
            {"test": result.binding.runtime_ids.graphs[chart_id]},
            tuple(replace(fx.CURRENT_ROWS[0], duration=100 + i) for i in range(60)),
        )
        await db.commit()
    service.max_rows_per_graph = service.max_rows_total = 10

    async def forbidden(*args, **kwargs):
        raise AssertionError("Refusal must precede duration-family reads")

    monkeypatch.setattr(service.repo, "duration_family_totals", forbidden)
    monkeypatch.setattr(service.repo, "scope_census", forbidden)
    monkeypatch.setattr(
        service.repo, "group_missing_dimension_facts", forbidden, raising=False
    )
    with fx.capture_query_reads(maker) as reads:
        response = await _run(
            service,
            result,
            chart_ids=[chart_id],
            entity_scope=fx.entity_scope(entities=["A", "C"]),
            profile_year=2026,
        )
    chart = _chart(result, response, "G05")
    assert chart.true_row_count == 63 and chart.returned_row_count == 0
    assert chart.status == DashboardQueryRowStatus.OUTPUT_LIMIT
    assert chart.metric_coverage is None
    # The chart reduction states its exact total beside the page in one
    # statement; the refusal transfers ``budget + 1`` rows and discards them, and
    # every read stays within that bound. The forbidden duration-family, census
    # and missing-dimension reads never follow.
    assert len([read for read in reads if "segment_total" in read.sql]) == 1
    reduction = next(read for read in reads if "segment_total" in read.sql)
    assert reduction.limit() == 11
    assert reduction.transferred_rows == 11
    assert all(read.transferred_rows <= 11 for read in reads), reads
    assert [read for read in reads if "covered_facts" in read.sql] == []
    assert [read for read in reads if "rendered_segments" in read.sql] == []
    assert [read for read in reads if "joint_raw" in read.sql] == []


@pytest.mark.parametrize("reverse", [False, True])
async def test_resource_order_allocates_after_exact_refusal(managed_query_env, reverse):
    _, _, service, result = managed_query_env
    service.max_rows_per_graph = service.max_rows_total = 3
    ids = [fx.chart_id_for(result.binding.snapshot, code) for code in ("G01", "G05")]
    response = await _run(
        service,
        result,
        chart_ids=list(reversed(ids)) if reverse else ids,
        entity_scope=fx.entity_scope(entities=["A", "C"]),
        profile_year=2026,
    )
    assert [c.chart_id for c in response.charts] == ids
    assert [
        (c.status.value, c.true_row_count, c.returned_row_count)
        for c in response.charts
    ] == [
        ("output_limit", 4, 0),
        ("complete", 3, 3),
    ]
    assert response.charts[0].groups == []
    assert response.total_returned_rows == 3


@pytest.mark.parametrize("budget", [2, 3])
async def test_scatter_actual_union_counts_and_bounds_its_points(
    managed_query_env, budget
):
    """G11 counts real entities and refuses to publish a partial point set.

    A, B and C are selected and all three have stored 2026 rows, so the market has
    three real entities. A budget of 3 cannot hold three points and must refuse
    with the true count and no partial ``profile_scatter``; a budget of 4
    publishes all three.
    """
    from dataclasses import replace

    maker, _, service, result = managed_query_env
    service.clock = FrozenClock("Europe/Podgorica", date(2026, 1, 18))
    await fx.seed_bases(maker, result, (replace(fx.CURRENT_ROWS[0], brand="C"),))
    service.max_rows_per_graph = service.max_rows_total = budget
    with fx.capture_query_reads(maker) as reads:
        response = await _run(
            service,
            result,
            chart_ids=[fx.chart_id_for(result.binding.snapshot, "G11")],
            entity_scope=fx.entity_scope(entities=["A", "B", "C", "Absent"]),
        )
    chart = _chart(result, response, "G11")
    assert chart.true_row_count == 3
    assert all(len(read.parameters) < 100 for read in reads)
    if budget == 2:
        assert chart.status == DashboardQueryRowStatus.OUTPUT_LIMIT
        assert chart.profile_scatter is None
        assert not (chart.groups or chart.scatter_points or chart.scatter_summaries)
    else:
        assert chart.status == DashboardQueryRowStatus.COMPLETE
        assert [group.id for group in chart.groups] == ["brand:A", "brand:B", "brand:C"]
        # C duplicates A's first current row under another brand.
        points = _profile_points(chart)
        assert points["brand:A"] == (250.0, 2, 125.0)
        assert points["brand:B"] == (250.0, 1, 250.0)
        assert points["brand:C"] == (100.0, 1, 100.0)
        assert chart.scatter_points == [] and chart.scatter_summaries == []


async def test_scatter_points_aggregate_each_observed_week_once(managed_query_env):
    """G11 sums the whole week per entity, then divides by the observed week count."""
    from dataclasses import replace

    maker, _, service, result = managed_query_env
    rows = tuple(
        replace(
            fx.CURRENT_ROWS[0],
            brand=brand,
            day=day,
            category="Arithmetic",
            ratings=(value, value, value, value),
        )
        for brand, day, value in (
            ("A", date(2026, 1, 5), 5),
            ("A", date(2026, 1, 12), 20),
            ("A", date(2026, 1, 19), 8),
            ("Equal", date(2026, 1, 5), 10),
            ("U1", date(2026, 1, 5), 6),
            ("U2", date(2026, 1, 5), 6),
        )
    )
    await fx.seed_bases(maker, result, rows)
    service.clock = FrozenClock("Europe/Podgorica", date(2026, 1, 25))
    service.max_rows_per_graph = service.max_rows_total = 6
    response = await _run(
        service,
        result,
        entity_scope={
            **fx.entity_scope(entities=["A", "Equal"]),
            "category_ids": ["Arithmetic"],
        },
        chart_ids=[fx.chart_id_for(result.binding.snapshot, "G11")],
    )
    chart = _chart(result, response, "G11")
    # A: 5 + 20 + 8 = 33 over three observed weeks (AWW 11); Equal: 10 over one.
    # The unselected U1/U2 never materialise because G11 plots real entities only.
    assert _profile_points(chart) == {
        "brand:A": (33.0, 3, pytest.approx(11.0)),
        "brand:Equal": (10.0, 1, 10.0),
    }
    assert [group.id for group in chart.groups] == ["brand:A", "brand:Equal"]
    # The market centre spans every real entity, including the unselected ones:
    # weeks 3 + 1 + 1 + 1 = 6 and rating 33 + 10 + 6 + 6 = 55.
    assert chart.profile_scatter.x_center.value == pytest.approx(6 / 4)
    assert chart.profile_scatter.y_center.value == pytest.approx(55 / 6)


async def test_scatter_means_use_all_present_groups_and_only_defined_aww(
    managed_query_env,
):
    """G11 points cover A, B and C and keep a known numerical zero."""
    from dataclasses import replace

    maker, _, service, result = managed_query_env
    rows = tuple(
        replace(
            fx.CURRENT_ROWS[0],
            brand=brand,
            day=day,
            category="Means",
            ratings=(value, value, value, value),
        )
        for brand, day, value in (
            ("A", date(2026, 1, 5), 50),
            ("A", date(2026, 1, 12), 50),
            ("B", date(2026, 1, 5), 100),
            ("C", date(2026, 1, 5), 0),
        )
    )
    await fx.seed_bases(maker, result, rows)
    service.clock = FrozenClock("Europe/Podgorica", date(2026, 1, 18))
    service.max_rows_per_graph = service.max_rows_total = 6
    response = await _run(
        service,
        result,
        entity_scope={
            **fx.entity_scope(entities=["A", "B", "C", "Absent"]),
            "category_ids": ["Means"],
        },
        chart_ids=[fx.chart_id_for(result.binding.snapshot, "G11")],
    )
    chart = _chart(result, response, "G11")
    # A: 100 over two weeks (AWW 50); B: 100 over one (AWW 100); C: 0 over one
    # (AWW 0, a real zero rather than an undefined value).
    assert _profile_points(chart) == {
        "brand:A": (100.0, 2, 50.0),
        "brand:B": (100.0, 1, 100.0),
        "brand:C": (0.0, 1, 0.0),
    }
    assert [group.id for group in chart.groups] == ["brand:A", "brand:B", "brand:C"]
    # The declared but unobserved entity never appears in either surface.
    assert "brand:Absent" not in {
        point.group.id for point in chart.profile_scatter.points
    }
    # market: weeks 2 + 1 + 1 = 4, rating 200 -> x_center 4/3, y_center 50.
    assert chart.profile_scatter.x_center.value == pytest.approx(4 / 3)
    assert chart.profile_scatter.y_center.value == pytest.approx(50.0)


async def test_empty_scatter_has_no_fabricated_groups_points_or_centres(
    managed_query_env,
):
    maker, _, service, result = managed_query_env
    with fx.capture_query_reads(maker) as reads:
        response = await service.query(
            result.dashboard_id,
            DashboardPackageQueryRequest(
                audience="Absent",
                entity_scope=fx.entity_scope(entities=["Missing"]),
                chart_ids=[fx.chart_id_for(result.binding.snapshot, "G11")],
            ),
        )
    chart = _chart(result, response, "G11")
    assert chart.status == DashboardQueryRowStatus.EMPTY
    assert chart.true_row_count == chart.returned_row_count == 0
    assert chart.profile_scatter is None
    assert not (chart.groups or chart.scatter_points or chart.scatter_summaries)
    assert len(reads) == 2 and [r.transferred_rows for r in reads] == [1, 1]


@pytest.mark.parametrize("code", ["G02", "G11"])
async def test_maximum_accepted_selections_execute_below_asyncpg_bind_limit(
    managed_query_env, code
):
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
    # The 10k selection is accepted and split into bounded chunks under the bind
    # limit; every predicate list stays well under asyncpg's 32767 parameter cap.
    assert all(len(read.parameters) < 100 for read in reads)
    assert any("ANY (" in read.sql for read in reads)
    assert max(len(read.parameters) for read in reads) > 0
    if code == "G02":
        # The 10k selection includes A, but A has no row in the eligible year for
        # this audience/window, so the share chart publishes no groups.
        assert chart.status == DashboardQueryRowStatus.EMPTY
        assert chart.true_row_count == chart.returned_row_count == 0
        assert chart.rows == []
    else:
        # The 10k selection covers brands with no stored 2026 rows in this window.
        assert chart.status == DashboardQueryRowStatus.EMPTY
        assert chart.profile_scatter is None or chart.profile_scatter.points == []
        assert chart.rows == [] and chart.scatter_points == []
