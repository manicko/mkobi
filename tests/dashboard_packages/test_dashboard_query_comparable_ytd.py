"""Comparable YTD through the managed query HTTP and PostgreSQL boundary."""

import json
from dataclasses import replace
from datetime import date
from typing import Any

import pytest
from fastapi import FastAPI
from pydantic import ValidationError

from mkobi.api.routes.dashboard_queries import router as query_router
from mkobi.dashboard_packages.models import DashboardPackageDefinition
from mkobi.models.enums import DashboardPackageCapability, DashboardQueryRowStatus
from tests.dashboard_packages import query_fixtures as fx
from tests.dashboard_packages.test_dashboard_query_coverage import (
    _chart,
    _Covered,
    covered_env as covered_env,
)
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
    g03_graph = scope_env.graph("G03")
    with fx.capture_query_reads(scope_env.maker) as reads:
        response = await scope_env.client.post(
            scope_env.url, json=_request(scope_env, "G03")
        )
    assert response.status_code == 200, response.text
    scope_env.rank_spy.assert_not_awaited()
    # cutoff, the single totals statement that pages and counts, then audience
    # coverage and the bounded source-fact census that states the chart's
    # population in covered facts.
    assert len(reads) == 4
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
    # The comparable-window totals state the exact count in the one statement
    # that pages them, bounded at ``budget + 1``; the bounded source-fact census
    # keeps carrying no LIMIT, so the refused chart's count and its coverage stay
    # exact.
    reductions = [read for read in reads if "EXTRACT(month FROM" in read.sql]
    assert len(reductions) == 2
    totals = next(read for read in reductions if "count(*) over ()" in read.sql.lower())
    assert totals.limit() == 6
    census = next(read for read in reductions if "eligible_facts" in read.parameters)
    assert census.limit() is None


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


# --- G03 coverage over the comparable window ---------------------------------


async def _run_g03(env: _Covered, **kwargs: Any) -> Any:
    """Run the comparable-YTD chart against the already-seeded rows.

    ``scope_env`` seeds a legacy store (no ``__mkobi_coverage``), so it can never
    exercise G03 coverage; these scenarios seed observed rows under the same
    activated resource and run the comparable-YTD chart beside them.
    """
    request = fx.scoped_request(
        audience=fx.AUDIENCE,
        entity_scope=fx.entity_scope(entities=["A", "B"]),
        chart_ids=[env.chart("G03")],
        **kwargs,
    )
    response = await env.service.query(env.result.dashboard_id, request)
    return _chart(response, env, "G03")


async def _g03_chart(
    env: _Covered,
    rows: list[dict[str, Any]],
    **kwargs: Any,
) -> Any:
    """Seed coverage rows, then run the comparable-YTD chart."""
    await fx.seed_observed(env.maker, env.result, rows)
    return await _run_g03(env, **kwargs)


def _covered_row(
    day: str, brand: str, ratings: tuple[float, float, float, float], **kwargs: Any
) -> dict[str, Any]:
    return fx.observed_row(
        replace(
            fx.CURRENT_ROWS[0],
            day=date.fromisoformat(day),
            brand=brand,
            ratings=ratings,
        ),
        **kwargs,
    )


async def test_coverage_excludes_a_post_cutoff_prior_year_fact(covered_env: _Covered):
    """A prior-year fact after the cutoff month/day leaves both rows and coverage.

    The cutoff derives from the global interval's last eligible day (2026-01-12),
    so the comparable window of every year ends on January 12. Brand ``March``
    airs on 2021-03-01, after that day, so it is part of neither the amounts nor
    the source-fact population: seeding it must leave the chart's rows and its
    coverage counts exactly as they are without it.
    """
    base = [
        _covered_row("2021-01-05", "A", (60, 60, 60, 60)),
        _covered_row("2026-01-05", "A", (100, 50, 300, 90)),
        _covered_row("2026-01-12", "B", (250, 0, 500, 0)),
    ]
    march = _covered_row("2021-03-01", "March", (999, 999, 999, 999))

    # Seed the base once and read it, then add the out-of-window fact and read
    # again: the window predicate must leave both the rows and the counts equal.
    await fx.seed_observed(covered_env.maker, covered_env.result, base)
    without = await _run_g03(
        covered_env, date_interval={"start": "2021-01-01", "end": "2026-12-31"}
    )
    await fx.seed_observed(covered_env.maker, covered_env.result, [march])
    with_march = await _run_g03(
        covered_env, date_interval={"start": "2021-01-01", "end": "2026-12-31"}
    )

    rows_without = {
        (row.key["year"], row.key["group"]): row.values["value"].value
        for row in without.rows
    }
    rows_with = {
        (row.key["year"], row.key["group"]): row.values["value"].value
        for row in with_march.rows
    }
    assert rows_with == rows_without
    assert (2021, "others") not in rows_with
    assert not any(group_id == "brand:March" for _year, group_id in rows_with)

    coverage_without = without.metric_coverage
    coverage_with = with_march.metric_coverage
    assert coverage_without is not None and coverage_with is not None
    assert coverage_with.observed_facts == coverage_without.observed_facts == 3
    assert (
        coverage_with.measures["RtgPerSum"].observed
        == coverage_without.measures["RtgPerSum"].observed
        == 3
    )


