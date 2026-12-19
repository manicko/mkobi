"""Tests for StorageManager."""

from __future__ import annotations

import datetime as dt
import inspect
import warnings
from pathlib import Path
from uuid import uuid4

import pytest
from asyncpg.exceptions import CardinalityViolationError
from pydantic import ValidationError
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from mkobi.data.storage import manager as manager_module
from mkobi.data.storage.manager import (
    MAX_CANONICAL_DIMS_BYTES,
    DimensionWidthExceededError,
    StorageManager,
    _canonical_dims_text,
)
from mkobi.db.models.aggregated_data import AggregatedData
from mkobi.db.repositories.aggregated_data_repo import AggregatedDataRepository
from mkobi.db.repositories.dashboard_repo import DashboardRepository
from mkobi.db.repositories.graph_repo import GraphRepository
from mkobi.models import ingestion_batch as contract
from mkobi.models.enums import AggregateMergePolicy, ErrorCode, GraphType
from mkobi.models.ingestion_batch import (
    COVERAGE_KEY,
    AggregateCoverage,
    MeasureObservation,
    PairObservation,
    merge_additive_metrics,
)
from mkobi.services.aggregation_service import AggregationService
from mkobi.utils.dimension_identity import (
    INTEGER_EXACT_LIMIT,
    render_dimension_scalar,
)
from tests.template_release_support import THEISS_RELEASE_ID


@pytest.fixture
def manager(async_db_session: AsyncSession) -> StorageManager:
    """Create StorageManager instance."""
    return StorageManager(db=async_db_session)


# --- Additive merge components (§2.1) ---------------------------------------
#
# The managed contract stores only additive primitives, so ``merge_additive_metrics``
# is a pure function of two stored ``metrics`` documents. These unit cases pin each
# component of §2.1 without a database; the write-path cases live beside the
# set-based write tests.

MEASURES = ("RtgPerSum", "StandRtgPerSum")
PAIR_KEY = "RtgPerSum__StandRtgPerSum"


def _managed_metrics(
    values: dict[str, float | None],
    *,
    observed: dict[str, int | None],
    eligible: int | None = 1,
    joint: int | None = 0,
    raw_sum: float | None = None,
    standard_sum: float | None = None,
) -> dict[str, object]:
    """One managed ``metrics`` document built through the real coverage contract."""
    coverage = AggregateCoverage(
        eligible_facts=eligible,
        measures={
            name: MeasureObservation(observed=observed[name]) for name in MEASURES
        },
        pairs={
            PAIR_KEY: PairObservation(
                joint_observed=joint, raw_sum=raw_sum, standard_sum=standard_sum
            )
        },
    )
    return {**values, COVERAGE_KEY: coverage.model_dump(mode="json")}


def _additive_metrics(value: float) -> dict[str, object]:
    """One managed row observing both measures on one eligible fact."""
    return _managed_metrics(
        {"RtgPerSum": value, "StandRtgPerSum": value},
        observed={"RtgPerSum": 1, "StandRtgPerSum": 1},
        eligible=1,
        joint=1,
        raw_sum=value,
        standard_sum=value,
    )


def test_merge_additive_measure_values_and_observations_sum() -> None:
    """Measure values and their observation counts both add."""
    existing = _managed_metrics(
        {"RtgPerSum": 5.0, "StandRtgPerSum": 2.0},
        observed={"RtgPerSum": 1, "StandRtgPerSum": 1},
        eligible=2,
        joint=1,
        raw_sum=5.0,
        standard_sum=2.0,
    )
    incoming = _managed_metrics(
        {"RtgPerSum": 7.0, "StandRtgPerSum": 3.0},
        observed={"RtgPerSum": 2, "StandRtgPerSum": 2},
        eligible=3,
        joint=2,
        raw_sum=7.0,
        standard_sum=3.0,
    )
    merged = merge_additive_metrics(existing, incoming)
    assert merged["RtgPerSum"] == 12.0
    assert merged["StandRtgPerSum"] == 5.0
    assert merged[COVERAGE_KEY]["measures"]["RtgPerSum"]["observed"] == 3
    assert merged[COVERAGE_KEY]["measures"]["StandRtgPerSum"]["observed"] == 3
    assert merged[COVERAGE_KEY]["eligible_facts"] == 5
    assert merged[COVERAGE_KEY]["pairs"][PAIR_KEY] == {
        "joint_observed": 3,
        "raw_sum": 12.0,
        "standard_sum": 5.0,
    }


def test_merge_additive_observed_zero_is_real_and_null_is_unknown() -> None:
    """An observed zero value survives; an unobserved (null) measure stays null."""
    existing = _managed_metrics(
        {"RtgPerSum": 0.0, "StandRtgPerSum": 0.0},
        observed={"RtgPerSum": 1, "StandRtgPerSum": 1},
        eligible=1,
        joint=0,
    )
    incoming = _managed_metrics(
        {"RtgPerSum": None, "StandRtgPerSum": None},
        observed={"RtgPerSum": 0, "StandRtgPerSum": 0},
        eligible=1,
        joint=0,
    )
    merged = merge_additive_metrics(existing, incoming)
    assert merged["RtgPerSum"] == 0.0
    assert merged[COVERAGE_KEY]["measures"]["RtgPerSum"]["observed"] == 1
    # Both sides unobserved: the value stays null and the count stays a real 0.
    unobserved = merge_additive_metrics(incoming, incoming)
    assert unobserved["RtgPerSum"] is None
    assert unobserved[COVERAGE_KEY]["measures"]["RtgPerSum"]["observed"] == 0


def test_merge_additive_pair_joint_zero_withholds_sums_and_positive_sums_add() -> None:
    """Pair sums exist exactly when the merged joint count is positive."""
    zero_a = _managed_metrics(
        {"RtgPerSum": 5.0, "StandRtgPerSum": 2.0},
        observed={"RtgPerSum": 1, "StandRtgPerSum": 1},
        eligible=1,
        joint=0,
    )
    zero_b = _managed_metrics(
        {"RtgPerSum": 4.0, "StandRtgPerSum": 1.0},
        observed={"RtgPerSum": 1, "StandRtgPerSum": 1},
        eligible=1,
        joint=0,
    )
    merged_zero = merge_additive_metrics(zero_a, zero_b)
    assert merged_zero[COVERAGE_KEY]["pairs"][PAIR_KEY] == {
        "joint_observed": 0,
        "raw_sum": None,
        "standard_sum": None,
    }
    positive_a = _managed_metrics(
        {"RtgPerSum": 4.0, "StandRtgPerSum": 2.0},
        observed={"RtgPerSum": 2, "StandRtgPerSum": 2},
        eligible=2,
        joint=2,
        raw_sum=4.0,
        standard_sum=2.0,
    )
    positive_b = _managed_metrics(
        {"RtgPerSum": 1.0, "StandRtgPerSum": 1.0},
        observed={"RtgPerSum": 1, "StandRtgPerSum": 1},
        eligible=1,
        joint=1,
        raw_sum=1.0,
        standard_sum=1.0,
    )
    merged_positive = merge_additive_metrics(positive_a, positive_b)
    assert merged_positive[COVERAGE_KEY]["pairs"][PAIR_KEY] == {
        "joint_observed": 3,
        "raw_sum": 5.0,
        "standard_sum": 3.0,
    }


def test_merge_additive_eligible_facts_is_stated_or_null() -> None:
    """``eligible_facts`` sums when both sides state it and is null otherwise."""
    stated = _managed_metrics(
        {"RtgPerSum": 1.0, "StandRtgPerSum": 1.0},
        observed={"RtgPerSum": 1, "StandRtgPerSum": 1},
        eligible=10,
        joint=0,
    )
    other = _managed_metrics(
        {"RtgPerSum": 1.0, "StandRtgPerSum": 1.0},
        observed={"RtgPerSum": 1, "StandRtgPerSum": 1},
        eligible=5,
        joint=0,
    )
    assert merge_additive_metrics(stated, other)[COVERAGE_KEY]["eligible_facts"] == 15
    unstated = _managed_metrics(
        {"RtgPerSum": 1.0, "StandRtgPerSum": 1.0},
        observed={"RtgPerSum": 1, "StandRtgPerSum": 1},
        eligible=None,
        joint=0,
    )
    merged = merge_additive_metrics(stated, unstated)
    assert merged[COVERAGE_KEY]["eligible_facts"] is None
    assert merged[COVERAGE_KEY]["measures"]["RtgPerSum"]["observed"] == 2


def test_merge_additive_omits_coverage_when_one_side_is_legacy() -> None:
    """A row lacking the coverage object withholds coverage from the merge."""
    legacy = {"RtgPerSum": 5.0, "StandRtgPerSum": 2.0}
    managed = _managed_metrics(
        {"RtgPerSum": 7.0, "StandRtgPerSum": 3.0},
        observed={"RtgPerSum": 2, "StandRtgPerSum": 2},
        eligible=2,
        joint=1,
        raw_sum=7.0,
        standard_sum=3.0,
    )
    merged = merge_additive_metrics(legacy, managed)
    assert COVERAGE_KEY not in merged
    assert merged == {"RtgPerSum": 12.0, "StandRtgPerSum": 5.0}
    reversed_merged = merge_additive_metrics(managed, legacy)
    assert COVERAGE_KEY not in reversed_merged
    assert reversed_merged == {"RtgPerSum": 12.0, "StandRtgPerSum": 5.0}


def test_merge_additive_refuses_a_malformed_value_observation_pair() -> None:
    """A value with zero observations, or observations with no value, is refused."""
    valid = _managed_metrics(
        {"RtgPerSum": 1.0, "StandRtgPerSum": 1.0},
        observed={"RtgPerSum": 1, "StandRtgPerSum": 1},
        eligible=1,
        joint=0,
    )
    value_with_zero = _managed_metrics(
        {"RtgPerSum": 5.0, "StandRtgPerSum": None},
        observed={"RtgPerSum": 0, "StandRtgPerSum": 0},
        eligible=1,
        joint=0,
    )
    with pytest.raises(ValueError, match="zero observations"):
        merge_additive_metrics(value_with_zero, valid)
    observations_without_value = _managed_metrics(
        {"RtgPerSum": None, "StandRtgPerSum": 1.0},
        observed={"RtgPerSum": 1, "StandRtgPerSum": 1},
        eligible=1,
        joint=0,
    )
    with pytest.raises(ValueError, match="observations but no value"):
        merge_additive_metrics(observations_without_value, valid)


def test_merge_additive_refuses_a_measure_key_mismatch() -> None:
    """Two rows of different measure shape are not the same managed contract."""
    two = _managed_metrics(
        {"RtgPerSum": 1.0, "StandRtgPerSum": 1.0},
        observed={"RtgPerSum": 1, "StandRtgPerSum": 1},
        eligible=1,
        joint=0,
    )
    one = {"RtgPerSum": 1.0}
    with pytest.raises(ValueError, match="identical measure key sets"):
        merge_additive_metrics(two, one)


@pytest.mark.asyncio
async def test_clear_graph_data(manager: StorageManager):
    """Test clear_graph_data method."""
    graph_id = uuid4()

    # Test deleting from empty table
    deleted = await manager.clear_graph_data(graph_id=graph_id)
    assert deleted == 0


@pytest.mark.asyncio
async def test_clear_graph_data_with_data(
    manager: StorageManager, async_db_session: AsyncSession
):
    """Test clear_graph_data method when actual data exists."""
    # Create a dashboard and graph to own the aggregated data
    dashboard_repo = DashboardRepository()
    dashboard = await dashboard_repo.create(
        db=async_db_session,
        name="test_dashboard",
        description="Test dashboard",
        template_release_id=THEISS_RELEASE_ID,
    )
    await async_db_session.commit()

    graph_repo = GraphRepository()
    graph = await graph_repo.create(
        db=async_db_session,
        dashboard_id=dashboard.id,
        name="test_graph",
        type=GraphType.TABLE,
        config={},
        dimensions=[],
        metrics=[],
    )
    await async_db_session.commit()

    # Insert aggregated data for the graph
    test_data = AggregatedData(
        dashboard_id=dashboard.id,
        graph_id=graph.id,
        dims={"category": "A"},
        metrics={"sales": 100},
    )
    async_db_session.add(test_data)
    await async_db_session.commit()

    # Verify data exists before deletion
    result = await async_db_session.execute(
        select(AggregatedData).where(AggregatedData.graph_id == graph.id)
    )
    assert len(result.scalars().all()) == 1

    # Clear graph data
    deleted = await manager.clear_graph_data(graph_id=graph.id)
    assert deleted == 1

    # Verify data is cleared
    result = await async_db_session.execute(
        select(AggregatedData).where(AggregatedData.graph_id == graph.id)
    )
    assert len(result.scalars().all()) == 0


@pytest.mark.asyncio
async def test_clear_dashboard_data(manager: StorageManager):
    """Test clear_dashboard_data method."""
    dashboard_id = uuid4()

    # Test deleting from empty table
    deleted = await manager.clear_dashboard_data(dashboard_id=dashboard_id)
    assert deleted == 0


@pytest.mark.asyncio
async def test_clear_dashboard_data_with_data(
    manager: StorageManager, async_db_session: AsyncSession
):
    """Test clear_dashboard_data method when actual data exists."""
    # Create a dashboard and graph to own the aggregated data
    dashboard_repo = DashboardRepository()
    dashboard = await dashboard_repo.create(
        db=async_db_session,
        name="test_dashboard_clear",
        description="Test dashboard for clear",
        template_release_id=THEISS_RELEASE_ID,
    )
    await async_db_session.commit()

    graph_repo = GraphRepository()
    graph = await graph_repo.create(
        db=async_db_session,
        dashboard_id=dashboard.id,
        name="test_graph_clear",
        type=GraphType.TABLE,
        config={},
        dimensions=[],
        metrics=[],
    )
    await async_db_session.commit()

    # Insert aggregated data for the dashboard
    test_data = AggregatedData(
        dashboard_id=dashboard.id,
        graph_id=graph.id,
        dims={"category": "B"},
        metrics={"revenue": 200},
    )
    async_db_session.add(test_data)
    await async_db_session.commit()

    # Verify data exists before deletion
    result = await async_db_session.execute(
        select(AggregatedData).where(AggregatedData.dashboard_id == dashboard.id)
    )
    assert len(result.scalars().all()) == 1

    # Clear dashboard data
    deleted = await manager.clear_dashboard_data(dashboard_id=dashboard.id)
    assert deleted == 1

    # Verify data is cleared
    result = await async_db_session.execute(
        select(AggregatedData).where(AggregatedData.dashboard_id == dashboard.id)
    )
    assert len(result.scalars().all()) == 0


@pytest.mark.asyncio
async def test_save_aggregates_empty_with_clear_old_still_clears(
    manager: StorageManager, async_db_session: AsyncSession
):
    """An empty list under clear_old=True must not return before the clear.

    DP-004: StorageManager.save_aggregates returned 0 at its ``if not
    aggregates:`` branch before its own ``clear_old: delete_by_dashboard``, so a
    caller that relied on the clear (and separately cleared filter values) was
    left with the previous aggregate rows still present. The clear now runs even
    for an empty list, so the method no longer silently skips it.
    """
    dashboard_repo = DashboardRepository()
    dashboard = await dashboard_repo.create(
        db=async_db_session,
        name="test_dashboard_empty_clear",
        description="Dashboard for empty clear_old test",
        template_release_id=THEISS_RELEASE_ID,
    )
    await async_db_session.commit()

    graph_repo = GraphRepository()
    graph = await graph_repo.create(
        db=async_db_session,
        dashboard_id=dashboard.id,
        name="test_graph_empty_clear",
        type=GraphType.TABLE,
        config={},
        dimensions=[],
        metrics=[],
    )
    await async_db_session.commit()

    async_db_session.add(
        AggregatedData(
            dashboard_id=dashboard.id,
            graph_id=graph.id,
            dims={"category": "A"},
            metrics={"sales": 100},
        )
    )
    await async_db_session.commit()

    # Sanity: the previous row exists before the empty overwrite.
    result = await async_db_session.execute(
        select(AggregatedData).where(AggregatedData.dashboard_id == dashboard.id)
    )
    assert len(result.scalars().all()) == 1

    saved = await manager.save_aggregates(
        dashboard_id=dashboard.id,
        aggregates=[],
        clear_old=True,
    )

    assert saved == 0

    # The clear ran: no previous rows survive an empty overwrite call.
    result = await async_db_session.execute(
        select(AggregatedData).where(AggregatedData.dashboard_id == dashboard.id)
    )
    assert len(result.scalars().all()) == 0


