"""Null-preserving aggregation and published metric coverage across members.

Every expectation here is a literal number derived by hand from the source rows
written in the test, never from the production reduction. The module exercises
the observable publication contract: the prepared record a member or the global
merge yields, and the JSONB row a reader finally sees.
"""

import gzip
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import select

from mkobi.config import get_config, ManagedBatchSettings
from mkobi.data.processing.package_batch import iter_prepared_graph_chunks, prepare_batch
from mkobi.data.storage.manager import StorageManager
from mkobi.db.models.aggregated_data import AggregatedData
from mkobi.db.models.dashboard import Dashboard
from mkobi.db.models.graphs import Graph
from mkobi.db.models.ingestion_batch import IngestionBatch
from mkobi.db.models.user import User
from mkobi.models.enums import (
    ErrorCode,
    FileExtensionEnum,
    GraphType,
    IngestionBatchStatus as State,
    UserRole,
)
from mkobi.models.ingestion_batch import (
    BatchCreateRequest,
    BatchInput,
    PreparedAggregateRecord,
    coverage_of,
)
from mkobi.services.ingestion_batch_service import IngestionBatchService
from mkobi.services.managed_dashboard_guard import ManagedDashboardGuard
from mkobi.utils.exceptions import AppException
from mkobi.workers.ingestion_batch_worker import run_ingestion_batch
from tests.dashboard_packages import test_package_lifecycle as lifecycle
from tests.dashboard_packages.test_batch_preparation import batch_input, input_bytes
from tests.dashboard_packages.test_theiss_preprocessing import source_row

package_env = lifecycle.package_env

BLANK = ""
MEASURES = ("RtgPerSum", "StandRtgPerSum", "SalesRtgPerSum", "StandSalesRtgPerSum")


_TARGET_CHART_ID = "annual-brand-volume"


def _records_by_date(result, staging) -> dict[str, dict[str, Any]]:
    """Every merged record of the daily-base chart, keyed by its retained date."""
    target = next(
        graph.graph_id for graph in result.graphs if graph.chart_id == _TARGET_CHART_ID
    )
    return {
        record.dims["date"]: record.model_dump()
        for chunk in iter_prepared_graph_chunks(result, staging, 50)
        if chunk.graph_id == target
        for record in chunk.records
    }


def _prepare(tmp_path, member_rows):
    inputs = batch_input(tmp_path, member_rows)
    return inputs, prepare_batch(*inputs, ManagedBatchSettings())


def _row(**changes: str | None) -> dict[str, str | None]:
    """A source row whose four ratings and duration are blank unless changed."""
    blank = {
        "RtgPerSum": BLANK,
        "StandRtgPerSum": BLANK,
        "SalesRtgPerSum": BLANK,
        "StandSalesRtgPerSum": BLANK,
        "adStandardDuration": BLANK,
    }
    return source_row(**(blank | changes))


def test_all_null_measure_is_null_not_zero(tmp_path):
    """A group whose declared numeric cells are all blank is unobserved, not zero."""
    inputs, result = _prepare(tmp_path, [[_row()]])
    records = _records_by_date(result, inputs[2])
    assert list(records) == ["2024-01-03"]
    metrics = records["2024-01-03"]["metrics"]
    assert all(metrics[name] is None for name in MEASURES)
    assert metrics["RtgPerSum"] != 0.0
    coverage = metrics["__mkobi_coverage"]
    assert coverage["measures"]["RtgPerSum"] == {"observed": 0}
    assert coverage["pairs"]["RtgPerSum__StandRtgPerSum"] == {
        "joint_observed": 0, "raw_sum": None, "standard_sum": None,
    }


def test_mixed_group_sums_only_observations(tmp_path):
    """A mixed group sums the supplied cells and counts exactly those."""
    rows = [
        [
            _row(RtgPerSum="10", StandRtgPerSum=BLANK),
            _row(RtgPerSum="32,5", StandRtgPerSum="1,5"),
        ]
    ]
    inputs, result = _prepare(tmp_path, rows)
    metrics = _records_by_date(result, inputs[2])["2024-01-03"]["metrics"]
    assert metrics["RtgPerSum"] == 42.5
    assert metrics["StandRtgPerSum"] == 1.5
    assert metrics["SalesRtgPerSum"] is None
    coverage = metrics["__mkobi_coverage"]
    assert coverage["eligible_facts"] == 2
    assert coverage["measures"]["RtgPerSum"] == {"observed": 2}
    assert coverage["measures"]["StandRtgPerSum"] == {"observed": 1}
    assert coverage["measures"]["SalesRtgPerSum"] == {"observed": 0}


