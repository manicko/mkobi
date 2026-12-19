"""Marked profile calculations through the managed HTTP and SQL boundary."""

import json
from collections.abc import AsyncIterator, Iterator
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError
from sqlalchemy import delete, event

from mkobi.api.deps import get_current_user_dependency, get_dashboard_query_service
from mkobi.api.routes.dashboard_queries import router as query_router
from mkobi.dashboard_packages.models import DashboardPackageDefinition
from mkobi.dashboard_packages.theiss.validation import validate_definition
from mkobi.db.models.aggregated_data import AggregatedData
from mkobi.db.repositories.dashboard_query_repo import RowScope
from mkobi.models.dashboard_package import (
    DashboardPackageApplyRequest,
    DashboardPackagePreviewRequest,
)
from mkobi.models.dashboard_query import (
    DashboardPackageQueryRequest,
    QueryEntityScope,
)
from mkobi.models.enums import (
    DashboardQueryDimensionMode,
    DashboardQueryValueReason,
    ErrorCode,
    UserRole,
)
from mkobi.models.user import UserRead
from mkobi.services import dashboard_package_service
from mkobi.utils.exceptions import AppException, add_exception_handlers
from tests.dashboard_packages import query_fixtures as fx
from tests.dashboard_packages.test_dashboard_query_entity_scope import (
    _QueryEnv,
    _scope,
    _v2_resource_payload,
    package_env as package_env,
    scope_env as scope_env,
)
from tests.dashboard_packages.theiss_v2_package_rollback import frozen_v1_definition

pytestmark = pytest.mark.usefixtures("setup_test_database")

_PROFILE_CHARTS = ("G05", "G06", "G07", "G08", "G09", "G10")
_GLOBAL_INTERVAL = {"start": "2025-01-06", "end": "2026-01-12"}


@pytest.fixture
def scope_rows() -> tuple[fx.SourceRow, ...]:
    def row(
        day: str,
        brand: str,
        advertiser: str,
        channel: str,
        ratings: tuple[float, float, float, float],
        *,
        category: str = "C1",
        audience: str = "A1",
        duration: float = 20,
        prime: str = "Prime",
        source_channel: str | None = None,
    ) -> fx.SourceRow:
        return replace(
            fx.CURRENT_ROWS[0],
            day=date.fromisoformat(day),
            brand=brand,
            advertiser=advertiser,
            channel=channel,
            source_channel=source_channel or channel,
            ratings=ratings,
            audience=audience,
            category=category,
            duration=duration,
            prime_status=prime,
        )

    first_week = date(2026, 1, 5)
    scatter_population = tuple(
        row(
            (first_week + timedelta(weeks=index)).isoformat(),
            brand,
            advertiser,
            "Ch-Scatter",
            (rating, rating, rating, rating),
            category="Scatter",
        )
        for brand, advertiser, rating, count in (
            ("A", "ZZ-A", 100, 5),
            ("B", "AA-B", 80, 10),
        )
        for index in range(count)
    )
    scatter_budget = tuple(
        row(
            "2026-10-05",
            brand,
            brand,
            "Ch-Budget",
            (1, 1, 1, 1),
            category="ScatterBudget",
        )
        for brand in ("X", "Y", "Z")
    )
    return (
        row("2025-01-06", "Old", "Old", "Ch-Old", (30, 30, 30, 30)),
        row(
            "2026-01-08",
            "A",
            "Zeta",
            "Ch-A",
            (4, 0, 40, 0),
            duration=0,
            source_channel="Ch-A (network)",
        ),
        row(
            "2026-01-09",
            "A",
            "Zeta",
            "Ch-A",
            (3, 3, 30, 3),
            category="C2",
            source_channel="Ch-A (internet)",
        ),
        row("2026-01-10", "A", "Zeta", "Ch-B", (2, 2, 20, 2)),
        row("2026-01-10", "A", "Zeta", "Ch-B", (1, 1, 1, 1), category="Duration"),
        row(
            "2026-01-11",
            "B",
            "Alpha",
            "Ch-B",
            (12, 12, 10, 1),
            category="C2",
            prime="Unknown",
        ),
        row("2026-01-12", "Z", "Zero", "Ch-Z", (0, 0, 0, 0), category="C2", duration=0),
        row("2026-01-10", "C", "Echo", "Ch-x", (3, 3, 4, 4), audience="A2"),
        row("2026-01-10", "D", "Foxtrot", "Ch-X", (3, 1, 8, 2), audience="A2"),
        row(
            "2026-01-12",
            "Outside category",
            "Out",
            "Ch-Out",
            (999, 999, 999, 999),
            category="C3",
        ),
        row("2026-01-20", "Outside dates", "Out", "Ch-Out", (999, 999, 999, 999)),
        row(
            "0001-01-01",
            "First",
            "First",
            "Ch-First",
            (1, 1, 1, 1),
            category="CalendarLimits",
        ),
        row(
            "9999-12-31",
            "Last",
            "Last",
            "Ch-Last",
            (1, 1, 1, 1),
            category="CalendarLimits",
        ),
        *scatter_population,
        row("2026-01-06", "C", "CC", "Ch-1", (0, 0, 0, 0), category="ScatterZero1"),
        row("2026-01-07", "C", "CC", "Ch-2", (0, 0, 0, 0), category="ScatterZero2"),
        row(
            "2017-12-31",
            "OTHERS",
            "OTHERS",
            "Ch-Edge",
            (999, 999, 999, 999),
            category="ScatterEdges",
        ),
        row(
            "2018-01-01",
            "OTHERS",
            "OTHERS",
            "Ch-Edge",
            (10, 10, 10, 10),
            category="ScatterEdges",
        ),
        row(
            "2018-01-07",
            "OTHERS",
            "OTHERS",
            "Ch-Edge",
            (5, 5, 5, 5),
            category="ScatterEdges",
        ),
        row(
            "2018-12-31",
            "OTHERS",
            "OTHERS",
            "Ch-Edge",
            (20, 20, 20, 20),
            category="ScatterEdges",
        ),
        row(
            "2019-01-01",
            "OTHERS",
            "OTHERS",
            "Ch-Edge",
            (999, 999, 999, 999),
            category="ScatterEdges",
        ),
        *scatter_budget,
        row(
            "2027-01-01",
            "Next",
            "Next",
            "Ch-Budget",
            (1, 1, 1, 1),
            category="ScatterBudget",
        ),
    )


_STRUCTURE_CODES = ("G05", "G06", "G07", "G08", "G09", "G10", "G11")
_MULTI_INTERVAL = {"start": "2024-06-01", "end": "2026-01-12"}


def _multi_row(
    day: str,
    brand: str,
    *,
    duration: float = 10.0,
    category: str = "C1",
    channel: str = "Ch-A",
    ad_type: str = "T1",
    distribution: str = "D1",
    prime: str = "Prime",
    position: str = "P1",
    ratings: tuple[float, float, float, float] = (10.0, 5.0, 20.0, 8.0),
    audience: str = "A1",
) -> fx.SourceRow:
    return replace(
        fx.CURRENT_ROWS[0],
        day=date.fromisoformat(day),
        brand=brand,
        advertiser=f"Adv-{brand}",
        duration=duration,
        segment=channel,
        channel=channel,
        source_channel=channel,
        ratings=ratings,
        ad_type=ad_type,
        distribution=distribution,
        prime_status=prime,
        position=position,
        audience=audience,
        category=category,
    )


def _multi_year_rows() -> tuple[fx.SourceRow, ...]:
    """Three in-interval years (2024-2026) plus out-of-interval rows."""
    return (
        _multi_row(
            "2024-06-15",
            "A",
            duration=10,
            channel="Ch-A",
            ad_type="T1",
            distribution="D1",
            ratings=(10, 5, 20, 8),
        ),
        _multi_row(
            "2024-12-31",
            "B",
            duration=20,
            category="C2",
            channel="Ch-B",
            ad_type="T2",
            distribution="D2",
            position="P2",
            ratings=(15, 7, 25, 10),
        ),
        _multi_row(
            "2025-03-01",
            "A",
            duration=0,
            channel="Ch-A",
            ad_type="T1",
            distribution="D1",
            ratings=(5, 2, 10, 4),
        ),
        _multi_row(
            "2025-07-01",
            "B",
            duration=30,
            category="C2",
            channel="Ch-B",
            ad_type="T2",
            distribution="D2",
            position="P2",
            ratings=(10, 4, 12, 6),
        ),
        _multi_row(
            "2025-07-02",
            "A",
            duration=10,
            channel="Ch-C",
            ad_type="T2",
            distribution="D2",
            prime="Unknown",
            position="P3",
            ratings=(3, 1, 4, 2),
        ),
        _multi_row(
            "2026-01-05",
            "A",
            duration=20,
            channel="Ch-C",
            ad_type="T1",
            distribution="D1",
            ratings=(7, 3, 14, 5),
        ),
        _multi_row(
            "2026-01-06",
            "C",
            duration=10,
            category="C2",
            channel="Ch-A",
            ad_type="T1",
            distribution="D1",
            ratings=(2, 1, 3, 1),
        ),
        _multi_row(
            "2026-01-07",
            "A",
            duration=10,
            channel="Ch-A",
            ad_type="T2",
            distribution="D2",
            prime="Unknown",
            position="P2",
            ratings=(1, 0, 2, 0),
        ),
        _multi_row(
            "2026-01-08",
            "B",
            duration=40,
            category="C2",
            channel="Ch-B",
            ad_type="T2",
            distribution="D1",
            position="P3",
            ratings=(4, 2, 8, 3),
        ),
        _multi_row("2027-02-01", "A", channel="Ch-A", ratings=(99, 99, 99, 99)),
        _multi_row("2024-01-01", "Out", channel="Ch-A", ratings=(99, 99, 99, 99)),
    )