@pytest.mark.asyncio
async def test_save_aggregates_empty_without_clear_old_keeps_rows(
    manager: StorageManager, async_db_session: AsyncSession
):
    """An empty list under clear_old=False keeps the previous rows."""
    dashboard_repo = DashboardRepository()
    dashboard = await dashboard_repo.create(
        db=async_db_session,
        name="test_dashboard_empty_append",
        description="Dashboard for empty append test",
        template_release_id=THEISS_RELEASE_ID,
    )
    await async_db_session.commit()

    graph_repo = GraphRepository()
    graph = await graph_repo.create(
        db=async_db_session,
        dashboard_id=dashboard.id,
        name="test_graph_empty_append",
        type=GraphType.TABLE,
        config={},
        dimensions=[],
        metrics=[],
    )
    await async_db_session.commit()

    async_db_session.add(
        AggregatedData(
            dashboard_id=dashboard.id,
            graph_id=graph.id,
            dims={"category": "A"},
            metrics={"sales": 100},
        )
    )
    await async_db_session.commit()

    saved = await manager.save_aggregates(
        dashboard_id=dashboard.id,
        aggregates=[],
        clear_old=False,
    )

    assert saved == 0

    result = await async_db_session.execute(
        select(AggregatedData).where(AggregatedData.dashboard_id == dashboard.id)
    )
    assert len(result.scalars().all()) == 1


@pytest.mark.asyncio
async def test_overwrite_inserts_and_never_merges_a_same_key_row(
    manager: StorageManager, async_db_session: AsyncSession
):
    """clear_old=True is exact replacement; a same-key row keeps no old value."""
    dashboard = await DashboardRepository().create(
        db=async_db_session,
        name=f"overwrite_{uuid4().hex[:12]}",
        description="OVERWRITE replacement",
        template_release_id=THEISS_RELEASE_ID,
    )
    await async_db_session.commit()
    graph = await GraphRepository().create(
        db=async_db_session,
        dashboard_id=dashboard.id,
        name=f"overwrite_graph_{uuid4().hex[:8]}",
        type=GraphType.TABLE,
        config={},
        dimensions=["region"],
        metrics=["revenue_sum"],
    )
    await async_db_session.commit()
    # A pre-existing row under the key the overwrite will write.
    await manager.save_aggregates(
        dashboard_id=dashboard.id,
        aggregates=[
            {
                "graph_id": graph.id,
                "dims": {"region": "A"},
                "metrics": {"revenue_sum": 100},
            }
        ],
        clear_old=False,
    )
    # OVERWRITE the dashboard: delete-all, then insert this same-key row.
    await manager.save_aggregates(
        dashboard_id=dashboard.id,
        aggregates=[
            {
                "graph_id": graph.id,
                "dims": {"region": "A"},
                "metrics": {"revenue_sum": 5},
            }
        ],
        clear_old=True,
    )
    rows = (
        (
            await async_db_session.execute(
                select(AggregatedData).where(
                    AggregatedData.dashboard_id == dashboard.id
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(rows) == 1
    assert rows[0].metrics == {"revenue_sum": 5}  # replaced, not 105
    # The additive policy is unreachable through the overwrite path.
    with pytest.raises(ValueError, match="OVERWRITE"):
        await manager.save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=[
                {
                    "graph_id": graph.id,
                    "dims": {"region": "A"},
                    "metrics": {"revenue_sum": 7},
                }
            ],
            clear_old=True,
            merge=AggregateMergePolicy.ADDITIVE,
        )


@pytest.mark.asyncio
async def test_managed_publication_adds_while_legacy_upload_replaces(
    manager: StorageManager, async_db_session: AsyncSession
):
    """One write path, two policies: each caller selects its own.

    The managed publication path calls ``save_aggregates`` with
    ``merge=AggregateMergePolicy.ADDITIVE`` (``store_prepared`` in
    ``workers/ingestion_batch_worker.py``), so an existing key's additive
    primitives combine. The legacy upload path calls ``save_aggregates`` with
    the default ``REPLACE`` (``workers/data_worker.py``), so an existing key's
    finished value is overwritten. This test fails if either policy is applied
    to the other path: the managed row would stop summing, or the legacy row
    would start summing.
    """
    dashboard = await DashboardRepository().create(
        db=async_db_session,
        name=f"merge_contract_{uuid4().hex[:12]}",
        description="Managed additive versus legacy replace",
        template_release_id=THEISS_RELEASE_ID,
    )
    await async_db_session.commit()
    managed_graph = await GraphRepository().create(
        db=async_db_session,
        dashboard_id=dashboard.id,
        name=f"managed_graph_{uuid4().hex[:8]}",
        type=GraphType.TABLE,
        config={},
        dimensions=["region"],
        metrics=["RtgPerSum", "StandRtgPerSum"],
    )
    legacy_graph = await GraphRepository().create(
        db=async_db_session,
        dashboard_id=dashboard.id,
        name=f"legacy_graph_{uuid4().hex[:8]}",
        type=GraphType.TABLE,
        config={},
        dimensions=["region"],
        metrics=["sales_mean"],
    )
    await async_db_session.commit()

    # Managed publication: two APPENDs of the same key add their primitives.
    for value, observed in ((5.0, 1), (7.0, 2)):
        await manager.save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=[
                {
                    "graph_id": managed_graph.id,
                    "dims": {"region": "A"},
                    "metrics": _managed_metrics(
                        {"RtgPerSum": value, "StandRtgPerSum": value},
                        observed={"RtgPerSum": observed, "StandRtgPerSum": observed},
                        eligible=observed,
                    ),
                }
            ],
            clear_old=False,
            merge=AggregateMergePolicy.ADDITIVE,
        )

    # Legacy upload: two APPENDs of the same key replace the finished value.
    for value in (5.0, 7.0):
        await manager.save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=[
                {
                    "graph_id": legacy_graph.id,
                    "dims": {"region": "A"},
                    "metrics": {"sales_mean": value},
                }
            ],
            clear_old=False,
        )

    managed_row = await async_db_session.scalar(
        select(AggregatedData).where(
            AggregatedData.dashboard_id == dashboard.id,
            AggregatedData.graph_id == managed_graph.id,
        )
    )
    legacy_row = await async_db_session.scalar(
        select(AggregatedData).where(
            AggregatedData.dashboard_id == dashboard.id,
            AggregatedData.graph_id == legacy_graph.id,
        )
    )
    assert managed_row is not None and legacy_row is not None
    # Managed APPEND added the primitives (5 + 7, observations 1 + 2).
    assert managed_row.metrics["RtgPerSum"] == 12.0
    assert managed_row.metrics[COVERAGE_KEY]["measures"]["RtgPerSum"]["observed"] == 3
    # Legacy APPEND replaced the finished value (7, not 12).
    assert legacy_row.metrics == {"sales_mean": 7.0}


@pytest.mark.asyncio
async def test_additive_write_skips_the_probe_only_for_an_empty_at_start_graph(
    manager: StorageManager, async_db_session: AsyncSession, monkeypatch
):
    """The probe skip is gated on the publication's proof, never on live emptiness.

    ``graphs_empty_at_start`` is the managed publication's per-graph fact, not a
    "look empty now" check, so the manager must honour it exactly: a graph in the
    set keeps its incoming document without a probe, and a graph absent from it --
    one that holds a stored row -- still probes and still merges additively. This
    is the storage-layer half of the negative control that stops the gate from
    silently disabling merging.
    """
    dashboard = await DashboardRepository().create(
        db=async_db_session,
        name=f"probe_skip_{uuid4().hex[:12]}",
        description="gate skips only an empty-at-start graph",
        template_release_id=THEISS_RELEASE_ID,
    )
    graph = await GraphRepository().create(
        db=async_db_session,
        dashboard_id=dashboard.id,
        name=f"probe_skip_graph_{uuid4().hex[:8]}",
        type=GraphType.TABLE,
        config={},
        dimensions=["region"],
        metrics=list(MEASURES),
    )
    control_graph = await GraphRepository().create(
        db=async_db_session,
        dashboard_id=dashboard.id,
        name=f"probe_control_graph_{uuid4().hex[:8]}",
        type=GraphType.TABLE,
        config={},
        dimensions=["region"],
        metrics=list(MEASURES),
    )
    await async_db_session.commit()

    probes: list[list] = []
    original = StorageManager._existing_metrics_by_key

    async def spy(self, dashboard_id, aggregates):
        probes.append([item["graph_id"] for item in aggregates])
        return await original(self, dashboard_id, aggregates)

    monkeypatch.setattr(StorageManager, "_existing_metrics_by_key", spy)

    first = _managed_metrics(
        {"RtgPerSum": 5.0, "StandRtgPerSum": 5.0},
        observed={"RtgPerSum": 1, "StandRtgPerSum": 1},
        eligible=1,
    )
    # Proven empty at publication start: the probe is skipped and the incoming
    # row is stored exactly as incoming.
    await manager.save_aggregates(
        dashboard_id=dashboard.id,
        aggregates=[{"graph_id": graph.id, "dims": {"region": "A"}, "metrics": first}],
        clear_old=False,
        merge=AggregateMergePolicy.ADDITIVE,
        graphs_empty_at_start={graph.id},
    )
    assert probes == []
    stored = await async_db_session.scalar(
        select(AggregatedData).where(
            AggregatedData.dashboard_id == dashboard.id,
            AggregatedData.graph_id == graph.id,
        )
    )
    assert stored is not None
    assert stored.metrics["RtgPerSum"] == 5.0

    # Equivalence proof: the same incoming document written to another fresh
    # graph *with* the probe enabled stores a byte-identical document, so the
    # skip is exactly the "probe finds nothing" case, not a different write.
    await manager.save_aggregates(
        dashboard_id=dashboard.id,
        aggregates=[
            {"graph_id": control_graph.id, "dims": {"region": "A"}, "metrics": first}
        ],
        clear_old=False,
        merge=AggregateMergePolicy.ADDITIVE,
    )
    control = await async_db_session.scalar(
        select(AggregatedData).where(
            AggregatedData.dashboard_id == dashboard.id,
            AggregatedData.graph_id == control_graph.id,
        )
    )
    assert control is not None
    assert control.metrics == stored.metrics
    assert probes == [[control_graph.id]]

    # The graph is not in the set now because it holds a row: the probe runs and
    # the contribution adds to the stored value instead of replacing it.
    second = _managed_metrics(
        {"RtgPerSum": 7.0, "StandRtgPerSum": 7.0},
        observed={"RtgPerSum": 2, "StandRtgPerSum": 2},
        eligible=2,
    )
    await manager.save_aggregates(
        dashboard_id=dashboard.id,
        aggregates=[{"graph_id": graph.id, "dims": {"region": "A"}, "metrics": second}],
        clear_old=False,
        merge=AggregateMergePolicy.ADDITIVE,
    )
    assert probes == [[control_graph.id], [graph.id]]
    await async_db_session.refresh(stored)
    assert stored.metrics["RtgPerSum"] == 12.0
    assert stored.metrics[COVERAGE_KEY]["measures"]["RtgPerSum"]["observed"] == 3


@pytest.mark.asyncio
async def test_additive_write_skips_the_key_render_when_no_stored_rows_were_read(
    manager: StorageManager, async_db_session: AsyncSession, monkeypatch
):
    """An empty stored-row map costs no per-row identity render.

    The key is rendered only to look a row up in the map read for this chunk.
    When nothing was read there is nothing to look up: a graph whose probe was
    skipped and a graph whose probe ran and matched nothing both hold no stored
    row, so every incoming document is already its merged value and must be
    stored unchanged without a key being rendered. Both cases are asserted in
    one test so it fails if the guard is keyed on the probe skip instead of on
    the read result itself.
    """
    dashboard = await DashboardRepository().create(
        db=async_db_session,
        name=f"key_guard_{uuid4().hex[:12]}",
        description="no stored rows means no identity render",
        template_release_id=THEISS_RELEASE_ID,
    )
    await async_db_session.commit()
    skipped_graph = await GraphRepository().create(
        db=async_db_session,
        dashboard_id=dashboard.id,
        name=f"key_guard_skipped_{uuid4().hex[:8]}",
        type=GraphType.TABLE,
        config={},
        dimensions=["region"],
        metrics=list(MEASURES),
    )
    probed_graph = await GraphRepository().create(
        db=async_db_session,
        dashboard_id=dashboard.id,
        name=f"key_guard_probed_{uuid4().hex[:8]}",
        type=GraphType.TABLE,
        config={},
        dimensions=["region"],
        metrics=list(MEASURES),
    )
    await async_db_session.commit()

    renders: list[dict] = []
    original_key = StorageManager._aggregate_key

    def counting_key(aggregate, *args, **kwargs):
        renders.append(aggregate)
        return original_key(aggregate, *args, **kwargs)

    monkeypatch.setattr(StorageManager, "_aggregate_key", staticmethod(counting_key))

    probes: list[list] = []
    original_probe = StorageManager._existing_metrics_by_key

    async def spy_probe(self, dashboard_id, aggregates):
        probes.append([item["graph_id"] for item in aggregates])
        return await original_probe(self, dashboard_id, aggregates)

    monkeypatch.setattr(StorageManager, "_existing_metrics_by_key", spy_probe)

    metrics = _managed_metrics(
        {"RtgPerSum": 5.0, "StandRtgPerSum": 5.0},
        observed={"RtgPerSum": 1, "StandRtgPerSum": 1},
        eligible=1,
    )
    # The publication proved the graph empty at start: the probe is skipped.
    await manager.save_aggregates(
        dashboard_id=dashboard.id,
        aggregates=[
            {"graph_id": skipped_graph.id, "dims": {"region": "A"}, "metrics": metrics}
        ],
        clear_old=False,
        merge=AggregateMergePolicy.ADDITIVE,
        graphs_empty_at_start={skipped_graph.id},
    )
    # The probe runs and matches nothing: the graph was empty at start but the
    # publication did not prove it, which is the second empty-map case.
    await manager.save_aggregates(
        dashboard_id=dashboard.id,
        aggregates=[
            {"graph_id": probed_graph.id, "dims": {"region": "A"}, "metrics": metrics}
        ],
        clear_old=False,
        merge=AggregateMergePolicy.ADDITIVE,
    )

    assert probes == [[probed_graph.id]]
    # No key rendered in either case: the incoming document is the merged value.
    assert renders == []
    for graph_id in (skipped_graph.id, probed_graph.id):
        stored = await async_db_session.scalar(
            select(AggregatedData).where(
                AggregatedData.dashboard_id == dashboard.id,
                AggregatedData.graph_id == graph_id,
            )
        )
        assert stored is not None
        assert stored.metrics == metrics


@pytest.mark.asyncio
async def test_additive_write_renders_the_key_and_merges_on_a_populated_graph(
    manager: StorageManager, async_db_session: AsyncSession, monkeypatch
):
    """The negative control: a populated graph still renders the key and merges.

    This is the proof that the empty-map guard cannot silently disable merging.
    Once a stored row exists the read result is non-empty, so every incoming row
    must pay the identity render and its additive contribution must combine with
    the stored value instead of replacing it.
    """
    dashboard = await DashboardRepository().create(
        db=async_db_session,
        name=f"key_guard_control_{uuid4().hex[:12]}",
        description="populated graph renders and merges",
        template_release_id=THEISS_RELEASE_ID,
    )
    await async_db_session.commit()
    graph = await GraphRepository().create(
        db=async_db_session,
        dashboard_id=dashboard.id,
        name=f"key_guard_control_graph_{uuid4().hex[:8]}",
        type=GraphType.TABLE,
        config={},
        dimensions=["region"],
        metrics=list(MEASURES),
    )
    await async_db_session.commit()

    first = _managed_metrics(
        {"RtgPerSum": 5.0, "StandRtgPerSum": 5.0},
        observed={"RtgPerSum": 1, "StandRtgPerSum": 1},
        eligible=1,
    )
    await manager.save_aggregates(
        dashboard_id=dashboard.id,
        aggregates=[{"graph_id": graph.id, "dims": {"region": "A"}, "metrics": first}],
        clear_old=False,
        merge=AggregateMergePolicy.ADDITIVE,
    )

    renders: list[dict] = []
    original_key = StorageManager._aggregate_key

    def counting_key(aggregate, *args, **kwargs):
        renders.append(aggregate)
        return original_key(aggregate, *args, **kwargs)

    monkeypatch.setattr(StorageManager, "_aggregate_key", staticmethod(counting_key))

    second = _managed_metrics(
        {"RtgPerSum": 7.0, "StandRtgPerSum": 7.0},
        observed={"RtgPerSum": 2, "StandRtgPerSum": 2},
        eligible=2,
    )
    await manager.save_aggregates(
        dashboard_id=dashboard.id,
        aggregates=[{"graph_id": graph.id, "dims": {"region": "A"}, "metrics": second}],
        clear_old=False,
        merge=AggregateMergePolicy.ADDITIVE,
    )

    # The key was rendered for the one incoming row, so the guard did not take
    # the empty-map path on a populated graph.
    assert len(renders) == 1
    stored = await async_db_session.scalar(
        select(AggregatedData).where(
            AggregatedData.dashboard_id == dashboard.id,
            AggregatedData.graph_id == graph.id,
        )
    )
    assert stored is not None
    assert stored.metrics["RtgPerSum"] == 12.0
    assert stored.metrics[COVERAGE_KEY]["measures"]["RtgPerSum"]["observed"] == 3


def _coverage_document(**overrides: object) -> dict[str, object]:
    """A two-measure coverage document, with one field overridden."""
    base: dict[str, object] = {
        "eligible_facts": 2,
        "measures": {
            "RtgPerSum": {"observed": 1},
            "StandRtgPerSum": {"observed": 1},
        },
        "pairs": {
            PAIR_KEY: {"joint_observed": 1, "raw_sum": 10.0, "standard_sum": 4.0}
        },
    }
    return base | overrides


MALFORMED_METRICS: list[tuple[str, dict[str, object], type[Exception], str]] = [
    (
        "value with zero observations",
        {
            "RtgPerSum": 1.0,
            "StandRtgPerSum": 1.0,
            COVERAGE_KEY: _coverage_document(
                measures={
                    "RtgPerSum": {"observed": 0},
                    "StandRtgPerSum": {"observed": 1},
                },
                pairs={},
            ),
        },
        ValueError,
        "carries a value with zero observations",
    ),
    (
        "observations without a value",
        {
            "RtgPerSum": None,
            "StandRtgPerSum": 1.0,
            COVERAGE_KEY: _coverage_document(
                eligible_facts=1,
                measures={
                    "RtgPerSum": {"observed": 1},
                    "StandRtgPerSum": {"observed": 1},
                },
                pairs={},
            ),
        },
        ValueError,
        "carries observations but no value",
    ),
    (
        "observed count over the population",
        {
            "RtgPerSum": 2.0,
            "StandRtgPerSum": 1.0,
            COVERAGE_KEY: _coverage_document(
                eligible_facts=1,
                measures={
                    "RtgPerSum": {"observed": 2},
                    "StandRtgPerSum": {"observed": 1},
                },
                pairs={},
            ),
        },
        ValidationError,
        "Observed count exceeds eligible facts",
    ),
    (
        "joint count over its marginal",
        {
            "RtgPerSum": 1.0,
            "StandRtgPerSum": 0.0,
            COVERAGE_KEY: _coverage_document(
                eligible_facts=None,
                measures={
                    "RtgPerSum": {"observed": 1},
                    "StandRtgPerSum": {"observed": 0},
                },
                pairs={
                    PAIR_KEY: {
                        "joint_observed": 1,
                        "raw_sum": 10.0,
                        "standard_sum": 4.0,
                    }
                },
            ),
        },
        ValidationError,
        "A joint pair count exceeds its measure observation count",
    ),
]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("metrics", "error", "message"),
    [(case[1], case[2], case[3]) for case in MALFORMED_METRICS],
    ids=[case[0] for case in MALFORMED_METRICS],
)
async def test_additive_validation_refuses_malformed_rows_before_the_guard(
    manager: StorageManager,
    async_db_session: AsyncSession,
    metrics: dict[str, object],
    error: type[Exception],
    message: str,
):
    """The value/count arms run before the empty-map guard, on a fresh graph.

    The guard removes the identity render, not the validation: it sits after the
    per-row ``validate_additive_metrics`` loop, so a malformed row is refused on
    the very path where no stored row was read -- the case where an early return
    would otherwise accept it. The rule sentences are unchanged, and the
    population arms reach the store through ``AggregateCoverage.model_validate``,
    so they raise ``ValidationError`` (a ``ValueError``) whose message carries the
    sentence. The complete six-arm coverage lives in
    ``tests/test_additive_coverage_contract.py``.
    """
    dashboard = await DashboardRepository().create(
        db=async_db_session,
        name=f"key_guard_refusal_{uuid4().hex[:12]}",
        description="value/count arms before the guard",
        template_release_id=THEISS_RELEASE_ID,
    )
    await async_db_session.commit()
    graph = await GraphRepository().create(
        db=async_db_session,
        dashboard_id=dashboard.id,
        name=f"key_guard_refusal_graph_{uuid4().hex[:8]}",
        type=GraphType.TABLE,
        config={},
        dimensions=["region"],
        metrics=list(MEASURES),
    )
    await async_db_session.commit()

    with pytest.raises(error, match=message):
        await manager.save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=[
                {"graph_id": graph.id, "dims": {"region": "A"}, "metrics": metrics}
            ],
            clear_old=False,
            merge=AggregateMergePolicy.ADDITIVE,
            graphs_empty_at_start={graph.id},
        )

    assert (
        await async_db_session.scalar(
            select(AggregatedData).where(
                AggregatedData.dashboard_id == dashboard.id,
                AggregatedData.graph_id == graph.id,
            )
        )
    ) is None


