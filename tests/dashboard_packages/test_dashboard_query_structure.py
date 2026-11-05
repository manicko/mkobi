"""Marked profile calculations through the managed HTTP and SQL boundary."""

import json
from dataclasses import replace
from datetime import date
from typing import Any
from unittest.mock import AsyncMock

import pytest

from mkobi.dashboard_packages.models import DashboardPackageDefinition
from mkobi.models.dashboard_package import DashboardPackagePreviewRequest
from mkobi.models.enums import DashboardQueryValueReason, ErrorCode
from mkobi.services import dashboard_package_service
from mkobi.utils.exceptions import AppException
from tests.dashboard_packages import query_fixtures as fx
from tests.dashboard_packages.test_dashboard_query_entity_scope import (
    _QueryEnv,
    _scope,
    _v2_resource_payload,
    package_env as package_env,
    scope_env as scope_env,
)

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
    )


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
    assert len(reductions) == 1 and reductions[0].limit() is None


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
    monkeypatch.setattr(
        dashboard_package_service,
        "load_dashboard_package",
        lambda _: DashboardPackageDefinition.model_validate_json(json.dumps(payload)),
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