def test_explicit_zero_is_an_observation_distinct_from_all_null(tmp_path):
    """A supplied zero is observed; an all-blank group is not."""
    inputs, result = _prepare(tmp_path, [[_row(RtgPerSum="0")]])
    metrics = _records_by_date(result, inputs[2])["2024-01-03"]["metrics"]
    assert metrics["RtgPerSum"] == 0.0
    assert metrics["StandRtgPerSum"] is None
    coverage = metrics["__mkobi_coverage"]
    assert coverage["measures"]["RtgPerSum"]["observed"] == 1
    assert coverage["measures"]["StandRtgPerSum"]["observed"] == 0


def test_jointly_observed_pair_split_survives_member_and_global_merge(tmp_path):
    """A pair is observed only where both its measures are; sums add across members."""
    rows = [
        [_row(RtgPerSum="10", StandRtgPerSum="4")],
        [
            _row(RtgPerSum="20", StandRtgPerSum=BLANK),
            _row(RtgPerSum="30", StandRtgPerSum="6"),
        ],
    ]
    inputs, result = _prepare(tmp_path, rows)
    metrics = _records_by_date(result, inputs[2])["2024-01-03"]["metrics"]
    assert metrics["RtgPerSum"] == 60.0
    assert metrics["StandRtgPerSum"] == 10.0
    coverage = metrics["__mkobi_coverage"]
    assert coverage["eligible_facts"] == 3
    assert coverage["measures"]["RtgPerSum"] == {"observed": 3}
    assert coverage["measures"]["StandRtgPerSum"] == {"observed": 2}
    pair = coverage["pairs"]["RtgPerSum__StandRtgPerSum"]
    assert pair == {"joint_observed": 2, "raw_sum": 40.0, "standard_sum": 10.0}
    assert pair["joint_observed"] <= min(
        coverage["measures"]["RtgPerSum"]["observed"],
        coverage["measures"]["StandRtgPerSum"]["observed"],
    )
    sales = coverage["pairs"]["SalesRtgPerSum__StandSalesRtgPerSum"]
    assert sales["joint_observed"] == coverage["measures"]["SalesRtgPerSum"]["observed"]


def test_v1_binding_still_refuses_a_blank_declared_number(tmp_path):
    """The rejecting processor version keeps its contract through the worker."""
    admission, claim, staging = batch_input(tmp_path, [[_row()]])
    binding = admission.context.binding.model_copy(deep=True)
    binding.processor_version = 1
    binding.snapshot.manifest.processor_version = 1
    admission = admission.model_copy(
        update={"context": admission.context.model_copy(update={"binding": binding})}
    )
    with pytest.raises(AppException) as raised:
        prepare_batch(admission, claim, staging, ManagedBatchSettings())
    assert raised.value.code == ErrorCode.VALIDATION_ERROR
    assert not list(staging.root.rglob("*.parquet"))



def test_counts_invariant_holds_with_blank_member(tmp_path):
    """Blanks are observations of a row, never an exclusion."""
    rows = [
        [_row(), source_row(Competitor="no", RtgPerSum="9")],
        [_row(RtgPerSum="7")],
    ]
    inputs, result = _prepare(tmp_path, rows)
    counts = result.counts
    assert counts.eligible_rows + counts.excluded_rows == counts.source_rows
    assert (counts.source_rows, counts.eligible_rows, counts.excluded_rows) == (3, 2, 1)
    for member in result.members:
        assert (
            member.preparation.counts.eligible_rows
            + member.preparation.counts.excluded_rows
            == member.preparation.counts.source_rows
        )


def test_nonfinite_measure_still_refused_with_nulls_allowed(tmp_path):
    """Relaxing the guard must not admit an infinite aggregate."""
    inputs = batch_input(
        tmp_path,
        [[_row(RtgPerSum="1e308"), _row(RtgPerSum="1e308")]],
    )
    with pytest.raises(AppException) as raised:
        prepare_batch(*inputs, ManagedBatchSettings())
    assert raised.value.code == ErrorCode.VALIDATION_ERROR