async def _create_additive_case(
    async_db_session: AsyncSession, name: str
) -> tuple[object, object]:
    """Create one dashboard and one managed-merge graph for a dedup test."""
    dashboard = await DashboardRepository().create(
        db=async_db_session,
        name=f"{name}_{uuid4().hex[:12]}",
        description="task 524 additive chunk dedup",
        template_release_id=THEISS_RELEASE_ID,
    )
    await async_db_session.commit()
    graph = await GraphRepository().create(
        db=async_db_session,
        dashboard_id=dashboard.id,
        name=f"{name}_graph_{uuid4().hex[:8]}",
        type=GraphType.TABLE,
        config={},
        dimensions=["region"],
        metrics=list(MEASURES),
    )
    await async_db_session.commit()
    return dashboard, graph


def _count_model_validates(monkeypatch: pytest.MonkeyPatch) -> list[object]:
    """Record every ``AggregateCoverage.model_validate`` call through the model."""
    calls: list[object] = []
    original = AggregateCoverage.model_validate

    def spy(cls, value, *args, **kwargs):
        calls.append(value)
        return original.__func__(cls, value, *args, **kwargs)

    monkeypatch.setattr(AggregateCoverage, "model_validate", classmethod(spy))
    return calls


def _count_coverage_of(monkeypatch: pytest.MonkeyPatch) -> list[object]:
    """Record every ``coverage_of`` call made by the contract module."""
    calls: list[object] = []
    original = contract.coverage_of

    def spy(metrics):
        calls.append(metrics)
        return original(metrics)

    monkeypatch.setattr(contract, "coverage_of", spy)
    return calls


def _count_validate_calls(monkeypatch: pytest.MonkeyPatch) -> list[object]:
    """Record ``validate_additive_metrics`` calls on both import sites."""
    calls: list[object] = []
    original = manager_module.validate_additive_metrics

    def spy(metrics):
        calls.append(metrics)
        return original(metrics)

    monkeypatch.setattr(contract, "validate_additive_metrics", spy)
    monkeypatch.setattr(manager_module, "validate_additive_metrics", spy)
    return calls


def _count_dim_renders(monkeypatch: pytest.MonkeyPatch) -> list[object]:
    """Record every ``_canonicalize_dims`` call in the storage manager."""
    calls: list[object] = []
    original = manager_module._canonicalize_dims

    def spy(data):
        calls.append(data)
        return original(data)

    monkeypatch.setattr(manager_module, "_canonicalize_dims", spy)
    return calls


@pytest.mark.asyncio
async def test_additive_chunk_parses_coverage_and_renders_dims_once_per_row(
    manager: StorageManager, async_db_session: AsyncSession, monkeypatch
):
    """A matched merge parses coverage once per side and renders dims once per row.

    The counts also prove the guard did not disable merging: matched keys
    combine additively, an unmatched new key (here an observed-zero /
    unobserved row) stores its incoming document verbatim, and every row's key
    is still rendered once for the lookup.
    """
    dashboard, graph = await _create_additive_case(async_db_session, "dedup_populated")
    seed = [
        {
            "graph_id": graph.id,
            "dims": {"region": region},
            "metrics": _additive_metrics(5.0),
        }
        for region in ("A", "B")
    ]
    await manager.save_aggregates(
        dashboard_id=dashboard.id,
        aggregates=seed,
        clear_old=False,
        merge=AggregateMergePolicy.ADDITIVE,
        graphs_empty_at_start={graph.id},
    )

    zero_null = _managed_metrics(
        {"RtgPerSum": 0.0, "StandRtgPerSum": None},
        observed={"RtgPerSum": 1, "StandRtgPerSum": 0},
        eligible=1,
        joint=0,
    )
    incoming = [
        {
            "graph_id": graph.id,
            "dims": {"region": "A"},
            "metrics": _additive_metrics(7.0),
        },
        {
            "graph_id": graph.id,
            "dims": {"region": "B"},
            "metrics": _additive_metrics(7.0),
        },
        {
            "graph_id": graph.id,
            "dims": {"region": "C"},
            "metrics": zero_null,
        },
        {
            "graph_id": graph.id,
            "dims": {"region": "D"},
            "metrics": _additive_metrics(7.0),
        },
    ]

    parse_calls = _count_model_validates(monkeypatch)
    coverage_calls = _count_coverage_of(monkeypatch)
    validate_calls = _count_validate_calls(monkeypatch)
    render_calls = _count_dim_renders(monkeypatch)
    key_calls: list[tuple] = []
    original_key = StorageManager._aggregate_key

    def counting_key(*args, **kwargs):
        key_calls.append(args)
        return original_key(*args, **kwargs)

    monkeypatch.setattr(StorageManager, "_aggregate_key", staticmethod(counting_key))
    merged_results: list[object] = []
    original_merge_chunk = StorageManager._merge_additive_chunk

    async def capture_merge_chunk(self, dashboard_id, chunk, **kwargs):
        result = await original_merge_chunk(self, dashboard_id, chunk, **kwargs)
        merged_results.append(result)
        return result

    monkeypatch.setattr(StorageManager, "_merge_additive_chunk", capture_merge_chunk)

    processed = await manager.save_aggregates(
        dashboard_id=dashboard.id,
        aggregates=incoming,
        clear_old=False,
        merge=AggregateMergePolicy.ADDITIVE,
    )
    assert processed == 4
    assert len(parse_calls) == 6
    assert len(coverage_calls) == 6
    assert len(validate_calls) == 6
    assert len(render_calls) == 10
    assert len(key_calls) == 4
    assert len(merged_results) == 1
    rows, canonical_dims = merged_results[0]
    input_ids = {id(item) for item in incoming}
    assert sum(1 for row in rows if id(row) not in input_ids) == 2
    assert len(canonical_dims) == 4

    result = await async_db_session.execute(
        select(AggregatedData).where(
            AggregatedData.dashboard_id == dashboard.id,
            AggregatedData.graph_id == graph.id,
        )
    )
    stored = {row.dims["region"]: row.metrics for row in result.scalars().all()}
    assert set(stored) == {"A", "B", "C", "D"}
    assert stored["A"] == merge_additive_metrics(
        seed[0]["metrics"], incoming[0]["metrics"]
    )
    assert stored["B"] == merge_additive_metrics(
        seed[1]["metrics"], incoming[1]["metrics"]
    )
    assert stored["A"]["RtgPerSum"] == 12.0
    assert stored["A"][COVERAGE_KEY]["measures"]["RtgPerSum"]["observed"] == 2
    assert stored["C"] == zero_null
    assert stored["C"]["RtgPerSum"] == 0.0
    assert stored["C"]["StandRtgPerSum"] is None
    assert stored["C"][COVERAGE_KEY]["measures"]["RtgPerSum"]["observed"] == 1
    assert stored["D"] == incoming[3]["metrics"]


@pytest.mark.asyncio
async def test_additive_chunk_reuses_canonical_dims_and_keeps_unmatched_rows_uncopied(
    manager: StorageManager, async_db_session: AsyncSession
):
    """Canonical dims match the stored key and are returned for the document.

    A matched row still gets its own outer dict (the stored metrics combine
    into it without mutating the incoming row); an unmatched new row is
    returned as the caller's own object, so the documented non-mutation
    contract now covers that path as well.
    """
    dashboard, graph = await _create_additive_case(async_db_session, "dedup_chunk")
    seed = [
        {
            "graph_id": graph.id,
            "dims": {"region": "1"},
            "metrics": _additive_metrics(5.0),
        },
        {
            "graph_id": graph.id,
            "dims": {"region": "B"},
            "metrics": _additive_metrics(5.0),
        },
    ]
    await manager.save_aggregates(
        dashboard_id=dashboard.id,
        aggregates=seed,
        clear_old=False,
        merge=AggregateMergePolicy.ADDITIVE,
        graphs_empty_at_start={graph.id},
    )

    chunk = [
        {
            "graph_id": graph.id,
            "dims": {"region": 1},
            "metrics": _additive_metrics(7.0),
        },
        {
            "graph_id": graph.id,
            "dims": {"region": "B"},
            "metrics": _additive_metrics(7.0),
        },
        {
            "graph_id": graph.id,
            "dims": {"region": 2},
            "metrics": _additive_metrics(7.0),
        },
        {
            "graph_id": graph.id,
            "dims": {"region": "D"},
            "metrics": _additive_metrics(7.0),
        },
    ]
    rows, canonical_dims = await manager._merge_additive_chunk(dashboard.id, chunk)
    assert len(rows) == 4
    assert canonical_dims == [
        {"region": "1"},
        {"region": "B"},
        {"region": "2"},
        {"region": "D"},
    ]
    assert rows[0] is not chunk[0]
    assert rows[1] is not chunk[1]
    assert rows[2] is chunk[2]
    assert rows[3] is chunk[3]
    assert rows[0]["metrics"] == merge_additive_metrics(
        seed[0]["metrics"], _additive_metrics(7.0)
    )
    assert rows[1]["metrics"] == merge_additive_metrics(
        seed[1]["metrics"], _additive_metrics(7.0)
    )
    assert rows[2]["metrics"] == _additive_metrics(7.0)
    assert rows[3]["metrics"] == _additive_metrics(7.0)
    assert chunk[0]["metrics"] == _additive_metrics(7.0)
    assert chunk[0]["dims"] == {"region": 1}


@pytest.mark.asyncio
async def test_additive_probed_empty_chunk_reuses_its_probe_dims(
    manager: StorageManager, async_db_session: AsyncSession, monkeypatch
):
    """A probed-empty chunk parses coverage once and renders dims once per row.

    The probe rendered the row's canonical dims for its input document, so the
    document build reuses that rendering instead of canonicalising the row a
    second time. The stored row still holds the incoming document verbatim.
    """
    dashboard, graph = await _create_additive_case(async_db_session, "dedup_empty")
    parse_calls = _count_model_validates(monkeypatch)
    coverage_calls = _count_coverage_of(monkeypatch)
    render_calls = _count_dim_renders(monkeypatch)
    probes: list[list] = []
    original_probe = StorageManager._existing_metrics_by_key

    async def spy_probe(self, dashboard_id, aggregates):
        probes.append([item["graph_id"] for item in aggregates])
        return await original_probe(self, dashboard_id, aggregates)

    monkeypatch.setattr(StorageManager, "_existing_metrics_by_key", spy_probe)
    incoming = _additive_metrics(5.0)

    processed = await manager.save_aggregates(
        dashboard_id=dashboard.id,
        aggregates=[
            {"graph_id": graph.id, "dims": {"region": "A"}, "metrics": incoming}
        ],
        clear_old=False,
        merge=AggregateMergePolicy.ADDITIVE,
    )
    assert processed == 1
    assert probes == [[graph.id]]
    assert len(parse_calls) == 1
    assert len(coverage_calls) == 1
    assert len(render_calls) == 2
    stored = await async_db_session.scalar(
        select(AggregatedData).where(
            AggregatedData.dashboard_id == dashboard.id,
            AggregatedData.graph_id == graph.id,
        )
    )
    assert stored is not None
    assert stored.metrics == incoming


@pytest.mark.asyncio
async def test_additive_empty_at_start_chunk_still_validates_each_row(
    manager: StorageManager, async_db_session: AsyncSession, monkeypatch
):
    """The probe skip never skips the per-row incoming validation.

    Counts prove each incoming row is validated (and its coverage parsed) once
    on the skip path, while no key is rendered and no stored row is copied.
    """
    dashboard, graph = await _create_additive_case(async_db_session, "dedup_fresh")
    parse_calls = _count_model_validates(monkeypatch)
    validate_calls = _count_validate_calls(monkeypatch)
    key_calls: list[tuple] = []
    original_key = StorageManager._aggregate_key

    def counting_key(*args, **kwargs):
        key_calls.append(args)
        return original_key(*args, **kwargs)

    monkeypatch.setattr(StorageManager, "_aggregate_key", staticmethod(counting_key))
    probes: list[list] = []
    original_probe = StorageManager._existing_metrics_by_key

    async def spy_probe(self, dashboard_id, aggregates):
        probes.append([item["graph_id"] for item in aggregates])
        return await original_probe(self, dashboard_id, aggregates)

    monkeypatch.setattr(StorageManager, "_existing_metrics_by_key", spy_probe)
    rows = [
        {
            "graph_id": graph.id,
            "dims": {"region": region},
            "metrics": _additive_metrics(5.0),
        }
        for region in ("A", "B", "C")
    ]
    processed = await manager.save_aggregates(
        dashboard_id=dashboard.id,
        aggregates=rows,
        clear_old=False,
        merge=AggregateMergePolicy.ADDITIVE,
        graphs_empty_at_start={graph.id},
    )
    assert processed == 3
    assert probes == []
    assert key_calls == []
    assert len(parse_calls) == 3
    assert len(validate_calls) == 3


