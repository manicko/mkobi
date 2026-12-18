"""HTTP and retained-data compatibility for the dormant managed V2 scope."""

import hashlib
import json
from collections.abc import AsyncIterator
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from typing import Any
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from mkobi.api.deps import get_current_user_dependency, get_dashboard_query_service
from mkobi.api.routes.dashboard_queries import router as query_router
from mkobi.dashboard_packages.models import DashboardPackageDefinition
from mkobi.dashboard_packages.registry import load_dashboard_package
from mkobi.dashboard_packages.theiss.validation import validate_definition
from mkobi.models.dashboard_package import (
    DashboardPackageApplyRequest,
    DashboardPackageApplyResult,
    DashboardPackageBinding,
    DashboardPackagePreviewRequest,
    definition_fingerprints,
)
from mkobi.models.dashboard_query import MAX_REQUEST_BYTES, DashboardPackageQueryRequest
from mkobi.models.enums import ErrorCode, UserRole
from mkobi.models.user import UserRead
from mkobi.services.dashboard_package_service import DashboardPackageService
from mkobi.services.dashboard_query_service import DashboardQueryService
from mkobi.utils.exceptions import add_exception_handlers
from tests.dashboard_packages import query_fixtures as fx
from tests.dashboard_packages.test_package_lifecycle import package_env as package_env
from tests.dashboard_packages.test_resource_contracts import THEISS_FINGERPRINTS

pytestmark = pytest.mark.usefixtures("setup_test_database")

_V1_HASHES = (
    "dfb63bdcd02df5679d1fcb4e1d38862e6f5b0539238739cb9eb89cc9d5158b57",
    "51c1ae87e03e8287333a5f2fa207be5e59016e8b50737c9a68d1e5347b4e52c0",
)
# Derived from the trusted fixture; the packaged resource is asserted to equal it.
_PACKAGED_HASHES = THEISS_FINGERPRINTS
_V1_REQUEST_HASHES = (
    "150d5058748333b22d1cfba473eff1dceb9c2e69cfcdcc95869390b7aac7dafd",
    "991d53bae94a54c604e3f9f96f4343e8884f0f88b4d2dad1b30b150b1ce3b72b",
)


def _v2_resource_payload(*, observed_scatter: bool = True) -> dict[str, Any]:
    """Make a trusted test-only revision with unchanged chart and data grains.

    The packaged resource is already the accepted marked design, so the default
    payload is the packaged definition itself. The downgrade path rebuilds the
    V1 legacy scatter to prove unfinished chart families are still refused.
    """
    data = load_dashboard_package("theiss").model_dump(mode="json")
    if not observed_scatter:
        scatter = next(chart for chart in data["charts"] if chart["code"] == "G11")
        scatter.update(
            period="current_iso_ytd",
            denominator="qualifying_weeks",
            scatter={
                "threshold_filter": "active-week-threshold",
                "threshold_comparison": "strictly_greater",
                "numerator": "all_period_ratings",
                "pool_before_threshold": True,
                "zero_qualifying_weeks": "undefined",
                "summaries": ["mean_aww", "mean_active_weeks"],
                "summary_population": "display_groups",
                "others_counted_once": True,
                "exclude_undefined_aww": True,
                "include_zero_week_counts": True,
                "focal_highlight": False,
                "business_timezone": "Europe/Podgorica",
                "include_current_partial_week": True,
                "current_rows_through_reference_date": True,
                "previous_year_through_matching_iso_week": True,
                "missing_period": "unavailable",
            },
        )
        data["filters"].insert(
            5,
            {
                "id": "active-week-threshold",
                "label": "Minimum weekly rating for active weeks and AWW",
                "kind": "number",
                "binding": "parameter",
                "parameter": "active_week_threshold",
                "scope": "chart",
                "default": 0.0,
                "minimum": 0.0,
                "options_from_data": False,
                "chart_ids": ["weekly-weight-scatter"],
            },
        )
        year = next(
            control for control in data["filters"] if control["id"] == "profile-year"
        )
        year["chart_ids"] = [
            chart_id for chart_id in year["chart_ids"] if chart_id != scatter["id"]
        ]
        weekly = next(
            section
            for section in data["layout"]["sections"]
            if scatter["id"] in section["chart_ids"]
        )
        weekly["filter_ids"].append("active-week-threshold")
    data["layout"]["sections"][0]["chart_ids"].reverse()
    return data


