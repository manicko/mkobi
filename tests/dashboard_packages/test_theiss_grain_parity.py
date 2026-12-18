"""Read-parity harness for dropping the raw channel from the managed grain.

The package no longer stores the raw ``source_channel``. ``tvCompanyName`` is
still projected and the display ``channel`` is still derived from it before the
first ``" ("``; G10 still groups by ``channel``. This module materialises both
arms - the pre-change grain, carried here as an explicit constant, and the
shipped grain - from one fixed synthetic source fixture, stores each arm under
its own managed dashboard through the production managed reduction, and compares
the managed query responses.

Tolerance: floating values compare with ``math.isclose(rel_tol=1e-6,
abs_tol=1e-9)``; every count, dimension value, status and reason compares
exactly. Later tasks reuse this convention instead of inventing a second one.

The fixture is one authored block of edge-case facts (two ISO years, two ISO
weeks around a partial week, two audiences, two categories/advertisers, three
brands, raw-channel variants that merge to one display channel, duration 0/10/20,
both rating families and every segment value) plus a deterministic bulk block of
February facts whose two raw channel variants share one display channel. The
bulk block keeps the stored-key and relation-size deltas visible above
PostgreSQL's page granularity.

Measured on the full export (35 ``data_old`` archives, 2,152,877 eligible rows,
read-only Polars distinct-key count; reproduces the direction exactly):

    base grain 557,557 -> 64,638
    G05 714,924 -> 99,463; G06 565,418 -> 77,217; G07 604,940 -> 78,561
    G08 815,549 -> 120,211; G09 1,066,247 -> 234,549; G10 557,557 -> 465,822
    total 7,112,420 -> 1,399,013

Fixture-scale per-graph rows and relation sizes are logged by
``test_fixture_grain_reduces_stored_rows_and_relation_size``. Archive-scale byte
sizes require the task 323 re-import of the new grain and are not claimed here;
the direction's byte figures are extrapolations.

On this module's fixture the recorded counts are: the base, G10 and G11 graphs
92 -> 51 distinct keys, the six segment graphs 92 -> 52, total 1,012 -> 566; the
two scratch relations measured 1,400,832 -> 745,472 bytes on the pinned
PostgreSQL test image (a 46.8% reduction). The counts are pinned by the test;
the byte figure is the measured value and varies with the image's page layout.
"""

from __future__ import annotations

import json
import logging
import math
from dataclasses import dataclass, field
from datetime import date
from typing import Any
from uuid import uuid4

import polars as pl
import pytest
from sqlalchemy import delete, func, select, text

from mkobi.dashboard_packages.declarations import duration_pairs
from mkobi.dashboard_packages.models import DashboardPackageDefinition
from mkobi.dashboard_packages.registry import load_dashboard_package
from mkobi.dashboard_packages.theiss.preprocessing import prepare_source_v2
from mkobi.data.processing.package_batch import _group, aggregate_record
from mkobi.data.storage.manager import StorageManager
from mkobi.db.models.aggregated_data import AggregatedData
from mkobi.models.dashboard_package import DashboardPackageApplyRequest
from mkobi.models.dashboard_query import QueryDateInterval, QueryOptionControl
from mkobi.models.enums import AggregateMergePolicy
from mkobi.services.dashboard_package_service import DashboardPackageService
from mkobi.services.managed_dashboard_guard import ManagedDashboardGuard
from tests.dashboard_packages import (
    query_fixtures as fx,
    test_package_lifecycle as lifecycle,
)

package_env = lifecycle.package_env
logger = logging.getLogger(__name__)

TOLERANCE_REL = 1e-6
TOLERANCE_ABS = 1e-9

AUDIENCE = "Adults"
BASE_GRAIN = ("date", "audience", "category", "advertiser", "brand")
ALL_CHART_IDS = tuple(chart.id for chart in load_dashboard_package("theiss").charts)