@pytest.mark.asyncio
async def test_additive_chunk_omits_coverage_when_stored_side_is_legacy(
    manager: StorageManager, async_db_session: AsyncSession
):
    """A legacy stored row merged with a managed incoming row omits coverage."""
    dashboard, graph = await _create_additive_case(async_db_session, "dedup_legacy")
    legacy = {"RtgPerSum": 5.0, "StandRtgPerSum": 2.0}
    await manager.save_aggregates(
        dashboard_id=dashboard.id,
        aggregates=[{"graph_id": graph.id, "dims": {"region": "A"}, "metrics": legacy}],
        clear_old=False,
    )
    incoming = _managed_metrics(
        {"RtgPerSum": 7.0, "StandRtgPerSum": 3.0},
        observed={"RtgPerSum": 2, "StandRtgPerSum": 2},
        eligible=2,
        joint=1,
        raw_sum=7.0,
        standard_sum=3.0,
    )
    await manager.save_aggregates(
        dashboard_id=dashboard.id,
        aggregates=[
            {"graph_id": graph.id, "dims": {"region": "A"}, "metrics": incoming}
        ],
        clear_old=False,
        merge=AggregateMergePolicy.ADDITIVE,
    )
    stored = await async_db_session.scalar(
        select(AggregatedData).where(
            AggregatedData.dashboard_id == dashboard.id,
            AggregatedData.graph_id == graph.id,
        )
    )
    assert stored is not None
    assert stored.metrics == {"RtgPerSum": 12.0, "StandRtgPerSum": 5.0}
    assert COVERAGE_KEY not in stored.metrics
    assert stored.metrics == merge_additive_metrics(legacy, incoming)


@pytest.mark.asyncio
async def test_additive_chunk_refuses_measure_key_mismatch_before_write(
    manager: StorageManager, async_db_session: AsyncSession, monkeypatch
):
    """A different measure key set is refused at the merge and the row stays."""
    dashboard, graph = await _create_additive_case(async_db_session, "dedup_keys")
    original = _additive_metrics(5.0)
    await manager.save_aggregates(
        dashboard_id=dashboard.id,
        aggregates=[
            {"graph_id": graph.id, "dims": {"region": "A"}, "metrics": original}
        ],
        clear_old=False,
        merge=AggregateMergePolicy.ADDITIVE,
        graphs_empty_at_start={graph.id},
    )
    probes: list[list] = []
    original_probe = StorageManager._existing_metrics_by_key

    async def spy_probe(self, dashboard_id, aggregates):
        probes.append([item["graph_id"] for item in aggregates])
        return await original_probe(self, dashboard_id, aggregates)

    monkeypatch.setattr(StorageManager, "_existing_metrics_by_key", spy_probe)
    with pytest.raises(ValueError, match="identical measure key sets"):
        await manager.save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=[
                {
                    "graph_id": graph.id,
                    "dims": {"region": "A"},
                    "metrics": {"RtgPerSum": 1.0},
                }
            ],
            clear_old=False,
            merge=AggregateMergePolicy.ADDITIVE,
        )
    assert probes == [[graph.id]]
    stored = await async_db_session.scalar(
        select(AggregatedData).where(
            AggregatedData.dashboard_id == dashboard.id,
            AggregatedData.graph_id == graph.id,
        )
    )
    assert stored is not None
    assert stored.metrics == original


@pytest.mark.asyncio
async def test_additive_chunk_refuses_malformed_incoming_before_probe_or_write(
    manager: StorageManager, async_db_session: AsyncSession, monkeypatch
):
    """Malformed incoming is refused in the pre-loop before probe, document, upsert."""
    dashboard, graph = await _create_additive_case(async_db_session, "dedup_malformed")
    seed_metrics = _additive_metrics(5.0)
    await manager.save_aggregates(
        dashboard_id=dashboard.id,
        aggregates=[
            {"graph_id": graph.id, "dims": {"region": "A"}, "metrics": seed_metrics}
        ],
        clear_old=False,
        merge=AggregateMergePolicy.ADDITIVE,
        graphs_empty_at_start={graph.id},
    )
    probes: list[list] = []
    original_probe = StorageManager._existing_metrics_by_key

    async def spy_probe(self, dashboard_id, aggregates):
        probes.append([item["graph_id"] for item in aggregates])
        return await original_probe(self, dashboard_id, aggregates)

    monkeypatch.setattr(StorageManager, "_existing_metrics_by_key", spy_probe)
    malformed = {
        "RtgPerSum": 1.0,
        "StandRtgPerSum": 1.0,
        COVERAGE_KEY: _coverage_document(
            measures={
                "RtgPerSum": {"observed": 0},
                "StandRtgPerSum": {"observed": 1},
            },
            pairs={},
        ),
    }
    with pytest.raises(ValueError, match="carries a value with zero observations"):
        await manager.save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=[
                {"graph_id": graph.id, "dims": {"region": "A"}, "metrics": malformed}
            ],
            clear_old=False,
            merge=AggregateMergePolicy.ADDITIVE,
        )
    assert probes == []
    stored = await async_db_session.scalar(
        select(AggregatedData).where(
            AggregatedData.dashboard_id == dashboard.id,
            AggregatedData.graph_id == graph.id,
        )
    )
    assert stored is not None
    assert stored.metrics == seed_metrics


@pytest.mark.asyncio
async def test_additive_chunk_keeps_duplicate_keys_for_the_store_to_refuse(
    manager: StorageManager, async_db_session: AsyncSession
):
    """Duplicate keys still reach the UPSERT and are refused there."""
    dashboard, graph = await _create_additive_case(async_db_session, "dedup_dupe")
    dashboard_id = dashboard.id
    graph_id = graph.id
    original = _additive_metrics(5.0)
    await manager.save_aggregates(
        dashboard_id=dashboard_id,
        aggregates=[
            {"graph_id": graph_id, "dims": {"region": "A"}, "metrics": original}
        ],
        clear_old=False,
        merge=AggregateMergePolicy.ADDITIVE,
        graphs_empty_at_start={graph_id},
    )
    await async_db_session.commit()
    duplicate = [
        {
            "graph_id": graph_id,
            "dims": {"region": "A"},
            "metrics": _additive_metrics(7.0),
        },
        {
            "graph_id": graph_id,
            "dims": {"region": "A"},
            "metrics": _additive_metrics(3.0),
        },
    ]
    with pytest.raises(DBAPIError) as excinfo:
        await manager.save_aggregates(
            dashboard_id=dashboard_id,
            aggregates=duplicate,
            clear_old=False,
            merge=AggregateMergePolicy.ADDITIVE,
        )
    assert isinstance(excinfo.value.orig.__cause__, CardinalityViolationError)
    assert "cannot affect row a second time" in str(excinfo.value)
    await async_db_session.rollback()
    stored = await async_db_session.scalar(
        select(AggregatedData).where(
            AggregatedData.dashboard_id == dashboard_id,
            AggregatedData.graph_id == graph_id,
        )
    )
    assert stored is not None
    assert stored.metrics == original


@pytest.mark.asyncio
async def test_clear_graph_data_compat_deprecated(async_db_session: AsyncSession):
    """Test clear_graph_data_compat emits deprecation warning."""
    graph_id = uuid4()

    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        deleted = await StorageManager.clear_graph_data_compat(
            graph_id=graph_id,
            db=async_db_session,
        )

    assert deleted == 0
    assert len(w) == 1
    assert issubclass(w[0].category, DeprecationWarning)
    assert "clear_graph_data_compat" in str(w[0].message)


@pytest.mark.asyncio
async def test_clear_dashboard_data_compat_deprecated(async_db_session: AsyncSession):
    """Test clear_dashboard_data_compat emits deprecation warning."""
    dashboard_id = uuid4()

    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        deleted = await StorageManager.clear_dashboard_data_compat(
            dashboard_id=dashboard_id,
            db=async_db_session,
        )

    assert deleted == 0
    assert len(w) == 1
    assert issubclass(w[0].category, DeprecationWarning)
    assert "clear_dashboard_data_compat" in str(w[0].message)


@pytest.mark.asyncio
async def test_save_aggregated_data_deprecated(async_db_session: AsyncSession):
    """Test save_aggregated_data emits deprecation warning."""
    from mkobi.models.enums import UploadMode

    dashboard_id = uuid4()
    graph_id = uuid4()

    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        await StorageManager.save_aggregated_data(
            dashboard_id=dashboard_id,
            graph_id=graph_id,
            aggregated_results=[],
            mode=UploadMode.OVERWRITE,
            db=async_db_session,
        )

    assert len(w) == 1
    assert issubclass(w[0].category, DeprecationWarning)
    assert "save_aggregated_data" in str(w[0].message)


def _scalar_repr_type(value: object) -> str:
    """Name the Python type of a stored JSON scalar for the round-trip matrix.

    Read back through ``jsonb_typeof`` a JSON string is ``"string"``. Native
    numbers and booleans are not strings, and that difference is exactly what
    the canonicalisation removes.
    """
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, str):
        return "string"
    return type(value).__name__


async def _create_dim_graph(
    async_db_session: AsyncSession, name: str
) -> tuple[object, object]:
    """Create a dashboard + graph pair; the graph is required by the FK."""
    dashboard = await DashboardRepository().create(
        db=async_db_session,
        name=name,
        description="dims canonicalisation",
        template_release_id=THEISS_RELEASE_ID,
    )
    graph = await GraphRepository().create(
        db=async_db_session,
        dashboard_id=dashboard.id,
        name=f"{name}_graph",
        type=GraphType.TABLE,
        config={},
        dimensions=["region"],
        metrics=["revenue"],
    )
    await async_db_session.commit()
    return dashboard, graph


def _build_aggregate(graph_id: object, dims: dict, metrics: dict | None = None) -> dict:
    """Build a hand-built aggregate dict, bypassing the service."""
    return {
        "graph_id": graph_id,
        "dims": dims,
        "metrics": metrics or {"revenue_sum": 1},
    }


async def _read_graph_rows(
    async_db_session: AsyncSession, dashboard_id: object, graph_id: object
) -> list:
    """Read a graph's stored rows through the repository read path."""
    return await AggregatedDataRepository().get_by_graph_id(
        graph_id=graph_id,
        db=async_db_session,
        dashboard_id=dashboard_id,
    )


def _region_measures(rows: list) -> dict[object, float]:
    """Map each stored ``region`` identity to its stored measure."""
    return {row.dims["region"]: row.metrics["revenue_sum"] for row in rows}


class TestDimensionIdentityRenderer:
    """DP-205: the shared renderer that defines a dimension's stored spelling.

    The write path (``_canonicalize_dim_scalar``) and the read path
    (``AggregatedDataRepository._graph_filter_conditions``) both render through
    :func:`mkobi.utils.dimension_identity.render_dimension_scalar`, so this
    table is the contract they share. Equal *finite* numeric identities must
    render identically -- a writer that spells ``1.0`` differently from ``1``
    splits one category into two rows, and a reader that renders a filter
    differently from the writer stops matching a row that exists.
    """

    def test_the_exact_limit_is_two_to_the_fifty_third(self) -> None:
        """The inclusive boundary is pinned, not remembered."""
        assert INTEGER_EXACT_LIMIT == 2**53

    def test_int_and_float_dimension_values_share_one_identity(self) -> None:
        """``1`` and ``1.0`` are one identity: that is the whole defect."""
        assert render_dimension_scalar(1) == "1"
        assert render_dimension_scalar(1.0) == "1"

    def test_zero_and_signed_zero_share_one_identity(self) -> None:
        """``0``, ``0.0`` and ``-0.0`` all render as ``"0"``.

        ``-0.0 == 0.0`` is one numeric value; its ``repr`` is ``'-0.0'``, which
        would be a second identity for the same category.
        """
        assert render_dimension_scalar(0) == "0"
        assert render_dimension_scalar(0.0) == "0"
        assert render_dimension_scalar(-0.0) == "0"

    def test_integral_floats_within_the_limit_render_as_integers(self) -> None:
        """An integral float inside the exact range renders as its integer."""
        for value in (2.0, -3.0, 5.0, 123456789.0):
            assert render_dimension_scalar(value) == str(int(value))
        assert render_dimension_scalar(float(INTEGER_EXACT_LIMIT)) == str(
            INTEGER_EXACT_LIMIT
        )
        assert render_dimension_scalar(-float(INTEGER_EXACT_LIMIT)) == str(
            -INTEGER_EXACT_LIMIT
        )

    def test_precision_boundaries_are_exact_and_diverge_above_the_limit(
        self,
    ) -> None:
        """``2**53``, ``2**53 + 1`` and ``2**53 + 2`` are pinned both ways.

        At the limit an ``int`` and an equal ``float`` are one identity. Above
        it they deliberately diverge: the integer keeps every digit, while the
        float cannot represent the value (``float(2**53 + 1)`` rounds down to
        ``2**53``) and so renders as its shortest ``repr``. Rendering that
        float as an integer would invent a category the source never held.
        """
        at_limit = INTEGER_EXACT_LIMIT
        assert render_dimension_scalar(at_limit) == "9007199254740992"
        assert render_dimension_scalar(float(at_limit)) == "9007199254740992"

        # ``2**53 + 1`` exists as an int only: the float rounds to ``2**53``.
        assert render_dimension_scalar(at_limit + 1) == "9007199254740993"
        assert float(at_limit + 1) == float(at_limit)

        # ``2**53 + 2`` is representable: the int and the float still differ.
        assert render_dimension_scalar(at_limit + 2) == "9007199254740994"
        assert render_dimension_scalar(float(at_limit + 2)) == "9007199254740994.0"
        assert render_dimension_scalar(at_limit + 2) != render_dimension_scalar(
            float(at_limit + 2)
        )

    def test_non_integral_and_wide_values_use_the_shortest_repr(self) -> None:
        """Outside the integer-exact range the float keeps its ``repr``.

        ``repr`` is the shortest spelling that round-trips, so the stored text
        is exactly what a reader can reproduce from the same value.
        """
        assert render_dimension_scalar(2.5) == "2.5"
        assert render_dimension_scalar(-0.25) == "-0.25"
        assert render_dimension_scalar(1e-07) == "1e-07"
        assert render_dimension_scalar(1e22) == "1e+22"

    @pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
    def test_non_finite_floats_are_the_null_identity(self, value: float) -> None:
        """A non-finite number is not a category: it renders as ``None``.

        It must not become the string ``"nan"``, which belongs to a literal
        text dimension of that name.
        """
        assert render_dimension_scalar(value) is None

    def test_booleans_are_independent_from_one_and_zero(self) -> None:
        """A boolean never collides with a ``0``/``1`` dimension.

        ``bool`` is an ``int`` subclass, so the renderer must check it first;
        otherwise ``True`` would render as ``"1"``.
        """
        assert render_dimension_scalar(True) == "True"
        assert render_dimension_scalar(False) == "False"
        assert render_dimension_scalar(True) != render_dimension_scalar(1)
        assert render_dimension_scalar(False) != render_dimension_scalar(0)

    def test_literal_numeric_looking_text_stays_literal(self) -> None:
        """Text is not a number: ``"1.0"`` must not become ``"1"``.

        A text column holding ``"001"`` or ``"1e3"`` is a different category
        from the numbers those spellings could denote, and collapsing them
        would merge two source categories.
        """
        for literal in ("1.0", "001", "1e3", "1", "-2.5", "True", ""):
            assert render_dimension_scalar(literal) == literal

    def test_none_is_the_null_identity(self) -> None:
        """``None`` stays ``None``: a real JSON null, distinct from ``""``."""
        assert render_dimension_scalar(None) is None

    def test_non_numeric_scalars_are_returned_unchanged(self) -> None:
        """The renderer owns numbers only; a date is handed back untouched.

        The write path keeps its own ``isoformat()`` arm for date/datetime and
        its ``str()`` fallback for anything else, so the renderer must not
        coerce those.
        """
        moment = dt.datetime(2024, 1, 1, 12, 30, 0)
        assert render_dimension_scalar(moment) is moment
        assert render_dimension_scalar(dt.date(2024, 1, 1)) == dt.date(2024, 1, 1)