def _rows() -> tuple[fx.SourceRow, ...]:
    current, prior = fx.CURRENT_ROWS[0], fx.PRIOR_ROWS[0]
    return (
        replace(
            current,
            brand="Shared",
            advertiser="Parent",
            category="C1",
            ratings=(40, 5, 40, 40),
        ),
        replace(
            current,
            brand="OTHERS",
            advertiser="Shared",
            category="C2",
            ratings=(20, 30, 20, 20),
        ),
        replace(
            current,
            brand="Other",
            advertiser="OTHERS",
            category="C2",
            ratings=(10, 30, 10, 10),
        ),
        replace(
            current,
            brand="Zero",
            advertiser="Zero",
            category="C2",
            ratings=(0, 0, 0, 0),
        ),
        replace(
            current,
            day=date(2026, 1, 12),
            brand="OTHERS",
            advertiser="Shared",
            category="C2",
            ratings=(50, 10, 50, 50),
        ),
        replace(
            current,
            brand="Out",
            advertiser="Out",
            category="C3",
            ratings=(100, 100, 100, 100),
        ),
        replace(
            current,
            brand="Off",
            advertiser="Off",
            category="C2",
            audience="A2",
            ratings=(200, 200, 200, 200),
        ),
        replace(
            prior,
            brand="Shared",
            advertiser="Parent",
            category="C1",
            ratings=(30, 30, 30, 30),
        ),
        replace(
            prior,
            brand="OTHERS",
            advertiser="Shared",
            category="C2",
            ratings=(20, 20, 20, 20),
        ),
        replace(
            prior,
            brand="Out",
            advertiser="Out",
            category="C3",
            ratings=(90, 90, 90, 90),
        ),
        replace(
            current, brand="Literal 100%_\\Value", category="Tag%_\\One", audience="A2"
        ),
        replace(
            current, brand="Literal 100xx\\Value", category="TagXX\\One", audience="A2"
        ),
        replace(
            current, brand="Literal 100%_XValue", category="Tag%_XOne", audience="A2"
        ),
    )


@dataclass(frozen=True)
class _QueryEnv:
    client: AsyncClient
    maker: async_sessionmaker[AsyncSession]
    package_service: DashboardPackageService
    query_service: DashboardQueryService
    rank_spy: AsyncMock
    result: DashboardPackageApplyResult

    @property
    def url(self) -> str:
        return f"/dashboards/{self.result.dashboard_id}/package-query"

    def chart(self, code: str) -> str:
        return fx.chart_id_for(self.result.binding.snapshot, code)

    def graph(self, code: str):
        """The runtime graph id a chart code resolves to (via its stored key)."""
        key = fx.stored_graph_key_for(self.result.binding.snapshot, code)
        return self.result.binding.runtime_ids.graphs[key]


@pytest.fixture
def scope_rows() -> tuple[fx.SourceRow, ...]:
    return _rows()


