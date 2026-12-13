"""Synthetic service-to-worker publication through independent root sessions."""

import gzip
import json
import time
from datetime import date, timedelta
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import bindparam, column, delete, func, insert, select, text, update
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID

from mkobi.config import get_config
from mkobi.data.storage.manager import _canonicalize_dims
from mkobi.db.models.aggregated_data import AggregatedData
from mkobi.db.models.dashboard import Dashboard
from mkobi.db.models.ingestion_batch import IngestionBatch
from mkobi.db.repositories.aggregated_data_repo import AggregatedDataRepository
from mkobi.db.repositories.dashboard_filter_values_repo import (
    DashboardFilterValuesRepository,
)
from mkobi.models.enums import (
    ErrorCode,
    FileExtensionEnum,
    IngestionBatchStatus as State,
    IngestionMemberStatus as MemberState,
)
from mkobi.models.ingestion_batch import COVERAGE_KEY, BatchCreateRequest, BatchInput
from mkobi.services.ingestion_batch_service import IngestionBatchService
from mkobi.services.managed_dashboard_guard import (
    ManagedDashboardGuard,
    owned_name,
    package_data_state,
)
from mkobi.workers.ingestion_batch_worker import run_ingestion_batch
from tests.dashboard_packages import (
    query_fixtures as fx,
    test_package_lifecycle as lifecycle,
)
from tests.dashboard_packages.test_batch_preparation import input_bytes
from tests.dashboard_packages.test_theiss_preprocessing import source_row

package_env = lifecycle.package_env

# --- Pre-registered APPEND-overlap performance gate --------------------------
#
# Recorded before any measurement, on the fixture built by
# ``test_overlap_check_plan_and_cost`` (10,000 stored rows per segment graph and
# 2,000 incoming rows per segment graph, six segment graphs):
#
#  * the key probe uses ``uq_aggregated_data_dashboard_graph_dims`` and the date
#    step uses ``idx_aggregated_data_dashboard_graph_date``;
#  * no sequential scan of ``aggregated_data`` appears in either plan;
#  * the check takes at most 10% of publishing a batch that carries the same
#    12,000 segment-graph keys through the real preparation/publication/options
#    path on this fixture, and at most 2.0 s absolute.
OVERLAP_MAX_WRITE_SHARE = 0.10
OVERLAP_MAX_SECONDS = 2.0
OVERLAP_STORED_ROWS_PER_GRAPH = 10_000
OVERLAP_INCOMING_ROWS_PER_GRAPH = 2_000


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
                delete(IngestionBatch).where(
                    IngestionBatch.context["dashboard_id"].astext
                    == str(activated.dashboard_id)
                )
            )
            await db.commit()