class TestDimsCanonicalisation:
    """DP-003: one category is one row -- the ``dims`` identity canonicalisation.

    Row identity is the unique index ``uq_aggregated_data_dashboard_graph_dims``
    on ``(dashboard_id, graph_id, dims::text)``; every write surface names the
    conflict target ``text("((dims)::text)")``. ``_normalize_json_keys`` sorted
    only the *keys*, leaving the *values* native, so the same five values
    serialised as ``{"region": "1"}`` when the column inferred ``Utf8`` and
    ``{"region": 1}`` when it inferred ``Int64``. Different text, no conflict
    match, a second row for one category, every chart total doubled.

    The rule (ruling ``D-05-E``, refined by ``DP-205``): every scalar dimension
    value is stored as its canonical text spelling, produced by the shared
    renderer :func:`mkobi.utils.dimension_identity.render_dimension_scalar` --
    the same one the read path applies to a filter value, so an equal ``int``
    and ``float`` (``1`` and ``1.0``) is one identity on both sides. It is
    applied at the storage layer -- ``_canonicalize_dims`` -- because the
    conflict target is evaluated by PostgreSQL on the bytes about to be
    inserted, so that is the only placement where the index key and the stored
    value are provably identical for all three write surfaces.

    Stored identities written under an older spelling are not repaired here;
    the legacy inventory and per-dashboard rebuild were cancelled as not
    applicable (task 266, D-05-Q). The overwrite rebuild path itself is
    exercised below.

    ``metrics`` are deliberately NOT canonicalised: numbers there are the data.
    """

    @staticmethod
    async def _make_graph(
        async_db_session: AsyncSession, name: str
    ) -> tuple[object, object]:
        """Create a dashboard + graph pair; the graph is required by the FK."""
        return await _create_dim_graph(async_db_session, name)

    @staticmethod
    def _agg(graph_id: object, dims: dict, metrics: dict | None = None) -> dict:
        """Build a hand-built aggregate dict, bypassing the service."""
        return _build_aggregate(graph_id, dims, metrics)

    async def _stored_dims(
        self, async_db_session: AsyncSession, dashboard_id: object
    ) -> list[dict]:
        """Return ``dims`` for a dashboard in stored id order."""
        result = await async_db_session.execute(
            select(AggregatedData.dims)
            .where(AggregatedData.dashboard_id == dashboard_id)
            .order_by(AggregatedData.id)
        )
        return list(result.scalars().all())

    # --- 1. The reproduction -------------------------------------------------

    async def test_append_same_values_twice_is_one_row(
        self, manager: StorageManager, async_db_session: AsyncSession
    ) -> None:
        """Reproduction (DP-003): APPEND the same five values twice, one row.

        Once ``Utf8`` (``"1"``) and once ``Int64`` (``1``). Before the fix these
        serialise differently and the second append inserts a duplicate instead
        of colliding. After the fix the second append merges the first row.
        """
        dashboard, graph = await self._make_graph(async_db_session, "dims_reproduction")

        for value in ("1", 1):
            await manager.save_aggregates(
                dashboard_id=dashboard.id,
                aggregates=[self._agg(graph.id, {"region": value})],
                clear_old=False,
            )

        stored = await self._stored_dims(async_db_session, dashboard.id)
        assert len(stored) == 1
        assert stored[0] == {"region": "1"}

    # --- 2. Both write paths and the mode switch -----------------------------

    async def test_overwrite_then_append_is_one_row(
        self, manager: StorageManager, async_db_session: AsyncSession
    ) -> None:
        """The mode-switch case a ``_bulk_upsert``-only fix misses.

        Write native-shaped input in OVERWRITE (``_bulk_insert``), then re-write
        the same logical value in APPEND (``_bulk_upsert``). If only the upsert
        path canonicalised, the overwrite would store ``1`` and the append
        ``"1"`` (or vice versa) and produce two rows.
        """
        dashboard, graph = await self._make_graph(async_db_session, "dims_mode_switch")

        await manager.save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=[self._agg(graph.id, {"region": 1})],
            clear_old=True,
        )
        await manager.save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=[self._agg(graph.id, {"region": "1"})],
            clear_old=False,
        )

        stored = await self._stored_dims(async_db_session, dashboard.id)
        assert len(stored) == 1
        assert stored[0] == {"region": "1"}

    # --- 3. Read path unaffected (the frontend range-slider) -----------------

    async def test_int_filter_value_reads_the_stored_row(
        self, manager: StorageManager, async_db_session: AsyncSession
    ) -> None:
        """A stored row is readable by ``get_by_graph_id`` with an int filter.

        The read path renders the filter value through the shared rule and
        compares ``dims[key].astext`` with the result; storing the canonical
        text keeps that comparison true for a native int filter, which is the
        frontend range-slider case.
        """
        dashboard, graph = await self._make_graph(async_db_session, "dims_int_filter")

        await manager.save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=[self._agg(graph.id, {"region": 5})],
            clear_old=True,
        )

        rows = await AggregatedDataRepository().get_by_graph_id(
            graph_id=graph.id,
            db=async_db_session,
            dashboard_id=dashboard.id,
            filters={"region": 5},
        )
        assert len(rows) == 1
        assert rows[0].dims["region"] == "5"

    # --- 4. Boolean, three assertions with different answers -----------------

    async def test_boolean_readable_does_not_collide_with_one_and_merges_with_text(
        self, manager: StorageManager, async_db_session: AsyncSession
    ) -> None:
        """Three different answers on the same axis -- the difference is the point.

        (a) A boolean dim written after the change IS readable via
            ``get_by_graph_id`` (it is not today: jsonb ``true`` renders
            ``true``, not ``str(True)=="True"``).
        (b) A boolean dim does NOT collide with a ``0``/``1`` dim:
            ``"True"`` != ``"1"``, so two rows survive.
        (c) A boolean dim and a text dim whose literal is ``"True"`` now merge
            into one row -- recorded, not rediscovered later as a bug.
        """
        dashboard, graph = await self._make_graph(async_db_session, "dims_boolean")
        repo = AggregatedDataRepository()

        # (c) boolean True and the text "True" are one logical value.
        await manager.save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=[self._agg(graph.id, {"region": True})],
            clear_old=True,
        )
        await manager.save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=[self._agg(graph.id, {"region": "True"})],
            clear_old=False,
        )
        stored = await self._stored_dims(async_db_session, dashboard.id)
        assert len(stored) == 1
        assert stored[0] == {"region": "True"}

        # (a) the boolean row is readable by a boolean filter.
        rows = await repo.get_by_graph_id(
            graph_id=graph.id,
            db=async_db_session,
            dashboard_id=dashboard.id,
            filters={"region": True},
        )
        assert len(rows) == 1
        assert rows[0].dims["region"] == "True"

        # (b) a 1 (int) is a different value and survives as its own row.
        await manager.save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=[self._agg(graph.id, {"region": 1})],
            clear_old=False,
        )
        stored = await self._stored_dims(async_db_session, dashboard.id)
        assert len(stored) == 2
        assert {tuple(sorted(d.items())) for d in stored} == {
            (("region", "1"),),
            (("region", "True"),),
        }

    # --- 5. Float round-trip -------------------------------------------------

    async def test_float_values_are_readable(
        self, manager: StorageManager, async_db_session: AsyncSession
    ) -> None:
        """Every float dim is readable under the renderer's own spelling.

        ``1e-07`` and ``1e+22`` fail without a stored string: a ``Float64`` dim
        renders through ``numeric`` as ``0.0000001`` / an expanded ``1e+22``,
        which is not the spelling a reader can reproduce from the value.
        Storing the rendered string fixes it because ``->>`` on a JSON string
        returns the string unchanged.

        The integral floats are the DP-205 extension: ``5.0`` stores as ``"5"``
        -- the identity an ``Int64`` holding ``5`` produces -- so a later append
        of the integer merges instead of adding a row, and the integer filter
        reads it back. The expected spelling is derived from the shared
        renderer, so this table and the read path cannot drift apart.
        """
        dashboard, graph = await self._make_graph(async_db_session, "dims_float")
        repo = AggregatedDataRepository()
        values = (1e-07, 1e22, 5.0, -3.0)

        await manager.save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=[self._agg(graph.id, {"region": value}) for value in values],
            clear_old=True,
        )

        stored = await self._stored_dims(async_db_session, dashboard.id)
        assert {d["region"] for d in stored} == {
            render_dimension_scalar(value) for value in values
        }

        for value in values:
            rows = await repo.get_by_graph_id(
                graph_id=graph.id,
                db=async_db_session,
                dashboard_id=dashboard.id,
                filters={"region": value},
            )
            assert len(rows) == 1
            assert rows[0].dims["region"] == render_dimension_scalar(value)

        # ``5`` and ``5.0`` are one identity: the append merges, and the same
        # row is readable by an integer filter.
        await manager.save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=[self._agg(graph.id, {"region": 5})],
            clear_old=False,
        )
        stored = await self._stored_dims(async_db_session, dashboard.id)
        assert len(stored) == len(values)

        integer_rows = await repo.get_by_graph_id(
            graph_id=graph.id,
            db=async_db_session,
            dashboard_id=dashboard.id,
            filters={"region": 5},
        )
        assert len(integer_rows) == 1
        assert integer_rows[0].dims["region"] == "5"

    # --- 6. Key-order independence (regression guard) ------------------------

    async def test_key_order_independence_is_one_row(
        self, manager: StorageManager, async_db_session: AsyncSession
    ) -> None:
        """The same logical dims with reordered keys collapse onto one row.

        Honest framing: this passes BEFORE and AFTER the change, because jsonb
        canonicalises key order itself. It is a regression guard on
        ``_normalize_json_keys``, not a demonstration that the sort provides
        index stability.
        """
        dashboard, graph = await self._make_graph(async_db_session, "dims_key_order")

        await manager.save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=[self._agg(graph.id, {"aa": 2, "b": 1})],
            clear_old=True,
        )
        await manager.save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=[self._agg(graph.id, {"b": 1, "aa": 2})],
            clear_old=False,
        )

        stored = await self._stored_dims(async_db_session, dashboard.id)
        assert len(stored) == 1
        assert stored[0] == {"aa": "2", "b": "1"}

    # --- 7. datetime keeps its isoformat separator ---------------------------

    async def test_datetime_dim_keeps_t_separator(
        self, manager: StorageManager, async_db_session: AsyncSession
    ) -> None:
        """A datetime dim's stored value keeps the ``T`` separator.

        Guards the ``str()``-instead-of-``isoformat()`` mistake: ``str()`` on a
        datetime gives ``'2024-01-01 00:00:00'`` and would silently re-space
        every stored datetime dimension.
        """
        dashboard, graph = await self._make_graph(async_db_session, "dims_datetime")
        moment = dt.datetime(2024, 1, 1, 12, 30, 0)

        await manager.save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=[self._agg(graph.id, {"region": moment})],
            clear_old=True,
        )

        stored = await self._stored_dims(async_db_session, dashboard.id)
        assert stored[0]["region"] == "2024-01-01T12:30:00"
        assert "T" in stored[0]["region"]

    # --- Round-trip invariant over the full scalar matrix --------------------

    async def test_full_matrix_round_trip_stored_value_and_read_back(
        self, manager: StorageManager, async_db_session: AsyncSession
    ) -> None:
        """Every scalar type stores its canonical form and reads it back.

        The first half catches a rule that changed; the second catches a
        regression to native types. The expected stored spelling comes from the
        same two rules the write path applies: ``isoformat()`` for a
        date/datetime (keeping the ``T``) and
        :func:`render_dimension_scalar` for a number, a boolean, text and
        ``None`` -- so an integer-valued float and an int are one spelling
        (``2.5`` stays ``"2.5"``, ``5`` stays ``"5"``, ``True`` stays
        ``"True"``).

        ``None`` canonicalises to a real JSON ``null`` (not ``""`` and not
        ``str(None) == "None"``): since DP-103 a missing dimension value is a
        distinct identity from the empty string, so it is read back through the
        null arm rather than by text equality. A date/datetime has its own
        ``T``-separator test; the read-back half covers the scalars whose stored
        text a filter reproduces.
        """
        dashboard, graph = await self._make_graph(async_db_session, "dims_matrix")
        repo = AggregatedDataRepository()
        matrix: list[tuple[str, object]] = [
            ("utf8", "5"),
            ("int64", 5),
            ("float64", 2.5),
            ("integral_float", 5.0),
            ("boolean", True),
            ("none", None),
            ("date", dt.date(2024, 1, 1)),
            ("datetime", dt.datetime(2024, 1, 1, 12, 30, 0)),
        ]

        for key, value in matrix:
            if hasattr(value, "isoformat"):
                # date/datetime canonicalise through isoformat(), keeping the T.
                expected = str(value.isoformat())
            else:
                expected = render_dimension_scalar(value)

            await manager.save_aggregates(
                dashboard_id=dashboard.id,
                aggregates=[self._agg(graph.id, {key: value})],
                clear_old=True,
            )
            stored = await self._stored_dims(async_db_session, dashboard.id)
            assert stored[0][key] == expected

            if value is None:
                # The stored identity is a real JSON null, distinct from "".
                result = await async_db_session.execute(
                    text(
                        "SELECT jsonb_typeof(dims -> :key) FROM aggregated_data "
                        "WHERE dashboard_id = :dashboard_id"
                    ),
                    {"key": key, "dashboard_id": dashboard.id},
                )
                assert result.scalar_one() == "null"
                continue

            # For every scalar except date/datetime the read path renders the
            # filter value through the same rule, so it selects the stored text.
            if isinstance(value, (dt.date, dt.datetime)):
                continue

            rows = await repo.get_by_graph_id(
                graph_id=graph.id,
                db=async_db_session,
                dashboard_id=dashboard.id,
                filters={key: value},
            )
            assert len(rows) == 1
            assert isinstance(rows[0].dims[key], str)
            assert rows[0].dims[key] == expected

    # --- The tripwire --------------------------------------------------------

    async def test_hand_built_aggregates_are_one_row_on_all_three_sites(
        self, manager: StorageManager, async_db_session: AsyncSession
    ) -> None:
        """Behavioural tripwire across all three write surfaces at once.

        Hand-built aggregate dicts bypass ``aggregate_for_dashboard`` entirely
        and pass through ``save_aggregates(clear_old=True)`` (``_bulk_insert``),
        ``save_aggregates(clear_old=False)`` (``_bulk_upsert``) and
        ``upsert_aggregate``. If someone canonicalises one call site and not the
        others, this test fails because the differing representations no longer
        collapse onto one row.
        """
        dashboard, graph = await self._make_graph(async_db_session, "dims_tripwire")

        await manager.save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=[self._agg(graph.id, {"region": 1})],
            clear_old=True,
        )
        await manager.save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=[self._agg(graph.id, {"region": "1"})],
            clear_old=False,
        )
        await manager.upsert_aggregate(
            dashboard_id=dashboard.id,
            graph_id=graph.id,
            dims={"region": 1},
            metrics={"revenue_sum": 1},
        )

        stored = await self._stored_dims(async_db_session, dashboard.id)
        assert len(stored) == 1
        assert stored[0] == {"region": "1"}

    def test_conflict_target_is_identical_on_every_site(self) -> None:
        """Source-level guard: every conflict target names ``((dims)::text)``.

        Precedent: ``tests/test_rq_worker.py::TestRegisteredJobCallable`` and
        ``tests/test_app_lifespan.py`` both use ``inspect.getsource``. Every
        ``on_conflict_do_update`` in ``data/storage/manager.py`` must be preceded
        by the same ``index_elements`` list containing ``text("((dims)::text)")``,
        so a hand-edited call site cannot silently diverge from the index.
        """
        # Read the whole file rather than inspect.getsource(StorageManager) so
        # the assertion is not exposed to linecache staleness for a class whose
        # source spans the snippet boundary.
        source_path = Path(inspect.getfile(StorageManager))
        source = source_path.read_text(encoding="utf-8")
        marker = "on_conflict_do_update"
        # Exactly two live conflict surfaces carry the clause: ``_bulk_upsert``
        # and ``upsert_aggregate``. ``_bulk_insert`` has no ON CONFLICT by
        # design (it is the OVERWRITE path); its canonicalisation is what makes
        # a later APPEND collide. Guard both, not three.
        assert source.count(marker) == 2

        for block in source.split(marker)[1:]:
            window = block.split("set_=", 1)[0]
            assert "index_elements" in window
            assert 'text("((dims)::text)")' in window

    # --- Stored representation is a JSON string ------------------------------

    async def test_stored_scalars_are_json_strings(
        self, manager: StorageManager, async_db_session: AsyncSession
    ) -> None:
        """The stored representation of every finite scalar dim is a JSON string.

        Read through ``jsonb_typeof``: native numbers and booleans are not
        strings, which is the second half of the round-trip invariant and the
        regression guard against native types returning. A missing value (``n``)
        is the exception since DP-103: it stores a real JSON ``null``, the
        distinct "missing" identity -- so it is asserted separately.
        """
        dashboard, graph = await self._make_graph(async_db_session, "dims_json_type")

        await manager.save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=[
                self._agg(
                    graph.id,
                    {"i": 1, "f": 2.5, "b": True, "n": None, "s": "x", "d": 1e-07},
                )
            ],
            clear_old=True,
        )

        result = await async_db_session.execute(
            text(
                "SELECT jsonb_typeof(dims -> 'i'), jsonb_typeof(dims -> 'f'), "
                "jsonb_typeof(dims -> 'b'), jsonb_typeof(dims -> 'n'), "
                "jsonb_typeof(dims -> 's'), jsonb_typeof(dims -> 'd') "
                "FROM aggregated_data WHERE dashboard_id = :dashboard_id"
            ),
            {"dashboard_id": dashboard.id},
        )
        row = result.one()
        assert list(row) == ["string", "string", "string", "null", "string", "string"]
        assert _scalar_repr_type(2.5) == "number"

    # --- DP-103: the canonical form is injective ----------------------------

    async def test_none_and_empty_string_are_distinct_identities(
        self, manager: StorageManager, async_db_session: AsyncSession
    ) -> None:
        """T1 (blocking): ``None`` and ``""`` do not collapse onto one row.

        Before DP-103 both canonicalised to ``""``, so the two logically
        distinct categories shared one stored identity. Now ``None`` stores a
        real JSON ``null`` (``jsonb_typeof = 'null'``) and ``""`` stays a JSON
        string (``jsonb_typeof = 'string'``): two rows survive.
        """
        dashboard, graph = await self._make_graph(
            async_db_session, "dp103_none_emptystr"
        )

        await manager.save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=[self._agg(graph.id, {"region": None})],
            clear_old=True,
        )
        await manager.save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=[self._agg(graph.id, {"region": ""})],
            clear_old=False,
        )

        stored = await self._stored_dims(async_db_session, dashboard.id)
        assert len(stored) == 2

        result = await async_db_session.execute(
            text(
                "SELECT dims::text, jsonb_typeof(dims -> 'region') "
                "FROM aggregated_data WHERE dashboard_id = :dashboard_id "
                "ORDER BY jsonb_typeof(dims -> 'region')"
            ),
            {"dashboard_id": dashboard.id},
        )
        rows = list(result)
        # Ordering by jsonb_typeof: 'null' sorts before 'string'.
        assert rows[0][1] == "null"
        assert rows[1][1] == "string"
        assert rows[1][0] == '{"region": ""}'

    async def test_nan_float_and_nan_text_are_distinct_identities(
        self, manager: StorageManager, async_db_session: AsyncSession
    ) -> None:
        """T2 (blocking): ``float("nan")`` and the text ``"nan"`` do not collide.

        Before DP-103 ``float("nan")`` fell through to ``str(value) == "nan"``
        and collided with a literal ``"nan"`` text dimension. Now the non-finite
        float stores a JSON ``null`` while the literal text keeps the string
        ``"nan"``.
        """
        dashboard, graph = await self._make_graph(async_db_session, "dp103_nan_nantext")

        await manager.save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=[self._agg(graph.id, {"region": float("nan")})],
            clear_old=True,
        )
        await manager.save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=[self._agg(graph.id, {"region": "nan"})],
            clear_old=False,
        )

        stored = await self._stored_dims(async_db_session, dashboard.id)
        assert len(stored) == 2
        assert {tuple(sorted(d.items())) for d in stored} == {
            (("region", None),),
            (("region", "nan"),),
        }

        result = await async_db_session.execute(
            text(
                "SELECT jsonb_typeof(dims -> 'region') FROM aggregated_data "
                "WHERE dashboard_id = :dashboard_id "
                "ORDER BY jsonb_typeof(dims -> 'region')"
            ),
            {"dashboard_id": dashboard.id},
        )
        assert [r[0] for r in result] == ["null", "string"]

    async def test_append_cross_upload_both_groups_survive(
        self, manager: StorageManager, async_db_session: AsyncSession
    ) -> None:
        """T3 (blocking): the DP-103 silent cross-upload overwrite is gone.

        APPEND upload A stores the missing-region group (``revenue_sum: 100``);
        APPEND upload B stores the empty-string group (``revenue_sum: 999``).
        Before the fix both collapsed onto one identity and B's upsert silently
        replaced A's aggregate. Now both survive as two rows.
        """
        dashboard, graph = await self._make_graph(
            async_db_session, "dp103_silent_overwrite"
        )

        await manager.save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=[self._agg(graph.id, {"region": None}, {"revenue_sum": 100})],
            clear_old=False,
        )
        await manager.save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=[self._agg(graph.id, {"region": ""}, {"revenue_sum": 999})],
            clear_old=False,
        )

        result = await async_db_session.execute(
            text(
                "SELECT dims, metrics FROM aggregated_data "
                "WHERE dashboard_id = :dashboard_id"
            ),
            {"dashboard_id": dashboard.id},
        )
        rows = list(result)
        assert len(rows) == 2
        by_region: dict[object, dict] = {row[0]["region"]: row[1] for row in rows}
        assert by_region[None] == {"revenue_sum": 100}
        assert by_region[""] == {"revenue_sum": 999}

    async def test_overwrite_with_duplicate_identity_raises(
        self, manager: StorageManager, async_db_session: AsyncSession
    ) -> None:
        """T4 (blocking): OVERWRITE (``_bulk_insert``) raises on a same-identity batch.

        Two records with the SAME new identity in one OVERWRITE batch violate the
        unique index ``uq_aggregated_data_dashboard_graph_dims``; SQLAlchemy
        surfaces the asyncpg unique violation as :class:`IntegrityError`.
        """
        dashboard, graph = await self._make_graph(
            async_db_session, "dp103_loud_overwrite"
        )

        duplicated = [
            self._agg(graph.id, {"region": None}, {"revenue_sum": 1}),
            self._agg(graph.id, {"region": None}, {"revenue_sum": 2}),
        ]

        with pytest.raises(IntegrityError):
            await manager.save_aggregates(
                dashboard_id=dashboard.id,
                aggregates=duplicated,
                clear_old=True,
            )

    async def test_append_with_duplicate_identity_raises(
        self, manager: StorageManager, async_db_session: AsyncSession
    ) -> None:
        """T4 (blocking): APPEND (``_bulk_upsert``) raises on a same-identity batch.

        ``ON CONFLICT DO UPDATE`` cannot affect the same row twice within one
        statement. asyncpg raises ``CardinalityViolationError``, which
        SQLAlchemy surfaces as :class:`DBAPIError` with that error chained.
        """
        dashboard, graph = await self._make_graph(async_db_session, "dp103_loud_append")

        duplicated = [
            self._agg(graph.id, {"region": None}, {"revenue_sum": 1}),
            self._agg(graph.id, {"region": None}, {"revenue_sum": 2}),
        ]

        with pytest.raises(DBAPIError) as excinfo:
            await manager.save_aggregates(
                dashboard_id=dashboard.id,
                aggregates=duplicated,
                clear_old=False,
            )
        assert isinstance(excinfo.value.orig.__cause__, CardinalityViolationError)
        assert "cannot affect row a second time" in str(excinfo.value)

    async def test_mixed_numeric_spellings_in_one_batch_raise(
        self, manager: StorageManager, async_db_session: AsyncSession
    ) -> None:
        """DP-205: two spellings of ONE numeric value in one batch stay loud.

        Before the rule, ``1`` and ``1.0`` were two identities and a batch
        holding both wrote two rows. Now they render to the same identity, so
        the batch violates the unique index (:class:`IntegrityError`). The
        APPEND arm is its own test below, where ``ON CONFLICT DO UPDATE`` makes
        the same batch hit one row twice. Silence here would mean two spellings
        of one category were stored as two chart rows again.
        """
        dashboard, graph = await self._make_graph(
            async_db_session, "dp205_loud_mixed_spelling"
        )
        duplicated = [
            self._agg(graph.id, {"region": 1}, {"revenue_sum": 1}),
            self._agg(graph.id, {"region": 1.0}, {"revenue_sum": 2}),
        ]

        with pytest.raises(IntegrityError):
            await manager.save_aggregates(
                dashboard_id=dashboard.id,
                aggregates=duplicated,
                clear_old=True,
            )

    async def test_mixed_numeric_spellings_in_one_append_batch_raise(
        self, manager: StorageManager, async_db_session: AsyncSession
    ) -> None:
        """The APPEND arm of the same collision: one row cannot be hit twice.

        ``ON CONFLICT DO UPDATE`` cannot affect the same row twice within one
        statement, so asyncpg raises ``CardinalityViolationError`` and
        SQLAlchemy surfaces it as :class:`DBAPIError` with that error chained.
        """
        dashboard, graph = await self._make_graph(
            async_db_session, "dp205_loud_mixed_spelling_append"
        )
        duplicated = [
            self._agg(graph.id, {"region": 1}, {"revenue_sum": 1}),
            self._agg(graph.id, {"region": 1.0}, {"revenue_sum": 2}),
        ]

        with pytest.raises(DBAPIError) as excinfo:
            await manager.save_aggregates(
                dashboard_id=dashboard.id,
                aggregates=duplicated,
                clear_old=False,
            )
        assert isinstance(excinfo.value.orig.__cause__, CardinalityViolationError)
        assert "cannot affect row a second time" in str(excinfo.value)

    async def test_read_path_returns_each_groups_own_values(
        self, manager: StorageManager, async_db_session: AsyncSession
    ) -> None:
        """T5 (blocking): a filter for one identity does not match the other.

        The read-path null arm's acceptance test: after storing the null group
        and the empty-string group, a filter for ``""`` returns ONLY the
        empty-string row, and a filter for the missing identity returns only the
        null row.
        """
        dashboard, graph = await self._make_graph(
            async_db_session, "dp103_read_filters"
        )
        repo = AggregatedDataRepository()

        await manager.save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=[self._agg(graph.id, {"region": None}, {"revenue_sum": 100})],
            clear_old=True,
        )
        await manager.save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=[self._agg(graph.id, {"region": ""}, {"revenue_sum": 999})],
            clear_old=False,
        )

        empty_rows = await repo.get_by_graph_id(
            graph_id=graph.id,
            db=async_db_session,
            dashboard_id=dashboard.id,
            filters={"region": ""},
        )
        assert len(empty_rows) == 1
        assert empty_rows[0].dims["region"] == ""
        assert empty_rows[0].metrics == {"revenue_sum": 999}

        # The "missing" filter: ``None`` renders to the null identity, so the
        # null arm's ``is_(None)`` is the ONLY predicate -- there is no
        # ``str(None) == "None"`` text comparison to accidentally match a stored
        # literal "None" (DP-205).
        null_rows = await repo.get_by_graph_id(
            graph_id=graph.id,
            db=async_db_session,
            dashboard_id=dashboard.id,
            filters={"region": None},
        )
        assert len(null_rows) == 1
        assert null_rows[0].dims["region"] is None
        assert null_rows[0].metrics == {"revenue_sum": 100}

    async def test_finite_scalars_do_not_become_null(
        self, manager: StorageManager, async_db_session: AsyncSession
    ) -> None:
        """T6: the ``isfinite`` guard does not over-reach.

        A finite float, an int, a bool and a plain string keep their canonical
        spelling -- :func:`render_dimension_scalar` for the numeric scalars
        (``2.5`` stays ``"2.5"``, ``5`` and ``True`` stay their own text) and
        the write path's ``str()`` fallback for text -- so the guard only ever
        maps a *non-finite* value onto the ``null`` identity. The expectation is
        derived from the renderer, not written out here, so this stays a
        regression guard on the shared rule rather than on a copy of it.
        """
        dashboard, graph = await self._make_graph(async_db_session, "dp103_finite")

        await manager.save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=[self._agg(graph.id, {"f": 2.5, "i": 5, "b": True, "s": "x"})],
            clear_old=True,
        )

        stored = await self._stored_dims(async_db_session, dashboard.id)
        assert stored[0] == {
            "b": render_dimension_scalar(True),
            "f": render_dimension_scalar(2.5),
            "i": render_dimension_scalar(5),
            "s": "x",
        }

        result = await async_db_session.execute(
            text(
                "SELECT jsonb_typeof(dims -> 'f'), jsonb_typeof(dims -> 'i'), "
                "jsonb_typeof(dims -> 'b'), jsonb_typeof(dims -> 's') "
                "FROM aggregated_data WHERE dashboard_id = :dashboard_id"
            ),
            {"dashboard_id": dashboard.id},
        )
        assert list(result.one()) == ["string", "string", "string", "string"]

    async def test_datetime_dims_keep_isoformat(
        self, manager: StorageManager, async_db_session: AsyncSession
    ) -> None:
        """T7: datetime/date dims keep the ``isoformat`` / ``T``-separator form."""
        dashboard, graph = await self._make_graph(async_db_session, "dp103_datetime")

        await manager.save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=[
                self._agg(
                    graph.id,
                    {
                        "dt": dt.datetime(2024, 1, 1, 12, 30, 0),
                        "d": dt.date(2024, 2, 3),
                    },
                )
            ],
            clear_old=True,
        )

        stored = await self._stored_dims(async_db_session, dashboard.id)
        assert stored[0]["dt"] == "2024-01-01T12:30:00"
        assert stored[0]["d"] == "2024-02-03"
        assert "T" in stored[0]["dt"]

    async def test_key_order_independence_with_none_is_one_row(
        self, manager: StorageManager, async_db_session: AsyncSession
    ) -> None:
        """T8: reordered keys still collapse to one row, null value included."""
        dashboard, graph = await self._make_graph(async_db_session, "dp103_key_order")

        await manager.save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=[self._agg(graph.id, {"region": None, "category": "A"})],
            clear_old=True,
        )
        await manager.save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=[self._agg(graph.id, {"category": "A", "region": None})],
            clear_old=False,
        )

        stored = await self._stored_dims(async_db_session, dashboard.id)
        assert len(stored) == 1
        assert stored[0] == {"category": "A", "region": None}


