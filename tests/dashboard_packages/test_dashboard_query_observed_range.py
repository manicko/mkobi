"""Per-chart observed-range projections for the managed query response (task 465).

Every chart result carries its own inclusive observed date bounds computed for
that chart's graph and the full applied ``RowScope`` (audience, category,
entity scope, advertisers, date bounds and profile year), under an explicit
coverage state. The query-level ``CoverageMetadata`` keeps its existing
audience-only, first-graph semantics and is asserted unchanged beside the chart
values. ``UNCOMPUTED``, empty and legacy-absent payloads never become a zero
date.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date
from typing import Any

import pytest
from pydantic import ValidationError
from sqlalchemy import delete

from mkobi.db.models.aggregated_data import AggregatedData
from mkobi.db.models.dashboard import Dashboard
from mkobi.db.models.filters import Filter
from mkobi.db.models.layout import Layout
from mkobi.db.repositories.dashboard_query_repo import RowScope
from mkobi.models.dashboard_query import (
    ChartObservedRange,
    ChartResult,
    DashboardPackageQueryResponse,
    QueryScope,
)
from mkobi.models.enums import (
    DashboardQueryCoverage,
    DashboardQueryRowStatus,
)
from tests.dashboard_packages import query_fixtures as fx
from tests.dashboard_packages.query_fixtures import FrozenClock
from tests.dashboard_packages.test_package_lifecycle import package_env as package_env

pytestmark = pytest.mark.usefixtures("setup_test_database")


@dataclass(frozen=True)
class _Covered:
    """An activated dashboard whose graphs a test seeds independently."""

    maker: Any
    service: Any
    result: Any

    def chart(self, code: str) -> str:
        return fx.chart_id_for(self.result.binding.snapshot, code)

    def graph(self, code: str) -> Any:
        key = fx.stored_graph_key_for(self.result.binding.snapshot, code)
        return self.result.binding.runtime_ids.graphs[key]


@pytest.fixture
async def observed_env(async_session_maker, package_env):
    maker, actor, _ = package_env
    result = await fx.activated(maker, actor)
    service = fx.build_service(maker, actor)
    service.clock = FrozenClock("Europe/Podgorica", date(2026, 12, 15))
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


async def _seed_graph(
    env: _Covered,
    code: str,
    rows: list[dict[str, Any]],
) -> None:
    """Insert projected stored rows under exactly one chart's runtime graph."""
    async with env.maker() as db:
        fx.insert_observed(
            db, env.result.dashboard_id, {"graph": env.graph(code)}, rows
        )
        await db.commit()


async def _query(
    env: _Covered,
    *,
    charts: list[str] | None = None,
    audience: str = fx.AUDIENCE,
    entity_scope: dict[str, Any] | None = None,
    **kwargs: Any,
) -> DashboardPackageQueryResponse:
    request = fx.scoped_request(
        audience=audience,
        entity_scope=entity_scope or fx.entity_scope(entities=["A", "B"]),
        chart_ids=charts,
        **kwargs,
    )
    return await env.service.query(env.result.dashboard_id, request)


def _chart(response: DashboardPackageQueryResponse, env: _Covered, code: str):
    chart_id = env.chart(code)
    return next(chart for chart in response.charts if chart.chart_id == chart_id)


def _source(
    day: date,
    *,
    brand: str = "A",
    audience: str = fx.AUDIENCE,
    category: str = fx.CATEGORY,
    advertiser: str = fx.ADVERTISER,
    ratings: tuple[float, float, float, float] = (100.0, 50.0, 300.0, 90.0),
) -> fx.SourceRow:
    return replace(
        fx.CURRENT_ROWS[0],
        day=day,
        brand=brand,
        audience=audience,
        category=category,
        advertiser=advertiser,
        ratings=ratings,
    )