# The pre-change grain, carried explicitly: the shipped definition plus the raw
# channel in the base grain and in every chart's dimensions. It is never read
# from git history.
PRE_CHANGE_BASE_GRAIN = (*BASE_GRAIN, "source_channel")
PRE_CHANGE_CHART_DIMENSIONS = {
    "annual-brand-volume": (*BASE_GRAIN, "source_channel"),
    "annual-brand-share": (*BASE_GRAIN, "source_channel"),
    "brand-year-comparison": (*BASE_GRAIN, "source_channel"),
    "weekly-brand-comparison": (*BASE_GRAIN, "source_channel"),
    "duration-mix": (*BASE_GRAIN, "source_channel", "duration_seconds"),
    "ad-type-mix": (*BASE_GRAIN, "source_channel", "ad_type"),
    "distribution-mix": (*BASE_GRAIN, "source_channel", "distribution"),
    "prime-mix": (*BASE_GRAIN, "source_channel", "prime_status"),
    "position-mix": (*BASE_GRAIN, "source_channel", "position"),
    "channel-mix": (*BASE_GRAIN, "source_channel", "channel"),
    "weekly-weight-scatter": (*BASE_GRAIN, "source_channel"),
}

# The measured fixture-scale distinct-key counts, pre-change -> shipped. The
# harness pins them so the recording cannot drift with the fixture silently.
FIXTURE_KEY_COUNTS = {
    "annual-brand-volume": (92, 51),
    "annual-brand-share": (92, 51),
    "brand-year-comparison": (92, 51),
    "weekly-brand-comparison": (92, 51),
    "duration-mix": (92, 52),
    "ad-type-mix": (92, 52),
    "distribution-mix": (92, 52),
    "prime-mix": (92, 52),
    "position-mix": (92, 52),
    "channel-mix": (92, 51),
    "weekly-weight-scatter": (92, 51),
}
FIXTURE_KEY_TOTAL = (1012, 566)


def _decimal(value: float) -> str:
    """Render one source numeric cell with the package's decimal comma."""
    return f"{value:.2f}".replace(".", ",")


def _source_row(**changes: str) -> dict[str, str]:
    """One source fact with every required analytical column supplied."""
    row = {
        "Competitor": "yes",
        "researchDate": "2026-01-05",
        "targetAudience": AUDIENCE,
        "articleLevel4Name_clean": "Cat1",
        "advertiserName_clean": "Adv1",
        "brandName_clean": "A",
        "RtgPerSum": "100,0",
        "StandRtgPerSum": "50,0",
        "SalesRtgPerSum": "300,0",
        "StandSalesRtgPerSum": "90,0",
        "QuantitySum": "2,0",
        "adStandardDuration": "10,0",
        "adTypeName": "T1",
        "adDistributionTypeName": "D1",
        "adPrimeTimeStatusName": "Prime",
        "adPositionTypeName": "First",
        "tvCompanyName": "Channel One (Network)",
    }
    return row | changes