@pytest.fixture
async def raw_env(
    package_env: tuple[Any, Any, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[_QueryEnv]:
    """Activated Theiss dashboard with no seeded rows and the real HTTP route."""
    maker, actor, package_service = package_env
    result = await fx.activated(maker, actor)
    query_service = fx.build_service(maker, actor)
    rank_spy = AsyncMock(wraps=query_service.repo.market_entity_rank)
    monkeypatch.setattr(query_service.repo, "market_entity_rank", rank_spy)
    user = UserRead(
        id=actor,
        email=f"{actor}@multi.example.com",
        role=UserRole.ADMIN,
        is_active=True,
        created_at=datetime.now(tz=UTC),
    )
    app = FastAPI()
    add_exception_handlers(app)
    app.include_router(query_router)
    app.dependency_overrides[get_dashboard_query_service] = lambda: query_service
    app.dependency_overrides[get_current_user_dependency] = lambda: user
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        yield _QueryEnv(client, maker, package_service, query_service, rank_spy, result)


def _payload(rows: tuple[fx.SourceRow, ...], *, covered: bool) -> list[dict[str, Any]]:
    if covered:
        return [fx.observed_row(row) for row in rows]
    return [fx.stored_row(row) for row in rows]


async def _seed_all_graphs_equivalent(
    maker: Any,
    result: Any,
    payload: list[dict[str, Any]],
) -> None:
    """Seed the same payload under every mapped stored-graph row."""
    await _seed_under_keys(
        maker,
        result,
        {
            key: [
                {
                    "dims": dict(item["dims"]),
                    "metrics": item["metrics"],
                }
                for item in payload
            ]
            for key in result.binding.runtime_ids.graphs
        },
    )


async def _seed_under_keys(
    maker: Any,
    result: Any,
    payloads: dict[str, list[dict[str, Any]]],
) -> None:
    """Seed payloads under explicit stored-graph keys, not every graph."""
    async with maker() as db:
        for graph_key, items in payloads.items():
            graph_id = result.binding.runtime_ids.graphs[graph_key]
            for item in items:
                db.add(
                    AggregatedData(
                        dashboard_id=result.dashboard_id,
                        graph_id=graph_id,
                        dims=item["dims"],
                        metrics=item["metrics"],
                    )
                )
        await db.commit()


def _structure_request(
    env: _QueryEnv,
    *codes: str,
    interval: dict[str, str] | None = _MULTI_INTERVAL,
    profile_year: int | None = None,
    all_profile_years: bool | None = None,
    **extra: Any,
) -> dict[str, Any]:
    request: dict[str, Any] = {
        "audience": "A1",
        "chart_ids": [env.chart(code) for code in codes] or None,
        "date_interval": interval,
        "entity_scope": _scope(categories=("C1", "C2")),
    }
    if profile_year is not None:
        request["profile_year"] = profile_year
    if all_profile_years is not None:
        request["all_profile_years"] = all_profile_years
    request.update(extra)
    return request


@contextmanager
def _capture_select_statements(maker: Any) -> Iterator[list[str]]:
    """Capture every real SELECT statement, regardless of table."""
    engine = maker.kw["bind"].sync_engine
    statements: list[str] = []

    def record(
        _connection: Any,
        _cursor: Any,
        statement: str,
        _parameters: Any,
        _context: Any,
        _executemany: bool,
    ) -> None:
        if statement.lstrip().lower().startswith("select"):
            statements.append(statement)

    event.listen(engine, "after_cursor_execute", record)
    try:
        yield statements
    finally:
        event.remove(engine, "after_cursor_execute", record)


@pytest.fixture
def year_spy(scope_env: _QueryEnv, monkeypatch: pytest.MonkeyPatch) -> AsyncMock:
    spy = AsyncMock(wraps=scope_env.query_service.repo.latest_profile_year)
    monkeypatch.setattr(scope_env.query_service.repo, "latest_profile_year", spy)
    return spy


def _request(scope_env: _QueryEnv, *codes: str) -> dict[str, Any]:
    return {
        "audience": "A1",
        "chart_ids": [scope_env.chart(code) for code in codes],
        "date_interval": _GLOBAL_INTERVAL,
        "entity_scope": _scope(categories=("C1", "C2")),
    }


@pytest.mark.parametrize(
    ("audience", "mode", "measure", "totals"),
    [
        ("A1", "brand", "RtgPerSum", {"brand:B": 12, "brand:A": 9, "brand:Z": 0}),
        (
            "A1",
            "advertiser",
            "StandRtgPerSum",
            {"advertiser:Alpha": 12, "advertiser:Zeta": 5, "advertiser:Zero": 0},
        ),
        ("A2", "brand", "SalesRtgPerSum", {"brand:D": 8, "brand:C": 4}),
        (
            "A2",
            "advertiser",
            "StandSalesRtgPerSum",
            {"advertiser:Echo": 4, "advertiser:Foxtrot": 2},
        ),
    ],
)
async def test_profiles_share_canonical_year_rank_and_totals(
    scope_env: _QueryEnv,
    year_spy: AsyncMock,
    audience: str,
    mode: str,
    measure: str,
    totals: dict[str, int],
):
    request = _request(scope_env, *_PROFILE_CHARTS)
    request.update(
        audience=audience, measure=measure, entity_scope=_scope(mode, ("C1", "C2"))
    )
    response = await scope_env.client.post(scope_env.url, json=request)
    assert response.status_code == 200, response.text
    rank_graph = scope_env.result.binding.runtime_ids.graphs[scope_env.chart("G01")]
    for spy in (year_spy, scope_env.rank_spy):
        spy.assert_awaited_once()
        call = spy.await_args
        assert call is not None
        assert call.args[:2] == (rank_graph, scope_env.result.dashboard_id)
    combined = response.json()["charts"]
    assert len(combined) == len(_PROFILE_CHARTS)
    for chart in combined:
        assert (
            chart["scope"]["profile_year"],
            chart["scope"]["date_start"],
            chart["scope"]["date_end"],
        ) == (
            2026,
            "2026-01-01",
            "2026-01-12",
        )
        assert [group["id"] for group in chart["groups"]] == list(totals)
        amounts: dict[str, float] = {}
        for row in chart["rows"]:
            group = row["key"]["group"]
            amounts[group] = amounts.get(group, 0) + row["values"]["value"]["value"]
        assert amounts == totals

    # Recheck every chart alone once, including the canonical source on G10-only.
    if measure == "RtgPerSum":
        for chart in combined:
            year_spy.reset_mock()
            scope_env.rank_spy.reset_mock()
            subset = await scope_env.client.post(
                scope_env.url, json={**request, "chart_ids": [chart["chart_id"]]}
            )
            assert subset.status_code == 200, subset.text
            assert subset.json()["charts"] == [chart]
            for spy in (year_spy, scope_env.rank_spy):
                spy.assert_awaited_once()
                call = spy.await_args
                assert call is not None and call.args[0] == rank_graph


async def test_channels_use_market_volume_order_including_the_pool(
    scope_env: _QueryEnv,
):
    request = _request(scope_env, "G10")
    request.update(
        profile_year=2026,
        entity_scope=_scope(categories=("C1", "C2"), entities=("A", "Z")),
    )
    response = await scope_env.client.post(scope_env.url, json=request)
    assert response.status_code == 200, response.text
    (chart,) = response.json()["charts"]
    assert chart["segment_order"] == ["Ch-B", "Ch-A", "Ch-Z"]
    assert [group["id"] for group in chart["groups"]] == [
        "brand:A",
        "brand:Z",
        "others",
    ]
    rows = {
        (row["key"]["group"], row["key"]["segment"]): row["values"]
        for row in chart["rows"]
    }
    assert set(rows) == {
        ("brand:A", "Ch-A"),
        ("brand:A", "Ch-B"),
        ("brand:Z", "Ch-Z"),
        ("others", "Ch-B"),
    }
    for key, total, share in [
        (("brand:A", "Ch-A"), 7, 7 / 9),
        (("brand:A", "Ch-B"), 2, 2 / 9),
        (("others", "Ch-B"), 12, 1),
    ]:
        assert rows[key]["value"] == {"value": total, "reason": None}
        assert rows[key]["share"]["value"] == pytest.approx(share)
    assert rows["brand:Z", "Ch-Z"]["value"] == {"value": 0, "reason": None}
    assert rows["brand:Z", "Ch-Z"]["share"] == {
        "value": None,
        "reason": DashboardQueryValueReason.ZERO_DENOMINATOR,
    }


async def test_channels_and_entities_break_equal_volume_ties_by_canonical_value(
    scope_env: _QueryEnv,
):
    request = _request(scope_env, "G10")
    request.update(audience="A2", profile_year=2026)
    response = await scope_env.client.post(scope_env.url, json=request)
    assert response.status_code == 200, response.text
    (chart,) = response.json()["charts"]
    assert [group["id"] for group in chart["groups"]] == ["brand:C", "brand:D"]
    assert chart["segment_order"] == ["Ch-X", "Ch-x"]


async def test_duration_and_unknown_survive_zero_and_pooling(scope_env: _QueryEnv):
    request = _request(scope_env, "G05", "G08")
    request.update(
        entity_scope=_scope(categories=("C1", "C2", "Duration"), entities=("A", "Z"))
    )
    response = await scope_env.client.post(scope_env.url, json=request)
    assert response.status_code == 200, response.text
    duration, prime = response.json()["charts"]
    a = [row for row in duration["rows"] if row["key"]["group"] == "brand:A"]
    assert [
        (
            float(row["key"]["segment"]),
            row["values"]["value"]["value"],
            row["values"]["share"]["value"],
        )
        for row in a
    ] == [(0, 4, 0.4), (20, 6, 0.6)]
    averages = {
        annotation["dimensions"]["group"]: annotation["value"]
        for annotation in duration["annotations"]
    }
    assert averages["brand:A"] == {"value": 12, "reason": None}
    assert averages["brand:Z"] == {
        "value": None,
        "reason": DashboardQueryValueReason.ZERO_DENOMINATOR,
    }
    (pool,) = [row for row in prime["rows"] if row["key"]["group"] == "others"]
    assert pool["key"]["segment"] == "Unknown"
    assert pool["values"] == {
        "value": {"value": 12, "reason": None},
        "share": {"value": 1, "reason": None},
    }
    assert "segment_order" not in duration and "segment_order" not in prime


@pytest.mark.parametrize(("year", "audience"), [(2024, "A1"), (None, "Missing")])
async def test_unresolved_or_disjoint_structure_scope_is_empty_without_rank(
    scope_env: _QueryEnv,
    year_spy: AsyncMock,
    year: int | None,
    audience: str,
):
    request = _request(scope_env, "G10")
    request.update(profile_year=year, audience=audience)
    response = await scope_env.client.post(scope_env.url, json=request)
    assert response.status_code == 200, response.text
    (chart,) = response.json()["charts"]
    assert chart["status"] == "empty" and "segment_order" not in chart
    assert chart["scope"]["profile_year"] == year
    assert chart["scope"]["date_start"] is None and chart["scope"]["date_end"] is None
    assert year_spy.await_count == (1 if year is None else 0)
    scope_env.rank_spy.assert_not_awaited()


@pytest.mark.parametrize("boundary", ["0001-01-01", "9999-12-31"])
async def test_structure_accepts_inclusive_civil_endpoints(
    scope_env: _QueryEnv, boundary: str
):
    request = _request(scope_env, "G10")
    year = int(boundary[:4])
    request.update(
        profile_year=year,
        date_interval={"start": boundary, "end": boundary},
        entity_scope=_scope(categories=("CalendarLimits",)),
    )
    response = await scope_env.client.post(scope_env.url, json=request)
    assert response.status_code == 200, response.text
    (chart,) = response.json()["charts"]
    assert chart["status"] == "complete" and chart["true_row_count"] == 1
    assert chart["scope"]["profile_year"] == year
    assert chart["scope"]["date_start"] == chart["scope"]["date_end"] == boundary


async def test_out_of_domain_structure_year_refuses_whole_chart_and_option_request(
    scope_env: _QueryEnv,
):
    request = _request(scope_env, "G01", "G10")
    request.update(profile_year=10000, options=[{"control_id": "profile-year"}])
    with fx.capture_query_reads(scope_env.maker) as reads:
        response = await scope_env.client.post(scope_env.url, json=request)
    assert response.status_code == 422
    assert response.json()["code"] == ErrorCode.VALIDATION_ERROR
    assert reads == []
    scope_env.rank_spy.assert_not_awaited()


async def test_market_charts_ignore_structure_year(
    scope_env: _QueryEnv, year_spy: AsyncMock
):
    request = _request(scope_env, "G01", "G02", "G03", "G04")
    before = await scope_env.client.post(
        scope_env.url, json={**request, "profile_year": 2025}
    )
    after = await scope_env.client.post(
        scope_env.url, json={**request, "profile_year": 2026}
    )
    assert before.status_code == after.status_code == 200
    assert before.json()["charts"] == after.json()["charts"]
    year_spy.assert_not_awaited()


@pytest.mark.parametrize(
    ("year", "offset", "candidate", "valid"),
    [(2026, 0, "2025", True), (2026, 1, "2026", True), (2024, 0, "2025", False)],
)
async def test_options_keep_selected_year_and_validate_membership_across_pages(
    scope_env: _QueryEnv,
    year_spy: AsyncMock,
    year: int,
    offset: int,
    candidate: str,
    valid: bool,
):
    request = _request(scope_env)
    request.update(
        profile_year=year,
        options=[{"control_id": "profile-year", "offset": offset, "limit": 1}],
    )
    response = await scope_env.client.post(scope_env.url, json=request)
    assert response.status_code == 200, response.text
    (option,) = response.json()["options"]
    assert option["total_count"] == 2
    assert [value["value"] for value in option["values"]] == [candidate]
    assert option["validity"] == {
        "control_id": "profile-year",
        "valid": [str(year)] if valid else [],
        "invalid": [] if valid else [str(year)],
    }
    year_spy.assert_not_awaited()
    scope_env.rank_spy.assert_not_awaited()


@pytest.mark.parametrize("budget", [2, 3])
async def test_channel_overflow_retains_exact_segment_count_without_order(
    scope_env: _QueryEnv, budget: int
):
    scope_env.query_service.max_rows_per_graph = budget
    with fx.capture_query_reads(scope_env.maker) as reads:
        response = await scope_env.client.post(
            scope_env.url, json={**_request(scope_env, "G10"), "profile_year": 2026}
        )
    assert response.status_code == 200, response.text
    (chart,) = response.json()["charts"]
    assert (chart["status"], chart["true_row_count"], chart["returned_row_count"]) == (
        "output_limit",
        4,
        0,
    )
    assert chart["rows"] == chart["groups"] == [] and "segment_order" not in chart
    reductions = [read for read in reads if "segment_total" in read.sql]
    assert len(reductions) == 1
    # One statement carries the exact total as a window column computed before
    # the limit, so the refusing reduction is bounded at ``budget + 1`` rows and
    # never re-executed for the count.
    assert reductions[0].limit() == budget + 1
    assert reductions[0].transferred_rows == min(4, budget + 1)


@pytest.mark.parametrize("invalid", ["flag", "companion"])
async def test_invalid_duration_definition_has_typed_trusted_preview_refusal(
    scope_env: _QueryEnv,
    monkeypatch: pytest.MonkeyPatch,
    invalid: str,
):
    payload = _v2_resource_payload()
    chart = next(chart for chart in payload["charts"] if chart["code"] == "G05")
    if invalid == "flag":
        chart["show_duration_average"] = False
        reason = "average duration annotation"
    else:
        chart["measure_ids"].remove("StandRtgPerSum")
        reason = "both measures in each rating family"

    def admitted(_key):
        definition = DashboardPackageDefinition.model_validate_json(json.dumps(payload))
        validate_definition(definition)
        return definition

    monkeypatch.setattr(
        dashboard_package_service,
        "load_dashboard_package",
        admitted,
    )
    service = dashboard_package_service.DashboardPackageService(
        scope_env.package_service.guard
    )
    with (
        fx.capture_query_reads(scope_env.maker) as reads,
        pytest.raises(AppException) as failure,
    ):
        async with scope_env.maker() as db:
            await service.preview("theiss", DashboardPackagePreviewRequest(), db)
    assert failure.value.code == ErrorCode.VALIDATION_ERROR
    assert reason in failure.value.detail
    assert reads == []


def _scatter_request(scope_env: _QueryEnv, *codes: str) -> dict[str, Any]:
    return {
        **_request(scope_env, *codes),
        "profile_year": 2026,
        "date_interval": {"start": "2026-01-01", "end": "2026-12-31"},
        "entity_scope": _scope(categories=("Scatter",)),
    }


@pytest.mark.parametrize(
    ("mode", "selection", "expected"),
    [
        ("brand", (), [("brand:B", 800, 10, 80), ("brand:A", 500, 5, 100)]),
        ("brand", ("A",), [("brand:A", 500, 5, 100)]),
        ("advertiser", ("ZZ-A",), [("advertiser:ZZ-A", 500, 5, 100)]),
    ],
)
async def test_scatter_centres_are_weighted_over_the_full_market(
    scope_env: _QueryEnv,
    mode: str,
    selection: tuple[str, ...],
    expected: list[tuple[str, int, int, int]],
):
    request = _scatter_request(scope_env, "G11")
    request["entity_scope"] = _scope(mode, ("Scatter",), selection)
    with fx.capture_query_reads(scope_env.maker) as reads:
        response = await scope_env.client.post(scope_env.url, json=request)
    assert response.status_code == 200, response.text
    (chart,) = response.json()["charts"]
    assert chart["status"] == "complete"
    assert chart["true_row_count"] == chart["returned_row_count"] == len(expected)
    assert chart["rows"] == chart["scatter_points"] == chart["scatter_summaries"] == []
    scatter = chart["profile_scatter"]
    assert scatter["year"] == 2026
    assert scatter["x_center"] == {"value": 7.5, "reason": None}
    assert scatter["y_center"]["value"] == pytest.approx(1300 / 15)
    assert scatter["y_center"]["reason"] is None
    assert [
        (
            point["group"]["id"],
            point["total_rating"],
            point["observed_weeks"],
            point["aww"],
        )
        for point in scatter["points"]
    ] == expected
    assert chart["groups"] == [point["group"] for point in scatter["points"]]
    (visible,) = [read for read in reads if "week_rating" in read.sql]
    # One statement serves the page and the whole-scope totals.
    assert "visible_count" in visible.sql
    assert visible.limit() == scope_env.query_service.max_rows_per_graph + 1
    assert visible.transferred_rows == len(expected)


@pytest.mark.parametrize("include_nonzero", [False, True])
async def test_scatter_counts_a_duplicated_zero_week_once(
    scope_env: _QueryEnv, include_nonzero: bool
):
    request = _scatter_request(scope_env, "G11")
    categories = ("ScatterZero1", "ScatterZero2")
    if include_nonzero:
        categories = (*categories, "Scatter")
    request["entity_scope"] = _scope(categories=categories)
    response = await scope_env.client.post(scope_env.url, json=request)
    assert response.status_code == 200, response.text
    (chart,) = response.json()["charts"]
    scatter = chart["profile_scatter"]
    assert scatter["x_center"]["value"] == pytest.approx(
        16 / 3 if include_nonzero else 1
    )
    assert scatter["y_center"]["value"] == pytest.approx(
        1300 / 16 if include_nonzero else 0
    )
    ids = [point["group"]["id"] for point in scatter["points"]]
    assert ids == (
        ["brand:B", "brand:A", "brand:C"] if include_nonzero else ["brand:C"]
    )
    zero = scatter["points"][-1]
    assert (zero["total_rating"], zero["observed_weeks"], zero["aww"]) == (0, 1, 0)


@pytest.mark.parametrize(("start", "total"), [("2017-12-31", 35), ("2018-01-03", 25)])
async def test_scatter_clips_civil_dates_and_distinguishes_iso_years(
    scope_env: _QueryEnv,
    start: str,
    total: int,
):
    request = _scatter_request(scope_env, "G11")
    request.update(
        profile_year=2018,
        date_interval={"start": start, "end": "2019-01-01"},
        entity_scope=_scope(categories=("ScatterEdges",), entities=("OTHERS",)),
    )
    response = await scope_env.client.post(scope_env.url, json=request)
    assert response.status_code == 200, response.text
    (chart,) = response.json()["charts"]
    assert chart["scope"]["date_start"] == max(start, "2018-01-01")
    assert chart["scope"]["date_end"] == "2018-12-31"
    scatter = chart["profile_scatter"]
    (point,) = scatter["points"]
    assert point["group"] == {
        "id": "brand:OTHERS",
        "label": "OTHERS",
        "value": "OTHERS",
        "kind": "brand",
    }
    assert (point["total_rating"], point["observed_weeks"], point["aww"]) == (
        total,
        2,
        total / 2,
    )
    assert (
        scatter["x_center"]["value"] == 2 and scatter["y_center"]["value"] == total / 2
    )


async def test_scatter_alone_matches_combined_structure_on_the_canonical_scope(
    scope_env: _QueryEnv,
    year_spy: AsyncMock,
):
    request = _scatter_request(scope_env, "G11")
    del request["profile_year"]
    canonical_graph = scope_env.result.binding.runtime_ids.graphs[
        scope_env.chart("G01")
    ]
    alone = await scope_env.client.post(scope_env.url, json=request)
    assert alone.status_code == 200, alone.text
    for spy in (year_spy, scope_env.rank_spy):
        spy.assert_awaited_once()
        assert spy.await_args is not None and spy.await_args.args[0] == canonical_graph
        spy.reset_mock()
    all_ids = [scope_env.chart(code) for code in (*_PROFILE_CHARTS, "G11")]
    combined = await scope_env.client.post(
        scope_env.url, json={**request, "chart_ids": all_ids}
    )
    assert combined.status_code == 200, combined.text
    assert len(combined.json()["charts"]) == 7
    results = {chart["chart_id"]: chart for chart in combined.json()["charts"]}
    assert alone.json()["charts"] == [results[scope_env.chart("G11")]]
    for spy in (year_spy, scope_env.rank_spy):
        spy.assert_awaited_once()
        assert spy.await_args is not None and spy.await_args.args[0] == canonical_graph


@pytest.mark.parametrize("case", ["no-visible", "no-market", "disjoint", "unresolved"])
async def test_scatter_distinguishes_its_empty_states(scope_env: _QueryEnv, case: str):
    request = _scatter_request(scope_env, "G11")
    if case == "no-visible":
        request["entity_scope"] = _scope(categories=("Scatter",), entities=("Missing",))
    elif case in {"no-market", "unresolved"}:
        request["entity_scope"] = _scope(categories=("Missing",))
        if case == "unresolved":
            del request["profile_year"]
    else:
        request["profile_year"] = 2025
    with fx.capture_query_reads(scope_env.maker) as reads:
        response = await scope_env.client.post(scope_env.url, json=request)
    assert response.status_code == 200, response.text
    payload = response.json()
    (chart,) = payload["charts"]
    assert chart["status"] == "empty"
    assert (
        chart["true_row_count"]
        == chart["returned_row_count"]
        == payload["total_returned_rows"]
        == 0
    )
    assert chart["rows"] == chart["groups"] == []
    scatter_reads = [read for read in reads if "week_rating" in read.sql]
    if case in {"disjoint", "unresolved"}:
        scope_env.rank_spy.assert_not_awaited()
        assert scatter_reads == []
        assert (
            chart["scope"]["date_start"] is None and chart["scope"]["date_end"] is None
        )
    else:
        (summary,) = scatter_reads
        budget = min(
            scope_env.query_service.max_rows_per_graph,
            scope_env.query_service.max_rows_total,
        )
        assert "visible_count" in summary.sql and summary.limit() == budget + 1
    if case == "unresolved":
        assert "profile_scatter" not in chart and chart["scope"]["profile_year"] is None
        return
    scatter = chart["profile_scatter"]
    assert scatter["year"] == chart["scope"]["profile_year"] == request["profile_year"]
    assert scatter["points"] == []
    if case == "no-visible":
        assert scatter["x_center"] == {"value": 7.5, "reason": None}
        assert scatter["y_center"]["value"] == pytest.approx(1300 / 15)
    else:
        assert (
            scatter["x_center"]
            == scatter["y_center"]
            == {"value": None, "reason": DashboardQueryValueReason.NO_DATA}
        )


@pytest.mark.parametrize("scope_env", ["scatter_first"], indirect=True)
@pytest.mark.parametrize("overflow", [False, True])
async def test_scatter_empty_and_overflow_leave_the_later_chart_budget(
    scope_env: _QueryEnv,
    overflow: bool,
):
    scope_env.query_service.max_rows_total = 1
    later_code = "G03" if overflow else "G10"
    request = _scatter_request(scope_env, later_code, "G11")
    request.update(
        date_interval={"start": "2026-10-01", "end": "2027-01-01"},
        entity_scope=_scope(
            categories=("ScatterBudget",), entities=() if overflow else ("Missing",)
        ),
    )
    with fx.capture_query_reads(scope_env.maker) as reads:
        response = await scope_env.client.post(scope_env.url, json=request)
    assert response.status_code == 200, response.text
    payload = response.json()
    scatter, later = payload["charts"]
    assert scatter["chart_id"] == scope_env.chart("G11")
    assert (
        scatter["returned_row_count"] == 0
        and scatter["groups"] == scatter["rows"] == []
    )
    if overflow:
        assert scatter["status"] == "output_limit" and scatter["true_row_count"] == 3
        assert "profile_scatter" not in scatter
    else:
        assert scatter["status"] == "empty" and scatter["true_row_count"] == 0
        assert scatter["profile_scatter"]["points"] == []
    assert later["chart_id"] == scope_env.chart(later_code)
    assert (
        later["status"] == "complete"
        and later["returned_row_count"] == payload["total_returned_rows"] == 1
    )
    (summary,) = [read for read in reads if "week_rating" in read.sql]
    # The scatter runs first with one row of total budget, so its page is
    # bounded at ``budget + 1`` in the same statement as its totals.
    assert "visible_count" in summary.sql and summary.limit() == 2


def _ordered_structure_ids(env: _QueryEnv, codes: tuple[str, ...]) -> list[str]:
    definition = env.result.binding.snapshot
    layout = [
        cid for section in definition.layout.sections for cid in section.chart_ids
    ]
    requested = {env.chart(code) for code in codes}
    ordered = [cid for cid in layout if cid in requested]
    ordered += sorted(requested.difference(layout))
    return ordered


@pytest.mark.parametrize("covered", [True, False], ids=["covered", "legacy"])
async def test_all_profile_years_parity_with_single_year(
    raw_env: _QueryEnv,
    monkeypatch: pytest.MonkeyPatch,
    covered: bool,
) -> None:
    """Every chart/year entry equals the single-year request for that year."""
    rows = _multi_year_rows()
    if covered:
        await fx.seed_observed(
            raw_env.maker, raw_env.result, [fx.observed_row(row) for row in rows]
        )
    else:
        await fx.seed_bases(raw_env.maker, raw_env.result, rows)
    spy = AsyncMock(wraps=raw_env.query_service.repo.profile_years)
    monkeypatch.setattr(raw_env.query_service.repo, "profile_years", spy)
    reversed_codes = tuple(reversed(_STRUCTURE_CODES))
    request = _structure_request(raw_env, *reversed_codes, all_profile_years=True)
    response = await raw_env.client.post(raw_env.url, json=request)
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["profile_years"] == [2024, 2025, 2026]
    spy.assert_awaited_once()
    call = spy.await_args
    assert call is not None
    assert call.args[:2] == (raw_env.graph("G01"), raw_env.result.dashboard_id)
    assert call.args[2].profile_year is None
    ordered_ids = _ordered_structure_ids(raw_env, _STRUCTURE_CODES)
    expected_pairs = [
        (chart_id, year) for chart_id in ordered_ids for year in (2024, 2025, 2026)
    ]
    assert [
        (chart["chart_id"], chart["scope"]["profile_year"])
        for chart in payload["charts"]
    ] == expected_pairs
    clipped = {
        2024: ("2024-06-01", "2024-12-31"),
        2025: ("2025-01-01", "2025-12-31"),
        2026: ("2026-01-01", "2026-01-12"),
    }
    for chart in payload["charts"]:
        year = chart["scope"]["profile_year"]
        assert (
            chart["scope"]["date_start"],
            chart["scope"]["date_end"],
        ) == clipped[year]
    assert payload["total_returned_rows"] == sum(
        chart["returned_row_count"] for chart in payload["charts"]
    )
    assert payload["output_limit_reached"] is False
    for code in _STRUCTURE_CODES:
        chart_id = raw_env.chart(code)
        for year in (2024, 2025, 2026):
            lone_request = _structure_request(raw_env, code, profile_year=year)
            lone = await raw_env.client.post(raw_env.url, json=lone_request)
            assert lone.status_code == 200, lone.text
            lone_payload = lone.json()
            assert "profile_years" not in lone_payload
            expected = lone_payload["charts"][0]
            actual = next(
                chart
                for chart in payload["charts"]
                if chart["chart_id"] == chart_id
                and chart["scope"]["profile_year"] == year
            )
            assert actual == expected, (code, year)
            assert payload["coverage"] == lone_payload["coverage"]
    # The rank-graph availability agrees with the year option vocabulary on the
    # Theiss-like fixture whose option common graph is the base rank graph.
    option_request = {
        "chart_ids": [],
        "audience": "A1",
        "date_interval": _MULTI_INTERVAL,
        "entity_scope": _scope(categories=("C1", "C2")),
        "options": [{"control_id": "profile-year", "limit": 200}],
    }
    options = await raw_env.client.post(raw_env.url, json=option_request)
    assert options.status_code == 200, options.text
    option_payload = options.json()
    assert option_payload["coverage"]["coverage"] == "uncomputed"
    (year_page,) = option_payload["options"]
    assert [value["value"] for value in year_page["values"]] == [
        str(year) for year in (2024, 2025, 2026)
    ]


async def test_all_profile_years_empty_dataset_returns_empty_unbounded_entries(
    raw_env: _QueryEnv,
) -> None:
    """No available years yields profile_years [] and one EMPTY entry per chart."""
    request = _structure_request(raw_env, "G05", "G07", "G11", all_profile_years=True)
    response = await raw_env.client.post(raw_env.url, json=request)
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["profile_years"] == []
    assert payload["output_limit_reached"] is False
    assert payload["total_returned_rows"] == 0
    assert payload["coverage"]["coverage"] == "observed_only"
    assert [chart["chart_id"] for chart in payload["charts"]] == _ordered_structure_ids(
        raw_env, ("G05", "G07", "G11")
    )
    for chart in payload["charts"]:
        assert chart["status"] == "empty"
        assert chart["scope"]["profile_year"] is None
        assert chart["scope"]["date_start"] is None
        assert chart["scope"]["date_end"] is None
        assert "metric_coverage" not in chart
        assert "profile_scatter" not in chart
        lone = await raw_env.client.post(
            raw_env.url,
            json={
                "audience": "A1",
                "chart_ids": [chart["chart_id"]],
                "date_interval": _MULTI_INTERVAL,
                "entity_scope": _scope(categories=("C1", "C2")),
            },
        )
        assert lone.status_code == 200, lone.text
        assert lone.json()["charts"][0] == chart


@pytest.mark.parametrize(
    "changes",
    [
        {"period": "current_iso_ytd"},
        {"kind": "share_bar"},
        {"segment_field": "brand"},
        {"prior_to_current_arrows": True},
        {"scatter": True},
    ],
)
def test_observed_scatter_requires_its_exact_resource_shape(changes: dict[str, Any]):
    payload = _v2_resource_payload()
    chart = next(chart for chart in payload["charts"] if chart["code"] == "G11")
    chart.update(changes)
    if chart["scatter"] is True:
        legacy = _v2_resource_payload(observed_scatter=False)
        chart["scatter"] = next(
            chart for chart in legacy["charts"] if chart["code"] == "G11"
        )["scatter"]
    with pytest.raises(ValidationError, match="Observed weeks require profile scatter"):
        DashboardPackageDefinition.model_validate_json(json.dumps(payload))


def test_observed_scatter_requires_the_entity_scope_marker():
    payload = _v2_resource_payload()
    payload["manifest"]["required_capabilities"].remove("entity_scope_v2")
    next(chart for chart in payload["charts"] if chart["code"] == "G03")["period"] = (
        "calendar_year"
    )
    with pytest.raises(
        ValidationError,
        match="Observed-week scatter requires the entity_scope_v2 capability",
    ):
        DashboardPackageDefinition.model_validate_json(json.dumps(payload))


@pytest.mark.parametrize("covered", [True, False], ids=["covered", "legacy"])
async def test_all_profile_years_zero_rendered_segment_year_parity(
    raw_env: _QueryEnv, covered: bool
) -> None:
    """A null-only segment year yields the exact single-year EMPTY payload."""
    rows = (
        _multi_row(
            "2025-03-01",
            "A",
            distribution="D1",
            ad_type="T1",
            channel="Ch-A",
            ratings=(5, 2, 10, 4),
        ),
        _multi_row(
            "2025-04-01",
            "B",
            category="C2",
            distribution="D2",
            ad_type="T2",
            channel="Ch-B",
            ratings=(3, 1, 4, 2),
        ),
        _multi_row(
            "2026-01-05",
            "A",
            distribution="D1",
            ad_type="T1",
            channel="Ch-A",
            ratings=(7, 3, 14, 5),
        ),
    )
    snapshot = raw_env.result.binding.snapshot
    g07_key = fx.stored_graph_key_for(snapshot, "G07")
    payloads = {
        key: _payload(rows, covered=covered)
        for key in raw_env.result.binding.runtime_ids.graphs
    }
    g07_payload = _payload(rows, covered=covered)
    for row, item in zip(rows, g07_payload, strict=True):
        if row.day.year == 2025:
            item["dims"]["distribution"] = None
    payloads[g07_key] = g07_payload
    await _seed_under_keys(raw_env.maker, raw_env.result, payloads)
    request = _structure_request(raw_env, "G07", all_profile_years=True)
    with fx.capture_query_reads(raw_env.maker) as reads:
        response = await raw_env.client.post(raw_env.url, json=request)
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["profile_years"] == [2025, 2026]
    by_year = {chart["scope"]["profile_year"]: chart for chart in payload["charts"]}
    assert by_year[2025]["status"] == "empty"
    assert by_year[2026]["status"] == "complete"
    lone = await raw_env.client.post(
        raw_env.url, json=_structure_request(raw_env, "G07", profile_year=2025)
    )
    assert lone.status_code == 200, lone.text
    assert by_year[2025] == lone.json()["charts"][0]
    if covered:
        coverage = by_year[2025]["metric_coverage"]
        assert coverage["observed_facts"] == 2
        assert coverage["applicable_facts"] == 0
        assert coverage["measured_facts"] == 0
        assert coverage["missing_dimension_facts"] == 2
        assert coverage["measures"]["RtgPerSum"] == {
            "observed": 0,
            "available": False,
        }
        assert coverage["unavailable_reason"] == "no_data"
    else:
        assert "metric_coverage" not in by_year[2025]
    # profile_years + per-year rank + one segment reduction + observed_range;
    # no per-year census fallback and no graph-covered probe.
    assert len(reads) == 4
    assert len([read for read in reads if "segment_total" in read.sql]) == 1
    assert all(read.limit() != 1 for read in reads)


@pytest.mark.parametrize("covered", [True, False], ids=["covered", "legacy"])
async def test_all_profile_years_chart_graph_missing_year_probes_once(
    raw_env: _QueryEnv,
    monkeypatch: pytest.MonkeyPatch,
    covered: bool,
) -> None:
    """A chart graph missing two years probes covered state once, not per year."""
    rows = (
        _multi_row("2024-06-15", "A", channel="Ch-A", ratings=(10, 5, 20, 8)),
        _multi_row(
            "2025-03-01",
            "B",
            category="C2",
            channel="Ch-B",
            ratings=(5, 2, 10, 4),
        ),
        _multi_row("2026-01-05", "A", channel="Ch-A", ratings=(7, 3, 14, 5)),
    )
    snapshot = raw_env.result.binding.snapshot
    g07_key = fx.stored_graph_key_for(snapshot, "G07")
    payloads = {
        key: _payload(rows, covered=covered)
        for key in raw_env.result.binding.runtime_ids.graphs
    }
    payloads[g07_key] = _payload(
        tuple(row for row in rows if row.day.year == 2026), covered=covered
    )
    await _seed_under_keys(raw_env.maker, raw_env.result, payloads)
    spy = AsyncMock(wraps=raw_env.query_service.repo.graph_is_covered)
    monkeypatch.setattr(raw_env.query_service.repo, "graph_is_covered", spy)
    request = _structure_request(raw_env, "G07", all_profile_years=True)
    with fx.capture_query_reads(raw_env.maker) as reads:
        response = await raw_env.client.post(raw_env.url, json=request)
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["profile_years"] == [2024, 2025, 2026]
    by_year = {chart["scope"]["profile_year"]: chart for chart in payload["charts"]}
    for year in (2024, 2025, 2026):
        lone = await raw_env.client.post(
            raw_env.url,
            json=_structure_request(raw_env, "G07", profile_year=year),
        )
        assert lone.status_code == 200, lone.text
        assert by_year[year] == lone.json()["charts"][0]
    for year in (2024, 2025):
        assert by_year[year]["status"] == "empty"
        if covered:
            coverage = by_year[year]["metric_coverage"]
            assert coverage["observed_facts"] == 0
            assert coverage["applicable_facts"] == 0
            assert coverage["measured_facts"] == 0
            assert coverage["missing_dimension_facts"] == 0
            assert coverage["measures"]["RtgPerSum"] == {
                "observed": 0,
                "available": False,
            }
            assert coverage["unavailable_reason"] == "no_data"
        else:
            assert "metric_coverage" not in by_year[year]
    spy.assert_awaited_once()
    # profile_years, rank, one segment reduction, one graph probe, observed_range.
    assert len(reads) == 5
    assert len([read for read in reads if read.limit() == 1]) == 1


async def test_all_profile_years_g05_duration_parity_per_year(
    raw_env: _QueryEnv,
) -> None:
    """G05 keeps per-year annotations and derives census and missing per year."""
    rows_2025 = (
        _multi_row("2025-03-01", "A", ratings=(5, 2, 10, 4)),
        _multi_row("2025-04-01", "B", category="C2", ratings=(3, 1, 4, 2)),
    )
    rows_2026 = (
        _multi_row("2026-01-05", "A", ratings=(8, 4, 16, 6)),
        _multi_row("2026-01-06", "B", category="C2", ratings=(4, 2, 8, 3)),
    )
    payload = [fx.observed_row(row, blank=True) for row in rows_2025] + [
        fx.observed_row(row) for row in rows_2026
    ]
    await _seed_all_graphs_equivalent(raw_env.maker, raw_env.result, payload)
    request = _structure_request(raw_env, "G05", all_profile_years=True)
    with fx.capture_query_reads(raw_env.maker) as reads:
        response = await raw_env.client.post(raw_env.url, json=request)
    assert response.status_code == 200, response.text
    payload_json = response.json()
    by_year = {
        chart["scope"]["profile_year"]: chart for chart in payload_json["charts"]
    }
    for year in (2025, 2026):
        lone = await raw_env.client.post(
            raw_env.url, json=_structure_request(raw_env, "G05", profile_year=year)
        )
        assert lone.status_code == 200, lone.text
        assert by_year[year] == lone.json()["charts"][0]
    assert by_year[2025]["status"] == "empty"
    coverage = by_year[2025]["metric_coverage"]
    assert coverage["observed_facts"] == 2
    assert coverage["applicable_facts"] == 0
    assert coverage["measured_facts"] == 0
    assert coverage["missing_dimension_facts"] == 2
    assert by_year[2026]["status"] == "complete"
    annotation_groups = {
        annotation["dimensions"]["group"] for annotation in by_year[2026]["annotations"]
    }
    assert annotation_groups == {"brand:A", "brand:B"}
    # profile_years, rank, segments, duration family, observed_range coverage.
    assert len(reads) == 5
    assert len([read for read in reads if "segment_total" in read.sql]) == 1
    assert len([read for read in reads if "joint_raw" in read.sql]) == 1
    assert len([read for read in reads if "covered_facts" in read.sql]) == 0
    assert len([read for read in reads if "rendered_segments" in read.sql]) == 0
    assert all(read.limit() != 1 for read in reads)


async def test_all_profile_years_refusal_coverage_branch_parity(
    raw_env: _QueryEnv,
) -> None:
    """Profile refusals omit coverage; the scatter refusal attaches its census."""
    rows = _multi_year_rows()
    await fx.seed_observed(
        raw_env.maker, raw_env.result, [fx.observed_row(row) for row in rows]
    )
    raw_env.query_service.max_rows_per_graph = 1
    raw_env.query_service.max_rows_total = 1_000
    request = _structure_request(raw_env, *_STRUCTURE_CODES, all_profile_years=True)
    response = await raw_env.client.post(raw_env.url, json=request)
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["profile_years"] == [2024, 2025, 2026]
    assert payload["output_limit_reached"] is True
    assert payload["total_returned_rows"] == 0
    for code in _STRUCTURE_CODES:
        chart_id = raw_env.chart(code)
        for year in (2024, 2025, 2026):
            actual = next(
                chart
                for chart in payload["charts"]
                if chart["chart_id"] == chart_id
                and chart["scope"]["profile_year"] == year
            )
            lone = await raw_env.client.post(
                raw_env.url, json=_structure_request(raw_env, code, profile_year=year)
            )
            assert lone.status_code == 200, lone.text
            assert actual == lone.json()["charts"][0]
            assert actual["status"] == "output_limit"
            if code == "G11":
                coverage = actual["metric_coverage"]
                assert coverage["measured_facts"] == 0
                assert coverage["observed_facts"] == coverage["applicable_facts"]
            else:
                assert "metric_coverage" not in actual


async def test_all_profile_years_budget_accounting_is_per_entry(
    raw_env: _QueryEnv,
) -> None:
    """A refused year consumes no budget; exhausted remaining refuses later entries."""
    rows = (
        _multi_row(
            "2025-03-01",
            "A",
            distribution="D1",
            channel="Ch-A",
            ratings=(5, 2, 10, 4),
        ),
        _multi_row(
            "2025-03-02",
            "A",
            distribution="D2",
            channel="Ch-B",
            ratings=(4, 2, 8, 3),
        ),
        _multi_row(
            "2025-03-03",
            "B",
            category="C2",
            distribution="D1",
            channel="Ch-A",
            ratings=(3, 1, 4, 2),
        ),
        _multi_row(
            "2026-01-05",
            "A",
            distribution="D1",
            channel="Ch-A",
            ratings=(7, 3, 14, 5),
        ),
        _multi_row(
            "2026-01-06",
            "B",
            category="C2",
            distribution="D1",
            channel="Ch-A",
            ratings=(2, 1, 3, 1),
        ),
    )
    await fx.seed_observed(
        raw_env.maker, raw_env.result, [fx.observed_row(row) for row in rows]
    )
    raw_env.query_service.max_rows_per_graph = 2
    raw_env.query_service.max_rows_total = 2
    response = await raw_env.client.post(
        raw_env.url, json=_structure_request(raw_env, "G07", all_profile_years=True)
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["profile_years"] == [2025, 2026]
    first, second = payload["charts"]
    assert (
        first["status"],
        first["true_row_count"],
        first["returned_row_count"],
        first["output_limit"],
    ) == ("output_limit", 3, 0, 2)
    assert "metric_coverage" not in first
    assert (
        second["status"],
        second["true_row_count"],
        second["returned_row_count"],
    ) == ("complete", 2, 2)
    assert payload["total_returned_rows"] == 2
    assert payload["output_limit_reached"] is True

    response = await raw_env.client.post(
        raw_env.url,
        json=_structure_request(raw_env, "G07", "G08", all_profile_years=True),
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    g07, g08 = raw_env.chart("G07"), raw_env.chart("G08")
    ordered = _ordered_structure_ids(raw_env, ("G07", "G08"))
    entries = payload["charts"]
    assert [
        (entry["chart_id"], entry["scope"]["profile_year"]) for entry in entries
    ] == [(chart_id, year) for chart_id in ordered for year in (2025, 2026)]
    by_key = {
        (entry["chart_id"], entry["scope"]["profile_year"]): entry for entry in entries
    }
    assert by_key[g07, 2025]["status"] == "output_limit"
    assert by_key[g07, 2025]["true_row_count"] == 3
    assert by_key[g07, 2026]["status"] == "complete"
    assert by_key[g07, 2026]["returned_row_count"] == 2
    # Remaining total budget is now zero, so later entries refuse deterministically.
    for year in (2025, 2026):
        later = by_key[g08, year]
        assert later["status"] == "output_limit"
        assert later["true_row_count"] == 2
        assert later["output_limit"] == 0
        assert later["returned_row_count"] == 0
    assert payload["total_returned_rows"] == 2
    assert payload["output_limit_reached"] is True


async def test_all_profile_years_rank_by_year_matches_single_year(
    raw_env: _QueryEnv,
) -> None:
    """Per-year rank keeps single-year order, ties, clipping and budget refusal."""
    rows = (
        _multi_row("2024-05-01", "Out", ratings=(100, 100, 100, 100)),
        _multi_row("2024-06-15", "B", ratings=(10, 5, 20, 8)),
        _multi_row("2024-07-01", "A", ratings=(10, 5, 20, 8)),
        _multi_row("2025-03-01", "A", ratings=(5, 2, 10, 4)),
        _multi_row("2025-04-01", "B", ratings=(9, 4, 18, 7)),
        _multi_row("2026-01-05", "A", ratings=(7, 3, 14, 5)),
        _multi_row("2026-01-06", "B", ratings=(4, 2, 8, 3)),
        _multi_row("2026-01-07", "C", category="C2", ratings=(7, 3, 14, 5)),
    )
    await fx.seed_observed(
        raw_env.maker, raw_env.result, [fx.observed_row(row) for row in rows]
    )
    definition = raw_env.result.binding.snapshot
    service = raw_env.query_service
    rank_chart = service._market_rank_source(definition, "RtgPerSum")
    scope_base = RowScope(
        audience="A1",
        measure="RtgPerSum",
        entity_scope=QueryEntityScope(
            dimension_mode=DashboardQueryDimensionMode.BRAND,
            category_ids=["C1", "C2"],
        ),
        date_start=date(2024, 6, 1),
        date_end=date(2026, 1, 12),
    )
    rank_scope = service._chart_scope(rank_chart, scope_base, "RtgPerSum", None)
    base_scope = service._structure_base_scope(rank_scope)
    graph_id = raw_env.graph("G01")
    repository = service.repo
    async with raw_env.maker() as db:
        captured: dict[int, tuple[int, list[str]]] = {}
        with fx.capture_query_reads(raw_env.maker) as reads:
            captured = await repository.market_entity_rank_by_year(
                graph_id, raw_env.result.dashboard_id, base_scope, 100, db
            )
        assert len(reads) == 1
        sql = reads[0].sql.lower()
        assert "row_number" in sql and "partition by" in sql
        assert "limit" not in sql
        for year in (2024, 2025, 2026):
            per_scope = service._structure_scope_for_year(rank_scope, year)
            single = await repository.market_entity_rank(
                graph_id, raw_env.result.dashboard_id, per_scope, 100, db
            )
            assert captured[year] == single
        assert captured[2024][1] == ["brand:A", "brand:B"]
        assert captured[2025][1] == ["brand:B", "brand:A"]
        assert captured[2026][1] == ["brand:A", "brand:C", "brand:B"]
        for budget in (1, 2):
            by_year = await repository.market_entity_rank_by_year(
                graph_id, raw_env.result.dashboard_id, base_scope, budget, db
            )
            for year in (2024, 2025, 2026):
                per_scope = service._structure_scope_for_year(rank_scope, year)
                single = await repository.market_entity_rank(
                    graph_id, raw_env.result.dashboard_id, per_scope, budget, db
                )
                assert by_year[year] == single
        by_year = await repository.market_entity_rank_by_year(
            graph_id, raw_env.result.dashboard_id, base_scope, 2, db
        )
        assert by_year[2026] == (3, [])
        assert by_year[2025] == (2, ["brand:B", "brand:A"])


async def test_duration_family_by_year_applies_per_year_group_budget(
    raw_env: _QueryEnv,
) -> None:
    """The G05 family reduction bounds every year by its own group budget."""
    rows = (
        _multi_row("2025-03-01", "A", duration=10),
        _multi_row("2026-01-05", "A", duration=10),
        _multi_row("2026-01-05", "B", category="C2", duration=20),
        _multi_row("2026-01-05", "C", category="C2", duration=30),
    )
    await fx.seed_observed(
        raw_env.maker, raw_env.result, [fx.observed_row(row) for row in rows]
    )
    definition = raw_env.result.binding.snapshot
    service = raw_env.query_service
    rank_chart = service._market_rank_source(definition, "RtgPerSum")
    scope_base = RowScope(
        audience="A1",
        measure="RtgPerSum",
        entity_scope=QueryEntityScope(
            dimension_mode=DashboardQueryDimensionMode.BRAND,
            category_ids=["C1", "C2"],
        ),
        date_start=date(2024, 6, 1),
        date_end=date(2026, 1, 12),
    )
    rank_scope = service._chart_scope(rank_chart, scope_base, "RtgPerSum", None)
    base_scope = service._structure_base_scope(rank_scope)
    graph_id = raw_env.graph("G05")
    repository = service.repo
    async with raw_env.maker() as db:
        zero_budget = await repository.duration_family_totals_by_year(
            graph_id,
            raw_env.result.dashboard_id,
            base_scope,
            "RtgPerSum",
            "StandRtgPerSum",
            {2025: 0, 2026: 2},
            db,
        )
        assert zero_budget.get(2025, {}) == {}
        assert len(zero_budget[2026]) == 2
        full = await repository.duration_family_totals_by_year(
            graph_id,
            raw_env.result.dashboard_id,
            base_scope,
            "RtgPerSum",
            "StandRtgPerSum",
            {2025: 1, 2026: 3},
            db,
        )
        for year, budget in ((2025, 1), (2026, 3)):
            per_scope = service._structure_scope_for_year(rank_scope, year)
            single = await repository.duration_family_totals(
                graph_id,
                raw_env.result.dashboard_id,
                per_scope,
                "RtgPerSum",
                "StandRtgPerSum",
                budget,
                db,
            )
            assert full[year] == single
        assert len(full[2025]) == 1
        assert len(full[2026]) == 3


async def test_all_profile_years_statement_count_is_constant_across_year_counts(
    raw_env: _QueryEnv,
) -> None:
    """One-year and three-year datasets execute the same fixed statement set."""
    rows = _multi_year_rows()
    await fx.seed_observed(
        raw_env.maker, raw_env.result, [fx.observed_row(row) for row in rows]
    )
    request = _structure_request(raw_env, *_STRUCTURE_CODES, all_profile_years=True)
    with (
        _capture_select_statements(raw_env.maker) as selects_three,
        fx.capture_query_reads(raw_env.maker) as reads_three,
    ):
        response = await raw_env.client.post(raw_env.url, json=request)
    assert response.status_code == 200, response.text
    assert response.json()["profile_years"] == [2024, 2025, 2026]
    async with raw_env.maker() as db:
        await db.execute(
            delete(AggregatedData).where(
                AggregatedData.dashboard_id == raw_env.result.dashboard_id
            )
        )
        await db.commit()
    rows_one = tuple(row for row in rows if row.day.year == 2026)
    await fx.seed_observed(
        raw_env.maker, raw_env.result, [fx.observed_row(row) for row in rows_one]
    )
    with (
        _capture_select_statements(raw_env.maker) as selects_one,
        fx.capture_query_reads(raw_env.maker) as reads_one,
    ):
        response = await raw_env.client.post(raw_env.url, json=request)
    assert response.status_code == 200, response.text
    assert response.json()["profile_years"] == [2026]
    # One profile_years, one per-year rank, one execution per chart reduction
    # (G05 two, G06-G10 five, G11 two), and one observed_range coverage read.
    assert len(reads_three) == len(reads_one) == 12
    assert len(selects_three) == len(selects_one)
    assert len([read for read in reads_three if "count(DISTINCT" in read.sql]) == 1
    assert all(read.limit() != 1 for read in reads_three)


async def test_all_profile_years_model_validation_refuses_value_combinations(
    raw_env: _QueryEnv,
) -> None:
    """Model-level validation covers the flag/profile_year/options-only/options set."""
    cases = (
        (
            {"profile_year": 2025},
            "all_profile_years cannot be combined with profile_year",
        ),
        (
            {"chart_ids": []},
            "all_profile_years requires at least one structure chart",
        ),
        (
            {"options": [{"control_id": "entity_ids"}]},
            "all_profile_years cannot be combined with options",
        ),
    )
    for extra, phrase in cases:
        body = {
            **_structure_request(raw_env, "G05", all_profile_years=True),
            **extra,
        }
        if extra.get("chart_ids") == []:
            body.pop("audience", None)
        response = await raw_env.client.post(raw_env.url, json=body)
        assert response.status_code == 422, response.text
        problem = response.json()
        assert problem["code"] == ErrorCode.VALIDATION_ERROR
        (error,) = problem["errors"]
        assert error["loc"] == ["body"]
        assert error["type"] == "value_error"
        assert phrase in error["msg"]


async def test_all_profile_years_refuses_unbound_selected_measure_like_single_year(
    package_env: tuple[Any, Any, Any],
    scope_rows: tuple[fx.SourceRow, ...],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Both V2 structure paths refuse a chart that does not bind the measure."""
    maker, actor, package_service = package_env
    payload = _v2_resource_payload()
    chart_payload = next(chart for chart in payload["charts"] if chart["code"] == "G06")
    chart_payload["measure_ids"] = [
        measure_id
        for measure_id in chart_payload["measure_ids"]
        if measure_id != "StandRtgPerSum"
    ]
    definition = DashboardPackageDefinition.model_validate_json(json.dumps(payload))
    monkeypatch.setattr(package_service, "_load_definition", lambda _: definition)
    async with maker() as db:
        result = await package_service.apply(
            "theiss", DashboardPackageApplyRequest(), db
        )
        await db.commit()
    await fx.seed_bases(maker, result, scope_rows)
    query_service = fx.build_service(maker, actor)
    user = UserRead(
        id=actor,
        email=f"{actor}@unbound-measure.example.com",
        role=UserRole.ADMIN,
        is_active=True,
        created_at=datetime.now(tz=UTC),
    )
    app = FastAPI()
    add_exception_handlers(app)
    app.include_router(query_router)
    app.dependency_overrides[get_dashboard_query_service] = lambda: query_service
    app.dependency_overrides[get_current_user_dependency] = lambda: user
    chart_id = fx.chart_id_for(result.binding.snapshot, "G06")
    body = {
        "audience": "A1",
        "chart_ids": [chart_id],
        "measure": "StandRtgPerSum",
        "date_interval": _MULTI_INTERVAL,
        "entity_scope": _scope(categories=("C1", "C2")),
    }
    outcomes = []
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        for extra in ({"profile_year": 2026}, {"all_profile_years": True}):
            response = await client.post(
                f"/dashboards/{result.dashboard_id}/package-query",
                json={**body, **extra},
            )
            assert response.status_code == 422
            assert response.headers["content-type"].startswith(
                "application/problem+json"
            )
            problem = response.json()
            assert problem["status"] == 422
            assert problem["code"] == ErrorCode.VALIDATION_ERROR
            assert problem["detail"] == "Selected measure is not bound to every chart"
            outcomes.append((problem["status"], problem["code"], problem["detail"]))
    assert outcomes[0] == outcomes[1]


@pytest.mark.parametrize(
    ("codes", "omit_chart_ids"),
    [
        (("G01",), False),
        (("G05", "G01"), False),
        ((), True),
    ],
    ids=["market-only", "mixed", "all-charts"],
)
async def test_all_profile_years_service_refuses_non_structure_charts(
    raw_env: _QueryEnv,
    codes: tuple[str, ...],
    omit_chart_ids: bool,
) -> None:
    """Definition-dependent checks refuse any non-structure chart before SQL."""
    body = _structure_request(raw_env, "G05", all_profile_years=True)
    if omit_chart_ids:
        body.pop("chart_ids")
    else:
        body["chart_ids"] = [raw_env.chart(code) for code in codes]
    with fx.capture_query_reads(raw_env.maker) as reads:
        response = await raw_env.client.post(raw_env.url, json=body)
    assert response.status_code == 422, response.text
    problem = response.json()
    assert problem["code"] == ErrorCode.VALIDATION_ERROR
    assert problem["detail"] == "all_profile_years supports only structure charts"
    assert reads == []
    assert raw_env.rank_spy.await_count == 0


async def test_all_profile_years_refuses_v2_request_without_entity_scope(
    raw_env: _QueryEnv,
) -> None:
    body = {
        "audience": "A1",
        "chart_ids": [raw_env.chart("G05")],
        "all_profile_years": True,
    }
    response = await raw_env.client.post(raw_env.url, json=body)
    assert response.status_code == 422
    problem = response.json()
    assert problem["code"] == ErrorCode.VALIDATION_ERROR
    assert "entity_scope" in problem["detail"]


async def test_all_profile_years_refused_for_v1_package_without_entity_scope(
    package_env: tuple[Any, Any, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    maker, actor, package_service = package_env
    v1 = frozen_v1_definition(Path(__file__).parent / "fixtures" / "theiss_frozen_v1")
    monkeypatch.setattr(package_service, "_load_definition", lambda _: v1)
    async with maker() as db:
        result = await package_service.apply(
            "theiss", DashboardPackageApplyRequest(), db
        )
        await db.commit()
    service = fx.build_service(maker, actor)
    request = DashboardPackageQueryRequest(audience="A1", all_profile_years=True)
    with pytest.raises(AppException) as failure:
        await service.query(result.dashboard_id, request)
    assert failure.value.code == ErrorCode.VALIDATION_ERROR
    assert "all_profile_years requires entity_scope" in failure.value.detail


def test_all_profile_years_request_serializes_only_when_true() -> None:
    default = DashboardPackageQueryRequest(audience="A1", chart_ids=["chart"])
    assert "all_profile_years" not in default.model_dump(mode="json")
    explicit_false = DashboardPackageQueryRequest(
        audience="A1", chart_ids=["chart"], all_profile_years=False
    )
    assert "all_profile_years" not in explicit_false.model_dump(mode="json")
    enabled = DashboardPackageQueryRequest(
        audience="A1", chart_ids=["chart"], all_profile_years=True
    )
    assert enabled.model_dump(mode="json")["all_profile_years"] is True


@pytest.mark.parametrize("covered", [True, False], ids=["covered", "legacy"])
async def test_all_profile_years_scatter_missing_year_parity_and_single_probe(
    raw_env: _QueryEnv,
    monkeypatch: pytest.MonkeyPatch,
    covered: bool,
) -> None:
    """G11 missing chart-graph years keep their empty scatter metadata/coverage."""
    rows = (
        _multi_row("2024-06-15", "A", channel="Ch-A", ratings=(10, 5, 20, 8)),
        _multi_row(
            "2025-03-01",
            "A",
            channel="Ch-A",
            ratings=(5, 2, 10, 4),
        ),
        _multi_row("2026-01-05", "A", channel="Ch-A", ratings=(7, 3, 14, 5)),
    )
    snapshot = raw_env.result.binding.snapshot
    g11_key = fx.stored_graph_key_for(snapshot, "G11")
    payloads = {
        key: _payload(rows, covered=covered)
        for key in raw_env.result.binding.runtime_ids.graphs
    }
    payloads[g11_key] = _payload(
        tuple(row for row in rows if row.day.year == 2026), covered=covered
    )
    await _seed_under_keys(raw_env.maker, raw_env.result, payloads)
    spy = AsyncMock(wraps=raw_env.query_service.repo.graph_is_covered)
    monkeypatch.setattr(raw_env.query_service.repo, "graph_is_covered", spy)
    request = _structure_request(raw_env, "G11", all_profile_years=True)
    with fx.capture_query_reads(raw_env.maker) as reads:
        response = await raw_env.client.post(raw_env.url, json=request)
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["profile_years"] == [2024, 2025, 2026]
    by_year = {chart["scope"]["profile_year"]: chart for chart in payload["charts"]}
    for year in (2024, 2025, 2026):
        lone = await raw_env.client.post(
            raw_env.url,
            json=_structure_request(raw_env, "G11", profile_year=year),
        )
        assert lone.status_code == 200, lone.text
        assert by_year[year] == lone.json()["charts"][0]
    for year in (2024, 2025):
        chart = by_year[year]
        assert chart["status"] == "empty"
        scatter = chart["profile_scatter"]
        assert scatter["year"] == year
        assert scatter["points"] == []
        assert scatter["x_center"] == {
            "value": None,
            "reason": DashboardQueryValueReason.NO_DATA,
        }
        assert scatter["y_center"] == scatter["x_center"]
        if covered:
            assert chart["metric_coverage"]["observed_facts"] == 0
            assert chart["metric_coverage"]["unavailable_reason"] == "no_data"
        else:
            assert "metric_coverage" not in chart
    spy.assert_awaited_once()
    # profile_years, rank, scatter reduction, per-year census, one graph probe,
    # coverage. G11 keeps its scope-local per-year census as the negative
    # control; a year with no row uses the single graph probe and emits no
    # group-missing statement.
    assert len(reads) == 6
    assert len([read for read in reads if "covered_facts" in read.sql]) == 1
    assert [read for read in reads if "rendered_segments" in read.sql] == []
    assert len([read for read in reads if read.limit() == 1]) == 1