async def test_every_chart_family_publishes_its_complete_observed_range(
    observed_env: _Covered,
):
    """The reduction-derived and bounded families all state inclusive bounds.

    The seeded rows are the fixture's current (2026-01-05..2026-01-12) and prior
    (2025-01-06) facts. Annual, comparable-YTD, weekly and profile charts each
    state the exact min/max observed day under their own applied scope.
    """
    payload = [fx.observed_row(row) for row in fx.CURRENT_ROWS + fx.PRIOR_ROWS]
    await fx.seed_observed(observed_env.maker, observed_env.result, payload)
    response = await _query(
        observed_env,
        charts=[
            observed_env.chart(code)
            for code in ("G01", "G02", "G03", "G04", "G05", "G07", "G11")
        ],
        date_interval={"start": "2025-01-06", "end": "2026-01-12"},
        profile_year=2026,
    )
    expected = {
        "G01": (date(2025, 1, 6), date(2026, 1, 12)),
        "G02": (date(2025, 1, 6), date(2026, 1, 12)),
        "G03": (date(2025, 1, 6), date(2026, 1, 12)),
        "G04": (date(2025, 1, 6), date(2026, 1, 12)),
        "G05": (date(2026, 1, 5), date(2026, 1, 12)),
        "G07": (date(2026, 1, 5), date(2026, 1, 12)),
        "G11": (date(2026, 1, 5), date(2026, 1, 12)),
    }
    serialized = response.model_dump(mode="json")
    by_id = {chart["chart_id"]: chart for chart in serialized["charts"]}
    for code, (start, end) in expected.items():
        chart = _chart(response, observed_env, code)
        assert chart.status == DashboardQueryRowStatus.COMPLETE, code
        observed = chart.observed_range
        assert observed is not None, code
        assert observed.coverage is DashboardQueryCoverage.OBSERVED_ONLY, code
        assert (observed.observed_start, observed.observed_end) == (start, end), code
        assert by_id[chart.chart_id]["observed_range"] == {
            "coverage": "observed_only",
            "observed_start": start.isoformat(),
            "observed_end": end.isoformat(),
        }, code


async def test_per_chart_bounds_follow_each_chart_graph_not_query_coverage(
    observed_env: _Covered,
):
    """Two charts on different graphs state different ends; query coverage stays.

    The response-level ``CoverageMetadata`` still describes the first section's
    chart graph (G01's shared graph) for the request audience only, while each
    chart result states its own applied-scope bounds. The ring graph stops in
    November, so the annual chart cannot honestly claim December.
    """
    await _seed_graph(
        observed_env,
        "G01",
        [
            fx.observed_row(_source(date(2026, 1, 5), brand="A")),
            fx.observed_row(_source(date(2026, 11, 30), brand="B")),
        ],
    )
    await _seed_graph(
        observed_env,
        "G05",
        [
            fx.observed_row(_source(date(2026, 10, 15), brand="A")),
        ],
    )
    response = await _query(
        observed_env,
        charts=[observed_env.chart("G01"), observed_env.chart("G05")],
        date_interval={"start": "2026-01-01", "end": "2026-12-15"},
        profile_year=2026,
    )
    annual = _chart(response, observed_env, "G01")
    profile = _chart(response, observed_env, "G05")
    assert annual.observed_range is not None
    assert annual.observed_range.observed_start == date(2026, 1, 5)
    assert annual.observed_range.observed_end == date(2026, 11, 30)
    assert profile.observed_range is not None
    assert profile.observed_range.observed_start == date(2026, 10, 15)
    assert profile.observed_range.observed_end == date(2026, 10, 15)
    # Query-level coverage keeps its audience-only first-graph semantics and is
    # not reused as any chart's cutoff.
    assert response.coverage.coverage is DashboardQueryCoverage.OBSERVED_ONLY
    assert response.coverage.observed_start == date(2026, 1, 5)
    assert response.coverage.observed_end == date(2026, 11, 30)