def _fixture_rows() -> list[dict[str, str]]:
    """The authored edge-case block plus the deterministic bulk block."""
    rows = [
        # Prior ISO year, matching week 2.
        _source_row(
            researchDate="2025-01-06",
            brandName_clean="A",
            RtgPerSum="40,0",
            StandRtgPerSum="10,0",
            SalesRtgPerSum="20,0",
            StandSalesRtgPerSum="5,0",
        ),
        _source_row(
            researchDate="2025-01-06",
            brandName_clean="B",
            RtgPerSum="60,0",
            StandRtgPerSum="20,0",
            SalesRtgPerSum="30,0",
            StandSalesRtgPerSum="10,0",
            tvCompanyName="Channel Two",
        ),
        # ISO year 2026 begins in the previous calendar year.
        _source_row(
            researchDate="2025-12-29",
            brandName_clean="B",
            RtgPerSum="8,0",
            StandRtgPerSum="2,0",
            SalesRtgPerSum="20,0",
            StandSalesRtgPerSum="5,0",
            tvCompanyName="Channel Two",
        ),
        # Current week: two raw variants of one display channel, a duplicate key
        # and a same-week internet variant on another day.
        _source_row(),
        _source_row(
            RtgPerSum="7,0",
            StandRtgPerSum="3,0",
            SalesRtgPerSum="9,0",
            StandSalesRtgPerSum="4,0",
            adStandardDuration="20,0",
            adTypeName="T2",
            adDistributionTypeName="D2",
            adPrimeTimeStatusName="N/A",
            adPositionTypeName="Middle",
            tvCompanyName="Channel One (Internet)",
        ),
        _source_row(
            RtgPerSum="3,0",
            StandRtgPerSum="1,0",
            SalesRtgPerSum="4,0",
            StandSalesRtgPerSum="2,0",
        ),
        _source_row(
            researchDate="2026-01-07",
            RtgPerSum="30,0",
            StandRtgPerSum="10,0",
            SalesRtgPerSum="70,0",
            StandSalesRtgPerSum="20,0",
            adStandardDuration="0",
            articleLevel4Name_clean="Cat2",
            advertiserName_clean="Adv2",
            adDistributionTypeName="D2",
            adPositionTypeName="Middle",
        ),
        _source_row(
            researchDate="2026-01-07",
            brandName_clean="B",
            RtgPerSum="50,0",
            StandRtgPerSum="15,0",
            SalesRtgPerSum="120,0",
            StandSalesRtgPerSum="30,0",
            adStandardDuration="20,0",
            advertiserName_clean="Adv2",
            adTypeName="T2",
            adPrimeTimeStatusName="N/A",
            tvCompanyName="Channel Two",
        ),
        _source_row(
            researchDate="2026-01-09",
            RtgPerSum="5,0",
            StandRtgPerSum="1,0",
            SalesRtgPerSum="15,0",
            StandSalesRtgPerSum="3,0",
            adStandardDuration="0",
            adTypeName="T2",
            adPositionTypeName="Middle",
            tvCompanyName="Channel One (Internet)",
        ),
        _source_row(
            researchDate="2026-01-12",
            brandName_clean="B",
            RtgPerSum="20,0",
            StandRtgPerSum="5,0",
            SalesRtgPerSum="60,0",
            StandSalesRtgPerSum="15,0",
            articleLevel4Name_clean="Cat2",
            tvCompanyName="Channel Two",
        ),
        _source_row(
            researchDate="2026-01-12",
            brandName_clean="C",
            RtgPerSum="10,0",
            StandRtgPerSum="2,0",
            SalesRtgPerSum="30,0",
            StandSalesRtgPerSum="6,0",
            adStandardDuration="20,0",
            adTypeName="T2",
            adDistributionTypeName="D2",
            adPrimeTimeStatusName="N/A",
            tvCompanyName="Channel Three",
        ),
        _source_row(
            researchDate="2026-01-14",
            RtgPerSum="25,0",
            StandRtgPerSum="8,0",
            SalesRtgPerSum="55,0",
            StandSalesRtgPerSum="18,0",
            adStandardDuration="20,0",
            advertiserName_clean="Adv2",
            adTypeName="T2",
        ),
        # A second audience that the request excludes.
        _source_row(
            researchDate="2026-01-14",
            targetAudience="Teens",
            RtgPerSum="999,0",
            StandRtgPerSum="999,0",
            SalesRtgPerSum="999,0",
            StandSalesRtgPerSum="999,0",
        ),
    ]
    for day in range(20):
        for brand in ("A", "B"):
            for variant in ("Network", "Internet"):
                ratings = 10.0 + day + (3.0 if brand == "B" else 0.0)
                rows.append(
                    _source_row(
                        researchDate=f"2026-02-{day + 1:02d}",
                        brandName_clean=brand,
                        RtgPerSum=_decimal(ratings),
                        StandRtgPerSum=_decimal(ratings / 2),
                        SalesRtgPerSum=_decimal(ratings * 3),
                        StandSalesRtgPerSum=_decimal(ratings / 2),
                        adStandardDuration=("10,0" if day % 2 else "20,0"),
                        adTypeName=("T1" if day % 3 else "T2"),
                        tvCompanyName=f"Channel One ({variant})",
                    )
                )
    return rows


@dataclass(frozen=True)
class Arm:
    """One materialised grain: its dashboard and its distinct stored keys."""

    result: Any
    key_counts: dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class ParityEnvironment:
    maker: Any
    actor: Any
    canonical: pl.DataFrame
    pre_change: Arm
    shipped: Arm