# --- Publication -------------------------------------------------------------


@pytest.fixture
async def managed_case(package_env, tmp_path, monkeypatch):
    maker, actor, _ = package_env
    activated = await lifecycle.activate(package_env)
    config = get_config().model_copy(deep=True)
    config.upload.temp_dir = str(tmp_path)
    service = IngestionBatchService(ManagedDashboardGuard(actor), config=config)

    async def deliver(*args, **kwargs):
        return None

    monkeypatch.setattr(
        "mkobi.services.ingestion_batch_service.ensure_batch_delivery", deliver
    )
    try:
        yield maker, service, activated, config
    finally:
        async with maker() as db:
            await db.execute(
                IngestionBatch.__table__.delete().where(
                    IngestionBatch.context["dashboard_id"].astext
                    == str(activated.dashboard_id)
                )
            )
            await db.execute(
                AggregatedData.__table__.delete().where(
                    AggregatedData.dashboard_id == activated.dashboard_id
                )
            )
            await db.commit()


async def _publish(case, rows):
    maker, service, activated, config = case
    async with maker() as db:
        status = await service.create(
            activated.dashboard_id,
            BatchCreateRequest(
                members=tuple(
                    BatchInput(filename=f"m{i}.csv.gz", extension=FileExtensionEnum.CSV_GZ)
                    for i in range(len(rows))
                )
            ),
            db,
        )
        for member, records in zip(status.members, rows, strict=True):
            payload = gzip.compress(input_bytes(records))

            async def chunks(data=payload):
                for offset in range(0, len(data), 8192):
                    yield data[offset : offset + 8192]

            await service.upload_member(
                activated.dashboard_id, status.id, member.id, chunks(),
                "application/gzip", db,
            )
        batch = await service.finalize(activated.dashboard_id, status.id, db)
    await run_ingestion_batch(batch.id, batch.generation, maker=maker, config=config)
    return batch


async def _stored_rows(case):
    maker, _, activated, _ = case
    async with maker() as db:
        return (
            await db.execute(
                select(AggregatedData.graph_id, AggregatedData.dims, AggregatedData.metrics)
                .where(AggregatedData.dashboard_id == activated.dashboard_id)
            )
        ).all()


async def test_published_row_keeps_null_and_coverage_object_verbatim(managed_case):
    """The database keeps a real JSON null and a nested object, not a string."""
    batch = await _publish(
        managed_case,
        [
            [_row(StandRtgPerSum="5")],
            [_row(RtgPerSum="12", StandRtgPerSum="6")],
        ],
    )
    maker, _, activated, _ = managed_case
    async with maker() as db:
        row = await db.get(IngestionBatch, batch.id)
        assert row is not None and row.status == State.COMPLETED
        stored = (
            await db.execute(
                select(AggregatedData.metrics).where(
                    AggregatedData.dashboard_id == activated.dashboard_id
                )
            )
        ).scalars().all()
    assert stored
    assert all(item["RtgPerSum"] == 12.0 for item in stored)
    assert all(item["StandRtgPerSum"] == 11.0 for item in stored)
    assert all(isinstance(item["__mkobi_coverage"], dict) for item in stored)
    coverage = stored[0]["__mkobi_coverage"]
    assert coverage["measures"]["RtgPerSum"] == {"observed": 1}
    assert coverage["measures"]["StandRtgPerSum"] == {"observed": 2}
    assert coverage["eligible_facts"] == 2


async def test_all_null_measure_publishes_as_json_null(managed_case):
    """A wholly blank measure reaches the reader as a JSON null, never 0.0."""
    await _publish(managed_case, [[source_row(RtgPerSum=BLANK, StandRtgPerSum=BLANK)]])
    rows = await _stored_rows(managed_case)
    assert rows
    assert all(item.metrics["RtgPerSum"] is None for item in rows)
    assert all(item.metrics["__mkobi_coverage"]["measures"]["RtgPerSum"]["observed"] == 0 for item in rows)


# --- Storage and legacy ------------------------------------------------------