async def test_chart_bounds_apply_category_advertiser_audience_entity_and_dates(
    observed_env: _Covered,
):
    """Every row predicate that narrows the chart narrows its observed range.

    The annual graph holds four independent facts with different dates; each
    request combination is checked against the rows that survive its own full
    ``RowScope``. The first request also proves that the query-level coverage
    range (audience-only, all categories) is wider than the filtered chart.
    """
    await _seed_graph(
        observed_env,
        "G01",
        [
            fx.observed_row(
                _source(
                    date(2026, 1, 5),
                    brand="A",
                    audience="A1",
                    category="Cat",
                    advertiser="Adv1",
                )
            ),
            fx.observed_row(
                _source(
                    date(2026, 6, 15),
                    brand="B",
                    audience="A1",
                    category="Cat",
                    advertiser="Adv2",
                )
            ),
            fx.observed_row(
                _source(
                    date(2026, 9, 30),
                    brand="C",
                    audience="A1",
                    category="Other",
                    advertiser="Adv1",
                )
            ),
            fx.observed_row(
                _source(
                    date(2026, 12, 15),
                    brand="D",
                    audience="A2",
                    category="Cat",
                    advertiser="Adv1",
                )
            ),
        ],
    )
    common = {
        "charts": [observed_env.chart("G01")],
        "date_interval": {"start": "2026-01-01", "end": "2026-12-15"},
    }

    category = await _query(
        observed_env,
        audience="A1",
        entity_scope=fx.entity_scope(entities=["A", "B"]) | {"category_ids": ["Cat"]},
        **common,
    )
    chart = _chart(category, observed_env, "G01")
    assert chart.observed_range is not None
    assert (
        chart.observed_range.observed_start,
        chart.observed_range.observed_end,
    ) == (date(2026, 1, 5), date(2026, 6, 15))
    # Pure audience-only query coverage spans the whole audience A1 relation,
    # including the Other category's September fact and December? December is A2.
    assert category.coverage.observed_end == date(2026, 9, 30)

    audience = await _query(
        observed_env,
        audience="A2",
        entity_scope=fx.entity_scope(entities=["A", "B"]) | {"category_ids": ["Cat"]},
        **common,
    )
    chart = _chart(audience, observed_env, "G01")
    assert chart.observed_range is not None
    assert (
        chart.observed_range.observed_start,
        chart.observed_range.observed_end,
    ) == (date(2026, 12, 15), date(2026, 12, 15))

    # The V2 request schema has no legacy advertiser field, so the advertiser
    # predicate is applied through the repository row scope directly: the
    # reduction's own statement derives the same narrowed bounds.
    advertiser_scope = RowScope(
        audience="A1",
        measure="RtgPerSum",
        category="Cat",
        advertisers=("Adv1",),
        date_start=date(2026, 1, 1),
        date_end=date(2026, 12, 15),
    )
    async with observed_env.maker() as db:
        count, _totals, bounds = await observed_env.service.repo.annual_totals(
            observed_env.graph("G01"),
            observed_env.result.dashboard_id,
            advertiser_scope,
            1000,
            db,
        )
    assert count == 1
    assert (bounds.start, bounds.end) == (date(2026, 1, 5), date(2026, 1, 5))

    entity_categories = await _query(
        observed_env,
        audience="A1",
        entity_scope=fx.entity_scope(entities=[]) | {"category_ids": ["Other"]},
        **common,
    )
    chart = _chart(entity_categories, observed_env, "G01")
    assert chart.observed_range is not None
    assert (
        chart.observed_range.observed_start,
        chart.observed_range.observed_end,
    ) == (date(2026, 9, 30), date(2026, 9, 30))

    bounded = await _query(
        observed_env,
        audience="A1",
        entity_scope=fx.entity_scope(entities=["A", "B"]) | {"category_ids": ["Cat"]},
        date_interval={"start": "2026-01-01", "end": "2026-03-31"},
        charts=[observed_env.chart("G01")],
    )
    chart = _chart(bounded, observed_env, "G01")
    assert chart.observed_range is not None
    assert (
        chart.observed_range.observed_start,
        chart.observed_range.observed_end,
    ) == (date(2026, 1, 5), date(2026, 1, 5))

    # The selected entity_ids only choose display groups; unselected brands are
    # pooled into OTHERS and remain part of the chart's observed range.
    entities = await _query(
        observed_env,
        audience="A1",
        entity_scope=fx.entity_scope(entities=["A"]) | {"category_ids": ["Cat"]},
        **common,
    )
    chart = _chart(entities, observed_env, "G01")
    assert chart.observed_range is not None
    assert (
        chart.observed_range.observed_start,
        chart.observed_range.observed_end,
    ) == (date(2026, 1, 5), date(2026, 6, 15))