def shipped_definition() -> DashboardPackageDefinition:
    return load_dashboard_package("theiss")


def pre_change_definition() -> DashboardPackageDefinition:
    """The shipped definition with the raw channel restored to both grains."""
    document = shipped_definition().model_dump(mode="json")
    document["processing"]["base_grain"] = list(PRE_CHANGE_BASE_GRAIN)
    for chart in document["charts"]:
        chart["dimensions"] = list(PRE_CHANGE_CHART_DIMENSIONS[chart["id"]])
    return DashboardPackageDefinition.model_validate_json(json.dumps(document))


async def _activate(
    maker: Any,
    monkeypatch: Any,
    actor: Any,
    definition: DashboardPackageDefinition,
    name: str,
) -> Any:
    service = DashboardPackageService(ManagedDashboardGuard(actor_user_id=actor))
    monkeypatch.setattr(service, "_load_definition", lambda _key: definition)
    async with maker() as db:
        result = await service.apply(
            "theiss", DashboardPackageApplyRequest(name=name), db
        )
        await db.commit()
        return result


async def _materialise(
    maker: Any,
    result: Any,
    canonical: pl.DataFrame,
) -> dict[str, int]:
    """Store one arm's chart reductions; return the distinct-key count per chart.

    Uses the production managed reduction (``_group`` + ``aggregate_record``), so
    the stored rows are exactly the rows a publication would write. Charts that
    share one stored graph (the collapsed G01-G04) are stored once, so the shared
    row is not inserted once per declaring chart; the per-chart key count is still
    recorded for every chart.
    """
    definition = result.binding.snapshot
    measures = tuple(measure.id for measure in definition.metrics.measures)
    pairs = duration_pairs(definition.metrics, measures)
    counts: dict[str, int] = {}
    async with maker() as db:
        written: set[str] = set()
        for chart in definition.charts:
            dimensions = tuple(chart.dimensions)
            grouped = _group(canonical.lazy(), dimensions, measures, pairs).collect()
            counts[chart.id] = grouped.height
            if chart.stored_graph_key in written:
                continue
            written.add(chart.stored_graph_key)
            for row in grouped.iter_rows(named=True):
                record = aggregate_record(row, dimensions, measures, pairs)
                db.add(
                    AggregatedData(
                        dashboard_id=result.dashboard_id,
                        graph_id=result.binding.runtime_ids.graphs[
                            chart.stored_graph_key
                        ],
                        dims=record.dims,
                        metrics=record.metrics,
                    )
                )
        await db.commit()
    return counts


def _perturbed(canonical: pl.DataFrame) -> pl.DataFrame:
    """One seeded single-fact change: the first bulk fact's RtgPerSum."""
    return (
        canonical
        .with_row_index("__row")
        .with_columns(
            pl
            .when(pl.col("__row") == 13)
            .then(pl.col("RtgPerSum") + 0.5)
            .otherwise(pl.col("RtgPerSum"))
            .alias("RtgPerSum")
        )
        .drop("__row")
    )


@pytest.fixture
async def parity_environment(package_env, monkeypatch):
    maker, actor, _ = package_env
    shipped = shipped_definition()
    pre_change = pre_change_definition()
    canonical = prepare_source_v2(pl.DataFrame(_fixture_rows()).lazy()).collect()
    shipped_arm = await _activate(maker, monkeypatch, actor, shipped, "Grain shipped")
    pre_change_arm = await _activate(
        maker, monkeypatch, actor, pre_change, "Grain pre change"
    )
    shipped_counts = await _materialise(maker, shipped_arm, canonical)
    pre_counts = await _materialise(maker, pre_change_arm, canonical)
    return ParityEnvironment(
        maker=maker,
        actor=actor,
        canonical=canonical,
        pre_change=Arm(result=pre_change_arm, key_counts=pre_counts),
        shipped=Arm(result=shipped_arm, key_counts=shipped_counts),
    )


OPTION_CONTROLS = ("category", "audience", "period", "profile-year")
SCOPES = (
    "full_fixture_span",
    "partial_week",
    "limited_profile_year",
    "comparable_ytd",
    "channel_grouping",
    "scatter",
)