@pytest.fixture
async def scope_env(
    package_env: tuple[async_sessionmaker[AsyncSession], UUID, DashboardPackageService],
    request: pytest.FixtureRequest,
    monkeypatch: pytest.MonkeyPatch,
    scope_rows: tuple[fx.SourceRow, ...],
) -> AsyncIterator[_QueryEnv]:
    maker, actor, package_service = package_env
    fixture = getattr(request, "param", True)
    if fixture is not False:
        payload = _v2_resource_payload(observed_scatter=fixture != "legacy_scatter")
        if fixture == "scatter_first":
            sections = payload["layout"]["sections"]
            sections.insert(1, sections.pop())
        definition = DashboardPackageDefinition.model_validate_json(json.dumps(payload))
        monkeypatch.setattr(package_service, "_load_definition", lambda _: definition)
    async with maker() as db:
        result = await package_service.apply(
            "theiss", DashboardPackageApplyRequest(), db
        )
        await db.commit()
    await fx.seed_bases(maker, result, scope_rows)
    query_service = fx.build_service(maker, actor)
    rank_spy = AsyncMock(wraps=query_service.repo.market_entity_rank)
    monkeypatch.setattr(query_service.repo, "market_entity_rank", rank_spy)
    user = UserRead(
        id=actor,
        email=f"{actor}@package.example.com",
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


def _scope(
    mode: str = "brand",
    categories: tuple[str, ...] = (),
    entities: tuple[str, ...] = (),
) -> dict[str, str | list[str]]:
    return {
        "dimension_mode": mode,
        "category_ids": list(categories),
        "entity_ids": list(entities),
    }


@pytest.mark.parametrize(
    ("mode", "entities", "expected"),
    [
        (
            "brand",
            (),
            {
                "brand:Shared": 40,
                "brand:OTHERS": 20,
                "brand:Other": 10,
                "brand:Zero": 0,
            },
        ),
        (
            "advertiser",
            (),
            {
                "advertiser:Parent": 40,
                "advertiser:Shared": 20,
                "advertiser:OTHERS": 10,
                "advertiser:Zero": 0,
            },
        ),
        ("brand", ("Shared",), {"brand:Shared": 40, "others": 30}),
        ("advertiser", ("Shared",), {"advertiser:Shared": 20, "others": 50}),
        (
            "brand",
            ("OTHERS", "Zero", "Missing"),
            {"brand:OTHERS": 20, "brand:Zero": 0, "others": 50},
        ),
        (
            "brand",
            ("Shared", "OTHERS", "Other", "Zero"),
            {
                "brand:Shared": 40,
                "brand:OTHERS": 20,
                "brand:Other": 10,
                "brand:Zero": 0,
            },
        ),
    ],
)
async def test_market_scope_preserves_totals_and_real_identities(
    scope_env: _QueryEnv,
    mode: str,
    entities: tuple[str, ...],
    expected: dict[str, int],
):
    body = {
        "chart_ids": [scope_env.chart(code) for code in ("G01", "G02", "G04")],
        "audience": "A1",
        "date_interval": {"start": "2026-01-05", "end": "2026-01-05"},
        "entity_scope": _scope(mode, ("C1", "C2", "C2"), entities),
    }
    response = await scope_env.client.post(scope_env.url, json=body)
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["entity_scope"] == _scope(mode, ("C1", "C2"), entities)
    for chart in payload["charts"]:
        assert "entity_scope" not in chart["scope"]
        assert [group["id"] for group in chart["groups"]] == list(expected)
        assert {
            row["key"]["group"]: row["values"]["value"]["value"]
            for row in chart["rows"]
        } == expected
        for group in chart["groups"]:
            assert (group["kind"], group["value"]) == (
                ("others", None)
                if group["id"] == "others"
                else (mode, group["id"].split(":", 1)[1])
            )
    share = next(
        chart
        for chart in payload["charts"]
        if chart["chart_id"] == scope_env.chart("G02")
    )
    for row in share["rows"]:
        assert row["values"]["share"]["value"] == pytest.approx(
            expected[row["key"]["group"]] / 70
        )
    weekly = next(
        chart
        for chart in payload["charts"]
        if chart["chart_id"] == scope_env.chart("G04")
    )
    assert len(weekly["comparisons"]) == len(expected)
    assert all(
        line["values"]["prior"] == {"value": 50, "reason": None}
        for line in weekly["comparisons"]
    )


async def test_market_rank_uses_one_canonical_graph_for_every_chart_subset(
    scope_env: _QueryEnv,
):
    chart_ids = [scope_env.chart(code) for code in ("G04", "G02", "G01")]
    body = {
        "audience": "A1",
        "date_interval": {"start": "2026-01-05", "end": "2026-01-05"},
        "entity_scope": _scope(
            categories=("C1", "C2"), entities=("Zero", "Other", "OTHERS", "Missing")
        ),
    }
    canonical_graph = scope_env.graph("G01")
    expected_order = ["brand:OTHERS", "brand:Other", "brand:Zero", "others"]
    combined: dict[str, Any] = {}
    generation: dict[str, Any] = {}
    for subset in (chart_ids, *([chart_id] for chart_id in chart_ids)):
        scope_env.rank_spy.reset_mock()
        response = await scope_env.client.post(
            scope_env.url, json={**body, "chart_ids": subset}
        )
        assert response.status_code == 200, response.text
        scope_env.rank_spy.assert_awaited_once()
        call = scope_env.rank_spy.await_args
        assert call is not None
        assert call.args[:2] == (canonical_graph, scope_env.result.dashboard_id)
        payload = response.json()
        for chart in payload["charts"]:
            assert [group["id"] for group in chart["groups"]] == expected_order
        if subset == chart_ids:
            generation = payload["generation"]
            combined = {chart["chart_id"]: chart for chart in payload["charts"]}
        else:
            assert payload["generation"] == generation
            assert payload["charts"] == [combined[subset[0]]]


@pytest.mark.parametrize(
    ("measure", "end", "expected"),
    [
        (
            "StandRtgPerSum",
            "2026-01-05",
            {"brand:OTHERS": 30, "brand:Other": 30, "brand:Shared": 5, "brand:Zero": 0},
        ),
        (
            "RtgPerSum",
            "2026-01-12",
            {
                "brand:OTHERS": 70,
                "brand:Shared": 40,
                "brand:Other": 10,
                "brand:Zero": 0,
            },
        ),
    ],
)
async def test_rank_uses_the_selected_measure_and_entire_global_interval(
    scope_env: _QueryEnv,
    measure: str,
    end: str,
    expected: dict[str, int],
):
    response = await scope_env.client.post(
        scope_env.url,
        json={
            "chart_ids": [scope_env.chart("G04")],
            "audience": "A1",
            "measure": measure,
            "date_interval": {"start": "2026-01-05", "end": end},
            "entity_scope": _scope(categories=("C1", "C2")),
        },
    )
    assert response.status_code == 200, response.text
    (chart,) = response.json()["charts"]
    assert [group["id"] for group in chart["groups"]] == list(expected)
    totals: dict[str, float] = {}
    for row in chart["rows"]:
        group = row["key"]["group"]
        totals[group] = totals.get(group, 0) + row["values"]["value"]["value"]
    assert totals == expected


@pytest.mark.parametrize(
    ("code", "graph_budget", "total_budget", "chart_count", "rank_transfers"),
    [("G01", 2, 8, 4, 3), ("G04", 8, 4, 5, 4)],
)
async def test_ungrouped_scope_counts_rank_and_buckets_before_bounded_transfer(
    scope_env: _QueryEnv,
    code: str,
    graph_budget: int,
    total_budget: int,
    chart_count: int,
    rank_transfers: int,
):
    """The rank states its exact total in the same statement that pages it."""
    scope_env.query_service.max_rows_per_graph = graph_budget
    scope_env.query_service.max_rows_total = total_budget
    with fx.capture_query_reads(scope_env.maker) as reads:
        response = await scope_env.client.post(
            scope_env.url,
            json={
                "chart_ids": [scope_env.chart(code)],
                "audience": "A1",
                "date_interval": {"start": "2026-01-05", "end": "2026-01-12"},
                "entity_scope": _scope(categories=("C1", "C2")),
            },
        )
    assert response.status_code == 200, response.text
    rank_reads = [read for read in reads if 'COLLATE "C"' in read.sql]
    assert len(rank_reads) == 1
    assert rank_reads[0].limit() == min(graph_budget, total_budget) + 1
    assert rank_reads[0].transferred_rows == rank_transfers
    payload = response.json()
    assert payload["output_limit_reached"] is True
    (chart,) = payload["charts"]
    assert (chart["status"], chart["true_row_count"], chart["returned_row_count"]) == (
        "output_limit",
        chart_count,
        0,
    )
    assert chart["groups"] == chart["rows"] == []


async def test_complete_chart_refuses_a_named_group_missing_from_canonical_rank(
    scope_env: _QueryEnv,
):
    # G01-G04 now share one stored graph, so a base chart can no longer hold a
    # group absent from the canonical rank. A segment chart (G05) keeps its own
    # stored graph while the rank is read from the base volume graph, so an extra
    # group under G05 alone reproduces the invariant the guard defends.
    share_id = scope_env.chart("G05")
    async with scope_env.maker() as db:
        await fx.insert_bases(
            db,
            scope_env.result.dashboard_id,
            {share_id: scope_env.graph("G05")},
            (replace(_rows()[0], brand="Share only"),),
        )
        await db.commit()
    response = await scope_env.client.post(
        scope_env.url,
        json={
            "chart_ids": [share_id],
            "audience": "A1",
            "date_interval": {"start": "2026-01-05", "end": "2026-01-05"},
            "entity_scope": _scope(categories=("C1", "C2")),
        },
    )
    assert response.status_code == 500
    assert response.json()["code"] == ErrorCode.INTERNAL_ERROR


async def test_mode_and_entity_discovery_use_distinct_contextual_dimensions(
    scope_env: _QueryEnv,
):
    response = await scope_env.client.post(
        scope_env.url,
        json={
            "chart_ids": [],
            "entity_scope": _scope("advertiser", ("C1",)),
            "options": [
                {"control_id": name}
                for name in ("dimension_mode", "entity_ids", "category")
            ],
        },
    )
    assert response.status_code == 200, response.text
    scope_env.rank_spy.assert_not_awaited()
    modes, entities, categories = response.json()["options"]
    assert [value["value"] for value in modes["values"]] == ["brand", "advertiser"]
    assert modes["validity"]["valid"] == ["advertiser"]
    assert [value["value"] for value in entities["values"]] == ["Parent"]
    assert "C2" in {value["value"] for value in categories["values"]}
    assert categories["validity"]["valid"] == ["C1"]


@pytest.mark.parametrize("offset", [0, 1])
async def test_literal_search_does_not_limit_selected_validity(
    scope_env: _QueryEnv, offset: int
):
    response = await scope_env.client.post(
        scope_env.url,
        json={
            "chart_ids": [],
            "audience": "A2",
            "entity_scope": _scope(entities=("Off", "Missing")),
            "options": [
                {
                    "control_id": "entity_ids",
                    "search": "lItErAl 100%_\\v",
                    "offset": offset,
                    "limit": 1,
                },
                {"control_id": "category", "search": "tAG%_\\", "limit": 1},
            ],
        },
    )
    assert response.status_code == 200, response.text
    entities, categories = response.json()["options"]
    assert entities["total_count"] == 1
    assert [value["value"] for value in entities["values"]] == (
        ["Literal 100%_\\Value"] if offset == 0 else []
    )
    assert entities["validity"] == {
        "control_id": "entity_ids",
        "valid": ["Off"],
        "invalid": ["Missing"],
    }
    assert categories["total_count"] == 1
    assert [value["value"] for value in categories["values"]] == ["Tag%_\\One"]


@pytest.mark.parametrize("scope_env", ["legacy_scatter"], indirect=True)
@pytest.mark.parametrize("selection", ["omitted", "null", "mixed", "unfinished"])
async def test_unfinished_marked_chart_sets_refuse_before_data_reads(
    scope_env: _QueryEnv, selection: str
):
    body: dict[str, Any] = {
        "audience": "A1",
        "entity_scope": _scope(),
        "options": [{"control_id": "entity_ids"}],
    }
    if selection == "null":
        body["chart_ids"] = None
    elif selection == "mixed":
        body["chart_ids"] = [scope_env.chart("G01"), scope_env.chart("G11")]
    elif selection == "unfinished":
        body["chart_ids"] = [scope_env.chart("G11")]
    with fx.capture_query_reads(scope_env.maker) as reads:
        response = await scope_env.client.post(scope_env.url, json=body)
    assert response.status_code == 422
    assert response.json()["code"] == ErrorCode.VALIDATION_ERROR
    scope_env.rank_spy.assert_not_awaited()
    assert reads == []


async def test_marked_full_chart_sets_include_observed_scatter(scope_env: _QueryEnv):
    scatter_id = scope_env.chart("G11")
    snapshot = scope_env.result.binding.snapshot
    year = next(control for control in snapshot.filters if control.id == "profile-year")
    assert scatter_id in year.chart_ids
    body = {"audience": "A1", "entity_scope": _scope()}
    baseline = await scope_env.client.post(scope_env.url, json=body)
    assert baseline.status_code == 200, baseline.text
    payload = baseline.json()
    assert len(payload["charts"]) == 11
    assert {
        chart["chart_id"] for chart in payload["charts"] if "profile_scatter" in chart
    } == {scatter_id}
    assert "active-week-threshold" not in {
        control["control_id"] for control in payload["context"]["controls"]
    }
    for selection in (None, [chart.id for chart in reversed(snapshot.charts)]):
        explicit = await scope_env.client.post(
            scope_env.url, json={**body, "chart_ids": selection}
        )
        assert explicit.status_code == 200, explicit.text
        assert explicit.json()["charts"] == payload["charts"]


@pytest.mark.parametrize(
    "legacy",
    [
        {"category": None},
        {"advertisers": []},
        {"display_brands": []},
        {"active_week_threshold": None},
    ],
)
async def test_marked_scope_rejects_explicit_legacy_defaults(
    scope_env: _QueryEnv, legacy: dict[str, Any]
):
    response = await scope_env.client.post(
        scope_env.url, json={"chart_ids": [], "entity_scope": _scope(), **legacy}
    )
    assert response.status_code == 422
    assert response.json()["code"] == ErrorCode.VALIDATION_ERROR


async def test_marked_scope_required_and_generation_precedes_scope_refusal(
    scope_env: _QueryEnv,
):
    response = await scope_env.client.post(scope_env.url, json={"chart_ids": []})
    assert response.status_code == 422
    assert response.json()["code"] == ErrorCode.VALIDATION_ERROR
    response = await scope_env.client.post(
        scope_env.url,
        json={
            "chart_ids": [],
            "expected_generation": {
                "published_revision": None,
                "reset_epoch": 0,
                "definition_revision": 999,
                "fingerprint": scope_env.result.binding.fingerprint,
            },
        },
    )
    assert response.status_code == 409
    assert response.json()["code"] == ErrorCode.DASHBOARD_PACKAGE_GENERATION_CONFLICT


@pytest.mark.parametrize("scope_env", [False], indirect=True)
async def test_packaged_runtime_requires_the_marked_scope(scope_env: _QueryEnv):
    """The packaged resource is the marked design: it requires and echoes the scope."""
    binding = scope_env.result.binding
    assert definition_fingerprints(binding.snapshot) == _PACKAGED_HASHES
    assert (
        DashboardPackageBinding.model_validate_json(binding.model_dump_json())
        == binding
    )
    async with scope_env.maker() as db:
        preview = await scope_env.package_service.preview(
            "theiss",
            DashboardPackagePreviewRequest(dashboard_id=scope_env.result.dashboard_id),
            db,
        )
        applied = await scope_env.package_service.apply(
            "theiss",
            DashboardPackageApplyRequest(dashboard_id=scope_env.result.dashboard_id),
            db,
        )
    assert preview.changes == [] and not applied.changed
    assert applied.binding == binding
    # A legacy-shaped request is refused before any data read.
    refused = await scope_env.client.post(scope_env.url, json={"audience": "A1"})
    assert refused.status_code == 422
    assert refused.json()["code"] == ErrorCode.VALIDATION_ERROR
    scope_env.rank_spy.assert_not_awaited()
    response = await scope_env.client.post(
        scope_env.url, json={"audience": "A1", "entity_scope": _scope()}
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["entity_scope"] == _scope()
    assert len(payload["charts"]) == 11
    first = next(
        chart
        for chart in payload["charts"]
        if chart["chart_id"] == scope_env.chart("G01")
    )
    # An empty V2 scope lists every observed group; the pool appears only on demand.
    assert "brand:Shared" in [group["id"] for group in first["groups"]]
    assert "others" not in [group["id"] for group in first["groups"]]
    assert "comparable_ytd" in next(
        chart
        for chart in payload["charts"]
        if chart["chart_id"] == scope_env.chart("G03")
    )
    for body in (
        {"chart_ids": [], "entity_scope": None},
        {"chart_ids": [], "options": [{"control_id": "category", "search": "C"}]},
        {"chart_ids": [], "options": [{"control_id": "category", "search": None}]},
    ):
        refused = await scope_env.client.post(scope_env.url, json=body)
        assert refused.status_code == 422
        assert refused.json()["code"] == ErrorCode.VALIDATION_ERROR


def test_resource_marker_requires_valid_controls_and_changes_the_data_fingerprint():
    """The packaged resource is processor version 2, so its data contract moved."""
    definition = DashboardPackageDefinition.model_validate_json(
        json.dumps(_v2_resource_payload())
    )
    definition_hash, data_hash = definition_fingerprints(definition)
    assert definition_hash != _V1_HASHES[0]
    assert data_hash != _V1_HASHES[1]
    assert data_hash == _PACKAGED_HASHES[1]
    data = _v2_resource_payload()
    mode = next(
        control for control in data["filters"] if control["id"] == "dimension_mode"
    )
    mode["default"] = "unsupported"
    with pytest.raises(ValueError, match="supported static default"):
        validate_definition(
            DashboardPackageDefinition.model_validate_json(json.dumps(data))
        )


def test_explicit_null_scope_and_search_survive_request_round_trip():
    request = DashboardPackageQueryRequest.model_validate({
        "chart_ids": [],
        "entity_scope": None,
        "options": [{"control_id": "category", "search": None}],
    })
    encoded = request.model_dump_json()
    payload = json.loads(encoded)
    assert payload["entity_scope"] is None
    assert payload["options"][0]["search"] is None
    restored = DashboardPackageQueryRequest.model_validate_json(encoded)
    assert "entity_scope" in restored.model_fields_set
    assert "search" in restored.options[0].model_fields_set


@pytest.mark.parametrize("delta", [0, 1])
def test_original_v1_option_byte_boundary(delta: int):
    payload: dict[str, Any] = {
        "chart_ids": [],
        "measure": None,
        "audience": None,
        "category": "X",
        "advertisers": ["\u00e9" * 256] * 2000,
        "date_interval": None,
        "display_brands": [],
        "profile_year": None,
        "active_week_threshold": None,
        "options": [{"control_id": "category", "offset": 0, "limit": 100}],
        "expected_generation": None,
    }

    def encode() -> bytes:
        return json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode(
            "utf-8"
        )

    target = MAX_REQUEST_BYTES + delta
    full, remaining = divmod(target - len(encode()), 259)
    payload["advertisers"].extend(["x" * 256] * full)
    if remaining >= 4:
        payload["advertisers"].append("x" * (remaining - 3))
    else:
        payload["category"] += "x" * remaining
    encoded = encode()
    assert len(encoded) == target
    assert hashlib.sha256(encoded).hexdigest() == _V1_REQUEST_HASHES[delta]
    if delta == 0:
        assert (
            DashboardPackageQueryRequest
            .model_validate(payload)
            .model_dump_json()
            .encode("utf-8")
            == encoded
        )
    else:
        with pytest.raises(
            ValidationError, match="normalized query exceeds maximum request bytes"
        ):
            DashboardPackageQueryRequest.model_validate(payload)