class TestDimensionIdentityReadBack:
    """DP-205: a filter reads back exactly the identity the writer stored.

    Every case writes one boundary value through the real write path and then
    reads it back twice through ``get_by_graph_id``: once with the native
    number, once with the canonical option string a chart's filter list would
    offer. Both spellings must select the same single row, because that is the
    symmetry the defect broke -- the writer stored one spelling and the reader
    compared ``str(value)``.
    """

    # ``(key, native value, stored spelling)`` -- the spelling is pinned here,
    # not derived, so a change to the renderer's contract fails this table.
    BOUNDARY_CASES: tuple[tuple[str, object, str], ...] = (
        ("one", 1, "1"),
        ("one_float", 1.0, "1"),
        ("zero", 0, "0"),
        ("zero_float", 0.0, "0"),
        ("negative_zero", -0.0, "0"),
        ("integral_float", 5.0, "5"),
        ("at_limit", 2**53, "9007199254740992"),
        ("at_limit_float", float(2**53), "9007199254740992"),
        ("above_limit", 2**53 + 1, "9007199254740993"),
        ("above_limit_float", float(2**53 + 2), "9007199254740994.0"),
        ("tiny", 1e-07, "1e-07"),
        ("huge", 1e22, "1e+22"),
        ("fraction", 2.5, "2.5"),
        ("flag_true", True, "True"),
        ("flag_false", False, "False"),
        ("literal_one_zero", "1.0", "1.0"),
        ("literal_leading_zero", "001", "001"),
        ("literal_scientific", "1e3", "1e3"),
        ("literal_one", "1", "1"),
    )

    @staticmethod
    async def _stored_dims(
        async_db_session: AsyncSession, dashboard_id: object
    ) -> list[dict]:
        """Return ``dims`` for a dashboard in stored id order."""
        result = await async_db_session.execute(
            select(AggregatedData.dims)
            .where(AggregatedData.dashboard_id == dashboard_id)
            .order_by(AggregatedData.id)
        )
        return list(result.scalars().all())

    async def test_every_boundary_identity_reads_back_from_native_and_text(
        self, manager: StorageManager, async_db_session: AsyncSession
    ) -> None:
        """Each boundary value stores its pinned spelling and reads back twice.

        The read-back is the point: it proves the read predicate renders a
        filter value exactly as the writer rendered the dimension, at the
        signed-zero, integral-float, ``2**53`` and ``1e+22`` edges as well as
        for plain integers. The literal text cases prove the other half of the
        rule -- ``"1.0"``, ``"001"`` and ``"1e3"`` are categories of their own
        and are neither merged with each other nor with a number.
        """
        dashboard, graph = await _create_dim_graph(async_db_session, "dp205_boundaries")
        repo = AggregatedDataRepository()

        for key, native, stored_text in self.BOUNDARY_CASES:
            assert render_dimension_scalar(native) == stored_text

            await manager.save_aggregates(
                dashboard_id=dashboard.id,
                aggregates=[_build_aggregate(graph.id, {key: native})],
                clear_old=True,
            )
            stored = await self._stored_dims(async_db_session, dashboard.id)
            assert stored[0][key] == stored_text

            for filter_value in (native, stored_text):
                rows = await repo.get_by_graph_id(
                    graph_id=graph.id,
                    db=async_db_session,
                    dashboard_id=dashboard.id,
                    filters={key: filter_value},
                )
                assert len(rows) == 1, (key, filter_value)
                assert rows[0].dims[key] == stored_text

    async def test_non_finite_identity_reads_back_through_the_null_arm(
        self, manager: StorageManager, async_db_session: AsyncSession
    ) -> None:
        """A non-finite float stores the null identity and reads back as it.

        ``nan``/``inf`` are not categories, so both the write path and the read
        path resolve them to ``None``; the filter is the null arm, not a text
        comparison against ``"nan"``.
        """
        dashboard, graph = await _create_dim_graph(async_db_session, "dp205_non_finite")
        repo = AggregatedDataRepository()

        for value in (float("nan"), float("inf"), float("-inf")):
            await manager.save_aggregates(
                dashboard_id=dashboard.id,
                aggregates=[_build_aggregate(graph.id, {"region": value})],
                clear_old=True,
            )
            stored = await self._stored_dims(async_db_session, dashboard.id)
            assert stored[0]["region"] is None

            rows = await repo.get_by_graph_id(
                graph_id=graph.id,
                db=async_db_session,
                dashboard_id=dashboard.id,
                filters={"region": value},
            )
            assert len(rows) == 1
            assert rows[0].dims["region"] is None

    async def test_scalar_none_filter_does_not_match_stored_none_text(
        self, manager: StorageManager, async_db_session: AsyncSession
    ) -> None:
        """A null filter selects the null row only, never the text ``"None"``.

        The previous scalar arm compared ``astext == str(None)`` before testing
        for null, so a stored literal ``"None"`` matched a "missing" filter.
        The null arm is now the only predicate for a value that renders to
        ``None``.
        """
        dashboard, graph = await _create_dim_graph(
            async_db_session, "dp205_null_only_arm"
        )
        repo = AggregatedDataRepository()

        for value in (None, "None"):
            await manager.save_aggregates(
                dashboard_id=dashboard.id,
                aggregates=[_build_aggregate(graph.id, {"region": value})],
                clear_old=False,
            )

        stored = await self._stored_dims(async_db_session, dashboard.id)
        assert {d["region"] for d in stored} == {None, "None"}

        rows = await repo.get_by_graph_id(
            graph_id=graph.id,
            db=async_db_session,
            dashboard_id=dashboard.id,
            filters={"region": None},
        )
        assert len(rows) == 1
        assert rows[0].dims["region"] is None

        text_rows = await repo.get_by_graph_id(
            graph_id=graph.id,
            db=async_db_session,
            dashboard_id=dashboard.id,
            filters={"region": "None"},
        )
        assert len(text_rows) == 1
        assert text_rows[0].dims["region"] == "None"

    async def test_list_membership_renders_each_item(
        self, manager: StorageManager, async_db_session: AsyncSession
    ) -> None:
        """A list filter renders every member, including ``[None]`` and ``[""]``.

        The multiselect form must agree with the scalar form on the same
        dimension: a numeric member matches the canonical identity, a ``None``
        member adds the null arm, and ``""`` stays a concrete identity that
        matches only the empty-string row. All three read entry points funnel
        through the same predicate, so ``count_by_graph_id`` and the bounded
        read agree with the unbounded one.
        """
        dashboard, graph = await _create_dim_graph(
            async_db_session, "dp205_list_membership"
        )
        repo = AggregatedDataRepository()

        await manager.save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=[
                _build_aggregate(graph.id, {"region": 1}),
                _build_aggregate(graph.id, {"region": 2.0}),
                _build_aggregate(graph.id, {"region": None}),
                _build_aggregate(graph.id, {"region": ""}),
            ],
            clear_old=True,
        )

        async def stored_values(filters: dict) -> list:
            rows = await repo.get_by_graph_id(
                graph_id=graph.id,
                db=async_db_session,
                dashboard_id=dashboard.id,
                filters=filters,
            )
            return sorted(
                (row.dims["region"] for row in rows),
                key=lambda value: (value is not None, value or ""),
            )

        # Mixed spellings of the same numeric identities: both rows, once each.
        assert await stored_values({"region": [1, 2.0]}) == ["1", "2"]
        assert await stored_values({"region": [2.0]}) == ["2"]
        assert await stored_values({"region": [1]}) == ["1"]

        # ``[None]`` selects the null arm only -- not ``""``.
        assert await stored_values({"region": [None]}) == [None]

        # A concrete member and a ``None`` member combine: null arm OR text.
        assert await stored_values({"region": [None, 1]}) == [None, "1"]

        # ``[""]`` is a concrete identity, distinct from the null identity.
        assert await stored_values({"region": [""]}) == [""]

        # The bounded read and the count agree with the same predicate.
        limited = await repo.get_by_graph_id_limited(
            graph_id=graph.id,
            db=async_db_session,
            max_rows=10,
            dashboard_id=dashboard.id,
            filters={"region": [None, 1]},
        )
        assert len(limited) == 2
        count = await repo.count_by_graph_id(
            graph_id=graph.id,
            db=async_db_session,
            dashboard_id=dashboard.id,
            filters={"region": [None, 1]},
        )
        assert count == 2

    async def test_overwrite_rebuild_from_mixed_spellings_matches_a_clean_upload(
        self, manager: StorageManager, async_db_session: AsyncSession
    ) -> None:
        """The overwrite rebuild from a mixed-spelling fixture is exact.

        The fixture seeds rows whose dimension text was written under an older
        spelling, so one category is split into ``"1"`` and ``"1.0"`` and its
        measure is counted twice. Both the seed and the rebuild run inside one
        transaction (the overwrite path deletes then inserts in the caller's
        transaction), so the dashboard never exposes a half-rebuilt state.
        After the rebuild the rows and measures must equal a clean full upload
        of the same authoritative input.
        """
        # Authoritative input: one measure per region, in native numeric form.
        source = ((1.0, 30.0), (2.0, 12.0), (3.0, 7.0))

        clean_dashboard, clean_graph = await _create_dim_graph(
            async_db_session, "dp205_rebuild_clean"
        )
        await manager.save_aggregates(
            dashboard_id=clean_dashboard.id,
            aggregates=[
                _build_aggregate(
                    graph_id=clean_graph.id,
                    dims={"region": region},
                    metrics={"revenue_sum": revenue},
                )
                for region, revenue in source
            ],
            clear_old=True,
        )

        legacy_dashboard, legacy_graph = await _create_dim_graph(
            async_db_session, "dp205_rebuild_legacy"
        )
        # The seed and the rebuild below share the caller's one open
        # transaction -- the transaction ``_bulk_insert`` deletes and re-inserts
        # in -- so the dashboard never exposes a half-rebuilt state, and the
        # assertions read exactly what a commit publishes.
        #
        # Legacy rows as they were stored before the rule: two spellings for
        # region 1, so the chart total for it was doubled. Inserted through the
        # table itself so the mixed text reaches the store unchanged.
        for region_text, revenue in (
            ("1", 10.0),
            ("1.0", 20.0),
            ("2", 12.0),
            ("3.0", 7.0),
        ):
            await async_db_session.execute(
                AggregatedData.__table__.insert().values(
                    dashboard_id=legacy_dashboard.id,
                    graph_id=legacy_graph.id,
                    dims={"region": region_text},
                    metrics={"revenue_sum": revenue},
                )
            )

        # The fixture really is mixed and really is double-counted.
        legacy_rows = await _read_graph_rows(
            async_db_session, legacy_dashboard.id, legacy_graph.id
        )
        assert {row.dims["region"] for row in legacy_rows} == {
            "1",
            "1.0",
            "2",
            "3.0",
        }
        double_counted = sum(
            row.metrics["revenue_sum"]
            for row in legacy_rows
            if row.dims["region"] in {"1", "1.0"}
        )
        assert double_counted == 30.0

        # The repair: one overwrite from the same complete source.
        await manager.save_aggregates(
            dashboard_id=legacy_dashboard.id,
            aggregates=[
                _build_aggregate(
                    graph_id=legacy_graph.id,
                    dims={"region": region},
                    metrics={"revenue_sum": revenue},
                )
                for region, revenue in source
            ],
            clear_old=True,
        )

        rebuilt_rows = await _read_graph_rows(
            async_db_session, legacy_dashboard.id, legacy_graph.id
        )
        clean_rows = await _read_graph_rows(
            async_db_session, clean_dashboard.id, clean_graph.id
        )
        assert _region_measures(rebuilt_rows) == _region_measures(clean_rows)
        assert {row.dims["region"] for row in rebuilt_rows} == {"1", "2", "3"}

        await async_db_session.commit()