async def test_coverage_sums_multiple_source_facts_in_one_bucket(covered_env: _Covered):
    """Two observed facts on one ``(year, group)`` key count two source facts.

    Both A rows air in January 2026 and land on the single key ``(2026, brand:A)``,
    yet each stored row states one eligible source fact. The coverage numerator
    and the population must therefore be two, never one bucket.
    """
    rows = [
        _covered_row("2026-01-05", "A", (100, 50, 300, 90)),
        _covered_row("2026-01-12", "A", (150, 150, 200, 140)),
    ]
    chart = await _g03_chart(
        covered_env,
        rows,
        date_interval={"start": "2026-01-01", "end": "2026-12-31"},
    )
    coverage = chart.metric_coverage
    assert coverage is not None
    assert coverage.observed_facts == 2
    assert coverage.applicable_facts == 2
    assert coverage.measures["RtgPerSum"].observed == 2
    assert coverage.measures["RtgPerSum"].available is True


async def test_coverage_counts_an_explicit_zero_as_an_observation(
    covered_env: _Covered,
):
    """A stored zero is an observed fact, never a missing one.

    The single A fact airs with a rating of exactly 0. It is one observed source
    fact, so the measure is available and its observation count is one.
    """
    rows = [_covered_row("2026-01-05", "A", (0, 0, 0, 0))]
    chart = await _g03_chart(
        covered_env,
        rows,
        date_interval={"start": "2026-01-01", "end": "2026-12-31"},
    )
    coverage = chart.metric_coverage
    assert coverage is not None
    assert coverage.observed_facts == 1
    assert coverage.measures["RtgPerSum"].observed == 1
    assert coverage.measures["RtgPerSum"].available is True
    assert coverage.unavailable_reason is None


async def test_coverage_all_missing_group_populates_the_denominator_only(
    covered_env: _Covered,
):
    """A fact missing the selected measure is a population fact, not an observation.

    A observes ``RtgPerSum`` and B does not, so the population is two source facts
    while the observation count is one. Both counts read the same window, so the
    population equals the applicable and measured counts and strictly exceeds the
    numerator.
    """
    rows = [
        _covered_row("2026-01-05", "A", (100, 50, 300, 90)),
        _covered_row("2026-01-12", "B", (250, 0, 500, 0), covered=("StandRtgPerSum",)),
    ]
    chart = await _g03_chart(
        covered_env,
        rows,
        date_interval={"start": "2026-01-01", "end": "2026-12-31"},
    )
    coverage = chart.metric_coverage
    assert coverage is not None
    assert coverage.observed_facts == 2
    assert coverage.measures["RtgPerSum"].observed == 1
    assert coverage.observed_facts > coverage.measures["RtgPerSum"].observed
    assert coverage.observed_facts == coverage.applicable_facts
    assert coverage.measured_facts == coverage.observed_facts


async def test_coverage_survives_budget_truncation_with_the_same_counts(
    covered_env: _Covered,
):
    """The bounded census keeps the refused chart's coverage exact.

    Three real groups exceed a one-row budget, so the chart is refused with
    ``output_limit`` and no payload. Its coverage is still present and states the
    same source-fact population and observation count as the complete run over the
    same data, because the census is one bounded aggregate over the window.
    """
    rows = [
        _covered_row("2026-01-05", "A", (100, 50, 300, 90)),
        _covered_row("2026-01-12", "B", (250, 0, 500, 0)),
        _covered_row("2026-01-12", "C", (10, 10, 10, 10)),
    ]
    interval = {"start": "2026-01-01", "end": "2026-12-31"}
    complete = await _g03_chart(covered_env, rows, date_interval=interval)
    assert complete.status == DashboardQueryRowStatus.COMPLETE
    complete_coverage = complete.metric_coverage
    assert complete_coverage is not None

    covered_env.service.max_rows_total = covered_env.service.max_rows_per_graph = 1
    refused = await _run_g03(covered_env, date_interval=interval)
    assert refused.status == DashboardQueryRowStatus.OUTPUT_LIMIT
    assert refused.returned_row_count == 0
    coverage = refused.metric_coverage
    assert coverage is not None
    assert coverage.observed_facts == complete_coverage.observed_facts
    assert (
        coverage.measures["RtgPerSum"].observed
        == complete_coverage.measures["RtgPerSum"].observed
    )


async def test_legacy_store_still_omits_g03_metric_coverage(scope_env: _QueryEnv):
    """The legacy G03 run keeps serializing no ``metric_coverage`` key.

    ``scope_env`` seeds a legacy store (rows without the reserved object), so the
    comparable-YTD chart must keep exactly the pre-coverage payload and omit the
    additive key entirely.
    """
    response = await scope_env.client.post(
        scope_env.url, json=_request(scope_env, "G03")
    )
    assert response.status_code == 200, response.text
    (chart,) = response.json()["charts"]
    assert chart["status"] == "complete"
    assert "metric_coverage" not in chart