def _request(scope: str) -> Any:
    """One of the six named scopes, always over all charts and control options."""
    options = [QueryOptionControl(control_id=control) for control in OPTION_CONTROLS]
    common: dict[str, Any] = {
        "audience": AUDIENCE,
        "chart_ids": list(ALL_CHART_IDS),
        "options": options,
        "entity_scope": fx.entity_scope(entities=["A", "B"]),
    }
    full = QueryDateInterval(start=date(2025, 1, 1), end=date(2026, 12, 31))
    if scope == "full_fixture_span":
        return fx.scoped_request(date_interval=full, **common)
    if scope == "partial_week":
        return fx.scoped_request(
            date_interval=QueryDateInterval(
                start=date(2026, 1, 5), end=date(2026, 1, 7)
            ),
            **common,
        )
    if scope == "limited_profile_year":
        return fx.scoped_request(date_interval=full, profile_year=2025, **common)
    if scope == "comparable_ytd":
        return fx.scoped_request(
            date_interval=QueryDateInterval(
                start=date(2026, 1, 1), end=date(2026, 1, 10)
            ),
            **common,
        )
    if scope == "channel_grouping":
        return fx.scoped_request(
            date_interval=QueryDateInterval(
                start=date(2026, 1, 1), end=date(2026, 12, 31)
            ),
            profile_year=2026,
            **common,
        )
    if scope == "scatter":
        return fx.scoped_request(date_interval=full, profile_year=2026, **common)
    raise AssertionError(f"unknown scope {scope!r}")


def _service(environment: ParityEnvironment) -> Any:
    frozen = fx.FrozenClock("Europe/Podgorica", date(2026, 1, 15))
    return fx.build_service(environment.maker, environment.actor, clock=frozen)


async def _responses(
    environment: ParityEnvironment, scope: str
) -> tuple[dict[str, Any], dict[str, Any]]:
    service = _service(environment)
    request = _request(scope)
    responses: list[dict[str, Any]] = []
    for arm in (environment.pre_change, environment.shipped):
        response = await service.query(arm.result.dashboard_id, request)
        payload = response.model_dump(mode="json")
        # The definition identity is expected to differ by design; every result,
        # option and coverage field below it must not.
        payload.pop("generation")
        responses.append(payload)
    return responses[0], responses[1]


class ParityFailure(AssertionError):
    """A value, count or dimension difference between the two arms."""


def _compare(left: Any, right: Any, path: str) -> None:
    if isinstance(left, dict):
        if set(left) != set(right):
            raise ParityFailure(
                f"{path}: keys differ: {sorted(set(left) ^ set(right))}"
            )
        for key in left:
            _compare(left[key], right[key], f"{path}.{key}")
        return
    if isinstance(left, list):
        if len(left) != len(right):
            raise ParityFailure(f"{path}: length {len(left)} != {len(right)}")
        for index, (item, other) in enumerate(zip(left, right, strict=True)):
            _compare(item, other, f"{path}[{index}]")
        return
    if isinstance(left, bool) or left is None or isinstance(left, str):
        if left != right:
            raise ParityFailure(f"{path}: {left!r} != {right!r}")
        return
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        if not math.isclose(
            float(left), float(right), rel_tol=TOLERANCE_REL, abs_tol=TOLERANCE_ABS
        ):
            raise ParityFailure(f"{path}: {left!r} != {right!r}")
        return
    raise ParityFailure(f"{path}: uncomparable {type(left)!r} / {type(right)!r}")


async def _assert_parity(environment: ParityEnvironment) -> None:
    for scope in SCOPES:
        expected, actual = await _responses(environment, scope)
        _compare(expected, actual, scope)


def test_packaged_grain_drops_the_raw_channel_but_keeps_the_display_channel() -> None:
    """No shipped chart stores the raw channel; the display channel survives."""
    definition = shipped_definition()
    assert "source_channel" not in definition.processing.base_grain
    assert "source_channel" in {item.field for item in definition.processing.fields}
    assert "channel" in definition.processing.derived_fields
    for chart in definition.charts:
        assert "source_channel" not in chart.dimensions, chart.id
        assert set(definition.processing.base_grain) <= set(chart.dimensions), chart.id
    channel = next(chart for chart in definition.charts if chart.code == "G10")
    assert channel.dimensions[-1] == "channel"
    assert channel.segment_field == "channel"


