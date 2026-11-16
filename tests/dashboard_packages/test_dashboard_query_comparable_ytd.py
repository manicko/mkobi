"""Comparable YTD through the managed query HTTP and PostgreSQL boundary."""

import json
from dataclasses import replace
from datetime import date
from typing import Any

from fastapi import FastAPI
from pydantic import ValidationError
import pytest

from mkobi.api.routes.dashboard_queries import router as query_router
from mkobi.dashboard_packages.models import DashboardPackageDefinition
from mkobi.models.enums import DashboardPackageCapability
from tests.dashboard_packages import query_fixtures as fx
from tests.dashboard_packages.test_dashboard_query_entity_scope import (
    _QueryEnv,
    _scope,
    _v2_resource_payload,
    package_env as package_env,
    scope_env as scope_env,
)

pytestmark = pytest.mark.usefixtures("setup_test_database")

_SELECTED = ("b", "B", "A", "Zero", "OldZ", "OldA", "Absent")


@pytest.fixture
def scope_rows() -> tuple[fx.SourceRow, ...]:
    def row(
        day: str,
        brand: str,
        value: float,
        *,
        category: str = "C1",
        audience: str = "A1",
    ) -> fx.SourceRow:
        return replace(
            fx.CURRENT_ROWS[0],
            day=date.fromisoformat(day),
            brand=brand,
            category=category,
            audience=audience,
            ratings=(value, value, value, value),
        )

    return (
        row("2020-01-10", "Legacy", 100),
        row("2021-01-05", "A", 60),
        row("2021-01-07", "OldZ", 20),
        row("2021-02-05", "OldA", 2),
        row("2021-02-28", "Zero", 0),
        row("2021-03-01", "March", 999),
        row("2022-10-15", "October", 200),
        row("2024-01-10", "A", 1),
        row("2024-01-10", "B", 9),
        row("2024-01-10", "b", 9),
        row("2024-02-29", "Cutoff source", 4, category="C2"),
        row("2024-11-28", "Outside category", 999, category="C3"),
        row("2024-12-20", "Outside audience", 999, audience="A2"),
        row("0001-01-01", "First day", 6, category="CalendarLimit"),
        row("9999-12-31", "Last day", 7, category="CalendarLimit"),
    )


def _request(scope_env: _QueryEnv, *codes: str) -> dict[str, Any]:
    return {
        "audience": "A1",
        "chart_ids": [scope_env.chart(code) for code in codes],
        "date_interval": {"start": "2021-04-01", "end": "2024-12-31"},
        "entity_scope": _scope(categories=("C1", "C2"), entities=_SELECTED),
    }


async def test_ytd_uses_full_eligible_cutoff_and_compares_observed_leap_windows(
    scope_env: _QueryEnv,
):
    g03 = scope_env.chart("G03")
    g03_graph = scope_env.result.binding.runtime_ids.graphs[g03]
    with fx.capture_query_reads(scope_env.maker) as reads:
        response = await scope_env.client.post(
            scope_env.url, json=_request(scope_env, "G03")
        )
    assert response.status_code == 200, response.text
    scope_env.rank_spy.assert_not_awaited()
    # cutoff, bounded count and fetch, then audience coverage and the bounded
    # source-fact census that states the chart's population in covered facts.
    assert len(reads) == 5
    assert all(g03_graph in read.parameters for read in reads[:3])
    # One aggregate row: it reads the stored coverage counts, never chart rows.
    census = next(read for read in reads if "eligible_facts" in read.parameters)
    assert "__mkobi_coverage" in census.parameters
    assert census.transferred_rows == 1

    (chart,) = response.json()["charts"]
    assert chart["status"] == "complete"
    assert chart["true_row_count"] == chart["returned_row_count"] == 8
    assert [group["id"] for group in chart["groups"]] == [
        "brand:B",
        "brand:b",
        "brand:A",
        "brand:OldA",
        "brand:OldZ",
        "brand:Zero",
        "others",
    ]
    assert {
        (row["key"]["year"], row["key"]["group"]): row["values"]["value"]
        for row in chart["rows"]
    } == {
        (year, group): {"value": total, "reason": None}
        for (year, group), total in {
            (2021, "brand:A"): 60,
            (2021, "brand:OldZ"): 20,
            (2021, "brand:OldA"): 2,
            (2021, "brand:Zero"): 0,
            (2024, "brand:A"): 1,
            (2024, "brand:B"): 9,
            (2024, "brand:b"): 9,
            (2024, "others"): 4,
        }.items()
    }
    assert chart["comparable_ytd"] == {
        "cutoff": "2024-02-29",
        "windows": [
            {
                "year": 2021,
                "start": "2021-01-01",
                "end": "2021-02-28",
                "observed_start": "2021-01-05",
                "observed_end": "2021-02-28",
            },
            {
                "year": 2024,
                "start": "2024-01-01",
                "end": "2024-02-29",
                "observed_start": "2024-01-10",
                "observed_end": "2024-02-29",
            },
        ],
    }

    combined = await scope_env.client.post(
        scope_env.url, json=_request(scope_env, "G01", "G02", "G03", "G04")
    )
    assert combined.status_code == 200, combined.text
    scope_env.rank_spy.assert_awaited_once()
    for result in combined.json()["charts"]:
        if result["chart_id"] == g03:
            assert result == chart
        else:
            assert "comparable_ytd" not in result