class TestDistinctDimValues:
    """DP-109: the bounded DISTINCT read behind the APPEND filter-value rebuild.

    The APPEND branch rebuilds a dashboard's filter values from its whole
    accumulated ``dims`` history. It needs only each filter dimension's distinct
    values, so :meth:`StorageManager.get_distinct_dim_values` reads them with
    ``SELECT DISTINCT dims ->> key`` (non-null, ordered, optionally limited)
    instead of every aggregate row.
    """

    @staticmethod
    async def _make_graph(
        async_db_session: AsyncSession, name: str
    ) -> tuple[object, object]:
        """Create a dashboard + graph pair; the graph is required by the FK."""
        dashboard = await DashboardRepository().create(
            db=async_db_session,
            name=name,
            description="distinct dim values",
            template_release_id=THEISS_RELEASE_ID,
        )
        graph = await GraphRepository().create(
            db=async_db_session,
            dashboard_id=dashboard.id,
            name=f"{name}_graph",
            type=GraphType.TABLE,
            config={},
            dimensions=["region"],
            metrics=["revenue"],
        )
        await async_db_session.commit()
        return dashboard, graph

    async def test_get_distinct_dim_values_is_bounded_and_distinct(
        self, manager: StorageManager, async_db_session: AsyncSession
    ) -> None:
        """The read returns each distinct non-null value once, and is bounded.

        Seeds rows with repeated ``region`` values (``north`` twice, ``south``
        once, a JSON null, and ``""``) plus a second key. Asserts (a) each
        distinct non-null value appears exactly once, (b) the JSON null is
        absent, and (c) a small ``limit`` bounds the per-key count.
        """
        dashboard = await DashboardRepository().create(
            db=async_db_session,
            name="distinct_dim_values",
            description="bounded distinct read",
            template_release_id=THEISS_RELEASE_ID,
        )
        graph = await GraphRepository().create(
            db=async_db_session,
            dashboard_id=dashboard.id,
            name="distinct_dim_values_graph",
            type=GraphType.TABLE,
            config={},
            dimensions=["region", "channel"],
            metrics=["revenue"],
        )
        await async_db_session.commit()

        # Repeated region values, a JSON-null region, and a second filter key.
        rows = [
            AggregatedData(
                dashboard_id=dashboard.id,
                graph_id=graph.id,
                dims={"region": "north", "channel": "web"},
                metrics={"revenue": 1},
            ),
            AggregatedData(
                dashboard_id=dashboard.id,
                graph_id=graph.id,
                dims={"region": "north", "channel": "store"},
                metrics={"revenue": 2},
            ),
            AggregatedData(
                dashboard_id=dashboard.id,
                graph_id=graph.id,
                dims={"region": "south", "channel": "web"},
                metrics={"revenue": 3},
            ),
            AggregatedData(
                dashboard_id=dashboard.id,
                graph_id=graph.id,
                dims={"region": None},
                metrics={"revenue": 4},
            ),
        ]
        async_db_session.add_all(rows)
        await async_db_session.commit()

        values = await manager.get_distinct_dim_values(
            dashboard.id, ["region", "channel"]
        )

        # (a) each distinct non-null value once, in ascending order.
        assert values["region"] == ["north", "south"]
        assert values["channel"] == ["store", "web"]
        # (b) the JSON null is absent (it renders as SQL NULL through ->>).
        assert None not in values["region"]

        # (c) a small limit bounds the per-key count.
        bounded = await manager.get_distinct_dim_values(
            dashboard.id, ["channel"], limit=1
        )
        assert bounded["channel"] == ["store"]

    async def test_append_rebuild_filter_values_preserved(
        self, manager: StorageManager, async_db_session: AsyncSession
    ) -> None:
        """The bounded read yields the same filter value set as a full read.

        ``extract_filter_values`` over the bounded per-(key, value) records must
        produce the same value set as over the full ``get_aggregates`` records
        for the same stored data -- the bounded read changes only how the values
        are fetched, never the resulting filter list.
        """
        dashboard = await DashboardRepository().create(
            db=async_db_session,
            name="append_rebuild_preserved",
            description="bounded read equivalence",
            template_release_id=THEISS_RELEASE_ID,
        )
        graph = await GraphRepository().create(
            db=async_db_session,
            dashboard_id=dashboard.id,
            name="append_rebuild_preserved_graph",
            type=GraphType.TABLE,
            config={},
            dimensions=["region", "channel"],
            metrics=["revenue"],
        )
        await async_db_session.commit()

        # Repetition comes from the same region value under a differing channel:
        # the unique index is on ``(dashboard_id, graph_id, dims::text)``, so two
        # rows can only repeat a value when another dimension differs.
        rows = [
            AggregatedData(
                dashboard_id=dashboard.id,
                graph_id=graph.id,
                dims={"region": "north", "channel": "web"},
                metrics={"revenue": 1},
            ),
            AggregatedData(
                dashboard_id=dashboard.id,
                graph_id=graph.id,
                dims={"region": "north", "channel": "store"},
                metrics={"revenue": 2},
            ),
            AggregatedData(
                dashboard_id=dashboard.id,
                graph_id=graph.id,
                dims={"region": "south", "channel": "web"},
                metrics={"revenue": 3},
            ),
            AggregatedData(
                dashboard_id=dashboard.id,
                graph_id=graph.id,
                dims={"region": None, "channel": "web"},
                metrics={"revenue": 4},
            ),
        ]
        async_db_session.add_all(rows)
        await async_db_session.commit()

        filter_names = ["region"]
        agg_service = AggregationService()

        full_records = await manager.get_aggregates(dashboard.id)
        full_values = await agg_service.extract_filter_values(
            full_records, filter_names
        )

        distinct_values = await manager.get_distinct_dim_values(
            dashboard.id, filter_names
        )
        bounded_records = [
            {"dims": {key: value}}
            for key, values in distinct_values.items()
            for value in values
        ]
        bounded_values = await agg_service.extract_filter_values(
            bounded_records, filter_names
        )

        assert bounded_values == full_values
        # The value set is exactly the non-null distinct values, once each.
        assert full_values["region"] == ["north", "south"]