def test_pre_change_constant_differs_from_the_shipped_grain_by_the_drop_only() -> None:
    """The explicit pre-change grain is exactly the shipped grain plus one key."""
    definition = shipped_definition()
    assert set(PRE_CHANGE_BASE_GRAIN) - set(definition.processing.base_grain) == {
        "source_channel"
    }
    assert set(definition.processing.base_grain) <= set(PRE_CHANGE_BASE_GRAIN)
    for chart in definition.charts:
        pre = set(PRE_CHANGE_CHART_DIMENSIONS[chart.id])
        assert pre - set(chart.dimensions) == {"source_channel"}, chart.id
        assert set(chart.dimensions) <= pre, chart.id


async def test_prepared_dims_equal_declared_dimensions(parity_environment) -> None:
    """Every stored row carries exactly its chart's declared dimensions."""
    for arm in (parity_environment.pre_change, parity_environment.shipped):
        definition = arm.result.binding.snapshot
        async with parity_environment.maker() as db:
            for chart in definition.charts:
                dims = await db.scalar(
                    select(AggregatedData.dims)
                    .where(
                        AggregatedData.dashboard_id == arm.result.dashboard_id,
                        AggregatedData.graph_id
                        == arm.result.binding.runtime_ids.graphs[
                            chart.stored_graph_key
                        ],
                    )
                    .limit(1)
                )
                assert dims is not None, chart.id
                assert set(dims) == set(chart.dimensions), chart.id
                assert ("source_channel" in dims) == (
                    arm is parity_environment.pre_change
                ), chart.id


@pytest.mark.parametrize("scope", SCOPES)
async def test_grain_parity_per_scope(parity_environment, scope) -> None:
    """Every chart, option and coverage value agrees at each named scope."""
    expected, actual = await _responses(parity_environment, scope)
    _compare(expected, actual, scope)


async def _store_additive(
    maker: Any,
    result: Any,
    frame: pl.DataFrame,
) -> None:
    """Write one frame once per distinct stored graph through the additive path.

    Uses the production managed reduction (``_group`` + ``aggregate_record``) and
    the production additive write (``save_aggregates(merge=ADDITIVE)``), so a
    second call onto the same dashboard merges into the stored rows exactly as a
    managed publication would. Charts sharing one stored graph are written once.
    """
    definition = result.binding.snapshot
    measures = tuple(measure.id for measure in definition.metrics.measures)
    pairs = duration_pairs(definition.metrics, measures)
    async with maker() as db:
        manager = StorageManager(db)
        seen: set[str] = set()
        for chart in definition.charts:
            if chart.stored_graph_key in seen:
                continue
            seen.add(chart.stored_graph_key)
            dimensions = tuple(chart.dimensions)
            grouped = _group(frame.lazy(), dimensions, measures, pairs).collect()
            aggregates = []
            for row in grouped.iter_rows(named=True):
                record = aggregate_record(row, dimensions, measures, pairs)
                aggregates.append({
                    "graph_id": result.binding.runtime_ids.graphs[
                        chart.stored_graph_key
                    ],
                    "dims": record.dims,
                    "metrics": record.metrics,
                })
            await manager.save_aggregates(
                result.dashboard_id,
                aggregates,
                clear_old=False,
                merge=AggregateMergePolicy.ADDITIVE,
            )
        await db.commit()


async def _row_counts_by_key(maker: Any, result: Any) -> dict[str, int]:
    """Stored row count per stored-graph local key, independent of the dashboard."""
    inverse = {
        identity: key for key, identity in result.binding.runtime_ids.graphs.items()
    }
    async with maker() as db:
        rows = await db.execute(
            select(AggregatedData.graph_id, func.count())
            .where(AggregatedData.dashboard_id == result.dashboard_id)
            .group_by(AggregatedData.graph_id)
        )
    return {inverse[graph_id]: count for graph_id, count in rows}