@pytest.fixture
async def owned_dashboard(managed_case):
    """An owner plus the list of dashboard/graph pairs a storage test creates."""
    maker, _, _, _ = managed_case
    created: list[tuple[Any, Any]] = []
    async with maker() as db:
        owner = uuid4()
        db.add(
            User(
                id=owner,
                email=f"{owner}@owner.example.com",
                password_hash="unused",
                role=UserRole.ADMIN,
            )
        )
        await db.commit()
    try:
        yield maker, owner, created
    finally:
        async with maker() as db:
            for dashboard_id, graph_id in created:
                await db.execute(
                    AggregatedData.__table__.delete().where(
                        AggregatedData.dashboard_id == dashboard_id
                    )
                )
                await db.execute(
                    Graph.__table__.delete().where(Graph.id == graph_id)
                )
                await db.execute(
                    Dashboard.__table__.delete().where(Dashboard.id == dashboard_id)
                )
            await db.execute(User.__table__.delete().where(User.id == owner))
            await db.commit()

@asynccontextmanager
async def owned_graph(maker, owner, created) -> AsyncIterator[tuple[Any, Any, Any]]:
    """Persist one dashboard owning one graph, for the body to write into."""
    dashboard_id, graph_id = uuid4(), uuid4()
    created.append((dashboard_id, graph_id))
    async with maker() as db:
        db.add(
            Dashboard(id=dashboard_id, name=f"cov-{dashboard_id}", created_by=owner)
        )
        db.add(
            Graph(
                id=graph_id,
                dashboard_id=dashboard_id,
                name="cov graph",
                type=GraphType.BAR,
            )
        )
        await db.commit()
        yield db, dashboard_id, graph_id


COVERAGE = {
    "eligible_facts": 2,
    "measures": {
        "RtgPerSum": {"observed": 0},
        "StandRtgPerSum": {"observed": 1},
        "SalesRtgPerSum": {"observed": 2},
        "StandSalesRtgPerSum": {"observed": 0},
    },
    "pairs": {
        "RtgPerSum__StandRtgPerSum": {
            "joint_observed": 0,
            "raw_sum": None,
            "standard_sum": None,
        },
        "SalesRtgPerSum__StandSalesRtgPerSum": {
            "joint_observed": 2,
            "raw_sum": 4.5,
            "standard_sum": 1.5,
        },
    },
}


async def _persist_metrics(maker, owner, created, metrics) -> dict[str, Any]:
    """Write one aggregate through the production storage surface and read it back."""
    async with owned_graph(maker, owner, created) as (db, dashboard_id, graph_id):
        await StorageManager(db).save_aggregates(
            dashboard_id,
            [{"graph_id": graph_id, "dims": {"date": "2024-01-03"}, "metrics": metrics}],
            clear_old=False,
        )
        await db.commit()
        stored = (
            await db.execute(
                select(AggregatedData.metrics).where(
                    AggregatedData.dashboard_id == dashboard_id
                )
            )
        ).scalar_one()
    return stored


async def test_storage_publishes_null_and_nested_coverage_verbatim(owned_dashboard):
    """``save_aggregates`` writes the null and the nested object unchanged."""
    maker, owner, created = owned_dashboard
    metrics = {
        "RtgPerSum": None,
        "StandRtgPerSum": 0.0,
        "SalesRtgPerSum": 1.5,
        "StandSalesRtgPerSum": None,
        "__mkobi_coverage": COVERAGE,
    }
    stored = await _persist_metrics(maker, owner, created, metrics)
    assert stored == metrics
    assert stored["RtgPerSum"] is None
    assert isinstance(stored["__mkobi_coverage"], dict)
    assert coverage_of(stored) is not None


async def test_legacy_record_without_coverage_publishes_and_reads_unchanged(
    owned_dashboard,
):
    """A legacy-shaped record keeps its exact stored value; no key is invented."""
    maker, owner, created = owned_dashboard
    legacy = dict(zip(MEASURES, (100.5, 50.25, 300.75, 125.125), strict=True))
    record = PreparedAggregateRecord(dims={"date": "2024-01-03"}, metrics=legacy)
    assert coverage_of(record.metrics) is None
    stored = await _persist_metrics(maker, owner, created, record.metrics)
    assert stored == legacy
    assert "__mkobi_coverage" not in stored
    assert coverage_of(stored) is None