async def admit(case, rows):
    maker, service, activated, _ = case
    async with maker() as db:
        status = await service.create(
            activated.dashboard_id,
            BatchCreateRequest(
                members=tuple(
                    BatchInput(
                        filename=f"member{i}.csv.gz", extension=FileExtensionEnum.CSV_GZ
                    )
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
                activated.dashboard_id,
                status.id,
                member.id,
                chunks(),
                "application/gzip",
                db,
            )
        return await service.finalize(activated.dashboard_id, status.id, db)


async def status_of(case, batch_id):
    maker, service, activated, _ = case
    async with maker() as db:
        return await service.status(activated.dashboard_id, batch_id, db)


async def run(case, batch):
    maker, _, _, config = case
    await run_ingestion_batch(batch.id, batch.generation, maker=maker, config=config)
    return await status_of(case, batch.id)


async def snapshot(case):
    maker, _, activated, _ = case
    async with maker() as db:
        rows = (
            await db.execute(
                select(
                    AggregatedData.graph_id, AggregatedData.dims, AggregatedData.metrics
                )
                .where(AggregatedData.dashboard_id == activated.dashboard_id)
                .order_by(AggregatedData.id)
            )
        ).all()
        dashboard = await db.get(Dashboard, activated.dashboard_id)
        values = await DashboardFilterValuesRepository().get_filter_values(
            activated.dashboard_id,
            owned_name(activated.dashboard_id, "profile-year"),
            db,
        )
        return rows, package_data_state(dashboard.config), values


async def test_synthetic_service_worker_two_members_publish_all_graphs_and_years(
    managed_case, monkeypatch
):
    import sys

    errors = []
    monkeypatch.setattr(
        "mkobi.workers.ingestion_batch_worker.logger.warning",
        lambda *a, **k: errors.append(sys.exception()),
    )
    batch = await admit(
        managed_case,
        [
            [source_row(RtgPerSum="100")],
            [
                source_row(RtgPerSum="150"),
                source_row(researchDate="2025-01-15", RtgPerSum="7"),
            ],
        ],
    )
    assert batch.status == State.QUEUED and batch.progress < 100
    result = await run(managed_case, batch)
    assert not errors, repr(errors)
    assert result.status == State.COMPLETED
    assert result.progress == 100 and result.prepared_members == 2
    assert all(m.status == "completed" for m in result.members)
    assert result.result.counts.source_rows == 3
    rows, state, years = await snapshot(managed_case)
    assert len(rows) == 16
    assert {row.metrics["RtgPerSum"] for row in rows} == {250, 7}
    assert years == ["2024", "2025"]
    assert state.published_revision == 1
    assert all("year" not in row.dims for row in rows)
    # Managed option keys stay the package-owned name; the raw control field has
    # no option row, so the standalone resolver's key cannot leak in.
    maker, _, activated, _ = managed_case
    async with maker() as db:
        raw_field_values = await DashboardFilterValuesRepository().get_filter_values(
            activated.dashboard_id, "year", db
        )
    assert raw_field_values == []


async def test_collapsed_shared_graph_publishes_each_key_once_and_rebuilds_options(
    managed_case, monkeypatch
):
    """A shared stored graph is published once per key and its options rebuild.

    G01-G04 declare one stored graph, so a batch must write the base grain once
    per graph id rather than once per chart, and the option vocabularies must
    rebuild from the shared row without a chart-id ``KeyError``.
    """
    from mkobi.workers import ingestion_batch_worker as worker

    maker, _, activated, _ = managed_case
    graphs = activated.binding.runtime_ids.graphs
    assert len(graphs) == 8
    shared = graphs["annual-brand-volume"]
    writes: list[tuple[object, str]] = []
    original = worker.StorageManager.save_aggregates

    async def record(store, dashboard_id, aggregates, **kwargs):
        writes.extend(
            (item["graph_id"], json.dumps(item["dims"], sort_keys=True))
            for item in aggregates
        )
        return await original(store, dashboard_id, aggregates, **kwargs)

    monkeypatch.setattr(worker.StorageManager, "save_aggregates", record)
    result = await run(managed_case, await admit(managed_case, [_dated_rows(3)]))
    assert result.status == State.COMPLETED
    # At the write boundary there is never more than one record per
    # (graph_id, dims), so no write can hit "cannot affect row a second time".
    assert writes
    assert len(writes) == len(set(writes))
    # The shared graph holds one row per distinct key -- three, not twelve.
    async with maker() as db:
        shared_rows = (
            await db.scalars(
                select(AggregatedData).where(
                    AggregatedData.dashboard_id == activated.dashboard_id,
                    AggregatedData.graph_id == shared,
                )
            )
        ).all()
    assert len(shared_rows) == 3
    # Option vocabularies rebuilt from the shared graph without a chart-id KeyError.
    async with maker() as db:
        repo = DashboardFilterValuesRepository()
        audience = await repo.get_filter_values(
            activated.dashboard_id,
            owned_name(activated.dashboard_id, "audience"),
            db,
        )
        years = await repo.get_filter_values(
            activated.dashboard_id,
            owned_name(activated.dashboard_id, "profile-year"),
            db,
        )
    assert audience == ["Adults"]
    assert years == ["2020"]


async def test_managed_publication_stores_only_additive_components(managed_case):
    """The stored metric keys are exactly the declared measures plus coverage.

    No finished share, average, AWW or standard deviation is persisted, so the
    additive merge can never sum a derived value.
    """
    maker, _, activated, _ = managed_case
    result = await run(managed_case, await admit(managed_case, [[source_row()]]))
    assert result.status == State.COMPLETED
    measure_ids = {
        measure.id for measure in activated.binding.snapshot.metrics.measures
    }
    async with maker() as db:
        stored = (
            await db.scalars(
                select(AggregatedData.metrics).where(
                    AggregatedData.dashboard_id == activated.dashboard_id
                )
            )
        ).all()
    assert stored
    for metrics in stored:
        assert set(metrics) == measure_ids | {COVERAGE_KEY}


async def test_second_overlapping_managed_batch_adds_on_confirmation(managed_case):
    """A confirmed overlapping batch adds to the stored components (managed only)."""
    from mkobi.models.ingestion_batch import BatchLoadRequest

    maker, service, activated, _ = managed_case
    first = await run(
        managed_case, await admit(managed_case, [[source_row(RtgPerSum="100")]])
    )
    assert first.status == State.COMPLETED
    incoming = await admit(managed_case, [[source_row(RtgPerSum="50")]])
    warned = await run(managed_case, incoming)
    # The task-328 gate still holds: an overlapping batch pauses before publication.
    assert warned.status == State.AWAITING_CONFIRMATION
    async with maker() as db:
        queued = await service.load(
            activated.dashboard_id,
            incoming.id,
            BatchLoadRequest(
                generation=warned.generation,
                warning_revision=warned.warning_revision,
                report_digest=warned.overlap.digest if warned.overlap else None,
            ),
            db,
        )
    completed = await run(managed_case, queued)
    assert completed.status == State.COMPLETED
    base = activated.binding.runtime_ids.graphs["annual-brand-volume"]
    async with maker() as db:
        metrics = await db.scalar(
            select(AggregatedData.metrics).where(
                AggregatedData.dashboard_id == activated.dashboard_id,
                AggregatedData.graph_id == base,
            )
        )
    # 100 + 50, not the replacement 50, with both facts counted.
    assert metrics["RtgPerSum"] == 150.0
    assert metrics[COVERAGE_KEY]["measures"]["RtgPerSum"]["observed"] == 2


async def test_append_anyway_adds_to_the_matched_key(managed_case):
    """A confirmed batch adds to the matched key: 42 + 1 = 43, not 1, no new row."""
    from mkobi.models.ingestion_batch import BatchLoadRequest

    maker, service, activated, _ = managed_case
    first = await run(
        managed_case, await admit(managed_case, [[source_row(RtgPerSum="42")]])
    )
    assert first.status == State.COMPLETED
    base = activated.binding.runtime_ids.graphs["annual-brand-volume"]
    async with maker() as db:
        before_count = await db.scalar(
            select(func.count())
            .select_from(AggregatedData)
            .where(
                AggregatedData.dashboard_id == activated.dashboard_id,
                AggregatedData.graph_id == base,
            )
        )
        before_metrics = await db.scalar(
            select(AggregatedData.metrics).where(
                AggregatedData.dashboard_id == activated.dashboard_id,
                AggregatedData.graph_id == base,
            )
        )
    assert before_count == 1
    assert before_metrics["RtgPerSum"] == 42.0

    incoming = await admit(managed_case, [[source_row(RtgPerSum="1")]])
    warned = await run(managed_case, incoming)
    assert warned.status == State.AWAITING_CONFIRMATION and warned.overlap is not None
    async with maker() as db:
        queued = await service.load(
            activated.dashboard_id,
            incoming.id,
            BatchLoadRequest(
                generation=warned.generation,
                warning_revision=warned.warning_revision,
                report_digest=warned.overlap.digest,
            ),
            db,
        )
    completed = await run(managed_case, queued)
    assert completed.status == State.COMPLETED

    rows, state, _ = await snapshot(managed_case)
    base_rows = [row for row in rows if row.graph_id == base]
    # The key was added to, not replaced: one row, holding 42 + 1.
    assert len(base_rows) == before_count
    assert [row.metrics["RtgPerSum"] for row in base_rows] == [43.0]
    # The publication advanced the revision by exactly one.
    assert state.published_revision == 2


async def test_publication_gate_runs_once_and_skips_the_probe_on_empty_graphs(
    managed_case, monkeypatch
):
    """The emptiness gate runs once per publication, not once per flush.

    Every mapped graph receives three rows while ``chunk_rows`` and the flush
    ceiling are both forced to two, so each graph is written in more than one
    flush of a single publication. The gate must still be evaluated exactly once
    (it is a statement about the transaction start, threaded down from
    ``publish_prepared``), and because every graph was empty at start no
    stored-row probe may run at all.
    """
    from mkobi.data.storage import manager as manager_module
    from mkobi.workers import ingestion_batch_worker as worker

    _, _, _, config = managed_case
    config.managed_batch = config.managed_batch.model_copy(update={"chunk_rows": 2})
    monkeypatch.setattr(worker, "PUBLICATION_ROWS_PER_WRITE", 2)

    gate_calls: list[frozenset] = []
    original_gate = worker.graphs_empty_at_start

    async def gate(db, dashboard_id, graph_ids):
        result = await original_gate(db, dashboard_id, graph_ids)
        gate_calls.append(result)
        return result

    monkeypatch.setattr(worker, "graphs_empty_at_start", gate)

    probe_calls: list[list] = []
    original_probe = manager_module.StorageManager._existing_metrics_by_key

    async def probe(self, dashboard_id, aggregates):
        probe_calls.append([item["graph_id"] for item in aggregates])
        return await original_probe(self, dashboard_id, aggregates)

    monkeypatch.setattr(
        manager_module.StorageManager, "_existing_metrics_by_key", probe
    )

    calls = _record_saves(worker, monkeypatch)
    result = await run(managed_case, await admit(managed_case, [_dated_rows(3)]))

    assert result.status == State.COMPLETED
    written = _rows_per_graph(calls)
    # More than one flush per graph really happened, with every graph's rows
    # written exactly once.
    assert set(written.values()) == {3}
    assert max(rows for rows, _graph in calls) <= 2
    assert len(calls) > len(written)
    # The gate evaluated once for the one publication and proved the whole batch
    # graph set empty at start.
    assert len(gate_calls) == 1
    assert set(gate_calls[0]) == set(written)
    # A fresh import never probes the store.
    assert probe_calls == []


async def test_populated_graph_still_probes_and_merges_through_the_gate(
    managed_case, monkeypatch
):
    """The negative control: a populated graph answers "not empty" and still merges.

    If the gate ever skipped a graph that held stored rows, its probe would not
    run and its additive contribution would be written as the incoming value
    instead of the sum. The gate's answer, the probe count and the merged totals
    are all asserted so the skip cannot pass by disabling merging.
    """
    from mkobi.data.storage import manager as manager_module
    from mkobi.models.ingestion_batch import BatchLoadRequest
    from mkobi.workers import ingestion_batch_worker as worker

    maker, service, activated, _ = managed_case
    base = activated.binding.runtime_ids.graphs["annual-brand-volume"]
    first = await run(
        managed_case, await admit(managed_case, [[source_row(RtgPerSum="100")]])
    )
    assert first.status == State.COMPLETED

    gate_calls: list[frozenset] = []
    original_gate = worker.graphs_empty_at_start

    async def gate(db, dashboard_id, graph_ids):
        result = await original_gate(db, dashboard_id, graph_ids)
        gate_calls.append(result)
        return result

    monkeypatch.setattr(worker, "graphs_empty_at_start", gate)

    probe_calls: list[list] = []
    original_probe = manager_module.StorageManager._existing_metrics_by_key

    async def probe(self, dashboard_id, aggregates):
        probe_calls.append([item["graph_id"] for item in aggregates])
        return await original_probe(self, dashboard_id, aggregates)

    monkeypatch.setattr(
        manager_module.StorageManager, "_existing_metrics_by_key", probe
    )

    incoming = await admit(managed_case, [[source_row(RtgPerSum="50")]])
    warned = await run(managed_case, incoming)
    assert warned.status == State.AWAITING_CONFIRMATION
    async with maker() as db:
        queued = await service.load(
            activated.dashboard_id,
            incoming.id,
            BatchLoadRequest(
                generation=warned.generation,
                warning_revision=warned.warning_revision,
                report_digest=warned.overlap.digest if warned.overlap else None,
            ),
            db,
        )
    completed = await run(managed_case, queued)
    assert completed.status == State.COMPLETED

    # One publication, one gate evaluation, and the populated graph is not in
    # the set it answers "empty" -- so its probe cannot be skipped.
    assert len(gate_calls) == 1
    assert base not in gate_calls[0]
    assert any(base in ids for ids in probe_calls)
    async with maker() as db:
        metrics = await db.scalar(
            select(AggregatedData.metrics).where(
                AggregatedData.dashboard_id == activated.dashboard_id,
                AggregatedData.graph_id == base,
            )
        )
    # 100 + 50, not the replacement 50, with both facts counted.
    assert metrics["RtgPerSum"] == 150.0
    assert metrics[COVERAGE_KEY]["measures"]["RtgPerSum"]["observed"] == 2


async def test_additive_merge_cost_beside_a_replace_control(managed_case, monkeypatch):
    """Record merge, publication and lock-held seconds beside a replace control.

    Measured on this fixture (one confirmed overlapping batch of a single fact
    merged onto an existing publication): merge 0.013 s, publication 0.679 s,
    lock held 0.358 s; the storage control on one key measured 0.0017 s REPLACE
    against 0.0062 s ADDITIVE. The merge is a bounded read+combine, a small
    fraction of the publication and well under it.
    """
    from mkobi.data.storage import manager as manager_module
    from mkobi.models.enums import AggregateMergePolicy
    from mkobi.models.ingestion_batch import BatchLoadRequest
    from mkobi.workers import ingestion_batch_worker as worker

    maker, service, activated, _ = managed_case
    first = await run(managed_case, await admit(managed_case, [[source_row()]]))
    assert first.status == State.COMPLETED

    merge_seconds: list[float] = []
    original_merge = manager_module.StorageManager._merge_additive_chunk

    async def timed_merge(self, *args, **kwargs):
        started = time.perf_counter()
        try:
            return await original_merge(self, *args, **kwargs)
        finally:
            merge_seconds.append(time.perf_counter() - started)

    monkeypatch.setattr(
        manager_module.StorageManager, "_merge_additive_chunk", timed_merge
    )

    lock_seconds: list[float] = []
    original_publish = worker.publish_prepared

    async def timed_publish(*args, **kwargs):
        started = time.perf_counter()
        try:
            return await original_publish(*args, **kwargs)
        finally:
            lock_seconds.append(time.perf_counter() - started)

    monkeypatch.setattr(worker, "publish_prepared", timed_publish)

    incoming = await admit(managed_case, [[source_row(RtgPerSum="50")]])
    warned = await run(managed_case, incoming)
    assert warned.status == State.AWAITING_CONFIRMATION
    async with maker() as db:
        queued = await service.load(
            activated.dashboard_id,
            incoming.id,
            BatchLoadRequest(
                generation=warned.generation,
                warning_revision=warned.warning_revision,
                report_digest=warned.overlap.digest if warned.overlap else None,
            ),
            db,
        )
    started = time.perf_counter()
    completed = await run(managed_case, queued)
    publication_seconds = time.perf_counter() - started
    assert completed.status == State.COMPLETED
    assert merge_seconds and lock_seconds

    # Replace control: the same document written REPLACE then ADDITIVE on one
    # scratch key of the base graph, in a rolled-back transaction.
    async with maker() as db:
        control_metrics = await db.scalar(
            select(AggregatedData.metrics).where(
                AggregatedData.dashboard_id == activated.dashboard_id,
                AggregatedData.graph_id
                == activated.binding.runtime_ids.graphs["annual-brand-volume"],
            )
        )
    control = [
        {
            "graph_id": activated.binding.runtime_ids.graphs["annual-brand-volume"],
            "dims": {
                "date": "1999-01-01",
                "audience": "Adults",
                "category": "Clean category",
                "advertiser": "Clean advertiser",
                "brand": "Clean brand",
            },
            "metrics": control_metrics,
        }
    ]
    async with maker() as db:
        store = worker.StorageManager(db)
        await store.save_aggregates(activated.dashboard_id, control, clear_old=False)
        started = time.perf_counter()
        await store.save_aggregates(activated.dashboard_id, control, clear_old=False)
        replace_seconds = time.perf_counter() - started
        started = time.perf_counter()
        await store.save_aggregates(
            activated.dashboard_id,
            control,
            clear_old=False,
            merge=AggregateMergePolicy.ADDITIVE,
        )
        additive_seconds = time.perf_counter() - started
        await db.rollback()

    timings = {
        "merge_seconds": sum(merge_seconds),
        "publication_seconds": publication_seconds,
        "lock_seconds": sum(lock_seconds),
        "replace_control_seconds": replace_seconds,
        "additive_control_seconds": additive_seconds,
    }
    assert timings["merge_seconds"] > 0
    assert timings["publication_seconds"] > 0
    assert timings["lock_seconds"] > 0
    assert timings["replace_control_seconds"] >= 0
    assert timings["additive_control_seconds"] >= 0
    # The merge is a bounded read+combine, not a second publication.
    assert timings["merge_seconds"] < timings["publication_seconds"]


async def test_overlap_load_reprepares_upserts_once_and_preserves_absent_keys(
    managed_case,
):
    from mkobi.models.ingestion_batch import BatchLoadRequest

    maker, service, activated, _ = managed_case
    first = await run(
        managed_case,
        await admit(
            managed_case,
            [
                [
                    source_row(RtgPerSum="100"),
                    source_row(brandName_clean="Retained", RtgPerSum="8"),
                    source_row(researchDate="2023-01-01", RtgPerSum="9"),
                ]
            ],
        ),
    )
    incoming = await admit(
        managed_case, [[source_row(RtgPerSum="100")], [source_row(RtgPerSum="150")]]
    )
    warned = await run(managed_case, incoming)
    assert warned.status == State.AWAITING_CONFIRMATION and warned.progress < 100
    before = await snapshot(managed_case)
    async with maker() as db:
        queued = await service.load(
            activated.dashboard_id,
            incoming.id,
            BatchLoadRequest(
                generation=warned.generation,
                warning_revision=warned.warning_revision,
                report_digest=warned.overlap.digest if warned.overlap else None,
            ),
            db,
        )
    assert queued.generation == warned.generation + 1 and queued.prepared_members == 0
    completed = await run(managed_case, queued)
    rows, state, _ = await snapshot(managed_case)
    assert completed.status == State.COMPLETED and state.published_revision == 2
    # Additive merge: the overlapping key adds (100 + 250 from the two-member
    # batch) while the absent keys keep their values. Replace would show 250.
    assert {r.metrics["RtgPerSum"] for r in rows} == {350, 8, 9}
    assert len(rows) == len(before[0]) == 24
    assert (await status_of(managed_case, first.id)).result == first.result


async def test_completed_publication_is_not_merged_again_on_a_same_generation_rerun(
    managed_case, monkeypatch
):
    """A completed batch cannot be re-run: no second merge, identical values.

    At-most-once is the claim's job: a ``COMPLETED`` batch fails
    ``claim_execution``, so a redelivery or a restarted worker at the same
    generation writes nothing and leaves every aggregate value unchanged.
    """
    from mkobi.data.storage.manager import StorageManager

    maker, _, activated, _ = managed_case
    batch = await admit(managed_case, [[source_row(RtgPerSum="100")]])
    completed = await run(managed_case, batch)
    assert completed.status == State.COMPLETED
    before = await snapshot(managed_case)

    writes: list[int] = []
    original = StorageManager.save_aggregates

    async def record(self, *args, **kwargs):
        writes.append(1)
        return await original(self, *args, **kwargs)

    monkeypatch.setattr(StorageManager, "save_aggregates", record)
    # The same batch+generation is redelivered / the worker is restarted.
    retried = await run(managed_case, batch)
    assert retried.status == State.COMPLETED
    assert writes == [], "a completed batch must never write its merge again"
    assert await snapshot(managed_case) == before


async def test_merge_and_completion_share_one_publication_transaction(managed_case):
    """No separate commit exists between the aggregate merge and completion.

    A future change that commits the merge separately would insert a commit
    between the aggregate ``INSERT`` and the completion ``UPDATE``, failing this
    assertion.
    """
    from sqlalchemy import event

    maker, _, _, _ = managed_case
    engine = maker.kw["bind"].sync_engine
    timeline: list[tuple[str, str]] = []

    def on_sql(conn, cursor, statement, parameters, context, executemany):
        timeline.append(("sql", statement.lower()))

    def on_commit(conn):
        timeline.append(("commit", ""))

    def on_rollback(conn):
        timeline.append(("rollback", ""))

    event.listen(engine, "before_cursor_execute", on_sql)
    event.listen(engine, "commit", on_commit)
    event.listen(engine, "rollback", on_rollback)
    try:
        batch = await admit(managed_case, [[source_row(RtgPerSum="100")]])
        completed = await run(managed_case, batch)
    finally:
        event.remove(engine, "before_cursor_execute", on_sql)
        event.remove(engine, "commit", on_commit)
        event.remove(engine, "rollback", on_rollback)
    assert completed.status == State.COMPLETED

    merge_at = next(
        index
        for index, (kind, statement) in enumerate(timeline)
        if kind == "sql" and "insert into aggregated_data" in statement
    )
    commit_after = next(
        index
        for index in range(merge_at, len(timeline))
        if timeline[index][0] == "commit"
    )
    window = timeline[merge_at:commit_after]
    assert not [entry for entry in window if entry[0] in ("commit", "rollback")], window
    completion = [
        statement
        for kind, statement in window
        if kind == "sql"
        and "update ingestion_batches" in statement
        and "status" in statement
    ]
    assert completion, window


# --- APPEND overlap detection and the three-level gate (task 329) ------------
#
# The detector classifies the overlap and persists the report. The publication
# gate is narrowed to the levels: Level 1 publishes silently, Level 2 publishes
# with a persisted notice and no confirmation, and Level 3 stops in
# AWAITING_CONFIRMATION and is loaded additively after `Append anyway`. No level
# refuses a batch, and Level 2 can auto-proceed only because task 327's additive
# merge is in place.


async def overlap_report_of(case, batch_id):
    """Read the persisted JSONB report straight from the batch row."""
    maker, _, _, _ = case
    async with maker() as db:
        return await db.scalar(
            select(IngestionBatch.overlap_report).where(IngestionBatch.id == batch_id)
        )


def _base_collision_row() -> dict[str, str | None]:
    """Same stored base key as ``source_row()`` but every segment value differs."""
    return source_row(
        RtgPerSum="11",
        adStandardDuration="99",
        adTypeName="OtherType",
        adDistributionTypeName="OtherDistribution",
        adPrimeTimeStatusName="Prime",
        adPositionTypeName="Second",
        tvCompanyName="Other Channel (HD)",
    )


async def test_level_one_publishes_silently_and_persists_a_none_report(managed_case):
    """No represented date: the batch proceeds and the report says Level 1."""
    maker, _, activated, _ = managed_case
    batch = await admit(managed_case, [[source_row()]])
    assert await overlap_report_of(managed_case, batch.id) is None
    result = await run(managed_case, batch)
    assert result.status == State.COMPLETED
    report = await overlap_report_of(managed_case, batch.id)
    assert report["level"] == "none"
    assert report["confirmation_required"] is False
    assert report["overlapping_dates"] == []
    assert report["aggregate_rows"]["matching"] == 0
    graph_rows = report["aggregate_rows"]["per_graph"]
    assert len(graph_rows) == 6
    assert all(row["incoming"] == 1 for row in graph_rows)
    assert all(row["matching"] == 0 and row["new"] == 1 for row in graph_rows)
    assert report["aggregate_rows"]["incoming"] == 6
    assert set(report["excluded_chart_ids"]) == {
        "annual-brand-volume",
        "annual-brand-share",
        "brand-year-comparison",
        "weekly-brand-comparison",
        "weekly-weight-scatter",
    }
    rows, state, _ = await snapshot(managed_case)
    assert rows and state.published_revision == 1


async def test_level_two_base_collision_proceeds_with_a_notice(managed_case):
    """Date overlap without a segment-key match is a Level 2 notice, not a stop.

    The incoming row shares the stored base-graph key but every segment value
    differs, so no segment graph matches. The batch proceeds without a decision
    and persists the report as an informational notice.
    """
    first = await run(managed_case, await admit(managed_case, [[source_row()]]))
    assert first.status == State.COMPLETED
    before = await snapshot(managed_case)
    batch = await admit(managed_case, [[_base_collision_row()]])
    result = await run(managed_case, batch)
    assert result.status == State.COMPLETED
    report = await overlap_report_of(managed_case, batch.id)
    assert report["level"] == "date_overlap"
    assert report["confirmation_required"] is False
    assert report["overlapping_dates"] == ["2024-01-03"]
    totals = report["aggregate_rows"]
    assert totals["matching"] == 0
    assert totals["incoming"] == totals["new"] == 6
    graph_rows = report["aggregate_rows"]["per_graph"]
    assert len(graph_rows) == 6
    assert all(
        row["matching"] == 0 and row["new"] == row["incoming"] for row in graph_rows
    )
    # It published: the base collision added to the existing row (additive merge).
    after = await snapshot(managed_case)
    assert after != before


async def test_level_three_segment_match_is_reported_and_still_gated(managed_case):
    """A segment-graph key match is Level 3; the report counts rows, not facts."""
    first = await run(managed_case, await admit(managed_case, [[source_row()]]))
    assert first.status == State.COMPLETED
    before = await snapshot(managed_case)
    batch = await admit(managed_case, [[source_row(RtgPerSum="150")]])
    result = await run(managed_case, batch)
    assert result.status == State.AWAITING_CONFIRMATION
    report = await overlap_report_of(managed_case, batch.id)
    assert report["level"] == "key_overlap"
    assert report["confirmation_required"] is True
    totals = report["aggregate_rows"]
    assert (
        totals["incoming"] == totals["matching"] == totals["new"] + totals["matching"]
    ), [
        (
            row["chart_id"],
            row["incoming"],
            row["matching"],
            row["new"],
            row["identical"],
        )
        for row in totals["per_graph"]
    ]
    assert totals["matching"] == 6
    assert totals["identical"] == 0
    graph_rows = report["aggregate_rows"]["per_graph"]
    assert len(graph_rows) == 6
    assert {row["matching"] for row in graph_rows} == {1}
    assert {row["identical"] for row in graph_rows} == {0}
    assert await snapshot(managed_case) == before


async def test_cancel_from_the_warning_writes_nothing(managed_case):
    """Cancel from the Level 3 warning moves the batch to cancelled and writes nothing.

    The stored aggregate rows, the published revision and the reset epoch are all
    identical to the pre-cancel state, because the cancel endpoint only settles
    the batch row.
    """
    maker, service, activated, _ = managed_case
    first = await run(
        managed_case, await admit(managed_case, [[source_row(RtgPerSum="100")]])
    )
    assert first.status == State.COMPLETED
    incoming = await admit(managed_case, [[source_row(RtgPerSum="50")]])
    warned = await run(managed_case, incoming)
    assert warned.status == State.AWAITING_CONFIRMATION
    before = await snapshot(managed_case)
    before_revision = before[1].published_revision
    before_epoch = before[1].reset_epoch

    async with maker() as db:
        cancelled = await service.cancel(activated.dashboard_id, incoming.id, db)
    assert cancelled.status == State.CANCELLED

    after = await snapshot(managed_case)
    assert after[0] == before[0]
    assert after[1].published_revision == before_revision
    assert after[1].reset_epoch == before_epoch


async def test_identical_rows_compare_the_whole_metrics_document(managed_case):
    """A republished identical fact matches and is identical; a changed sum is not."""
    first = await run(managed_case, await admit(managed_case, [[source_row()]]))
    assert first.status == State.COMPLETED
    identical = await run(
        managed_case,
        await admit(managed_case, [[source_row()]]),
    )
    assert identical.status == State.AWAITING_CONFIRMATION
    report = await overlap_report_of(managed_case, identical.id)
    assert report["level"] == "key_overlap"
    assert report["aggregate_rows"]["matching"] == 6
    assert report["aggregate_rows"]["identical"] == 6
    assert {row["identical"] for row in report["aggregate_rows"]["per_graph"]} == {1}
    # A different supplied sum shares the key but is not identical.
    changed = await run(
        managed_case,
        await admit(managed_case, [[source_row(RtgPerSum="150")]]),
    )
    assert changed.status == State.AWAITING_CONFIRMATION
    changed_report = await overlap_report_of(managed_case, changed.id)
    assert changed_report["aggregate_rows"]["matching"] == 6
    assert changed_report["aggregate_rows"]["identical"] == 0


async def test_identical_counts_never_change_the_level(managed_case):
    """Same keys and totals decide the level; only the `identical` diagnostic moves."""
    from mkobi.models.ingestion_batch import overlap_report_digest

    first = await run(
        managed_case, await admit(managed_case, [[source_row(RtgPerSum="100")]])
    )
    assert first.status == State.COMPLETED
    identical = await run(
        managed_case, await admit(managed_case, [[source_row(RtgPerSum="100")]])
    )
    changed = await run(
        managed_case, await admit(managed_case, [[source_row(RtgPerSum="150")]])
    )
    assert identical.status == State.AWAITING_CONFIRMATION
    assert changed.status == State.AWAITING_CONFIRMATION
    identical_report = await overlap_report_of(managed_case, identical.id)
    changed_report = await overlap_report_of(managed_case, changed.id)
    # Same level and matching totals; the exact-equality count differs.
    assert identical_report["level"] == changed_report["level"] == "key_overlap"
    assert identical_report["aggregate_rows"]["matching"] == 6
    assert changed_report["aggregate_rows"]["matching"] == 6
    assert identical_report["aggregate_rows"]["identical"] == 6
    assert changed_report["aggregate_rows"]["identical"] == 0
    # The diagnostic never enters the confirmation digest: the decision is the
    # same, so the digest the user would confirm is the same.
    assert overlap_report_digest(identical_report) == overlap_report_digest(
        changed_report
    )


def test_overlap_report_digest_binds_the_decision_not_the_identical_count():
    """The digest ignores drifting `identical` but binds every decision field."""
    from mkobi.models.ingestion_batch import overlap_report_digest

    report = {
        "level": "key_overlap",
        "confirmation_required": True,
        "incoming_dates": ["2024-01-03"],
        "overlapping_dates": ["2024-01-03"],
        "excluded_chart_ids": ["annual-brand-volume", "weekly-weight-scatter"],
        "aggregate_rows": {
            "incoming": 6,
            "matching": 6,
            "new": 0,
            "identical": 3,
            "per_graph": [
                {
                    "graph_id": "g5",
                    "chart_id": "g05",
                    "dimensions": ["date"],
                    "incoming": 1,
                    "matching": 1,
                    "new": 0,
                    "identical": 1,
                }
            ],
        },
    }
    # Drifting only the exact-equality diagnostic never changes the digest.
    drifted = json.loads(json.dumps(report))
    drifted["aggregate_rows"]["identical"] = 5
    drifted["aggregate_rows"]["per_graph"][0]["identical"] = 0
    assert overlap_report_digest(report) == overlap_report_digest(drifted)

    # Every decision field changes it.
    def set_level(value):
        value["level"] = "date_overlap"

    def add_incoming_date(value):
        value["incoming_dates"].append("2024-01-04")

    def add_overlapping_date(value):
        value["overlapping_dates"].append("2024-01-04")

    def add_excluded(value):
        value["excluded_chart_ids"].append("extra")

    def clear_confirmation(value):
        value["confirmation_required"] = False

    def bump_incoming(value):
        value["aggregate_rows"]["incoming"] = 7

    def bump_matching(value):
        value["aggregate_rows"]["matching"] = 5

    mutations = {
        "level": set_level,
        "incoming_dates": add_incoming_date,
        "overlapping_dates": add_overlapping_date,
        "excluded_chart_ids": add_excluded,
        "confirmation_required": clear_confirmation,
        "incoming": bump_incoming,
        "matching": bump_matching,
    }
    base = overlap_report_digest(report)
    for name, mutate in mutations.items():
        candidate = json.loads(json.dumps(report))
        mutate(candidate)
        assert overlap_report_digest(candidate) != base, name


async def test_segment_overlap_counts_per_graph_and_missing_coverage(managed_case):
    """The repository counts aggregate rows per graph and honours coverage equality."""
    from uuid import uuid4

    from mkobi.db.repositories.aggregated_data_repo import AggregatedDataRepository

    maker, _, activated, _ = managed_case
    runtime_ids = activated.binding.runtime_ids.graphs
    duration_graph = runtime_ids["duration-mix"]
    channel_graph = runtime_ids["channel-mix"]
    new_graph_id = uuid4()
    dims = {
        "date": "2024-01-03",
        "audience": "Adults",
        "category": "Cat",
        "advertiser": "Adv",
        "brand": "Brand",
        "duration_seconds": 10.0,
    }
    coverage = {
        "eligible_facts": 1,
        "measures": {"RtgPerSum": {"observed": 1}},
        "pairs": {},
    }
    async with maker() as db:
        db.add_all([
            AggregatedData(
                dashboard_id=activated.dashboard_id,
                graph_id=duration_graph,
                dims=dims,
                metrics={"RtgPerSum": 100.0, "__mkobi_coverage": coverage},
            ),
            AggregatedData(
                dashboard_id=activated.dashboard_id,
                graph_id=duration_graph,
                dims={**dims, "duration_seconds": 20.0},
                metrics={"RtgPerSum": 7.0},
            ),
            AggregatedData(
                dashboard_id=activated.dashboard_id,
                graph_id=channel_graph,
                dims={**dims, "channel": "C1"},
                metrics={"RtgPerSum": 8.0},
            ),
        ])
        await db.commit()
        records = [
            (duration_graph, dims, {"RtgPerSum": 100.0, "__mkobi_coverage": coverage}),
            (
                duration_graph,
                {**dims, "duration_seconds": 20.0},
                {"RtgPerSum": 7.0, "__mkobi_coverage": coverage},
            ),
            (duration_graph, {**dims, "duration_seconds": 30.0}, {"RtgPerSum": 5.0}),
            (channel_graph, dims, {"RtgPerSum": 9.0}),
            (new_graph_id, dims, {"RtgPerSum": 1.0}),
        ]
        results = {}
        for shape in ("temporary_table", "chunked"):
            rows = await AggregatedDataRepository().segment_key_overlap(
                activated.dashboard_id, records, db, shape=shape
            )
            results[shape] = {row.graph_id: row for row in rows}
        await db.rollback()

    expected = results["temporary_table"]
    assert expected == results["chunked"]
    duration = expected[duration_graph]
    assert (
        duration.incoming_rows,
        duration.matching_rows,
        duration.identical_rows,
    ) == (3, 2, 1)
    # The identical pair is exact; the stored row without coverage and the
    # incoming row with coverage differ even though the value matches.
    channel = expected[channel_graph]
    assert (channel.incoming_rows, channel.matching_rows, channel.identical_rows) == (
        1,
        0,
        0,
    )
    # A new graph with no stored rows is still counted as incoming.
    assert expected[new_graph_id] == results["chunked"][new_graph_id]
    assert (
        expected[new_graph_id].incoming_rows,
        expected[new_graph_id].matching_rows,
        expected[new_graph_id].identical_rows,
    ) == (1, 0, 0)


@pytest.mark.parametrize(
    "failure", ["member", "merge", "aggregate", "options", "completion", "lease"]
)
async def test_any_late_failure_rolls_back_all_publication_state(
    managed_case, monkeypatch, failure
):
    from datetime import timedelta

    from sqlalchemy import func, update

    from mkobi.db.repositories.ingestion_batch_repo import IngestionBatchRepository
    from mkobi.workers import ingestion_batch_worker as worker

    await run(managed_case, await admit(managed_case, [[source_row()]]))
    before = await snapshot(managed_case)
    new = source_row(researchDate="2025-01-01")
    batch = await admit(
        managed_case,
        [[new], [new | {"RtgPerSum": "bad" if failure == "member" else "1"}]],
    )
    original = worker.StorageManager.save_aggregates
    calls = 0

    async def save(store, *args, **kwargs):
        nonlocal calls
        calls += 1
        result = await original(store, *args, **kwargs)
        if failure == "merge" and calls == 1:
            raise RuntimeError("injected merge failure")
        if failure == "aggregate" and calls == 2:
            raise RuntimeError("injected aggregate failure")
        if failure == "lease":
            await store.db.execute(
                update(IngestionBatch)
                .where(IngestionBatch.id == batch.id)
                .values(lease_deadline=func.clock_timestamp() - timedelta(seconds=1))
            )
        return result

    async def fail_options(*args, **kwargs):
        raise RuntimeError("injected option failure")

    async def fail_complete(*args, **kwargs):
        return False

    monkeypatch.setattr(worker.StorageManager, "save_aggregates", save)
    if failure == "options":
        monkeypatch.setattr(worker, "rebuild_options", fail_options)
    if failure == "completion":
        monkeypatch.setattr(
            IngestionBatchRepository, "complete_publication", fail_complete
        )
    result = await run(managed_case, batch)
    assert (
        result.status == State.FAILED
        and result.result is None
        and result.progress < 100
    )
    after = await snapshot(managed_case)
    # Every aggregate value and the revision are rolled back, not just the status.
    assert after[0] == before[0]
    assert after[1].published_revision == before[1].published_revision
    assert after[1].reset_epoch == before[1].reset_epoch
    assert after == before


async def test_moved_revision_forces_reconfirmation_without_adding_values(managed_case):
    """A publication between confirmation and re-run re-pauses; nothing is added."""
    from mkobi.models.ingestion_batch import BatchLoadRequest

    maker, service, activated, _ = managed_case
    first = await run(
        managed_case, await admit(managed_case, [[source_row(RtgPerSum="100")]])
    )
    assert first.status == State.COMPLETED
    incoming = await admit(managed_case, [[source_row(RtgPerSum="50")]])
    warned = await run(managed_case, incoming)
    assert warned.status == State.AWAITING_CONFIRMATION
    assert warned.overlap is not None
    async with maker() as db:
        queued = await service.load(
            activated.dashboard_id,
            incoming.id,
            BatchLoadRequest(
                generation=warned.generation,
                warning_revision=warned.warning_revision,
                report_digest=warned.overlap.digest,
            ),
            db,
        )
    # A concurrent publication moves the revision before the confirmed re-run.
    third = await run(
        managed_case,
        await admit(
            managed_case, [[source_row(researchDate="2025-01-01", RtgPerSum="7")]]
        ),
    )
    assert third.status == State.COMPLETED
    settled = await snapshot(managed_case)

    # The confirmed re-run sees the moved revision and re-pauses instead of adding.
    rerun = await run(managed_case, queued)
    assert rerun.status == State.AWAITING_CONFIRMATION
    assert rerun.warning_revision == 2
    assert rerun.overlap is not None
    # No values were added on the superseded confirmation.
    assert await snapshot(managed_case) == settled

    # Re-confirming against the new report completes the batch additively.
    async with maker() as db:
        reloaded = await service.load(
            activated.dashboard_id,
            incoming.id,
            BatchLoadRequest(
                generation=rerun.generation,
                warning_revision=rerun.warning_revision,
                report_digest=rerun.overlap.digest,
            ),
            db,
        )
    completed = await run(managed_case, reloaded)
    assert completed.status == State.COMPLETED
    base = activated.binding.runtime_ids.graphs["annual-brand-volume"]
    async with maker() as db:
        base_rows = (
            await db.execute(
                select(AggregatedData.dims, AggregatedData.metrics).where(
                    AggregatedData.dashboard_id == activated.dashboard_id,
                    AggregatedData.graph_id == base,
                )
            )
        ).all()
    values = {row.dims["date"]: row.metrics["RtgPerSum"] for row in base_rows}
    # The 2024 key added 50 exactly once; the 2025 key kept its own value.
    assert values == {"2024-01-03": 150.0, "2025-01-01": 7.0}


async def test_moved_revision_without_remaining_keys_publishes_without_a_warning(
    managed_case,
):
    """A moved revision re-checks the keys: with no match it publishes silently."""
    maker, _, activated, _ = managed_case
    first = await run(managed_case, await admit(managed_case, [[source_row()]]))
    assert first.status == State.COMPLETED
    # A date-only overlap: shares the stored date but no segment key.
    batch = await admit(managed_case, [[_base_collision_row()]])
    # Record a confirmation taken at an older published revision on a batch that
    # matches no segment key any more: the moved revision re-checks the keys and
    # must not re-warn when none still match.
    async with maker() as db:
        await db.execute(
            update(IngestionBatch)
            .where(IngestionBatch.id == batch.id)
            .values(confirmed_revision=0)
        )
        await db.commit()
    result = await run(managed_case, batch)
    assert result.status == State.COMPLETED
    report = await overlap_report_of(managed_case, batch.id)
    assert report["level"] == "date_overlap"
    assert report["confirmation_required"] is False


async def test_reprepared_report_with_drifted_identical_keeps_confirmation_valid(
    managed_case, monkeypatch
):
    """A re-preparation that only moves the exact-equality count keeps the Load valid.

    The confirmation binds to the decision content, not to the drifting
    diagnostic, so a report whose `identical` counts moved between the user's
    decision and the re-run still publishes instead of re-pausing (the livelock).
    """
    from mkobi.models.ingestion_batch import BatchLoadRequest
    from mkobi.workers import ingestion_batch_worker as worker

    maker, service, activated, _ = managed_case
    first = await run(
        managed_case, await admit(managed_case, [[source_row(RtgPerSum="100")]])
    )
    assert first.status == State.COMPLETED
    incoming = await admit(managed_case, [[source_row(RtgPerSum="50")]])
    warned = await run(managed_case, incoming)
    assert warned.status == State.AWAITING_CONFIRMATION and warned.overlap is not None
    async with maker() as db:
        queued = await service.load(
            activated.dashboard_id,
            incoming.id,
            BatchLoadRequest(
                generation=warned.generation,
                warning_revision=warned.warning_revision,
                report_digest=warned.overlap.digest,
            ),
            db,
        )

    original = worker.detect_append_overlap

    async def drifted(*args, **kwargs):
        result = await original(*args, **kwargs)
        report = dict(result.report)
        totals = dict(report["aggregate_rows"])
        totals["identical"] = totals["identical"] + 1
        per_graph = [dict(row) for row in totals["per_graph"]]
        if per_graph:
            per_graph[0]["identical"] += 1
        totals["per_graph"] = per_graph
        report["aggregate_rows"] = totals
        return worker.AppendOverlap(
            overlapping_dates=result.overlapping_dates, report=report
        )

    monkeypatch.setattr(worker, "detect_append_overlap", drifted)
    completed = await run(managed_case, queued)
    assert completed.status == State.COMPLETED


async def test_tampered_confirmed_digest_reconfirms_without_publishing(managed_case):
    """A digest that no longer matches the recomputed decision re-pauses the batch."""
    from mkobi.models.ingestion_batch import BatchLoadRequest

    maker, service, activated, _ = managed_case
    await run(managed_case, await admit(managed_case, [[source_row(RtgPerSum="100")]]))
    incoming = await admit(managed_case, [[source_row(RtgPerSum="50")]])
    warned = await run(managed_case, incoming)
    assert warned.status == State.AWAITING_CONFIRMATION and warned.overlap is not None
    before = await snapshot(managed_case)
    async with maker() as db:
        queued = await service.load(
            activated.dashboard_id,
            incoming.id,
            BatchLoadRequest(
                generation=warned.generation,
                warning_revision=warned.warning_revision,
                report_digest=warned.overlap.digest,
            ),
            db,
        )
    # The stored confirmed digest no longer matches what the server recomputes,
    # even though the published revision did not move.
    async with maker() as db:
        await db.execute(
            update(IngestionBatch)
            .where(IngestionBatch.id == incoming.id)
            .values(confirmed_report_digest="stale-digest")
        )
        await db.commit()
    rerun = await run(managed_case, queued)
    assert rerun.status == State.AWAITING_CONFIRMATION
    assert rerun.warning_revision == warned.warning_revision
    assert await snapshot(managed_case) == before


async def _advisory_lock_rows(maker, dashboard_id):
    from mkobi.db.advisory_lock import dashboard_rebuild_lock_key

    key = dashboard_rebuild_lock_key(dashboard_id)
    async with maker() as db:
        return await db.scalar(
            text(
                "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' "
                "AND classid::bigint = :hi AND objid::bigint = :lo"
            ),
            {"hi": (key & ((1 << 64) - 1)) >> 32, "lo": key & ((1 << 32) - 1)},
        )


async def test_publication_lock_is_not_held_during_preparation_or_confirmation_wait(
    managed_case, monkeypatch
):
    """The rebuild lock is taken only inside the publication transaction."""
    import asyncio
    import threading

    from mkobi.workers import ingestion_batch_worker as worker

    maker, _, activated, config = managed_case
    first = await run(
        managed_case, await admit(managed_case, [[source_row(RtgPerSum="100")]])
    )
    assert first.status == State.COMPLETED
    batch = await admit(managed_case, [[source_row(RtgPerSum="50")]])
    entered, release = threading.Event(), threading.Event()
    original = worker.prepare_batch

    def paused(*args, **kwargs):
        entered.set()
        release.wait(10)
        return original(*args, **kwargs)

    monkeypatch.setattr(worker, "prepare_batch", paused)
    task = asyncio.create_task(
        worker.run_ingestion_batch(
            batch.id, batch.generation, maker=maker, config=config
        )
    )
    try:
        assert await asyncio.to_thread(entered.wait, 5)
        # During preparation the dashboard rebuild lock is not held.
        assert await _advisory_lock_rows(maker, activated.dashboard_id) == 0
        release.set()
        await task
    finally:
        release.set()
    paused_status = await status_of(managed_case, batch.id)
    assert paused_status.status == State.AWAITING_CONFIRMATION
    # While the batch waits for confirmation, the lock is not held either.
    assert await _advisory_lock_rows(maker, activated.dashboard_id) == 0


async def test_publication_lock_hold_and_wall_clock_recorded(managed_case, monkeypatch):
    """Record the lock-held publication duration beside the wall-clock."""
    from mkobi.workers import ingestion_batch_worker as worker

    maker, _, _, _ = managed_case
    publish_seconds: list[float] = []
    original_publish = worker.publish_prepared

    async def timed_publish(*args, **kwargs):
        started = time.perf_counter()
        try:
            return await original_publish(*args, **kwargs)
        finally:
            publish_seconds.append(time.perf_counter() - started)

    monkeypatch.setattr(worker, "publish_prepared", timed_publish)
    started = time.perf_counter()
    result = await run(
        managed_case, await admit(managed_case, [[source_row(RtgPerSum="100")]])
    )
    wall_clock = time.perf_counter() - started
    assert result.status == State.COMPLETED
    assert publish_seconds, "the publication transaction must have run"
    # The lock is held for the publication transaction, a subset of the job.
    assert 0 < publish_seconds[0] <= wall_clock + 1.0


def _aggregate_map(rows):
    """Aggregate rows keyed by ``(graph_id, dims)`` so ordering never matters."""
    return {
        (row.graph_id, json.dumps(row.dims, sort_keys=True)): json.dumps(
            row.metrics, sort_keys=True
        )
        for row in rows
    }


async def test_reset_then_import_replaces_exactly_like_a_fresh_load(managed_case):
    """Reset deletes every row; a following import equals one fresh load."""
    maker, service, activated, _ = managed_case
    loaded = await run(
        managed_case, await admit(managed_case, [[source_row(RtgPerSum="100")]])
    )
    assert loaded.status == State.COMPLETED
    fresh_rows, _, fresh_values = await snapshot(managed_case)
    assert fresh_rows

    async with maker() as db:
        cleared = await service.clear(activated.dashboard_id, db)
    assert cleared.data_state.status == "empty"
    assert cleared.data_state.reset_epoch == 1
    empty_rows, empty_state, empty_values = await snapshot(managed_case)
    assert not empty_rows and not empty_values
    assert empty_state.status == "empty" and empty_state.reset_epoch == 1

    reimported = await run(
        managed_case, await admit(managed_case, [[source_row(RtgPerSum="100")]])
    )
    assert reimported.status == State.COMPLETED
    rows, state, values = await snapshot(managed_case)
    # Exactly the fresh-load rows and values, on the new epoch.
    assert _aggregate_map(rows) == _aggregate_map(fresh_rows)
    assert values == fresh_values
    assert state.reset_epoch == 1


async def test_append_after_reset_and_load_adds_not_replaces(managed_case):
    """After RESET + LOAD, a later APPEND with the same key adds."""
    from mkobi.models.ingestion_batch import BatchLoadRequest

    maker, service, activated, _ = managed_case
    async with maker() as db:
        await service.clear(activated.dashboard_id, db)
    loaded = await run(
        managed_case, await admit(managed_case, [[source_row(RtgPerSum="100")]])
    )
    assert loaded.status == State.COMPLETED

    warned = await run(
        managed_case, await admit(managed_case, [[source_row(RtgPerSum="50")]])
    )
    assert warned.status == State.AWAITING_CONFIRMATION
    assert warned.overlap is not None
    async with maker() as db:
        queued = await service.load(
            activated.dashboard_id,
            warned.id,
            BatchLoadRequest(
                generation=warned.generation,
                warning_revision=warned.warning_revision,
                report_digest=warned.overlap.digest,
            ),
            db,
        )
    completed = await run(managed_case, queued)
    assert completed.status == State.COMPLETED
    base = activated.binding.runtime_ids.graphs["annual-brand-volume"]
    async with maker() as db:
        value = await db.scalar(
            select(AggregatedData.metrics["RtgPerSum"].astext).where(
                AggregatedData.dashboard_id == activated.dashboard_id,
                AggregatedData.graph_id == base,
            )
        )
    # 100 (from the load) + 50 (the append), not a replacement 50.
    assert float(value) == 150.0


async def test_reset_races_in_flight_publication_and_leaves_no_merged_row(
    managed_case, monkeypatch
):
    """A reset waits for an in-flight publication, then deletes its merged row."""
    import asyncio
    import threading

    from mkobi.workers import ingestion_batch_worker as worker
    from tests.dashboard_packages.test_package_concurrency import wait_for_lock_waiter

    maker, service, activated, config = managed_case
    first = await run(
        managed_case, await admit(managed_case, [[source_row(RtgPerSum="100")]])
    )
    assert first.status == State.COMPLETED
    batch = await admit(
        managed_case, [[source_row(researchDate="2025-01-01", RtgPerSum="7")]]
    )
    entered, release = threading.Event(), threading.Event()
    original = worker.store_prepared

    async def paused(*args, **kwargs):
        entered.set()
        await asyncio.to_thread(release.wait, 10)
        return await original(*args, **kwargs)

    monkeypatch.setattr(worker, "store_prepared", paused)
    publication = asyncio.create_task(
        worker.run_ingestion_batch(
            batch.id, batch.generation, maker=maker, config=config
        )
    )

    async def do_reset():
        async with maker() as db:
            return await service.clear(activated.dashboard_id, db)

    reset_task = None
    try:
        assert await asyncio.to_thread(entered.wait, 5)
        # The publication holds the lock; the reset must wait behind it.
        reset_task = asyncio.create_task(do_reset())
        await wait_for_lock_waiter(maker, activated.dashboard_id)
        assert not reset_task.done()
        release.set()
        await publication
        cleared = await reset_task
    finally:
        release.set()
        if reset_task is not None and not reset_task.done():
            reset_task.cancel()
            await asyncio.gather(reset_task, return_exceptions=True)
    assert cleared.data_state.status == "empty"
    assert cleared.data_state.reset_epoch == 1
    rows, state, _ = await snapshot(managed_case)
    # The publication's merged row does not survive the reset.
    assert not rows and state.status == "empty" and state.reset_epoch == 1


async def test_zero_eligible_preserves_data_and_immutable_history_after_clear(
    managed_case,
):
    maker, service, activated, _ = managed_case
    first = await run(managed_case, await admit(managed_case, [[source_row()]]))
    before = await snapshot(managed_case)
    empty = await run(
        managed_case,
        await admit(
            managed_case, [[source_row(Competitor="no", researchDate="broken")]]
        ),
    )
    assert (
        empty.status == State.COMPLETED
        and empty.result.counts.source_rows == empty.result.counts.excluded_rows == 1
    )
    assert empty.result.counts.eligible_rows == empty.result.counts.aggregate_rows == 0
    assert await snapshot(managed_case) == before
    async with maker() as db:
        cleared = await service.clear(activated.dashboard_id, db)
    assert (
        cleared.data_state.published_revision == 2
        and cleared.data_state.reset_epoch == 1
    )
    rows, state, years = await snapshot(managed_case)
    assert not rows and not years and state.status == "empty"
    assert (await status_of(managed_case, first.id)).result == first.result


async def test_timed_out_reader_releases_database_locks_before_drain(
    managed_case, monkeypatch
):
    import asyncio
    import threading

    from mkobi.workers import ingestion_batch_worker as worker

    maker, service, activated, config = managed_case
    config.managed_batch.db_statement_timeout_seconds = 1
    config.managed_batch.db_lock_timeout_seconds = 1
    batch = await admit(managed_case, [[source_row()]])
    entered, release = threading.Event(), threading.Event()
    original = worker.iter_prepared_graph_chunks

    def blocked(*args):
        entered.set()
        release.wait(8)
        yield from original(*args)

    monkeypatch.setattr(worker, "iter_prepared_graph_chunks", blocked)
    execution = asyncio.create_task(run(managed_case, batch))
    try:
        assert await asyncio.to_thread(entered.wait, 5)
        await asyncio.sleep(1.3)
        assert not execution.done()
        async with maker() as db:
            cleared = await asyncio.wait_for(
                service.clear(activated.dashboard_id, db), 2
            )
        assert cleared.data_state.reset_epoch == 1
    finally:
        release.set()
    assert (await execution).status == State.FAILED
    assert not (await snapshot(managed_case))[0]


async def test_same_session_renewals_support_publication_longer_than_one_lease(
    managed_case, monkeypatch
):
    import asyncio

    from mkobi.workers import ingestion_batch_worker as worker

    _, _, _, config = managed_case
    config.managed_batch = config.managed_batch.model_copy(
        update={
            "db_statement_timeout_seconds": 1,
            "db_lock_timeout_seconds": 1,
            "lease_safety_margin_seconds": 1,
            "heartbeat_seconds": 1,
            "execution_lease_seconds": 3,
        }
    )
    batch = await admit(managed_case, [[source_row()]])
    original = worker.StorageManager.save_aggregates
    calls = 0

    async def slow(store, *args, **kwargs):
        nonlocal calls
        calls += 1
        await asyncio.sleep(0.35)
        return await original(store, *args, **kwargs)

    monkeypatch.setattr(worker.StorageManager, "save_aggregates", slow)
    completed = await run(managed_case, batch)
    assert completed.status == State.COMPLETED and calls == 8
    assert completed.result.published_revision == 1


async def test_append_overlap_pass_longer_than_the_lease_still_completes(
    managed_case, monkeypatch
):
    """A pass whose total work exceeds the lease completes and merges once.

    ``detect_append_overlap`` has no loop of its own in ``publish_prepared``: it
    materialises the whole prepared stream and probes each bounded document.
    Before the renewal hook nothing renewed the lease while it ran, so a pass
    longer than the lease died at the post-overlap renewal with "Batch state
    changed or its deadline elapsed", before the first flush -- the corpus-scale
    abort this task fixes. The lease keeps its shipped duration; only this test's
    clock is shortened, and the pass is slowed by a wrapper that preserves the
    rendering it must match.
    """
    from mkobi.db.repositories import aggregated_data_repo as repo_module
    from mkobi.models.enums import OverlapLevel
    from mkobi.models.ingestion_batch import BatchLoadRequest
    from mkobi.workers import ingestion_batch_worker as worker

    maker, service, activated, config = managed_case
    config.managed_batch = config.managed_batch.model_copy(
        update={
            "db_statement_timeout_seconds": 1,
            "db_lock_timeout_seconds": 1,
            "lease_safety_margin_seconds": 1,
            "heartbeat_seconds": 1,
            "execution_lease_seconds": 3,
        }
    )
    # Three bounded probe documents of six records: each document fits inside the
    # three-second lease, their sum does not.
    monkeypatch.setattr(repo_module, "OVERLAP_ROWS_PER_STATEMENT", 6)
    original_render = worker._canonicalize_dims

    def slow_render(dims):
        rendered = original_render(dims)
        time.sleep(0.35)
        return rendered

    monkeypatch.setattr(worker, "_canonicalize_dims", slow_render)

    first = await run(managed_case, await admit(managed_case, [_dated_rows(3)]))
    assert first.status == State.COMPLETED, first.error
    before, _, _ = await snapshot(managed_case)

    incoming = await admit(managed_case, [_dated_rows(3)])
    warned = await run(managed_case, incoming)
    assert warned.status == State.AWAITING_CONFIRMATION, warned.error
    assert warned.overlap is not None
    assert warned.overlap.level is OverlapLevel.KEY_OVERLAP
    assert (
        warned.overlap.aggregate_rows.matching == warned.overlap.aggregate_rows.incoming
    )

    async with maker() as db:
        queued = await service.load(
            activated.dashboard_id,
            incoming.id,
            BatchLoadRequest(
                generation=warned.generation,
                warning_revision=warned.warning_revision,
                report_digest=warned.overlap.digest,
            ),
            db,
        )
    completed = await run(managed_case, queued)
    assert completed.status == State.COMPLETED, completed.error

    after, state, _ = await snapshot(managed_case)
    assert state.published_revision == 2
    assert len(after) == len(before), "the append must not change the key count"

    def doubled(value):
        if isinstance(value, bool):
            return value
        if isinstance(value, int | float):
            return value * 2
        if isinstance(value, dict):
            return {key: doubled(item) for key, item in value.items()}
        return value

    def rounded(value):
        if isinstance(value, float):
            return float(f"{value:.12g}")
        if isinstance(value, dict):
            return {key: rounded(item) for key, item in value.items()}
        return value

    stored = {
        (row.graph_id, json.dumps(row.dims, sort_keys=True)): row.metrics
        for row in after
    }
    for row in before:
        key = (row.graph_id, json.dumps(row.dims, sort_keys=True))
        assert json.dumps(rounded(stored[key]), sort_keys=True) == json.dumps(
            rounded(doubled(row.metrics)), sort_keys=True
        ), f"key {key} did not double exactly"


async def test_heartbeat_and_target_freshness_never_select_retained_aggregate_rows(
    managed_case,
):
    import asyncio
    import threading

    from sqlalchemy import event

    from mkobi.db.repositories.ingestion_batch_repo import IngestionBatchRepository
    from mkobi.workers.ingestion_batch_worker import execution_heartbeat

    maker, service, activated, config = managed_case
    await run(managed_case, await admit(managed_case, [[source_row()]]))
    queued = await admit(managed_case, [[source_row(researchDate="2025-01-01")]])
    async with maker() as db:
        claim = await IngestionBatchRepository().claim_execution(
            queued.id, queued.generation, config.managed_batch, db
        )
        await db.commit()
    statements = []

    def observe(connection, cursor, statement, parameters, context, executemany):
        statements.append(statement.lower())

    engine = maker.kw["bind"].sync_engine
    event.listen(engine, "before_cursor_execute", observe)
    try:
        async with maker() as db:
            await service.managed_target(activated.dashboard_id, db, lock=True)
            await db.rollback()
        config.managed_batch.heartbeat_seconds = 1
        stop = asyncio.Event()
        heartbeat = asyncio.create_task(
            execution_heartbeat(claim, maker, config, stop, threading.Event())
        )
        await asyncio.sleep(1.2)
        stop.set()
        await heartbeat
    finally:
        event.remove(engine, "before_cursor_execute", observe)
    assert statements and not any(
        "from aggregated_data" in statement for statement in statements
    )


async def test_managed_preview_and_target_freshness_never_select_retained_aggregates(
    managed_case,
):
    from sqlalchemy import event

    from mkobi.models.dashboard_package import (
        DashboardPackageApplyRequest,
        DashboardPackagePreviewRequest,
    )
    from mkobi.services.dashboard_package_service import DashboardPackageService

    maker, service, activated, _ = managed_case
    await run(managed_case, await admit(managed_case, [[source_row()]]))
    retained = await snapshot(managed_case)
    assert retained[0], "a retained aggregate row must exist to surface a selectin load"
    package = DashboardPackageService(
        ManagedDashboardGuard(service.guard.actor_user_id)
    )
    statements = []

    def observe(connection, cursor, statement, parameters, context, executemany):
        statements.append(statement.lower())

    engine = maker.kw["bind"].sync_engine
    event.listen(engine, "before_cursor_execute", observe)
    try:
        async with maker() as db:
            preview = await package.preview(
                "theiss",
                DashboardPackagePreviewRequest(dashboard_id=activated.dashboard_id),
                db,
            )
            await db.rollback()
        assert preview.dashboard_id == activated.dashboard_id
        async with maker() as db:
            applied = await package.apply(
                "theiss",
                DashboardPackageApplyRequest(dashboard_id=activated.dashboard_id),
                db,
            )
            await db.rollback()
        assert applied.changed is False and applied.binding is not None
    finally:
        event.remove(engine, "before_cursor_execute", observe)
    assert statements and not any(
        "from aggregated_data" in statement for statement in statements
    )


async def test_changed_revision_repeats_only_period_warning_and_cancel_preserves_data(
    managed_case,
):
    from mkobi.models.ingestion_batch import BatchLoadRequest

    maker, service, activated, _ = managed_case
    await run(managed_case, await admit(managed_case, [[source_row()]]))
    warning = await run(
        managed_case,
        await admit(managed_case, [[source_row(RtgPerSum="150")]]),
    )
    assert warning.status == State.AWAITING_CONFIRMATION
    async with maker() as db:
        loaded = await service.load(
            activated.dashboard_id,
            warning.id,
            BatchLoadRequest(
                generation=warning.generation,
                warning_revision=warning.warning_revision,
                report_digest=warning.overlap.digest if warning.overlap else None,
            ),
            db,
        )
    await run(
        managed_case,
        await admit(managed_case, [[source_row(researchDate="2025-01-01")]]),
    )
    warned_again = await run(managed_case, loaded)
    assert (
        warned_again.status == State.AWAITING_CONFIRMATION
        and warned_again.warning_revision == 2
    )
    before = await snapshot(managed_case)
    async with maker() as db:
        cancelled = await service.cancel(activated.dashboard_id, warning.id, db)
    assert cancelled.status == State.CANCELLED
    assert await snapshot(managed_case) == before


@pytest.mark.parametrize("clear_first", [True, False])
async def test_clear_and_publication_both_lock_orders_never_resurrect_data(
    managed_case, monkeypatch, clear_first
):
    import asyncio
    import threading

    from mkobi.workers import ingestion_batch_worker as worker

    maker, service, activated, _ = managed_case
    batch = await admit(managed_case, [[source_row()]])
    release = threading.Event()
    prepared = threading.Event()
    stored = asyncio.Event()
    proceed = asyncio.Event()
    original_prepare = worker.prepare_batch

    def paused_prepare(*args, **kwargs):
        result = original_prepare(*args, **kwargs)
        prepared.set()
        release.wait(8)
        return result

    original_save = worker.StorageManager.save_aggregates

    async def paused_save(store, *args, **kwargs):
        result = await original_save(store, *args, **kwargs)
        stored.set()
        await proceed.wait()
        return result

    monkeypatch.setattr(
        worker,
        "prepare_batch" if clear_first else "unused",
        paused_prepare,
        raising=False,
    )
    if not clear_first:
        monkeypatch.setattr(worker.StorageManager, "save_aggregates", paused_save)
    execution = asyncio.create_task(run(managed_case, batch))

    async def clear():
        async with maker() as db:
            return await service.clear(activated.dashboard_id, db)

    try:
        if clear_first:
            assert await asyncio.to_thread(prepared.wait, 5)
            cleared = await clear()
        else:
            await asyncio.wait_for(stored.wait(), 5)
            clearing = asyncio.create_task(clear())
            await asyncio.sleep(0.1)
            assert not clearing.done()
            proceed.set()
            cleared = await clearing
    finally:
        release.set()
        proceed.set()
    result = await execution
    assert result.status == (State.FAILED if clear_first else State.COMPLETED)
    rows, state, years = await snapshot(managed_case)
    assert not rows and not years and state.reset_epoch == 1 and state.status == "empty"
    assert cleared.data_state == state


@pytest.mark.parametrize("change", ["definition", "processor", "runtime", "epoch"])
async def test_frozen_definition_runtime_processor_and_epoch_refuse_stale_batch(
    managed_case, change
):
    maker, _, activated, _ = managed_case
    batch = await admit(managed_case, [[source_row()]])
    async with maker() as db:
        dashboard = await db.get(Dashboard, activated.dashboard_id)
        config = dict(dashboard.config)
        if change == "epoch":
            state = dict(config.get("package_data_state", {}))
            state["reset_epoch"] = 1
            config["package_data_state"] = state
        else:
            binding = dict(config["package_binding"])
            if change == "definition":
                binding["definition_revision"] += 1
            elif change == "processor":
                binding["processor_version"] = "999"
            else:
                from uuid import uuid4

                runtime = dict(binding["runtime_ids"])
                runtime["graphs"] = {
                    **runtime["graphs"],
                    next(iter(runtime["graphs"])): str(uuid4()),
                }
                binding["runtime_ids"] = runtime
            config["package_binding"] = binding
        dashboard.config = config
        await db.commit()
    result = await run(managed_case, batch)
    assert result.status == State.FAILED and result.result is None
    assert not (await snapshot(managed_case))[0]


async def test_fresh_user_revocation_while_waiting_for_dashboard_lock_blocks_publication(
    managed_case, monkeypatch
):
    import asyncio

    from sqlalchemy import update

    from mkobi.db.advisory_lock import acquire_dashboard_rebuild_lock
    from mkobi.db.models.user import User
    from mkobi.db.repositories.ingestion_batch_repo import IngestionBatchRepository

    maker, service, activated, _ = managed_case
    batch = await admit(managed_case, [[source_row()]])
    reached = asyncio.Event()
    original = ManagedDashboardGuard.lock_dashboard

    async def waiting(guard, *args, **kwargs):
        reached.set()
        return await original(guard, *args, **kwargs)

    monkeypatch.setattr(ManagedDashboardGuard, "lock_dashboard", waiting)
    async with maker() as holder:
        await acquire_dashboard_rebuild_lock(holder, activated.dashboard_id)
        execution = asyncio.create_task(
            run_ingestion_batch(
                batch.id, batch.generation, maker=maker, config=managed_case[3]
            )
        )
        await asyncio.wait_for(reached.wait(), 5)
        async with maker() as db:
            await db.execute(
                update(User)
                .where(User.id == service.guard.actor_user_id)
                .values(is_active=False)
            )
            await db.commit()
        await holder.rollback()
        await execution
    async with maker() as db:
        current = await IngestionBatchRepository().get(batch.id, db)
        assert current.status == State.FAILED and current.result is None
    assert not (await snapshot(managed_case))[0]


async def test_completion_that_returns_after_live_deadline_rolls_back(
    managed_case, monkeypatch
):
    import asyncio

    from sqlalchemy import func

    from mkobi.db.repositories.ingestion_batch_repo import IngestionBatchRepository
    from mkobi.services.ingestion_batch_reconciliation import IngestionBatchReconciler

    maker, _, _, config = managed_case
    await run(managed_case, await admit(managed_case, [[source_row()]]))
    before = await snapshot(managed_case)
    config.managed_batch = config.managed_batch.model_copy(
        update={
            "db_statement_timeout_seconds": 1,
            "db_lock_timeout_seconds": 1,
            "lease_safety_margin_seconds": 1,
            "heartbeat_seconds": 1,
            "execution_lease_seconds": 3,
        }
    )
    batch = await admit(managed_case, [[source_row(researchDate="2025-01-01")]])
    original = IngestionBatchRepository.complete_publication

    async def late(repo, *args, **kwargs):
        result = await original(repo, *args, **kwargs)
        await asyncio.sleep(3.1)
        return result

    monkeypatch.setattr(IngestionBatchRepository, "complete_publication", late)
    result = await run(managed_case, batch)
    assert result.status == State.PREPARING and result.result is None
    assert await snapshot(managed_case) == before
    async with maker() as db:
        current = await IngestionBatchRepository().get(batch.id, db)
        assert current.lease_deadline <= await db.scalar(select(func.clock_timestamp()))

    async def deliver(*args):
        return None

    monkeypatch.setattr(
        "mkobi.services.ingestion_batch_reconciliation.ensure_batch_delivery", deliver
    )
    await IngestionBatchReconciler(config).recover(current, maker)
    recovered = await status_of(managed_case, batch.id)
    assert (
        recovered.status == State.QUEUED
        and recovered.generation == batch.generation + 1
    )
    assert await snapshot(managed_case) == before


async def test_blocked_external_heartbeat_shutdown_is_bounded(
    managed_case, monkeypatch
):
    import asyncio
    import threading
    import time

    from sqlalchemy.exc import DBAPIError

    from mkobi.db.repositories.ingestion_batch_repo import IngestionBatchRepository
    from mkobi.workers.ingestion_batch_worker import execution_heartbeat, stop_heartbeat

    maker, _, _, config = managed_case
    batch = await admit(managed_case, [[source_row()]])
    config.managed_batch.db_statement_timeout_seconds = 1
    config.managed_batch.db_lock_timeout_seconds = 1
    config.managed_batch.heartbeat_seconds = 1
    repo = IngestionBatchRepository()
    async with maker() as db:
        claim = await repo.claim_execution(batch.id, 1, config.managed_batch, db)
        await db.commit()
    reached = asyncio.Event()
    original = IngestionBatchRepository.renew_execution

    async def attempting(repository, *args, **kwargs):
        reached.set()
        return await original(repository, *args, **kwargs)

    monkeypatch.setattr(IngestionBatchRepository, "renew_execution", attempting)
    stop, cancelled = asyncio.Event(), threading.Event()
    async with maker() as holder:
        await holder.execute(
            select(IngestionBatch.id)
            .where(IngestionBatch.id == batch.id)
            .with_for_update()
        )
        heartbeat = asyncio.create_task(
            execution_heartbeat(claim, maker, config, stop, cancelled)
        )
        await asyncio.wait_for(reached.wait(), 3)
        started = time.monotonic()
        with pytest.raises(DBAPIError):
            await stop_heartbeat(heartbeat, stop, config)
        assert time.monotonic() - started < 3 and cancelled.is_set()
        await holder.rollback()
    current = await status_of(managed_case, batch.id)
    assert current.status == State.PREPARING and current.result is None
    assert not (await snapshot(managed_case))[0]


async def test_option_overflow_refuses_complete_publication(managed_case):
    config = managed_case[3]
    config.data.max_filter_dim_values = 1
    batch = await admit(
        managed_case, [[source_row(), source_row(targetAudience="Other")]]
    )
    result = await run(managed_case, batch)
    assert result.status == State.FAILED and result.result is None
    rows, state, years = await snapshot(managed_case)
    assert not rows and not years and state.published_revision is None


async def test_represented_dates_query_is_graph_scoped_and_uncapped(managed_case):
    from datetime import date, timedelta

    from sqlalchemy import insert

    from mkobi.db.repositories.aggregated_data_repo import AggregatedDataRepository

    maker, _, activated, config = managed_case
    dates = tuple(date(2020, 1, 1) + timedelta(days=i) for i in range(1101))
    graphs = list(activated.binding.runtime_ids.graphs.values())
    async with maker() as db:
        await db.execute(
            insert(AggregatedData),
            [
                {
                    "dashboard_id": activated.dashboard_id,
                    "graph_id": graphs[0],
                    "dims": {"date": d.isoformat()},
                    "metrics": {"RtgPerSum": 1},
                }
                for d in dates[:-1]
            ],
        )
        await db.execute(
            insert(AggregatedData),
            [
                {
                    "dashboard_id": activated.dashboard_id,
                    "graph_id": graphs[1],
                    "dims": {"date": dates[-1].isoformat()},
                    "metrics": {"RtgPerSum": 1},
                }
            ],
        )
        await db.commit()
        config.data.max_rows_total = config.data.max_rows_per_graph = 1
        actual = await AggregatedDataRepository().represented_dates_for_graph(
            activated.dashboard_id, graphs[0], db, dates
        )
    assert actual == set(dates[:-1]) and dates[-1] not in actual


# --- Coalesced publication writes (task 138) --------------------------------


def _record_saves(worker, monkeypatch):
    """Record each ``save_aggregates`` call as ``(row count, graph ids)``.

    The row count proves the 8000-row ceiling; the graph-id set proves that no
    coalesced write spans two graphs. This is the direct seam probe.
    """
    calls: list[tuple[int, set]] = []
    original = worker.StorageManager.save_aggregates

    async def save(store, dashboard_id, aggregates, **kwargs):
        calls.append((len(aggregates), {item["graph_id"] for item in aggregates}))
        return await original(store, dashboard_id, aggregates, **kwargs)

    monkeypatch.setattr(worker.StorageManager, "save_aggregates", save)
    return calls


def _dated_rows(count: int, *, year: int = 2020) -> list[dict[str, str | None]]:
    """``count`` source rows on distinct dates: every mapped graph gets ``count`` rows."""
    from datetime import date, timedelta

    start = date(year, 1, 1)
    return [
        source_row(researchDate=(start + timedelta(days=offset)).isoformat())
        for offset in range(count)
    ]


def _assert_single_graph_per_write(calls):
    """Assert every write carries exactly one graph id and return the graph set."""
    assert calls, "no write was recorded"
    for _rows, graph_ids in calls:
        assert len(graph_ids) == 1, "a coalesced write spans two graphs"
    return {next(iter(graph_ids)) for _rows, graph_ids in calls}


def _rows_per_graph(calls):
    """Total rows written per graph id across all coalesced calls."""
    per_graph = {}
    for count, graph_ids in calls:
        graph_id = next(iter(graph_ids))
        per_graph[graph_id] = per_graph.get(graph_id, 0) + count
    return per_graph


async def test_publication_coalesces_same_graph_parts_into_bounded_writes(
    managed_case, monkeypatch
):
    """Repeated same-graph parts collapse into one bounded write per graph.

    Ten dates over the mapped graphs with ``chunk_rows=2`` produce several parts
    per graph, so the per-part loop issues one write per part. Every graph's ten
    rows fit the 8000-row ceiling, so the change must collapse them into exactly
    one write per graph that receives rows.
    """
    from mkobi.workers import ingestion_batch_worker as worker

    _, _, _, config = managed_case
    config.managed_batch = config.managed_batch.model_copy(update={"chunk_rows": 2})
    calls = _record_saves(worker, monkeypatch)
    result = await run(managed_case, await admit(managed_case, [_dated_rows(10)]))

    assert result.status == State.COMPLETED
    graphs = _assert_single_graph_per_write(calls)
    assert len(calls) == len(graphs), "more than one write for a single graph"
    assert max(rows for rows, _graph in calls) <= worker.PUBLICATION_ROWS_PER_WRITE
    per_graph = _rows_per_graph(calls)
    assert sum(per_graph.values()) == result.result.counts.aggregate_rows
    assert set(per_graph.values()) == {10}


async def test_publication_splits_writes_at_the_ceiling_within_one_graph(
    managed_case, monkeypatch
):
    """A graph larger than the ceiling is written in ceiling-sized parts.

    ``store_prepared`` is the seam that owns the buffer, so this drives it
    directly with a synthetic chunk stream instead of publishing 8000 real rows
    through the whole preparation pipeline. One graph yields 8001 records in
    chunks of 4000, which flush at the ceiling and again at the end of input.

    This is the *ceiling-aligned* case: 4000 divides 8000, so it says nothing
    about an uneven tail. The uneven-tail regression is a separate test.
    """
    from uuid import uuid4

    from mkobi.models.ingestion_batch import (
        PreparedAggregateRecord,
        PreparedGraphChunk,
    )
    from mkobi.workers import ingestion_batch_worker as worker

    maker, _, _, config = managed_case
    ceiling = worker.PUBLICATION_ROWS_PER_WRITE
    graph_id = uuid4()
    records = tuple(
        PreparedAggregateRecord(
            dims={"category": f"c{index}"}, metrics={"revenue": 1.0}
        )
        for index in range(ceiling + 1)
    )
    chunks = [
        PreparedGraphChunk(graph_id=graph_id, records=records[offset : offset + 4000])
        for offset in range(0, len(records), 4000)
    ]

    async def no_renewal(*args, **kwargs):
        return None

    def chunks_of(*args, **kwargs):
        yield from chunks

    # The seam under test is the buffering, so the writer records the calls and
    # performs no database work; graph validation is covered end to end above.
    calls: list[tuple[int, set]] = []

    async def record(store, dashboard_id, aggregates, **kwargs):
        calls.append((len(aggregates), {item["graph_id"] for item in aggregates}))
        return len(aggregates)

    monkeypatch.setattr(worker.StorageManager, "save_aggregates", record)
    monkeypatch.setattr(worker, "renew_publication", no_renewal)
    monkeypatch.setattr(worker, "iter_prepared_graph_chunks", chunks_of)
    async with maker() as db:
        await worker.store_prepared(
            prepared=None,
            staging=None,
            dashboard_id=uuid4(),
            claim=None,
            db=db,
            config=config,
            chunk_rows=config.managed_batch.chunk_rows,
        )

    assert max(count for count, _graph in calls) <= ceiling
    _assert_single_graph_per_write(calls)
    assert [count for count, _graph in calls] == [ceiling, 1]
    assert sum(count for count, _graph in calls) == ceiling + 1


async def test_controlled_deadline_commits_terminal_failure_within_rq_grace(
    managed_case, monkeypatch
):
    """A deadline inside the publication writer settles as a terminal failure.

    ``managed_batch.job_timeout_seconds`` was both the worker's own cancel point
    and the RQ job timeout, so RQ killed the work horse at the instant the worker
    self-cancelled and the failure was never committed: the batch read
    ``preparing`` with no error. The worker now runs inside one finite RQ grace,
    so it rolls the publication back, commits ``failed`` for the generation it
    still owns, and leaves the prior revision untouched.
    """
    import asyncio

    from mkobi.db.repositories.ingestion_batch_repo import IngestionBatchRepository
    from mkobi.workers import ingestion_batch_worker as worker

    maker, _service, _activated, config = managed_case
    await run(managed_case, await admit(managed_case, [[source_row()]]))
    before = await snapshot(managed_case)

    deadline = 2
    config.managed_batch = config.managed_batch.model_copy(
        update={
            "job_timeout_seconds": deadline,
            "db_statement_timeout_seconds": 1,
            "db_lock_timeout_seconds": 1,
            "lease_safety_margin_seconds": 1,
            "heartbeat_seconds": 1,
            # Keep the lease alive across the controlled failure commit, so the
            # terminal write is a proof of ownership rather than a lease race.
            "execution_lease_seconds": 30,
        }
    )
    original = worker.StorageManager.save_aggregates
    writes = {"count": 0}

    async def slow(store, *args, **kwargs):
        writes["count"] += 1
        await asyncio.sleep(deadline + 1)
        return await original(store, *args, **kwargs)

    monkeypatch.setattr(worker.StorageManager, "save_aggregates", slow)
    batch = await admit(managed_case, [[source_row(researchDate="2025-01-01")]])
    # The defect was the coincidence of the two deadlines: the delivered job
    # must carry the managed deadline plus one grace, so the broker fires
    # strictly after the worker's own controlled cancel.
    import rq

    from mkobi.core import task_queue as queue_module
    from mkobi.models.ingestion_batch import batch_job_id
    from tests.test_task_queue import _test_redis_connection

    job_id = batch_job_id(batch.id, batch.generation)
    await queue_module.ensure_batch_delivery(
        batch.id, batch.generation, job_id, deadline
    )
    delivered_queue = _test_redis_connection()
    try:
        delivered = rq.job.Job.fetch(job_id, connection=delivered_queue.connection)
        assert delivered.timeout == (
            deadline + queue_module.MANAGED_DELIVERY_GRACE_SECONDS
        )
        assert delivered.timeout > deadline
    finally:
        delivered_queue.connection.delete(f"rq:job:{job_id}", f"rq:results:{job_id}")
        delivered_queue.connection.close()
    result = await asyncio.wait_for(run(managed_case, batch), timeout=60)

    assert writes["count"] > 0, "the deadline never reached the publication writer"
    assert result.status == State.FAILED
    assert result.error is not None and result.error.code
    assert result.result is None and result.progress < 100
    assert await snapshot(managed_case) == before
    async with maker() as db:
        current = await IngestionBatchRepository().get(batch.id, db)
        assert current.generation == batch.generation
        assert current.execution_token is None
        assert current.lease_deadline is None


async def _drive_store_prepared(managed_case, monkeypatch, parts):
    """Run ``store_prepared`` over a synthetic graph-contiguous chunk stream.

    ``parts`` is a sequence of ``(graph_id, row_count)``; each becomes one
    ``PreparedGraphChunk`` (the generator emits one chunk per prepared part, so
    this is exactly the shape the seam consumes). Returns the recorded writes as
    ``(row count, graph ids)`` plus the ledger of every record written, which
    proves each record lands exactly once.
    """
    from uuid import uuid4

    from mkobi.models.ingestion_batch import (
        PreparedAggregateRecord,
        PreparedGraphChunk,
    )
    from mkobi.workers import ingestion_batch_worker as worker

    maker, _, _, config = managed_case
    chunks = []
    for ordinal, (graph_id, count) in enumerate(parts):
        chunks.append(
            PreparedGraphChunk(
                graph_id=graph_id,
                records=tuple(
                    PreparedAggregateRecord(
                        dims={"category": f"{ordinal}-{index}"},
                        metrics={"revenue": 1.0},
                    )
                    for index in range(count)
                ),
            )
        )

    async def no_renewal(*args, **kwargs):
        return None

    def chunks_of(*args, **kwargs):
        yield from chunks

    calls: list[tuple[int, set]] = []
    written: list[str] = []

    async def record(store, dashboard_id, aggregates, **kwargs):
        calls.append((len(aggregates), {item["graph_id"] for item in aggregates}))
        written.extend(item["dims"]["category"] for item in aggregates)
        return len(aggregates)

    monkeypatch.setattr(worker.StorageManager, "save_aggregates", record)
    monkeypatch.setattr(worker, "renew_publication", no_renewal)
    monkeypatch.setattr(worker, "iter_prepared_graph_chunks", chunks_of)
    async with maker() as db:
        await worker.store_prepared(
            prepared=None,
            staging=None,
            dashboard_id=uuid4(),
            claim=None,
            db=db,
            config=config,
            chunk_rows=config.managed_batch.chunk_rows,
        )
    return calls, written


async def test_publication_splits_at_exactly_the_ceiling_for_an_uneven_tail(
    managed_case, monkeypatch
):
    """Production-shaped parts [2000,2000,2000,1999,2000] write [8000, 1999].

    The pre-fix loop appended a whole part before checking its limit, so the
    buffer reached 7999 after the fourth part and flushed 9999 after the fifth,
    exceeding the 8000 ceiling. The fixed loop fills the remaining capacity,
    flushes at exactly the ceiling and carries the rest forward.
    """
    from uuid import uuid4

    from mkobi.workers import ingestion_batch_worker as worker

    ceiling = worker.PUBLICATION_ROWS_PER_WRITE
    graph_id = uuid4()
    sizes = [2000, 2000, 2000, 1999, 2000]
    calls, written = await _drive_store_prepared(
        managed_case, monkeypatch, [(graph_id, size) for size in sizes]
    )

    assert [count for count, _graph in calls] == [ceiling, 1999]
    assert max(count for count, _graph in calls) <= ceiling
    _assert_single_graph_per_write(calls)
    # Every record lands exactly once: 8000 + 1999 == the input, no duplicates.
    assert sum(count for count, _graph in calls) == sum(sizes) == 9999
    assert len(written) == len(set(written)) == sum(sizes)


async def test_publication_flushes_a_residual_before_a_graph_change(
    managed_case, monkeypatch
):
    """Graph A's 7999-row residual flushes before graph B receives any row."""
    from uuid import uuid4

    graph_a, graph_b = uuid4(), uuid4()
    parts = [
        (graph_a, 2000),
        (graph_a, 2000),
        (graph_a, 2000),
        (graph_a, 1999),
        (graph_b, 2000),
    ]
    calls, written = await _drive_store_prepared(managed_case, monkeypatch, parts)

    assert [(count, graph) for count, graph in calls] == [
        (7999, {graph_a}),
        (2000, {graph_b}),
    ]
    _assert_single_graph_per_write(calls)
    assert len(written) == len(set(written)) == 9999


async def test_publication_flushes_a_single_sub_ceiling_part_at_end_of_input(
    managed_case, monkeypatch
):
    """A sub-ceiling part is written exactly once, at end of input."""
    from uuid import uuid4

    graph_id = uuid4()
    calls, written = await _drive_store_prepared(
        managed_case, monkeypatch, [(graph_id, 1999)]
    )

    assert [count for count, _graph in calls] == [1999]
    assert len(written) == len(set(written)) == 1999


async def test_publication_splits_a_part_larger_than_the_ceiling(
    managed_case, monkeypatch
):
    """One part bigger than the ceiling is written as [8000, remainder].

    ``chunk_rows`` is operator-configurable up to ``max_aggregate_rows`` and has
    no relationship to the publication ceiling, so a single prepared part can
    legitimately exceed 8000 rows.
    """
    from uuid import uuid4

    from mkobi.workers import ingestion_batch_worker as worker

    ceiling = worker.PUBLICATION_ROWS_PER_WRITE
    graph_id = uuid4()
    calls, written = await _drive_store_prepared(
        managed_case, monkeypatch, [(graph_id, ceiling + 1000)]
    )

    assert [count for count, _graph in calls] == [ceiling, 1000]
    assert max(count for count, _graph in calls) <= ceiling
    _assert_single_graph_per_write(calls)
    assert len(written) == len(set(written)) == ceiling + 1000


async def test_publication_splits_a_multi_ceiling_part_without_graph_spanning(
    managed_case, monkeypatch
):
    """A part of 2.5 ceilings becomes [8000, 8000, remainder] for one graph."""
    from uuid import uuid4

    from mkobi.workers import ingestion_batch_worker as worker

    ceiling = worker.PUBLICATION_ROWS_PER_WRITE
    graph_id = uuid4()
    total = ceiling * 2 + 500
    calls, written = await _drive_store_prepared(
        managed_case, monkeypatch, [(graph_id, total)]
    )

    assert [count for count, _graph in calls] == [ceiling, ceiling, 500]
    assert max(count for count, _graph in calls) <= ceiling
    _assert_single_graph_per_write(calls)
    assert len(written) == len(set(written)) == total


async def _expired_claim_case(managed_case, monkeypatch, *, writer=None, job_timeout=4):
    """Publish once, then arm a deadline whose rollback leaves an expired lease.

    The publication transaction renews the lease in-session and holds the batch
    row, so the heartbeat's separate-session renewal blocks on that row and hits
    the one-second statement timeout. No renewal commits while the publication
    is open; when the deadline cancels and the publication rolls back, the
    committed lease reverts to a value that has already expired.

    ``writer`` replaces the default stalling writer, so a test can make the
    publication raise an unrelated error on the same expired claim.
    """
    import asyncio

    from mkobi.workers import ingestion_batch_worker as worker

    maker, _service, _activated, config = managed_case
    await run(managed_case, await admit(managed_case, [[source_row()]]))
    before = await snapshot(managed_case)
    config.managed_batch = config.managed_batch.model_copy(
        update={
            "job_timeout_seconds": job_timeout,
            "db_statement_timeout_seconds": 1,
            "db_lock_timeout_seconds": 1,
            "lease_safety_margin_seconds": 1,
            "heartbeat_seconds": 1,
            "execution_lease_seconds": 3,
        }
    )
    original = worker.StorageManager.save_aggregates
    writes = {"count": 0}

    async def slow(store, *args, **kwargs):
        writes["count"] += 1
        # Longer than the lease, so the committed lease expires while this
        # write holds the publication transaction open.
        await asyncio.sleep(5)
        return await original(store, *args, **kwargs)

    monkeypatch.setattr(worker.StorageManager, "save_aggregates", writer or slow)
    batch = await admit(managed_case, [[source_row(researchDate="2025-01-01")]])
    result = await asyncio.wait_for(run(managed_case, batch), timeout=90)
    return maker, batch, result, before, writes


async def test_deadline_failure_settles_an_expired_claim(managed_case, monkeypatch):
    """A deadline failure is recorded even when the committed lease expired.

    The in-transaction renewals are discarded by the publication rollback, so
    the committed lease is already past when the failure is written. The
    settlement CAS must still record ``failed`` for the exact observed claim,
    because recovery would otherwise be the only thing that ever ends the batch.
    """
    from mkobi.db.repositories.ingestion_batch_repo import IngestionBatchRepository

    maker, batch, result, before, writes = await _expired_claim_case(
        managed_case, monkeypatch
    )

    assert writes["count"] > 0, "the deadline never reached the publication writer"
    assert result.status == State.FAILED
    assert result.error is not None and result.error.code
    assert result.result is None and result.progress < 100
    assert await snapshot(managed_case) == before, "the prior revision changed"
    # Durable at the public boundary: a fresh read through the service status
    # route still reports the terminal failure and its error.
    public = await status_of(managed_case, batch.id)
    assert public.status == State.FAILED
    assert public.error is not None and public.error.code
    assert public.result is None and public.progress < 100
    async with maker() as db:
        current = await IngestionBatchRepository().get(batch.id, db)
        assert current.generation == batch.generation
        assert current.execution_token is None
        assert current.lease_deadline is None


async def test_settlement_cannot_overwrite_a_terminal_batch(managed_case, monkeypatch):
    """A terminal batch keeps its winner's status and error.

    The worker always settles the expired claim first, so by the time a late
    settlement arrives the batch is already terminal. The CAS must refuse it and
    leave the recorded failure untouched.
    """
    from mkobi.db.repositories.ingestion_batch_repo import IngestionBatchRepository
    from mkobi.models.ingestion_batch import BatchFailure
    from mkobi.workers.ingestion_batch_worker import observation

    maker, batch, result, _before, _writes = await _expired_claim_case(
        managed_case, monkeypatch
    )
    assert result.status == State.FAILED
    async with maker() as db:
        stale = await IngestionBatchRepository().get(batch.id, db)
        winner = stale.error
        won = await IngestionBatchRepository().settle_deadline_failure(
            observation(stale),
            BatchFailure(code=ErrorCode.PROCESSING_FAILED, detail="again"),
            db,
        )
        await db.commit()
    assert won is False, "the settlement overwrote a terminal batch"
    async with maker() as db:
        after = await IngestionBatchRepository().get(batch.id, db)
        assert after.status == State.FAILED
        assert after.error == winner
        assert after.generation == stale.generation
    public = await status_of(managed_case, batch.id)
    assert public.status == State.FAILED
    assert public.error is not None and public.error.code == winner["code"]


async def _halt_expired_case(managed_case, monkeypatch):
    """Claim a batch, expire its committed lease, and stop before any settlement.

    This is the adversarial starting point for the "someone else already won"
    tests: the row is still ``PREPARING`` under generation ``G`` with an expired
    lease, so a real recovery *can* advance it.
    """
    from sqlalchemy import func, update

    from mkobi.db.models.ingestion_batch import IngestionBatch as Batch

    maker, _service, _activated, config = managed_case
    await run(managed_case, await admit(managed_case, [[source_row()]]))
    config.managed_batch = config.managed_batch.model_copy(
        update={
            "job_timeout_seconds": 300,
            "db_statement_timeout_seconds": 1,
            "db_lock_timeout_seconds": 1,
            "lease_safety_margin_seconds": 1,
            "heartbeat_seconds": 1,
            "execution_lease_seconds": 3,
        }
    )
    batch = await admit(managed_case, [[source_row(researchDate="2025-01-01")]])
    async with maker() as db:
        # Claim the execution so the row is a live claim with a token and lease,
        # then move that lease into the past: the owner is now expired.
        await db.execute(
            update(Batch)
            .where(Batch.id == batch.id)
            .values(
                status=State.PREPARING,
                generation=batch.generation,
                execution_token=uuid4(),
                lease_deadline=func.clock_timestamp() + timedelta(seconds=60),
            )
        )
        await db.execute(
            update(Batch)
            .where(Batch.id == batch.id)
            .values(lease_deadline=func.clock_timestamp() - timedelta(seconds=1))
        )
        await db.commit()
        row = await db.get(Batch, batch.id)
    assert row is not None and row.status == State.PREPARING
    assert row.execution_token is not None and row.lease_deadline is not None
    return maker, batch, row, config


async def test_unrelated_failure_on_an_expired_claim_stays_recoverable(
    managed_case, monkeypatch
):
    """An unrelated error keeps the live-lease failure path, not the settlement.

    The relaxed expired-claim CAS exists only for the owned managed deadline. A
    real processing error on the same expired claim must leave the batch to the
    reconciler, which redelivers it under a new generation; settling it would turn
    a retryable failure into a permanent one.
    """
    import asyncio

    from mkobi.db.repositories.ingestion_batch_repo import IngestionBatchRepository
    from mkobi.models.enums import ErrorCode
    from mkobi.services.ingestion_batch_reconciliation import IngestionBatchReconciler
    from mkobi.utils.exceptions import AppException

    async def failing(store, *args, **kwargs):
        # Outlive the lease so the committed lease is expired when the unrelated
        # error is raised; this is what separates the settlement from ``fail``.
        await asyncio.sleep(5)
        raise AppException(
            ErrorCode.FILE_TOO_LARGE, detail="unrelated processing error"
        )

    maker, batch, result, _before, _writes = await _expired_claim_case(
        managed_case, monkeypatch, writer=failing, job_timeout=300
    )
    assert result.status == State.PREPARING, "an unrelated error was settled terminally"

    async def deliver(*args):
        return None

    monkeypatch.setattr(
        "mkobi.services.ingestion_batch_reconciliation.ensure_batch_delivery", deliver
    )
    async with maker() as db:
        stale = await IngestionBatchRepository().get(batch.id, db)
    await IngestionBatchReconciler(config_of(managed_case)).recover(stale, maker)
    async with maker() as db:
        recovered = await IngestionBatchRepository().get(batch.id, db)
    assert recovered.generation == batch.generation + 1
    assert recovered.status == State.QUEUED


async def test_external_cancellation_is_not_settled(managed_case, monkeypatch):
    """An injected CancelledError propagates and is never settled.

    The publication is stalled until the committed lease has expired, then the
    task is cancelled from outside. With an expired lease the live-lease ``fail``
    matches nothing either, so a terminal ``FAILED`` would prove the relaxed
    settlement ran for a cancellation -- which it must not.
    """
    import asyncio

    from sqlalchemy import func, update

    from mkobi.db.models.ingestion_batch import IngestionBatch as Batch
    from mkobi.db.repositories.ingestion_batch_repo import IngestionBatchRepository
    from mkobi.workers import ingestion_batch_worker as worker

    maker, _service, _activated, config = managed_case
    await run(managed_case, await admit(managed_case, [[source_row()]]))
    config.managed_batch = config.managed_batch.model_copy(
        update={
            "job_timeout_seconds": 60,
            "db_statement_timeout_seconds": 1,
            "db_lock_timeout_seconds": 1,
            "lease_safety_margin_seconds": 1,
            "heartbeat_seconds": 1,
            "execution_lease_seconds": 3,
        }
    )
    started = asyncio.Event()

    async def blocking(store, *args, **kwargs):
        started.set()
        await asyncio.sleep(60)

    monkeypatch.setattr(worker.StorageManager, "save_aggregates", blocking)
    batch = await admit(managed_case, [[source_row(researchDate="2025-01-01")]])
    task = asyncio.create_task(
        worker.run_ingestion_batch(
            batch.id, batch.generation, maker=maker, config=config
        )
    )
    await asyncio.wait_for(started.wait(), timeout=30)
    async with maker() as db:
        # The owner's committed lease is now expired while it is still working.
        await db.execute(
            update(Batch)
            .where(Batch.id == batch.id)
            .values(lease_deadline=func.clock_timestamp() - timedelta(seconds=1))
        )
        await db.commit()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    async with maker() as db:
        current = await IngestionBatchRepository().get(batch.id, db)
    assert current.status == State.PREPARING, "cancellation was settled terminally"


async def test_settlement_refuses_a_recovery_that_advanced_the_generation(
    managed_case, monkeypatch
):
    """An old observation cannot overwrite a recovery that bumped the generation.

    Built from a genuinely expired executing lease; the reconciler must actually
    advance the generation in PostgreSQL before the old CAS is refused.
    """
    from mkobi.db.repositories.ingestion_batch_repo import IngestionBatchRepository
    from mkobi.models.enums import ErrorCode
    from mkobi.models.ingestion_batch import BatchFailure
    from mkobi.services.ingestion_batch_reconciliation import IngestionBatchReconciler
    from mkobi.workers.ingestion_batch_worker import observation

    maker, batch, row, config = await _halt_expired_case(managed_case, monkeypatch)
    old = observation(row)
    generation = row.generation

    async def deliver(*args):
        return None

    monkeypatch.setattr(
        "mkobi.services.ingestion_batch_reconciliation.ensure_batch_delivery", deliver
    )
    await IngestionBatchReconciler(config).recover(row, maker)
    async with maker() as db:
        winner = await IngestionBatchRepository().get(batch.id, db)
    assert winner.generation == generation + 1, "the reconciler did not advance"
    assert winner.status == State.QUEUED and winner.execution_token is None

    async with maker() as db:
        won = await IngestionBatchRepository().settle_deadline_failure(
            old, BatchFailure(code=ErrorCode.PROCESSING_FAILED, detail="late"), db
        )
        await db.commit()
    assert won is False
    async with maker() as db:
        after = await IngestionBatchRepository().get(batch.id, db)
    assert after.generation == winner.generation
    assert after.status == winner.status
    assert after.execution_token is None


async def test_settlement_refuses_an_expired_batch_lifetime(managed_case, monkeypatch):
    """The settlement cannot end a batch whose lifetime already expired."""
    from sqlalchemy import func, update

    from mkobi.db.models.ingestion_batch import IngestionBatch as Batch
    from mkobi.db.repositories.ingestion_batch_repo import IngestionBatchRepository
    from mkobi.models.enums import ErrorCode
    from mkobi.models.ingestion_batch import BatchFailure
    from mkobi.workers.ingestion_batch_worker import observation

    maker, batch, row, _config = await _halt_expired_case(managed_case, monkeypatch)
    old = observation(row)
    async with maker() as db:
        # Move the whole lifetime into the past, honouring the table's
        # ``admission_deadline <= expires_at`` and ``created_at < expires_at``
        # invariants.
        await db.execute(
            update(Batch)
            .where(Batch.id == batch.id)
            .values(
                created_at=func.clock_timestamp() - timedelta(hours=2),
                admission_deadline=func.clock_timestamp() - timedelta(hours=2),
                expires_at=func.clock_timestamp() - timedelta(hours=1),
            )
        )
        await db.commit()
        won = await IngestionBatchRepository().settle_deadline_failure(
            old, BatchFailure(code=ErrorCode.PROCESSING_FAILED, detail="late"), db
        )
        await db.commit()
    assert won is False
    async with maker() as db:
        after = await IngestionBatchRepository().get(batch.id, db)
    assert after.status == State.PREPARING, "an expired lifetime was settled"


def config_of(case):
    """The managed configuration of a publication case."""
    return case[3]


async def test_expanded_limit_refusal_publishes_the_effective_limit(managed_case):
    """A checked_scan refusal settles with the reviewed typed detail.

    Negative control for the old generic assignment: the assertions below fail
    if the worker replaces ``ManagedExpandedLimitError.detail`` with
    "Managed batch could not be processed".
    """
    from mkobi.db.repositories.ingestion_batch_repo import IngestionBatchRepository

    maker, _service, _activated, config = managed_case
    await run(managed_case, await admit(managed_case, [[source_row()]]))
    before = await snapshot(managed_case)
    limit = 64
    config.managed_batch = config.managed_batch.model_copy(
        update={"max_member_expanded_bytes": limit}
    )
    batch = await admit(managed_case, [[source_row()], [source_row()]])
    result = await run(managed_case, batch)

    expected = (
        "Expanded input exceeds the effective configured limit of "
        f"{limit} bytes. Check the managed per-file and batch-total "
        "expanded limits."
    )
    assert result.status == State.FAILED
    assert result.error is not None
    assert result.error.code == ErrorCode.FILE_TOO_LARGE
    assert result.error.detail == expected
    assert result.result is None and result.progress < 100

    failed = [m for m in result.members if m.status == MemberState.FAILED]
    assert len(failed) == 1
    assert failed[0].ordinal == 0
    assert failed[0].error is not None
    assert failed[0].error.code == ErrorCode.FILE_TOO_LARGE
    assert failed[0].error.detail == expected
    remaining = [m for m in result.members if m.ordinal != 0]
    assert remaining
    assert all(m.status == MemberState.UPLOADED and m.error is None for m in remaining)

    assert await snapshot(managed_case) == before, "the prior publication changed"
    async with maker() as db:
        current = await IngestionBatchRepository().get(batch.id, db)
    assert current.status == State.FAILED and current.result is None
    assert current.generation == batch.generation
    assert current.execution_token is None
    assert current.lease_deadline is None


async def test_unrelated_file_too_large_exception_keeps_generic_text(
    managed_case, monkeypatch
):
    """Only the reviewed typed detail is publishable; a plain AppException is not."""
    from mkobi.utils.exceptions import AppException
    from mkobi.workers import ingestion_batch_worker as worker

    _maker, _service, _activated, _config = managed_case
    batch = await admit(managed_case, [[source_row()]])

    def refuse(*_args, **_kwargs):
        raise AppException(
            code=ErrorCode.FILE_TOO_LARGE, detail="/synthetic/private.csv"
        )

    monkeypatch.setattr(worker, "prepare_batch", refuse)
    result = await run(managed_case, batch)
    assert result.status == State.FAILED
    assert result.error is not None
    assert result.error.code == ErrorCode.FILE_TOO_LARGE
    assert result.error.detail == "Managed batch could not be processed"


async def test_unexpected_error_with_secret_keeps_generic_text(
    managed_case, monkeypatch
):
    """An unexpected exception never leaks its text into the public detail."""
    from mkobi.workers import ingestion_batch_worker as worker

    _maker, _service, _activated, _config = managed_case
    batch = await admit(managed_case, [[source_row()]])

    def explode(*_args, **_kwargs):
        raise RuntimeError("secret=/synthetic/private.csv token=abc123")

    monkeypatch.setattr(worker, "prepare_batch", explode)
    result = await run(managed_case, batch)
    assert result.status == State.FAILED
    assert result.error is not None
    assert result.error.code == ErrorCode.PROCESSING_FAILED
    assert result.error.detail == "Managed batch could not be processed"
    assert "synthetic" not in result.error.detail
    assert "token" not in result.error.detail


async def test_cancelled_execution_never_commits_partial_publication(
    managed_case, monkeypatch
):
    """A batch cancelled mid-preparation leaves the prior publication untouched.

    The publication transaction only starts after preparation and the owned
    generation revalidation, so a cancellation that clears the execution fence
    makes publication refuse. The retained aggregate rows, filter options and
    revision are exactly the pre-cancellation snapshot.
    """
    import asyncio
    import threading

    from mkobi.workers import ingestion_batch_worker as worker

    maker, service, activated, config = managed_case
    await run(managed_case, await admit(managed_case, [[source_row()]]))
    before = await snapshot(managed_case)
    batch = await admit(managed_case, [[source_row(researchDate="2025-01-01")]])

    entered, release = threading.Event(), threading.Event()
    original = worker.prepare_batch

    def paused(*args, **kwargs):
        entered.set()
        while not release.wait(0.02):
            pass
        return original(*args, **kwargs)

    monkeypatch.setattr(worker, "prepare_batch", paused)
    execution = asyncio.create_task(
        worker.run_ingestion_batch(
            batch.id, batch.generation, maker=maker, config=config
        )
    )
    try:
        assert await asyncio.to_thread(entered.wait, 5)
        async with maker() as db:
            cancelled = await service.cancel(activated.dashboard_id, batch.id, db)
        assert cancelled.status == State.CANCELLED
    finally:
        release.set()
    await asyncio.wait_for(execution, timeout=30)

    result = await status_of(managed_case, batch.id)
    assert result.status == State.CANCELLED
    assert result.result is None and result.progress < 100
    assert await snapshot(managed_case) == before


# --- APPEND-overlap probe plan and measured cost -----------------------------


def _segment_field_map(activated: Any) -> dict[str, str]:
    """Segment graph id -> the one dimension its chart adds to the base grain."""
    return {
        activated.binding.runtime_ids.graphs[
            chart.stored_graph_key
        ]: chart.segment_field
        for chart in activated.binding.snapshot.charts
        if chart.segment_field is not None
    }


def _base_dims(index: int) -> dict[str, Any]:
    # Bounded option cardinality: 400 dates and 25 brands keep the date step
    # selective while every control stays far below max_filter_dim_values.
    return {
        "date": (date(2020, 1, 1) + timedelta(days=index % 400)).isoformat(),
        "audience": "Adults",
        "category": "Category",
        "advertiser": "Advertiser",
        "brand": f"Brand {index // 400}",
    }


def _probe_dims(segment_field: str, index: int) -> dict[str, Any]:
    dims = _base_dims(index)
    dims[segment_field] = {
        "duration_seconds": float(index),
        "ad_type": f"Type {index}",
        "distribution": f"Dist {index}",
        "prime_status": f"Prime {index}",
        "position": f"Position {index}",
        "channel": f"Channel {index}",
    }[segment_field]
    return dims


def _probe_metrics(index: int) -> dict[str, Any]:
    return {
        "RtgPerSum": float(index + 1),
        "__mkobi_coverage": {
            "eligible_facts": 1,
            "measures": {"RtgPerSum": {"observed": 1}},
            "pairs": {},
        },
    }


def _recordset() -> Any:
    return (
        func
        .jsonb_to_recordset(bindparam("document", type_=JSONB))
        .table_valued(
            column("dashboard_id", PG_UUID(as_uuid=True)),
            column("graph_id", PG_UUID(as_uuid=True)),
            column("dims", JSONB),
            column("metrics", JSONB),
        )
        .render_derived(with_types=True)
    )


def _chunks(
    document: list[dict[str, Any]], size: int = 2_000
) -> list[list[dict[str, Any]]]:
    return [
        document[offset : offset + size] for offset in range(0, len(document), size)
    ]


async def _seed_overlap_rows(maker: Any, activated: Any) -> None:
    dashboard_id = activated.dashboard_id
    fields = _segment_field_map(activated)
    storage = [
        {
            "dashboard_id": str(dashboard_id),
            "graph_id": str(graph_id),
            "dims": _canonicalize_dims(_probe_dims(field, index)),
            "metrics": _probe_metrics(index),
        }
        for graph_id, field in fields.items()
        for index in range(OVERLAP_STORED_ROWS_PER_GRAPH)
    ]
    # The date step reads the stored base graph, so it is seeded too.
    base_graph = activated.binding.runtime_ids.graphs["annual-brand-volume"]
    storage += [
        {
            "dashboard_id": str(dashboard_id),
            "graph_id": str(base_graph),
            "dims": _canonicalize_dims(_base_dims(index)),
            "metrics": _probe_metrics(index),
        }
        for index in range(OVERLAP_STORED_ROWS_PER_GRAPH)
    ]
    async with maker() as db:
        for chunk in _chunks(storage):
            recordset = _recordset()
            await db.execute(
                insert(AggregatedData.__table__).from_select(
                    ["dashboard_id", "graph_id", "dims", "metrics"],
                    select(
                        recordset.c.dashboard_id,
                        recordset.c.graph_id,
                        recordset.c.dims,
                        recordset.c.metrics,
                    ),
                ),
                {"document": chunk},
            )
        await db.commit()
        await db.execute(text("ANALYZE aggregated_data"))
        await db.commit()


def _incoming_records(
    activated: Any,
) -> list[tuple[Any, dict[str, Any], dict[str, Any]]]:
    return [
        (
            graph_id,
            _canonicalize_dims(_probe_dims(field, index)),
            _probe_metrics(index),
        )
        for graph_id, field in _segment_field_map(activated).items()
        for index in range(OVERLAP_INCOMING_ROWS_PER_GRAPH)
    ]


async def _publication_seconds(managed_case: Any) -> float:
    """Time one real publication carrying the same 12,000 segment-graph keys.

    The batch carries 2,000 facts on distinct dates whose dates overlap the
    stored fixture but whose segment keys do not, so it is a Level 2 date-only
    overlap that publishes without a decision (preparation, publication, options
    and completion).
    """
    maker, service, activated, _ = managed_case
    start = date(2020, 1, 1)
    facts = [
        source_row(
            researchDate=(start + timedelta(days=index % 20)).isoformat(),
            brandName_clean=f"Batch brand {index}",
        )
        for index in range(OVERLAP_INCOMING_ROWS_PER_GRAPH)
    ]
    batch = await admit(managed_case, [facts])
    started = time.perf_counter()
    completed = await run(managed_case, batch)
    elapsed = time.perf_counter() - started
    assert completed.status == State.COMPLETED, completed.error
    return elapsed


def _plan_nodes(plan: Any) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            if "Node Type" in node:
                found.append(node)
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(plan)
    return found


async def _explain(raw: Any, read: Any) -> dict[str, Any]:
    rows = await raw.fetch(
        f"EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) {read.sql}", *read.parameters
    )
    payload = rows[0][0]
    if isinstance(payload, (str, bytes, bytearray)):
        payload = json.loads(payload)
    return payload[0]["Plan"] if isinstance(payload, list) else payload["Plan"]


async def _shape_seconds(
    maker: Any,
    activated: Any,
    records: list[Any],
    base_graph: Any,
    dates: tuple[date, ...],
    shape: str,
) -> float:
    """Time one materialisation shape (the two overlap statements only)."""
    repository = AggregatedDataRepository()
    async with maker() as db:
        started = time.perf_counter()
        overlaps = await repository.segment_key_overlap(
            activated.dashboard_id, records, db, shape=shape
        )
        await repository.represented_dates_for_graph(
            activated.dashboard_id, base_graph, db, dates
        )
        elapsed = time.perf_counter() - started
        assert len(overlaps) == 6
        assert all(row.matching_rows > 0 for row in overlaps)
        await db.rollback()
    return elapsed


async def _shape_plan(
    maker: Any,
    activated: Any,
    records: list[Any],
    base_graph: Any,
    dates: tuple[date, ...],
    shape: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Capture the join and date plans of one materialisation shape."""
    repository = AggregatedDataRepository()
    async with maker() as db:
        with fx.capture_query_reads(maker) as reads:
            await repository.segment_key_overlap(
                activated.dashboard_id, records, db, shape=shape
            )
            await repository.represented_dates_for_graph(
                activated.dashboard_id, base_graph, db, dates
            )
        join = next(
            read
            for read in reads
            if "LATERAL" in read.sql and "aggregated_data" in read.sql
        )
        date_read = next(
            read
            for read in reads
            if "dims ->> 'date'" in read.sql and "aggregated_data" in read.sql
        )
        raw = (await (await db.connection()).get_raw_connection()).driver_connection
        join_nodes = _plan_nodes(await _explain(raw, join))
        date_nodes = _plan_nodes(await _explain(raw, date_read))
        await db.rollback()
    return join_nodes, date_nodes


async def test_overlap_check_plan_and_cost(managed_case):
    """The probe plans onto both indexes and stays within the pre-registered bound.

    Measured on this fixture: temporary table 0.174 s, chunked 0.159 s (so the
    chunked shape ships), against a 3.957 s real publication of the same 12,000
    segment keys -> 4.0 %. The join plan is ``Nested Loop -> Limit -> Index Scan``
    on ``uq_aggregated_data_dashboard_graph_dims`` with the full three-column
    ``Index Cond`` (16,200 shared hit blocks, 13.7 ms); the date plan is an
    ``Index Scan`` on ``idx_aggregated_data_dashboard_graph_date`` (820 hit
    blocks, 0.59 ms, 7 rows).
    """
    maker, _, activated, _ = managed_case
    await _seed_overlap_rows(maker, activated)
    records = _incoming_records(activated)
    publication_seconds = await _publication_seconds(managed_case)
    base_graph = activated.binding.runtime_ids.graphs["annual-brand-volume"]
    dates = tuple(
        sorted({date(2020, 1, 1) + timedelta(days=index) for index in range(7)})
    )
    temporary_seconds = min([
        await _shape_seconds(
            maker, activated, records, base_graph, dates, "temporary_table"
        )
        for _ in range(3)
    ])
    chunked_seconds = min([
        await _shape_seconds(maker, activated, records, base_graph, dates, "chunked")
        for _ in range(3)
    ])
    # The chunked shape ships: it is the simpler no-DDL path and the measured
    # difference stays within noise. It must not be materially slower.
    assert chunked_seconds <= temporary_seconds * 1.10, (
        temporary_seconds,
        chunked_seconds,
    )
    detection_seconds = chunked_seconds
    join_nodes, date_nodes = await _shape_plan(
        maker, activated, records, base_graph, dates, "chunked"
    )
    assert not [
        node
        for node in join_nodes
        if node.get("Node Type") == "Seq Scan"
        and node.get("Relation Name") == "aggregated_data"
    ], join_nodes
    assert any(
        node.get("Index Name") == "uq_aggregated_data_dashboard_graph_dims"
        for node in join_nodes
    ), [
        (node.get("Node Type"), node.get("Index Name"), node.get("Index Cond"))
        for node in join_nodes
    ]
    assert not [
        node
        for node in date_nodes
        if node.get("Node Type") == "Seq Scan"
        and node.get("Relation Name") == "aggregated_data"
    ], date_nodes
    assert any(
        node.get("Index Name") == "idx_aggregated_data_dashboard_graph_date"
        for node in date_nodes
    ), date_nodes
    assert detection_seconds <= OVERLAP_MAX_SECONDS, detection_seconds
    assert detection_seconds <= OVERLAP_MAX_WRITE_SHARE * publication_seconds, (
        detection_seconds,
        publication_seconds,
        temporary_seconds,
        chunked_seconds,
    )