async def test_sequential_append_equals_full_load_at_every_scope(
    package_env, monkeypatch
) -> None:
    """Two append batches add up to one full load for every chart and scope.

    The fixture facts are split into two disjoint batches by row parity; because
    a base key is fed by several facts, the two halves still share keys, so the
    second write merges additively into the first. The stored union must equal a
    single full load within the parity tolerance, with exact counts, at all six
    scopes of task 322.
    """
    maker, actor, _ = package_env
    definition = shipped_definition()
    canonical = prepare_source_v2(pl.DataFrame(_fixture_rows()).lazy()).collect()
    full = await _activate(maker, monkeypatch, actor, definition, "Append full load")
    appended = await _activate(
        maker, monkeypatch, actor, definition, "Append two batches"
    )
    await _store_additive(maker, full, canonical)
    indexed = canonical.with_row_index("__row")
    first = indexed.filter(pl.col("__row") % 2 == 0).drop("__row")
    second = indexed.filter(pl.col("__row") % 2 == 1).drop("__row")
    await _store_additive(maker, appended, first)
    await _store_additive(maker, appended, second)

    # The merged union holds exactly the full load's rows per stored graph.
    assert await _row_counts_by_key(maker, appended) == await _row_counts_by_key(
        maker, full
    )

    service = fx.build_service(
        maker, actor, clock=fx.FrozenClock("Europe/Podgorica", date(2026, 1, 15))
    )
    for scope in SCOPES:
        expected = (await service.query(full.dashboard_id, _request(scope))).model_dump(
            mode="json"
        )
        actual = (
            await service.query(appended.dashboard_id, _request(scope))
        ).model_dump(mode="json")
        expected.pop("generation")
        actual.pop("generation")
        _compare(expected, actual, scope)


async def test_parity_is_non_vacuous_at_the_named_scopes(parity_environment) -> None:
    """Each scope actually exercises the feature it is named for."""
    service = _service(parity_environment)
    shipped = parity_environment.shipped.result
    full = await service.query(shipped.dashboard_id, _request("full_fixture_span"))
    charts = {chart.chart_id: chart for chart in full.charts}
    assert set(charts) == set(ALL_CHART_IDS)
    assert all(chart.status.value == "complete" for chart in charts.values())
    assert all(chart.metric_coverage is not None for chart in charts.values())
    assert charts["brand-year-comparison"].comparable_ytd is not None
    scatter_full = charts["weekly-weight-scatter"].profile_scatter
    assert scatter_full is not None and scatter_full.points
    assert charts["channel-mix"].rows
    pages = {page.control_id: page for page in full.options}
    assert set(pages) == set(OPTION_CONTROLS)
    assert all(page.total_count > 0 for page in pages.values())
    assert {value.value for value in pages["category"].values} == {"Cat1", "Cat2"}
    # A control's own current selection is excluded from its option page.
    assert {value.value for value in pages["audience"].values} == {"Teens"}
    assert {value.value for value in pages["profile-year"].values} == {
        "2025",
        "2026",
    }
    assert full.coverage.observed_date_count > 0

    partial = await service.query(shipped.dashboard_id, _request("partial_week"))
    partial_scope = {chart.chart_id: chart for chart in partial.charts}[
        "annual-brand-volume"
    ].scope
    assert partial_scope.date_start == date(2026, 1, 5)
    assert partial_scope.date_end == date(2026, 1, 7)

    limited = await service.query(
        shipped.dashboard_id, _request("limited_profile_year")
    )
    limited_scope = {chart.chart_id: chart for chart in limited.charts}[
        "duration-mix"
    ].scope
    assert limited_scope.profile_year == 2025

    ytd = await service.query(shipped.dashboard_id, _request("comparable_ytd"))
    ytd_chart = {chart.chart_id: chart for chart in ytd.charts}["brand-year-comparison"]
    assert ytd_chart.comparable_ytd is not None
    assert ytd_chart.comparable_ytd.windows

    channel = await service.query(shipped.dashboard_id, _request("channel_grouping"))
    channel_chart = {chart.chart_id: chart for chart in channel.charts}["channel-mix"]
    segments = {row.key.get("segment") for row in channel_chart.rows}
    assert {"Channel One", "Channel Two"} <= segments

    scatter = await service.query(shipped.dashboard_id, _request("scatter"))
    scatter_chart = {chart.chart_id: chart for chart in scatter.charts}[
        "weekly-weight-scatter"
    ]
    assert scatter_chart.profile_scatter is not None
    assert scatter_chart.profile_scatter.points