class TestDimensionWidthBudget:
    """PERF-203: the canonical ``dims`` width is bounded at the write boundary.

    Every row's ``dims`` document is the ``((dims)::text)`` unique-index key, so
    an unbounded document inflates the index and every upsert touching it. The
    guard measures the UTF-8 byte length of the canonical JSONB text -- the same
    serialization the set-based write hands PostgreSQL -- and refuses an
    over-budget record with :class:`DimensionWidthExceededError` before any
    destructive delete or upsert.
    """

    @staticmethod
    async def _make_graph(
        async_db_session: AsyncSession, name: str
    ) -> tuple[object, object]:
        """Create a dashboard + graph pair; the graph is required by the FK."""
        dashboard = await DashboardRepository().create(
            db=async_db_session,
            name=name,
            description="dims width budget",
            template_release_id=THEISS_RELEASE_ID,
        )
        graph = await GraphRepository().create(
            db=async_db_session,
            dashboard_id=dashboard.id,
            name=f"{name}_graph",
            type=GraphType.TABLE,
            config={},
            dimensions=["region"],
            metrics=["revenue"],
        )
        await async_db_session.commit()
        return dashboard, graph

    @staticmethod
    def _agg(graph_id: object, dims: dict, metrics: dict | None = None) -> dict:
        """Build a hand-built aggregate dict, bypassing the service."""
        return {
            "graph_id": graph_id,
            "dims": dims,
            "metrics": metrics or {"revenue_sum": 1},
        }

    @staticmethod
    def _dims_of_bytes(total: int) -> dict[str, str]:
        """Build ``dims`` whose canonical JSON text is exactly ``total`` bytes.

        The canonical text of ``{"k": "<fill>"}`` is ``9 + len(fill)`` bytes
        (``{"k": "`` + fill + ``"}``), so the fill keeps the total exact.
        """
        empty_scaffold = len('{"k": ""}')  # 9
        return {"k": "a" * (total - empty_scaffold)}

    async def test_canonical_length_matches_postgresql_text(
        self, async_db_session: AsyncSession
    ) -> None:
        """The measured length equals PostgreSQL's own ``jsonb::text`` bytes.

        Covers multi-byte Unicode, escaped quotes and backslashes, control
        characters (short escapes and ``\\u00XX``), an emoji (4-byte UTF-8), a
        nested document, and numeric values, which canonicalisation reduces to
        their string form. The measurement must match the store for the bound to
        bound the real index key.
        """
        cases = [
            {"city": "Москва"},
            {"quoted": 'he said "hi" \\ back\\slash'},
            {"controls": "nl\n tab\t cr\r bs\b ff\f soh\x01"},
            {"emoji": "\U0001f600"},
            {"nested": {"alpha": "True", "beta": ["1", "2", None]}},
            {"scientific": 1e-07, "whole": 100, "decimal": 1.0},
        ]
        for dims in cases:
            canonical_json = _canonical_dims_text(dims)
            pg_bytes = (
                await async_db_session.execute(
                    text("SELECT octet_length(CAST(:document AS jsonb)::text)"),
                    {"document": canonical_json},
                )
            ).scalar_one()
            assert len(canonical_json.encode("utf-8")) == pg_bytes, dims

    async def test_numeric_dimension_is_measured_as_its_string_form(
        self, manager: StorageManager, async_db_session: AsyncSession
    ) -> None:
        """A numeric dim is stringified, so PG's numeric normalisation never runs.

        PostgreSQL renders a raw JSON number ``1e-07`` as ``0.0000001``; the
        canonical write stores the string ``"1e-07"`` instead, so the measured
        bound matches the stored index key rather than the longer numeric form.
        """
        dashboard, graph = await self._make_graph(
            async_db_session, "dims_width_numeric"
        )
        dims = {"scientific": 1e-07, "whole": 100, "decimal": 1.0}

        await manager.save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=[self._agg(graph.id, dims, {"revenue_sum": 1})],
            clear_old=False,
        )

        stored = (
            (
                await async_db_session.execute(
                    text(
                        "SELECT dims::text AS dims_text, octet_length(dims::text) AS bytes"
                        " FROM aggregated_data WHERE dashboard_id = :dashboard_id"
                    ),
                    {"dashboard_id": dashboard.id},
                )
            )
            .mappings()
            .one()
        )

        # The stored spelling is the shared renderer's, so the bound is measured
        # over that spelling rather than over a second, locally written one.
        stored_spelling = render_dimension_scalar(1e-07)
        assert f'"{stored_spelling}"' in stored["dims_text"]
        assert "0.0000001" not in stored["dims_text"]
        assert stored["bytes"] == len(_canonical_dims_text(dims).encode("utf-8"))

    @pytest.mark.parametrize(
        ("total_bytes", "accepted"),
        [
            (MAX_CANONICAL_DIMS_BYTES - 1, True),
            (MAX_CANONICAL_DIMS_BYTES, True),
            (MAX_CANONICAL_DIMS_BYTES + 1, False),
        ],
    )
    async def test_boundary_writes_and_refusals(
        self,
        manager: StorageManager,
        async_db_session: AsyncSession,
        total_bytes: int,
        accepted: bool,
    ) -> None:
        """Below and at the budget is written; one byte over is refused."""
        dashboard, graph = await self._make_graph(
            async_db_session, f"dims_width_boundary_{total_bytes}"
        )
        dims = self._dims_of_bytes(total_bytes)
        assert len(_canonical_dims_text(dims).encode("utf-8")) == total_bytes

        if accepted:
            await manager.save_aggregates(
                dashboard_id=dashboard.id,
                aggregates=[self._agg(graph.id, dims)],
                clear_old=False,
            )
            rows = await manager.get_aggregates(dashboard.id, graph.id)
            assert len(rows) == 1
            return

        with pytest.raises(DimensionWidthExceededError) as excinfo:
            await manager.save_aggregates(
                dashboard_id=dashboard.id,
                aggregates=[self._agg(graph.id, dims)],
                clear_old=False,
            )
        assert excinfo.value.code is ErrorCode.VALIDATION_ERROR
        assert str(MAX_CANONICAL_DIMS_BYTES) in excinfo.value.detail
        # The refusal never carries the oversized content.
        assert dims["k"] not in excinfo.value.detail
        assert await manager.get_aggregates(dashboard.id, graph.id) == []

    @pytest.mark.parametrize("clear_old", [True, False])
    async def test_refused_overwrite_leaves_previous_rows_intact(
        self,
        manager: StorageManager,
        async_db_session: AsyncSession,
        clear_old: bool,
    ) -> None:
        """A refused write leaves the previous rows readable and unchanged.

        The width guard runs during validation, before the ``clear_old`` delete
        and before either bulk write, so a refused OVERWRITE must not erase the
        old rows and a refused APPEND must not update them.
        """
        dashboard, graph = await self._make_graph(
            async_db_session, f"dims_width_refused_{clear_old}"
        )
        await manager.save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=[self._agg(graph.id, {"region": "north"}, {"revenue_sum": 10})],
            clear_old=True,
        )
        before = await manager.get_aggregates(dashboard.id, graph.id)
        assert len(before) == 1

        oversized = self._dims_of_bytes(MAX_CANONICAL_DIMS_BYTES + 1)
        with pytest.raises(DimensionWidthExceededError):
            await manager.save_aggregates(
                dashboard_id=dashboard.id,
                aggregates=[self._agg(graph.id, oversized, {"revenue_sum": 99})],
                clear_old=clear_old,
            )

        after = await manager.get_aggregates(dashboard.id, graph.id)
        assert len(after) == 1
        assert after[0]["id"] == before[0]["id"]
        assert after[0]["dims"] == {"region": "north"}
        assert after[0]["metrics"] == {"revenue_sum": 10}

    async def test_single_upsert_refuses_over_budget(
        self, manager: StorageManager, async_db_session: AsyncSession
    ) -> None:
        """The single-row UPSERT path enforces the same budget before writing."""
        dashboard, graph = await self._make_graph(
            async_db_session, "dims_width_single_upsert"
        )
        with pytest.raises(DimensionWidthExceededError):
            await manager.upsert_aggregate(
                dashboard_id=dashboard.id,
                graph_id=graph.id,
                dims=self._dims_of_bytes(MAX_CANONICAL_DIMS_BYTES + 1),
                metrics={"revenue_sum": 1},
            )

    async def test_existing_oversized_rows_remain_readable(
        self, manager: StorageManager, async_db_session: AsyncSession
    ) -> None:
        """A pre-existing over-budget row still reads; only a rewrite is refused.

        The census (documented in ``docs/09-database/schema-processing.md``)
        lets an operator find such rows before remediation. Reads must keep
        serving them, so the guard is applied on the write path only.
        """
        dashboard, graph = await self._make_graph(async_db_session, "dims_width_legacy")
        oversized = self._dims_of_bytes(MAX_CANONICAL_DIMS_BYTES + 100)

        # Insert directly, bypassing the write surface, to model a row stored
        # before the guard existed.
        await async_db_session.execute(
            text(
                "INSERT INTO aggregated_data (dashboard_id, graph_id, dims, metrics)"
                " VALUES (:dashboard_id, :graph_id, CAST(:dims AS jsonb),"
                " CAST(:metrics AS jsonb))"
            ),
            {
                "dashboard_id": dashboard.id,
                "graph_id": graph.id,
                "dims": _canonical_dims_text(oversized),
                "metrics": '{"revenue_sum": 5}',
            },
        )
        await async_db_session.commit()

        rows = await manager.get_aggregates(dashboard.id, graph.id)
        assert len(rows) == 1
        assert rows[0]["dims"] == oversized

        # Rewriting the same row through the canonical write path is refused.
        with pytest.raises(DimensionWidthExceededError):
            await manager.save_aggregates(
                dashboard_id=dashboard.id,
                aggregates=[self._agg(graph.id, oversized, {"revenue_sum": 6})],
                clear_old=False,
            )
        still = await manager.get_aggregates(dashboard.id, graph.id)
        assert len(still) == 1
        assert still[0]["metrics"] == {"revenue_sum": 5}


class TestFindMeasureKeyMismatches:
    """DP-212: the bounded per-graph stored measure-key probe.

    ``StorageManager.find_measure_key_mismatches`` compares each graph's stored
    per-row measure keys -- the managed coverage key excluded -- with the
    expected set, by set containment in both directions. It reports the graphs
    whose rows are incompatible, stops at the first offending row of a graph, and
    distinguishes "no stored rows" (allowed) from "stored rows with an empty key
    set" (a mismatch).
    """

    @staticmethod
    async def _make_dashboard(
        async_db_session: AsyncSession, name: str
    ) -> tuple[object, object]:
        """Create a dashboard + graph pair; the graph is required by the FK."""
        dashboard = await DashboardRepository().create(
            db=async_db_session,
            name=name,
            description="measure key probe",
            template_release_id=THEISS_RELEASE_ID,
        )
        graph = await GraphRepository().create(
            db=async_db_session,
            dashboard_id=dashboard.id,
            name=f"{name}_graph",
            type=GraphType.TABLE,
            config={},
            dimensions=["region"],
            metrics=["revenue"],
        )
        await async_db_session.commit()
        return dashboard, graph

    @staticmethod
    async def _seed(
        async_db_session: AsyncSession,
        dashboard_id,
        graph_id,
        dims: dict,
        metrics: dict,
    ) -> None:
        """Insert one stored aggregate row for the probe to read."""
        async_db_session.add(
            AggregatedData(
                dashboard_id=dashboard_id,
                graph_id=graph_id,
                dims=dims,
                metrics=metrics,
            )
        )
        await async_db_session.commit()

    async def test_no_stored_rows_is_not_a_mismatch(
        self, manager: StorageManager, async_db_session: AsyncSession
    ) -> None:
        """A graph with no stored row at all allows an initial append."""
        dashboard, graph = await self._make_dashboard(async_db_session, "probe_no_rows")

        mismatched = await manager.find_measure_key_mismatches(
            dashboard.id, {graph.id: {"revenue_sum"}}
        )

        assert mismatched == []

    async def test_matching_key_set_is_not_a_mismatch(
        self, manager: StorageManager, async_db_session: AsyncSession
    ) -> None:
        """A stored row carrying exactly the expected keys matches."""
        dashboard, graph = await self._make_dashboard(
            async_db_session, "probe_matching"
        )
        await self._seed(
            async_db_session,
            dashboard.id,
            graph.id,
            {"region": "north"},
            {"revenue_sum": 1},
        )

        mismatched = await manager.find_measure_key_mismatches(
            dashboard.id, {graph.id: {"revenue_sum"}}
        )

        assert mismatched == []

    async def test_key_order_does_not_affect_the_comparison(
        self, manager: StorageManager, async_db_session: AsyncSession
    ) -> None:
        """The same key set stored in another order still matches."""
        dashboard, graph = await self._make_dashboard(
            async_db_session, "probe_key_order"
        )
        await self._seed(
            async_db_session,
            dashboard.id,
            graph.id,
            {"region": "north"},
            {"profit_sum": 2, "revenue_sum": 1},
        )

        mismatched = await manager.find_measure_key_mismatches(
            dashboard.id, {graph.id: {"revenue_sum", "profit_sum"}}
        )

        assert mismatched == []

    async def test_the_managed_coverage_key_is_excluded(
        self, manager: StorageManager, async_db_session: AsyncSession
    ) -> None:
        """A published coverage key beside the measures is not a mismatch."""
        from mkobi.models.ingestion_batch import COVERAGE_KEY

        dashboard, graph = await self._make_dashboard(
            async_db_session, "probe_coverage"
        )
        await self._seed(
            async_db_session,
            dashboard.id,
            graph.id,
            {"region": "north"},
            {"revenue_sum": 1, COVERAGE_KEY: {"observed": 1}},
        )

        mismatched = await manager.find_measure_key_mismatches(
            dashboard.id, {graph.id: {"revenue_sum"}}
        )

        assert mismatched == []

    @pytest.mark.parametrize("case", ["coverage-key-only", "empty-metrics"])
    async def test_stored_row_without_measures_is_a_mismatch(
        self,
        manager: StorageManager,
        async_db_session: AsyncSession,
        case: str,
    ) -> None:
        """A stored row whose only key is the coverage key mismatches a non-empty set.

        This is the difference between "the graph has no rows yet" and "the graph
        has a row that carries no measure": only the first allows an append.
        """
        from mkobi.models.ingestion_batch import COVERAGE_KEY

        dashboard, graph = await self._make_dashboard(
            async_db_session, f"probe_no_measures_{uuid4().hex[:6]}"
        )
        metrics = {COVERAGE_KEY: {"observed": 1}} if case == "coverage-key-only" else {}
        await self._seed(
            async_db_session,
            dashboard.id,
            graph.id,
            {"region": "north"},
            metrics,
        )

        mismatched = await manager.find_measure_key_mismatches(
            dashboard.id, {graph.id: {"revenue_sum"}}
        )

        assert mismatched == [graph.id]

    async def test_mixed_rows_whose_union_matches_are_a_mismatch(
        self, manager: StorageManager, async_db_session: AsyncSession
    ) -> None:
        """Per-row comparison: a matching union of mixed rows is still reported."""
        dashboard, graph = await self._make_dashboard(
            async_db_session, "probe_mixed_rows"
        )
        await self._seed(
            async_db_session,
            dashboard.id,
            graph.id,
            {"region": "north"},
            {"revenue_sum": 1, "profit_sum": 2},
        )
        await self._seed(
            async_db_session,
            dashboard.id,
            graph.id,
            {"region": "south"},
            {"revenue_sum": 3},
        )

        mismatched = await manager.find_measure_key_mismatches(
            dashboard.id, {graph.id: {"revenue_sum", "profit_sum"}}
        )

        assert mismatched == [graph.id]

    async def test_only_incompatible_graphs_are_reported(
        self, manager: StorageManager, async_db_session: AsyncSession
    ) -> None:
        """A matching graph beside a mismatching one is not reported."""
        dashboard = await DashboardRepository().create(
            db=async_db_session,
            name="probe_two_graphs",
            description="measure key probe",
            template_release_id=THEISS_RELEASE_ID,
        )
        graphs = [
            await GraphRepository().create(
                db=async_db_session,
                dashboard_id=dashboard.id,
                name=f"probe_two_graphs_{index}",
                type=GraphType.TABLE,
                config={},
                dimensions=["region"],
                metrics=["revenue"],
            )
            for index in (0, 1)
        ]
        await async_db_session.commit()
        await self._seed(
            async_db_session,
            dashboard.id,
            graphs[0].id,
            {"region": "north"},
            {"revenue_sum": 1},
        )
        await self._seed(
            async_db_session,
            dashboard.id,
            graphs[1].id,
            {"region": "north"},
            {"revenue_mean": 1},
        )

        mismatched = await manager.find_measure_key_mismatches(
            dashboard.id,
            {graphs[0].id: {"revenue_sum"}, graphs[1].id: {"revenue_sum"}},
        )

        assert mismatched == [graphs[1].id]

    async def test_an_empty_expected_set_mismatches_a_stored_row(
        self, manager: StorageManager, async_db_session: AsyncSession
    ) -> None:
        """A chart that declares no metric no longer matches stored measures."""
        dashboard, graph = await self._make_dashboard(
            async_db_session, "probe_empty_expected"
        )
        await self._seed(
            async_db_session,
            dashboard.id,
            graph.id,
            {"region": "north"},
            {"revenue_sum": 1},
        )

        mismatched = await manager.find_measure_key_mismatches(
            dashboard.id, {graph.id: set()}
        )

        assert mismatched == [graph.id]

    async def test_rows_of_another_dashboard_are_never_probed(
        self, manager: StorageManager, async_db_session: AsyncSession
    ) -> None:
        """The probe is scoped to the dashboard handed to it."""
        owned, owned_graph = await self._make_dashboard(
            async_db_session, "probe_scope_owned"
        )
        other, other_graph = await self._make_dashboard(
            async_db_session, "probe_scope_other"
        )
        await self._seed(
            async_db_session,
            other.id,
            other_graph.id,
            {"region": "north"},
            {"revenue_mean": 1},
        )

        mismatched = await manager.find_measure_key_mismatches(
            owned.id, {owned_graph.id: {"revenue_sum"}}
        )

        assert mismatched == []