async def test_omitted_interval_uses_first_observation_and_shows_earlier_only_name(
    scope_env: _QueryEnv,
):
    request = _request(scope_env, "G03")
    del request["date_interval"]
    request["entity_scope"] = _scope(categories=("C1", "C2"))
    response = await scope_env.client.post(scope_env.url, json=request)
    assert response.status_code == 200, response.text
    (chart,) = response.json()["charts"]
    assert [window["year"] for window in chart["comparable_ytd"]["windows"]] == [
        2020,
        2021,
        2024,
    ]
    assert [group["id"] for group in chart["groups"]] == [
        "brand:B",
        "brand:b",
        "brand:Cutoff source",
        "brand:A",
        "brand:Legacy",
        "brand:OldA",
        "brand:OldZ",
        "brand:Zero",
    ]


async def test_empty_global_interval_omits_ytd_metadata(scope_env: _QueryEnv):
    request = _request(scope_env, "G03")
    request["date_interval"] = {"start": "2023-01-01", "end": "2023-12-31"}
    response = await scope_env.client.post(scope_env.url, json=request)
    assert response.status_code == 200, response.text
    (chart,) = response.json()["charts"]
    assert chart["status"] == "empty"
    assert chart["rows"] == []
    assert "comparable_ytd" not in chart


@pytest.mark.parametrize("boundary", ["0001-01-01", "9999-12-31"])
async def test_comparison_supports_inclusive_civil_date_endpoints(
    scope_env: _QueryEnv, boundary: str
):
    request = _request(scope_env, "G03")
    request["date_interval"] = {"start": boundary, "end": boundary}
    request["entity_scope"] = _scope(categories=("CalendarLimit",))
    response = await scope_env.client.post(scope_env.url, json=request)
    assert response.status_code == 200, response.text
    (chart,) = response.json()["charts"]
    assert chart["comparable_ytd"] == {
        "cutoff": boundary,
        "windows": [
            {
                "year": int(boundary[:4]),
                "start": f"{boundary[:4]}-01-01",
                "end": boundary,
                "observed_start": boundary,
                "observed_end": boundary,
            },
        ],
    }


async def test_ytd_refusal_keeps_exact_count_and_leaves_budget_for_later_chart(
    scope_env: _QueryEnv,
):
    scope_env.query_service.max_rows_total = 5
    with fx.capture_query_reads(scope_env.maker) as reads:
        response = await scope_env.client.post(
            scope_env.url, json=_request(scope_env, "G03", "G04")
        )
    assert response.status_code == 200, response.text
    payload = response.json()
    refused, weekly = payload["charts"]
    assert refused["chart_id"] == scope_env.chart("G03")
    assert refused["status"] == "output_limit"
    assert refused["true_row_count"] == 8 and refused["returned_row_count"] == 0
    assert refused["rows"] == refused["groups"] == []
    assert "comparable_ytd" not in refused
    assert weekly["chart_id"] == scope_env.chart("G04")
    assert weekly["status"] == "complete" and weekly["returned_row_count"] == 5
    assert payload["total_returned_rows"] == 5
    reductions = [read for read in reads if "EXTRACT(month FROM" in read.sql]
    assert len(reductions) == 1 and reductions[0].limit() is None


@pytest.mark.parametrize(
    "changes",
    [
        {"kind": "stacked_bar"},
        {"denominator": "eligible_year"},
        {"segment_field": "brand"},
    ],
)
def test_comparable_ytd_resource_refuses_an_incompatible_tuple(changes: dict[str, str]):
    payload = _v2_resource_payload()
    next(chart for chart in payload["charts"] if chart["code"] == "G03").update(changes)
    with pytest.raises(ValidationError, match="Comparable YTD requires a grouped bar"):
        DashboardPackageDefinition.model_validate_json(json.dumps(payload))


def test_comparable_ytd_resource_requires_entity_scope_marker():
    payload = _v2_resource_payload()
    payload["manifest"]["required_capabilities"].remove(
        DashboardPackageCapability.ENTITY_SCOPE_V2
    )
    with pytest.raises(
        ValidationError, match="Comparable YTD requires the entity_scope_v2 capability"
    ):
        DashboardPackageDefinition.model_validate_json(json.dumps(payload))


def test_package_query_openapi_keeps_typed_ytd_windows():
    app = FastAPI()
    app.include_router(query_router)
    schema = app.openapi()
    definitions = schema["components"]["schemas"]
    route = schema["paths"]["/dashboards/{dashboard_id}/package-query"]["post"]
    response = route["responses"]["200"]["content"]["application/json"]["schema"]
    model = definitions[response["$ref"].rsplit("/", 1)[-1]]
    assert "entity_scope" in model["properties"]
    chart = model["properties"]["charts"]["items"]["$ref"].rsplit("/", 1)[-1]
    field = definitions[chart]["properties"]["comparable_ytd"]
    assert {"$ref": "#/components/schemas/ComparableYTD"} in field["anyOf"]
    assert definitions["ComparableYTD"]["properties"]["windows"]["items"] == {
        "$ref": "#/components/schemas/ComparableYTDWindow",
    }