@pytest.mark.parametrize("arm", ["pre_change", "shipped"])
async def test_harness_fails_on_one_perturbed_fact(parity_environment, arm) -> None:
    """A seeded single-fact change in either arm makes the comparison fail."""
    await _assert_parity(parity_environment)
    victim = getattr(parity_environment, arm)
    async with parity_environment.maker() as db:
        await db.execute(
            delete(AggregatedData).where(
                AggregatedData.dashboard_id == victim.result.dashboard_id
            )
        )
        await db.commit()
    await _materialise(
        parity_environment.maker,
        victim.result,
        _perturbed(parity_environment.canonical),
    )
    with pytest.raises(ParityFailure) as failure:
        await _assert_parity(parity_environment)
    assert "full_fixture_span" in str(failure.value)


async def test_fixture_grain_reduces_stored_rows_and_relation_size(
    parity_environment,
) -> None:
    """Record the per-graph key counts and the fixture relation sizes."""
    pre = parity_environment.pre_change.key_counts
    shipped = parity_environment.shipped.key_counts
    for chart_id in ALL_CHART_IDS:
        assert (pre[chart_id], shipped[chart_id]) == FIXTURE_KEY_COUNTS[chart_id], (
            chart_id
        )
    total_pre = sum(pre.values())
    total_shipped = sum(shipped.values())
    assert (total_pre, total_shipped) == FIXTURE_KEY_TOTAL

    pre_size, shipped_size = await _relation_sizes(parity_environment)
    logger.info("fixture relation bytes pre=%s shipped=%s", pre_size, shipped_size)
    assert 0 < shipped_size < pre_size


async def _relation_sizes(environment: ParityEnvironment) -> tuple[int, int]:
    """Measure both arms' rows and indexes in scratch unlogged relations."""
    suffix = uuid4().hex[:8]
    names = (f"grain_parity_pre_{suffix}", f"grain_parity_shipped_{suffix}")
    arms = (environment.pre_change, environment.shipped)
    sizes: list[int] = []
    async with environment.maker() as db:
        for name in names:
            await db.execute(
                text(
                    f"CREATE UNLOGGED TABLE {name} ("
                    "dashboard_id uuid NOT NULL, graph_id uuid NOT NULL, "
                    "dims jsonb NOT NULL, metrics jsonb NOT NULL)"
                )
            )
            await db.execute(
                text(
                    f"CREATE UNIQUE INDEX {name}_dims ON {name} "
                    "(dashboard_id, graph_id, ((dims)::text))"
                )
            )
        for name, arm in zip(names, arms, strict=True):
            rows = (
                await db.execute(
                    text(
                        "SELECT dashboard_id, graph_id, dims, metrics "
                        "FROM aggregated_data WHERE dashboard_id = :dashboard_id"
                    ),
                    {"dashboard_id": arm.result.dashboard_id},
                )
            ).all()
            for row in rows:
                await db.execute(
                    text(
                        f"INSERT INTO {name} "
                        "(dashboard_id, graph_id, dims, metrics) "
                        "VALUES (:dashboard_id, :graph_id, "
                        "CAST(:dims AS jsonb), CAST(:metrics AS jsonb))"
                    ),
                    {
                        "dashboard_id": row.dashboard_id,
                        "graph_id": row.graph_id,
                        "dims": json.dumps(row.dims, sort_keys=True),
                        "metrics": json.dumps(row.metrics, sort_keys=True),
                    },
                )
            sizes.append(
                int(
                    await db.scalar(
                        text("SELECT pg_total_relation_size(to_regclass(:name))"),
                        {"name": name},
                    )
                )
            )
        for name in names:
            await db.execute(text(f"DROP TABLE {name}"))
        await db.commit()
    return sizes[0], sizes[1]