async def test_profile_chart_honours_the_profile_year_scope(observed_env: _Covered):
    """A profile year narrows the profile chart's own observed range."""
    profile_rows = [
        fx.observed_row(_source(date(2025, 3, 10), brand="A")),
        fx.observed_row(_source(date(2026, 4, 20), brand="A")),
    ]
    await _seed_graph(observed_env, "G05", profile_rows)
    # The V2 structure ranking reads the retained market-rank graph, which is
    # G01's shared graph; it needs the same displayed brand to rank G05.
    await _seed_graph(observed_env, "G01", profile_rows)
    prior = await _query(
        observed_env,
        charts=[observed_env.chart("G05")],
        profile_year=2025,
    )
    chart = _chart(prior, observed_env, "G05")
    assert chart.observed_range is not None
    assert (
        chart.observed_range.observed_start,
        chart.observed_range.observed_end,
    ) == (date(2025, 3, 10), date(2025, 3, 10))

    current = await _query(
        observed_env,
        charts=[observed_env.chart("G05")],
        profile_year=2026,
    )
    chart = _chart(current, observed_env, "G05")
    assert chart.observed_range is not None
    assert (
        chart.observed_range.observed_start,
        chart.observed_range.observed_end,
    ) == (date(2026, 4, 20), date(2026, 4, 20))


async def test_empty_and_refused_charts_carry_explicit_coverage_facts(
    observed_env: _Covered,
):
    """EMPTY carries computed null bounds; OUTPUT_LIMIT still states dates."""
    await _seed_graph(
        observed_env,
        "G01",
        [
            fx.observed_row(_source(date(2026, 1, 5), brand="A")),
            fx.observed_row(_source(date(2026, 11, 30), brand="B")),
        ],
    )
    empty = await _query(
        observed_env,
        charts=[observed_env.chart("G01")],
        date_interval={"start": "2030-01-01", "end": "2030-12-31"},
    )
    chart = _chart(empty, observed_env, "G01")
    assert chart.status == DashboardQueryRowStatus.EMPTY
    assert chart.observed_range == ChartObservedRange(
        coverage=DashboardQueryCoverage.OBSERVED_ONLY,
        observed_start=None,
        observed_end=None,
    )
    assert empty.model_dump(mode="json")["charts"][0]["observed_range"] == {
        "coverage": "observed_only",
        "observed_start": None,
        "observed_end": None,
    }

    observed_env.service.max_rows_per_graph = 1
    observed_env.service.max_rows_total = 1
    refused = await _query(
        observed_env,
        charts=[observed_env.chart("G01")],
        date_interval={"start": "2026-01-01", "end": "2026-12-15"},
    )
    chart = _chart(refused, observed_env, "G01")
    assert chart.status == DashboardQueryRowStatus.OUTPUT_LIMIT
    assert chart.observed_range == ChartObservedRange(
        coverage=DashboardQueryCoverage.OBSERVED_ONLY,
        observed_start=date(2026, 1, 5),
        observed_end=date(2026, 11, 30),
    )


async def test_options_only_and_legacy_payloads_never_invent_dates(
    observed_env: _Covered,
):
    """Uncomputed coverage has no bounds; an absent chart field is omitted."""
    response = await _query(
        observed_env,
        charts=[],
        options=[{"control_id": "period"}],
    )
    payload = response.model_dump(mode="json")
    assert payload["charts"] == []
    assert payload["coverage"]["coverage"] == "uncomputed"
    assert response.coverage.observed_start is None
    assert response.coverage.observed_end is None

    with pytest.raises(ValidationError):
        ChartObservedRange()  # type: ignore[call-arg]
    with pytest.raises(ValidationError):
        ChartObservedRange(
            coverage=DashboardQueryCoverage.UNCOMPUTED,
            observed_start=date(2026, 1, 5),
            observed_end=date(2026, 11, 30),
        )
    with pytest.raises(ValidationError):
        ChartObservedRange(
            coverage=DashboardQueryCoverage.OBSERVED_ONLY,
            observed_start=date(2026, 1, 5),
        )
    with pytest.raises(ValidationError):
        ChartObservedRange(
            coverage=DashboardQueryCoverage.OBSERVED_ONLY,
            observed_start=date(2026, 11, 30),
            observed_end=date(2026, 1, 5),
        )

    legacy = ChartResult(
        chart_id="legacy",
        status=DashboardQueryRowStatus.COMPLETE,
        scope=QueryScope(),
        true_row_count=1,
        returned_row_count=1,
    )
    assert "observed_range" not in legacy.model_dump(mode="json")
