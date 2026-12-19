"""Date-only APPEND overlap: two-stage classification, confirmation and cancel.

The Theiss template declares the ``date_only`` APPEND policy, so publication
compares stored and incoming date bounds first and evaluates exact represented
dates only inside the intersecting range. Disjoint ranges exit after the bounds
statement; an intersection without a common represented date publishes normally;
a shared represented date pauses for confirmation. No segment-key, full-key or
hash probe runs in this mode.
"""

from __future__ import annotations

import asyncio
import gzip
import inspect
import json
import time
from contextlib import contextmanager
from datetime import date
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import delete, event, select

from mkobi.db.models.aggregated_data import AggregatedData
from mkobi.db.models.ingestion_batch import IngestionBatch
from mkobi.db.repositories.aggregated_data_repo import AggregatedDataRepository
from mkobi.models.enums import (
    ErrorCode,
    IngestionBatchStatus as State,
    OverlapLevel,
)
from mkobi.models.ingestion_batch import (
    BatchLoadRequest,
    build_overlap_report,
    overlap_report_digest,
)
from mkobi.utils.exceptions import AppException
from mkobi.workers import ingestion_batch_worker as worker
from tests.dashboard_packages import test_batch_publication as publication
from tests.dashboard_packages.test_theiss_preprocessing import source_row

managed_case = publication.managed_case
package_env = publication.package_env
admit = publication.admit
run = publication.run
status_of = publication.status_of
snapshot = publication.snapshot
overlap_report_of = publication.overlap_report_of


def test_segment_key_overlap_probe_surface_is_absent_with_live_date_route():
    """Removed segment-key probe symbols are absent; the date overlap path stays.

    Negative control: the same existence predicate finds the live date
    repository methods, the live interface declarations and the live worker
    overlap route, so the absence assertions cannot pass because of a failed
    import or a wrong module.
    """
    import mkobi.db.repositories.aggregated_data_repo as repository_module
    from mkobi.interfaces.repository_interfaces import IAggregatedDataRepository

    def present(target: Any, name: str) -> bool:
        return hasattr(target, name)

    removed_module_symbols = (
        "OVERLAP_ROWS_PER_STATEMENT",
        "_OVERLAP_TEMP_TABLE",
        "OVERLAP_SHAPES",
        "_IncomingRecord",
        "GraphKeyOverlap",
        "_overlap_chunks",
        "_overlap_incoming_relation",
        "_overlap_recordset",
        "_overlap_counts_statement",
    )
    removed_repository_methods = (
        "segment_key_overlap",
        "_segment_overlap_temp_table",
        "_segment_overlap_chunked",
        "represented_dates_for_graph",
    )
    live_repository_methods = (
        "stored_period_bounds",
        "represented_dates_in_range",
        "bulk_insert",
    )

    for name in live_repository_methods:
        assert present(AggregatedDataRepository, name), name
        assert present(IAggregatedDataRepository, name), name
    assert present(worker, "detect_append_overlap")
    assert callable(worker.detect_append_overlap)

    for name in removed_module_symbols:
        assert not present(repository_module, name), name
    for name in removed_repository_methods:
        assert not present(AggregatedDataRepository, name), name
    assert not present(IAggregatedDataRepository, "represented_dates_for_graph")

    parameters = inspect.signature(worker.detect_append_overlap).parameters
    assert "on_chunk" in parameters
    for name in ("staging", "chunk_rows"):
        assert name not in parameters, name


class OverlapSpy:
    """Records repository calls, SQL and lease renewals during one overlap pass."""

    def __init__(self) -> None:
        self.active = False
        self.detect_calls = 0
        self.bounds_calls = 0
        self.bounds_args: list[tuple[Any, Any]] = []
        self.bounds_results: list[tuple[date | None, date | None]] = []
        self.range_calls: list[tuple[date, date, tuple[date, ...]]] = []
        self.chunk_iter_calls = 0
        self.canonicalize_calls = 0
        self.renewals = 0
        self.sql: list[str] = []


@contextmanager
def overlap_spies(case: Any, monkeypatch: pytest.MonkeyPatch):
    """Install call/SQL spies while a batch executes one overlap pass."""
    maker = case[0]
    engine = maker.kw["bind"].sync_engine
    spy = OverlapSpy()

    original_detect = worker.detect_append_overlap

    async def observed_detect(*args: Any, **kwargs: Any):
        spy.active = True
        try:
            return await original_detect(*args, **kwargs)
        finally:
            spy.active = False
            spy.detect_calls += 1

    monkeypatch.setattr(worker, "detect_append_overlap", observed_detect)

    original_bounds = getattr(AggregatedDataRepository, "stored_period_bounds", None)

    async def bounds(self: Any, dashboard_id: Any, graph_id: Any, db: Any):
        if spy.active:
            spy.bounds_calls += 1
            spy.bounds_args.append((dashboard_id, graph_id))
        if original_bounds is None:
            raise AssertionError(
                "AggregatedDataRepository.stored_period_bounds is missing"
            )
        result = await original_bounds(self, dashboard_id, graph_id, db)
        if spy.active:
            spy.bounds_results.append(result)
        return result

    monkeypatch.setattr(
        AggregatedDataRepository, "stored_period_bounds", bounds, raising=False
    )

    original_range = getattr(
        AggregatedDataRepository, "represented_dates_in_range", None
    )

    async def in_range(
        self: Any,
        dashboard_id: Any,
        graph_id: Any,
        db: Any,
        start: date,
        end: date,
        incoming_dates: tuple[date, ...],
    ):
        if spy.active:
            spy.range_calls.append((start, end, tuple(incoming_dates)))
        if original_range is None:
            raise AssertionError(
                "AggregatedDataRepository.represented_dates_in_range is missing"
            )
        return await original_range(
            self, dashboard_id, graph_id, db, start, end, incoming_dates
        )

    monkeypatch.setattr(
        AggregatedDataRepository, "represented_dates_in_range", in_range, raising=False
    )

    original_chunks = worker.iter_prepared_graph_chunks

    def chunks(*args: Any, **kwargs: Any):
        if spy.active:
            spy.chunk_iter_calls += 1
        return original_chunks(*args, **kwargs)

    monkeypatch.setattr(worker, "iter_prepared_graph_chunks", chunks)

    from mkobi.data.storage import manager as storage_manager

    original_canonicalize = storage_manager._canonicalize_dims

    def canonicalize(dims: Any):
        if spy.active:
            spy.canonicalize_calls += 1
        return original_canonicalize(dims)

    monkeypatch.setattr(storage_manager, "_canonicalize_dims", canonicalize)
    if hasattr(worker, "_canonicalize_dims"):
        monkeypatch.setattr(worker, "_canonicalize_dims", canonicalize)

    original_renew = worker.renew_publication

    async def renew(claim: Any, db: Any, settings: Any):
        if spy.active:
            spy.renewals += 1
        return await original_renew(claim, db, settings)

    monkeypatch.setattr(worker, "renew_publication", renew)

    def on_sql(
        conn: Any,
        cursor: Any,
        statement: str,
        parameters: Any,
        context: Any,
        executemany: Any,
    ) -> None:
        # The inter-stage lease renewal writes ingestion_batches, not overlap
        # evidence; every other statement inside the pass is captured.
        if spy.active and "update ingestion_batches" not in statement.lower():
            spy.sql.append(statement)

    event.listen(engine, "before_cursor_execute", on_sql)
    try:
        yield spy
    finally:
        event.remove(engine, "before_cursor_execute", on_sql)


def _chart_ids(case: Any) -> list[str]:
    _, _, activated, _ = case
    return sorted(chart.id for chart in activated.binding.snapshot.charts)


def _base_graph(case: Any) -> Any:
    _, _, activated, _ = case
    return activated.binding.runtime_ids.graphs[
        next(
            chart.stored_graph_key
            for chart in activated.binding.snapshot.charts
            if chart.dimensions == activated.binding.snapshot.processing.base_grain
        )
    ]


def _assert_no_probe_sql(sql: list[str]) -> None:
    joined = " \n ".join(sql).lower()
    for forbidden in (
        "jsonb_to_recordset",
        "lateral",
        "cast(dims as text)",
        "cast(aggregated_data.dims as text)",
        "uq_aggregated_data_dashboard_graph_dims",
    ):
        assert forbidden not in joined, (forbidden, sql)
    assert not any("hash" in statement.lower() for statement in sql), sql


async def test_append_date_mode_overlap_disjoint_ranges_skip_exact_date_evaluation(
    managed_case, monkeypatch
):
    """Disjoint bounds exit after one bounds statement and never evaluate dates."""
    first = await run(managed_case, await admit(managed_case, [[source_row()]]))
    assert first.status == State.COMPLETED

    with overlap_spies(managed_case, monkeypatch) as spy:
        incoming = await admit(
            managed_case,
            [[source_row(researchDate="2025-01-01", RtgPerSum="50")]],
        )
        result = await run(managed_case, incoming)

    assert result.status == State.COMPLETED
    assert spy.detect_calls == 1
    assert spy.bounds_calls == 1
    assert spy.bounds_args == [
        (managed_case[2].dashboard_id, _base_graph(managed_case))
    ]
    assert spy.bounds_results == [(date(2024, 1, 3), date(2024, 1, 3))]
    assert spy.range_calls == []
    assert spy.chunk_iter_calls == 0
    assert spy.canonicalize_calls == 0
    assert spy.renewals == 0, "a disjoint range must not renew between stages"
    assert len(spy.sql) == 1, spy.sql
    sql = spy.sql[0].lower()
    assert "min(dims ->> 'date')" in sql
    assert "max(dims ->> 'date')" in sql
    assert "select distinct dims ->> 'date'" not in sql
    _assert_no_probe_sql(spy.sql)

    report = await overlap_report_of(managed_case, incoming.id)
    assert report["level"] == "none"
    assert report["confirmation_required"] is False
    assert report["overlapping_dates"] == []
    assert report["aggregate_rows"] == {
        "incoming": 0,
        "matching": 0,
        "new": 0,
        "identical": 0,
        "per_graph": [],
    }
    assert report["excluded_chart_ids"] == _chart_ids(managed_case)


async def test_append_date_mode_overlap_intersecting_bounds_without_common_date_proceeds(
    managed_case, monkeypatch
):
    """Bounds intersect but no represented date is shared, so publication proceeds."""
    first = await run(
        managed_case,
        await admit(
            managed_case,
            [
                [
                    source_row(researchDate="2024-01-01"),
                    source_row(researchDate="2024-01-10", brandName_clean="Other"),
                ]
            ],
        ),
    )
    assert first.status == State.COMPLETED
    before = await snapshot(managed_case)

    with overlap_spies(managed_case, monkeypatch) as spy:
        incoming = await admit(
            managed_case, [[source_row(researchDate="2024-01-05", RtgPerSum="50")]]
        )
        result = await run(managed_case, incoming)

    assert result.status == State.COMPLETED
    assert spy.bounds_calls == 1
    assert spy.bounds_results == [(date(2024, 1, 1), date(2024, 1, 10))]
    assert spy.range_calls == [
        (date(2024, 1, 5), date(2024, 1, 5), (date(2024, 1, 5),))
    ]
    assert spy.chunk_iter_calls == 0
    assert spy.canonicalize_calls == 0
    assert len(spy.sql) == 2, spy.sql
    assert "min(dims ->> 'date')" in spy.sql[0].lower()
    bounded = spy.sql[1].lower()
    assert "select distinct dims ->> 'date'" in bounded
    assert "dims ->> 'date' >=" in bounded
    assert "dims ->> 'date' <=" in bounded
    _assert_no_probe_sql(spy.sql)

    report = await overlap_report_of(managed_case, incoming.id)
    assert report["level"] == "none"
    assert report["confirmation_required"] is False
    assert report["overlapping_dates"] == []
    assert report["incoming_dates"] == ["2024-01-05"]
    assert await snapshot(managed_case) != before


async def test_append_date_mode_overlap_shared_date_warns_for_confirmation(
    managed_case, monkeypatch
):
    """A represented date in common yields the typed date warning and pauses."""
    first = await run(
        managed_case, await admit(managed_case, [[source_row(RtgPerSum="100")]])
    )
    assert first.status == State.COMPLETED
    before = await snapshot(managed_case)

    with overlap_spies(managed_case, monkeypatch) as spy:
        incoming = await admit(managed_case, [[publication._base_collision_row()]])
        warned = await run(managed_case, incoming)

    assert warned.status == State.AWAITING_CONFIRMATION
    assert warned.warning_revision == 1
    assert warned.overlap is not None
    assert warned.overlap.level is OverlapLevel.DATE_OVERLAP
    assert warned.overlap.confirmation_required is True
    assert watched_overlap(spy) == {
        "bounds_calls": 1,
        "bounds_results": [(date(2024, 1, 3), date(2024, 1, 3))],
        "range_calls": [(date(2024, 1, 3), date(2024, 1, 3), (date(2024, 1, 3),))],
        "chunk_iter_calls": 0,
        "canonicalize_calls": 0,
    }
    assert len(spy.sql) == 2, spy.sql
    _assert_no_probe_sql(spy.sql)

    report = await overlap_report_of(managed_case, incoming.id)
    assert report["level"] == "date_overlap"
    assert report["confirmation_required"] is True
    assert report["overlapping_dates"] == ["2024-01-03"]
    assert report["incoming_dates"] == ["2024-01-03"]
    assert report["aggregate_rows"] == {
        "incoming": 0,
        "matching": 0,
        "new": 0,
        "identical": 0,
        "per_graph": [],
    }
    assert report["excluded_chart_ids"] == _chart_ids(managed_case)
    assert await snapshot(managed_case) == before


def watched_overlap(spy: OverlapSpy) -> dict[str, Any]:
    return {
        "bounds_calls": spy.bounds_calls,
        "bounds_results": spy.bounds_results,
        "range_calls": spy.range_calls,
        "chunk_iter_calls": spy.chunk_iter_calls,
        "canonicalize_calls": spy.canonicalize_calls,
    }


async def test_append_date_mode_overlap_runs_no_segment_full_key_or_hash_probe(
    managed_case, monkeypatch
):
    """The date-mode pass runs exactly the bounds aggregate and bounded date query."""
    first = await run(
        managed_case, await admit(managed_case, [[source_row(RtgPerSum="100")]])
    )
    assert first.status == State.COMPLETED

    with overlap_spies(managed_case, monkeypatch) as spy:
        incoming = await admit(managed_case, [[source_row(RtgPerSum="150")]])
        warned = await run(managed_case, incoming)

    assert warned.status == State.AWAITING_CONFIRMATION
    assert spy.chunk_iter_calls == 0
    assert spy.canonicalize_calls == 0
    assert len(spy.sql) == 2, spy.sql
    _assert_no_probe_sql(spy.sql)
    bounded = spy.sql[1].lower()
    assert "select distinct dims ->> 'date'" in bounded
    assert "from aggregated_data" in bounded


async def test_append_date_mode_overlap_confirm_bound_to_generation_revision_and_digest(
    managed_case,
):
    """Append anyway requires the exact observed generation/revision/digest tuple."""
    maker, service, activated, _ = managed_case
    first = await run(
        managed_case, await admit(managed_case, [[source_row(RtgPerSum="100")]])
    )
    assert first.status == State.COMPLETED
    incoming = await admit(managed_case, [[source_row(RtgPerSum="50")]])
    warned = await run(managed_case, incoming)
    assert warned.status == State.AWAITING_CONFIRMATION
    assert warned.overlap is not None
    assert warned.overlap.level is OverlapLevel.DATE_OVERLAP
    assert warned.overlap.confirmation_required is True
    assert warned.overlap.overlapping_dates == (date(2024, 1, 3),)
    digest = warned.overlap.digest
    before = await snapshot(managed_case)

    invalid_requests = [
        BatchLoadRequest(
            generation=warned.generation,
            warning_revision=warned.warning_revision,
            report_digest=None,
        ),
        BatchLoadRequest(
            generation=warned.generation + 1,
            warning_revision=warned.warning_revision,
            report_digest=digest,
        ),
        BatchLoadRequest(
            generation=warned.generation,
            warning_revision=(warned.warning_revision or 0) + 1,
            report_digest=digest,
        ),
        BatchLoadRequest(
            generation=warned.generation,
            warning_revision=warned.warning_revision,
            report_digest="stale-digest",
        ),
    ]
    for request in invalid_requests:
        async with maker() as db:
            with pytest.raises(AppException) as error:
                await service.load(activated.dashboard_id, incoming.id, request, db)
        assert error.value.code == ErrorCode.INVALID_TRANSITION
        assert error.value.details is not None
        current = error.value.details["current_report"]
        assert current["level"] == "date_overlap"
        assert current["confirmation_required"] is True
        assert current["overlapping_dates"] == ["2024-01-03"]
        assert current["digest"] == digest
        refused = await status_of(managed_case, incoming.id)
        assert refused.status == State.AWAITING_CONFIRMATION
        assert refused.generation == warned.generation
        assert refused.warning_revision == warned.warning_revision
        assert await snapshot(managed_case) == before

    async with maker() as db:
        queued = await service.load(
            activated.dashboard_id,
            incoming.id,
            BatchLoadRequest(
                generation=warned.generation,
                warning_revision=warned.warning_revision,
                report_digest=digest,
            ),
            db,
        )
    assert queued.status == State.QUEUED
    assert queued.generation == warned.generation + 1
    assert queued.prepared_members == 0
    async with maker() as db:
        row = await db.scalar(
            select(IngestionBatch).where(IngestionBatch.id == incoming.id)
        )
    assert row is not None
    assert row.confirmed_revision == warned.warning_revision
    assert row.confirmed_report_digest == digest

    completed = await run(managed_case, queued)
    assert completed.status == State.COMPLETED
    rows, state, _ = await snapshot(managed_case)
    base = activated.binding.runtime_ids.graphs["annual-brand-volume"]
    base_rows = [row for row in rows if row.graph_id == base]
    assert [row.metrics["RtgPerSum"] for row in base_rows] == [150.0]
    assert state.published_revision == 2

    # The consumed tuple can never confirm twice.
    async with maker() as db:
        with pytest.raises(AppException) as repeated:
            await service.load(
                activated.dashboard_id,
                incoming.id,
                BatchLoadRequest(
                    generation=warned.generation,
                    warning_revision=warned.warning_revision,
                    report_digest=digest,
                ),
                db,
            )
    assert repeated.value.code == ErrorCode.INVALID_TRANSITION
    assert (await status_of(managed_case, incoming.id)).status == State.COMPLETED


async def test_append_date_mode_overlap_cancel_leaves_data_and_revision_unchanged(
    managed_case,
):
    """Cancel upload from the date warning stops publication without writes."""
    maker, service, activated, _ = managed_case
    first = await run(
        managed_case, await admit(managed_case, [[source_row(RtgPerSum="100")]])
    )
    assert first.status == State.COMPLETED
    incoming = await admit(managed_case, [[source_row(RtgPerSum="50")]])
    warned = await run(managed_case, incoming)
    assert warned.status == State.AWAITING_CONFIRMATION and warned.overlap is not None
    assert warned.overlap.confirmation_required is True
    before = await snapshot(managed_case)

    async with maker() as db:
        cancelled = await service.cancel(activated.dashboard_id, incoming.id, db)
    assert cancelled.status == State.CANCELLED
    after = await snapshot(managed_case)
    assert after[0] == before[0]
    assert after[1].published_revision == before[1].published_revision
    assert after[1].reset_epoch == before[1].reset_epoch
    assert after[2] == before[2]

    # The warning can no longer be confirmed after cancellation.
    async with maker() as db:
        with pytest.raises(AppException) as refused:
            await service.load(
                activated.dashboard_id,
                incoming.id,
                BatchLoadRequest(
                    generation=warned.generation,
                    warning_revision=warned.warning_revision,
                    report_digest=warned.overlap.digest,
                ),
                db,
            )
    assert refused.value.code == ErrorCode.INVALID_TRANSITION


async def test_append_date_mode_overlap_empty_incoming_and_empty_store_skip_probes(
    managed_case, monkeypatch
):
    """An empty store runs only bounds; empty incoming dates run no overlap SQL."""
    with overlap_spies(managed_case, monkeypatch) as empty_store_spy:
        first = await admit(managed_case, [[source_row()]])
        completed_first = await run(managed_case, first)
    assert completed_first.status == State.COMPLETED
    assert empty_store_spy.bounds_calls == 1
    assert empty_store_spy.bounds_results == [(None, None)]
    assert empty_store_spy.range_calls == []
    assert len(empty_store_spy.sql) == 1, empty_store_spy.sql
    first_report = await overlap_report_of(managed_case, first.id)
    assert first_report["level"] == "none"
    assert first_report["confirmation_required"] is False

    with overlap_spies(managed_case, monkeypatch) as empty_dates_spy:
        zero = await admit(
            managed_case,
            [[source_row(Competitor="no", researchDate="broken")]],
        )
        completed_zero = await run(managed_case, zero)
    assert completed_zero.status == State.COMPLETED
    assert completed_zero.result is not None
    assert completed_zero.result.counts.eligible_rows == 0
    assert empty_dates_spy.bounds_calls == 0
    assert empty_dates_spy.range_calls == []
    assert empty_dates_spy.sql == []
    zero_report = await overlap_report_of(managed_case, zero.id)
    assert zero_report["level"] == "none"
    assert zero_report["confirmation_required"] is False
    assert zero_report["excluded_chart_ids"] == _chart_ids(managed_case)


def test_append_date_mode_overlap_report_digest_binds_date_decision():
    """The date report validates with zeros and its digest binds the decision."""
    report: dict[str, Any] = {
        "level": "date_overlap",
        "confirmation_required": True,
        "incoming_dates": ["2024-01-03", "2024-01-10"],
        "overlapping_dates": ["2024-01-03"],
        "aggregate_rows": {
            "incoming": 0,
            "matching": 0,
            "new": 0,
            "identical": 0,
            "per_graph": [],
        },
        "excluded_chart_ids": ["annual-brand-share", "weekly-weight-scatter"],
    }
    base = overlap_report_digest(report)
    built = build_overlap_report(report)
    assert built is not None
    assert built.level is OverlapLevel.DATE_OVERLAP
    assert built.confirmation_required is True
    assert built.overlapping_dates == (date(2024, 1, 3),)
    assert built.aggregate_rows.incoming == 0
    assert built.aggregate_rows.per_graph == ()
    assert built.digest == base

    # Diagnostic-only content never changes the digest.
    diagnosed = {
        **report,
        "aggregate_rows": {
            **report["aggregate_rows"],
            "identical": 5,
            "per_graph": [
                {
                    "graph_id": str(uuid4()),
                    "chart_id": "g05",
                    "dimensions": ["date"],
                    "incoming": 1,
                    "matching": 1,
                    "new": 0,
                    "identical": 5,
                }
            ],
        },
    }
    assert overlap_report_digest(diagnosed) == base

    mutations = {
        "level": lambda value: value.__setitem__("level", "key_overlap"),
        "incoming_dates": lambda value: value["incoming_dates"].append("2024-01-11"),
        "overlapping_dates": lambda value: value["overlapping_dates"].append(
            "2024-01-10"
        ),
        "excluded_chart_ids": lambda value: value["excluded_chart_ids"].append("extra"),
        "confirmation_required": lambda value: value.__setitem__(
            "confirmation_required", False
        ),
        "incoming": lambda value: value["aggregate_rows"].__setitem__("incoming", 1),
        "matching": lambda value: value["aggregate_rows"].__setitem__("matching", 1),
    }
    for name, mutate in mutations.items():
        candidate = {
            **report,
            "incoming_dates": list(report["incoming_dates"]),
            "overlapping_dates": list(report["overlapping_dates"]),
            "excluded_chart_ids": list(report["excluded_chart_ids"]),
            "aggregate_rows": dict(report["aggregate_rows"]),
        }
        mutate(candidate)
        assert overlap_report_digest(candidate) != base, name


async def test_append_date_mode_overlap_repository_bounds_and_range_queries(
    managed_case,
):
    """The repository bounds aggregate and bounded date query answer exactly."""
    maker, _, activated, _ = managed_case
    repo = AggregatedDataRepository()
    graph_id = _base_graph(managed_case)
    other_graph = next(
        candidate
        for candidate in activated.binding.runtime_ids.graphs.values()
        if candidate != graph_id
    )
    async with maker() as db:
        assert await repo.stored_period_bounds(
            activated.dashboard_id, graph_id, db
        ) == (None, None)
        assert await repo.stored_period_bounds(
            activated.dashboard_id, other_graph, db
        ) == (None, None)
        await db.execute(
            AggregatedData.__table__.insert(),
            [
                {
                    "dashboard_id": activated.dashboard_id,
                    "graph_id": graph_id,
                    "dims": {"date": "2024-01-01"},
                    "metrics": {"RtgPerSum": 1},
                },
                {
                    "dashboard_id": activated.dashboard_id,
                    "graph_id": graph_id,
                    "dims": {"date": "2024-01-05"},
                    "metrics": {"RtgPerSum": 2},
                },
                {
                    "dashboard_id": activated.dashboard_id,
                    "graph_id": graph_id,
                    "dims": {"date": "2024-01-10"},
                    "metrics": {"RtgPerSum": 3},
                },
                {
                    "dashboard_id": activated.dashboard_id,
                    "graph_id": other_graph,
                    "dims": {"date": "2024-02-01"},
                    "metrics": {"RtgPerSum": 4},
                },
            ],
        )
        await db.commit()

        engine = maker.kw["bind"].sync_engine
        statements: list[str] = []

        def on_sql(
            conn: Any,
            cursor: Any,
            statement: str,
            parameters: Any,
            context: Any,
            executemany: Any,
        ) -> None:
            statements.append(statement)

        event.listen(engine, "before_cursor_execute", on_sql)
        try:
            bounds = await repo.stored_period_bounds(
                activated.dashboard_id, graph_id, db
            )
            shared = await repo.represented_dates_in_range(
                activated.dashboard_id,
                graph_id,
                db,
                date(2024, 1, 2),
                date(2024, 1, 10),
                (
                    date(2024, 1, 1),
                    date(2024, 1, 5),
                    date(2024, 1, 10),
                    date(2024, 1, 15),
                ),
            )
            empty_incoming = await repo.represented_dates_in_range(
                activated.dashboard_id,
                graph_id,
                db,
                date(2024, 1, 1),
                date(2024, 1, 10),
                (),
            )
        finally:
            event.remove(engine, "before_cursor_execute", on_sql)

    assert bounds == (date(2024, 1, 1), date(2024, 1, 10))
    assert shared == {date(2024, 1, 5), date(2024, 1, 10)}
    assert empty_incoming == set()
    assert len(statements) == 2, statements
    bounds_sql = statements[0].lower()
    assert "min(dims ->> 'date')" in bounds_sql
    assert "max(dims ->> 'date')" in bounds_sql
    assert "::date" not in bounds_sql
    range_sql = statements[1].lower()
    assert "select distinct dims ->> 'date'" in range_sql
    assert "dims ->> 'date' >=" in range_sql
    assert "dims ->> 'date' <=" in range_sql


async def test_append_date_mode_overlap_pass_renews_lease_and_completes(
    managed_case, monkeypatch
):
    """One inter-stage renewal keeps each bounded date query within the lease."""
    _, service, activated, config = managed_case
    config.managed_batch = config.managed_batch.model_copy(
        update={
            "db_statement_timeout_seconds": 1,
            "db_lock_timeout_seconds": 1,
            "lease_safety_margin_seconds": 1,
            "heartbeat_seconds": 1,
            "execution_lease_seconds": 3,
        }
    )
    first = await run(
        managed_case, await admit(managed_case, [[source_row(RtgPerSum="100")]])
    )
    assert first.status == State.COMPLETED, first.error

    original_bounds = AggregatedDataRepository.stored_period_bounds
    original_range = AggregatedDataRepository.represented_dates_in_range
    durations: list[tuple[str, float]] = []

    async def slow_bounds(self: Any, *args: Any, **kwargs: Any):
        started = time.perf_counter()
        try:
            return await original_bounds(self, *args, **kwargs)
        finally:
            await asyncio.sleep(1.8)
            durations.append(("bounds", time.perf_counter() - started))

    async def slow_range(self: Any, *args: Any, **kwargs: Any):
        started = time.perf_counter()
        try:
            return await original_range(self, *args, **kwargs)
        finally:
            await asyncio.sleep(1.8)
            durations.append(("range", time.perf_counter() - started))

    monkeypatch.setattr(AggregatedDataRepository, "stored_period_bounds", slow_bounds)
    monkeypatch.setattr(
        AggregatedDataRepository, "represented_dates_in_range", slow_range
    )

    incoming = await admit(managed_case, [[source_row(RtgPerSum="50")]])
    warned = await run(managed_case, incoming)
    assert warned.status == State.AWAITING_CONFIRMATION, warned.error
    assert warned.overlap is not None
    assert warned.overlap.level is OverlapLevel.DATE_OVERLAP

    async with managed_case[0]() as db:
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
    assert [name for name, _elapsed in durations] == [
        "bounds",
        "range",
        "bounds",
        "range",
    ]
    assert all(elapsed >= 1.8 for _name, elapsed in durations)


def _reordered_binding(key: str) -> tuple[Any, Any]:
    """Return a real binding whose exact base-grain charts reorder dimensions."""
    from mkobi.dashboard_packages.models import DashboardPackageDefinition
    from mkobi.dashboard_packages.registry import load_dashboard_package
    from mkobi.models.dashboard_package import (
        DashboardPackageBinding,
        DashboardPackageRuntimeIds,
        definition_fingerprints,
    )

    definition = load_dashboard_package(key)
    document = definition.model_dump(mode="json")
    base_grain = set(document["processing"]["base_grain"])
    for chart in document["charts"]:
        if set(chart["dimensions"]) == base_grain:
            chart["dimensions"] = list(reversed(chart["dimensions"]))
    reordered = DashboardPackageDefinition.model_validate_json(json.dumps(document))
    fingerprint, data_fingerprint = definition_fingerprints(reordered)
    binding = DashboardPackageBinding(
        package_key=reordered.manifest.key,
        schema_version=reordered.manifest.schema_version,
        version=reordered.manifest.version,
        processor_key=reordered.manifest.processor,
        processor_version=reordered.manifest.processor_version,
        snapshot=reordered,
        fingerprint=fingerprint,
        data_contract_fingerprint=data_fingerprint,
        definition_revision=1,
        runtime_ids=DashboardPackageRuntimeIds(
            graphs={chart.stored_graph_key: uuid4() for chart in reordered.charts}
        ),
    )
    return binding, reordered


@pytest.mark.parametrize("key", ["theiss", "demo"])
async def test_detect_append_overlap_resolves_reordered_base_grain_chart(
    key, monkeypatch
):
    """Both real bindings resolve the same period source after reordering."""
    from types import SimpleNamespace

    binding, definition = _reordered_binding(key)
    base_chart = next(
        chart
        for chart in definition.charts
        if frozenset(chart.dimensions) == frozenset(definition.processing.base_grain)
    )
    expected_graph = binding.runtime_ids.graphs[base_chart.stored_graph_key]
    target_id = uuid4()
    calls: list[tuple[Any, Any]] = []

    async def bounds(self: Any, dashboard_id: Any, graph_id: Any, db: Any):
        calls.append((dashboard_id, graph_id))
        return (None, None)

    async def range_query(*args: Any, **kwargs: Any):
        raise AssertionError("range query must not run without stored bounds")

    monkeypatch.setattr(AggregatedDataRepository, "stored_period_bounds", bounds)
    monkeypatch.setattr(
        AggregatedDataRepository, "represented_dates_in_range", range_query
    )
    result = await worker.detect_append_overlap(
        SimpleNamespace(id=target_id),
        binding,
        SimpleNamespace(incoming_dates=(date(2024, 1, 3),)),
        None,
    )
    assert result.report["level"] == "none"
    assert result.report["confirmation_required"] is False
    assert calls == [(target_id, expected_graph)]


def test_market_rank_source_resolves_reordered_base_grain_chart():
    """The query market rank source uses the shared order-insensitive rule."""
    from mkobi.services.dashboard_query_service import DashboardQueryService

    _binding, definition = _reordered_binding("theiss")
    service = object.__new__(DashboardQueryService)
    chart = service._market_rank_source(definition, "RtgPerSum")
    assert chart.id == "annual-brand-volume"
    assert frozenset(chart.dimensions) == frozenset(definition.processing.base_grain)


def _demo_batch_upload(maker, batch_service, dashboard_id: Any, payload: bytes):
    from mkobi.models.enums import FileExtensionEnum
    from mkobi.models.ingestion_batch import BatchCreateRequest, BatchInput

    async def upload():
        async with maker() as db:
            status = await batch_service.create(
                dashboard_id,
                BatchCreateRequest(
                    members=(
                        BatchInput(
                            filename="demo.csv.gz",
                            extension=FileExtensionEnum.CSV_GZ,
                        ),
                    )
                ),
                db,
            )
            member = status.members[0]

            async def chunks():
                for offset in range(0, len(payload), 8192):
                    yield payload[offset : offset + 8192]

            await batch_service.upload_member(
                dashboard_id,
                status.id,
                member.id,
                chunks(),
                "application/gzip",
                db,
            )
            return await batch_service.finalize(dashboard_id, status.id, db)

    return upload()


@pytest.fixture
async def demo_date_case(package_env, tmp_path, monkeypatch):
    """Activate the real Demo package and own its durable batch rows."""
    from mkobi.config import get_config
    from mkobi.models.dashboard_package import DashboardPackageApplyRequest
    from mkobi.services.ingestion_batch_service import IngestionBatchService
    from mkobi.services.managed_dashboard_guard import ManagedDashboardGuard

    maker, actor, package_service = package_env
    async with maker() as db:
        activated = await package_service.apply(
            "demo", DashboardPackageApplyRequest(), db
        )
        await db.commit()
    config = get_config().model_copy(deep=True)
    config.upload.temp_dir = str(tmp_path)
    batch_service = IngestionBatchService(ManagedDashboardGuard(actor), config=config)

    async def deliver(*args: Any, **kwargs: Any):
        return None

    monkeypatch.setattr(
        "mkobi.services.ingestion_batch_service.ensure_batch_delivery", deliver
    )
    try:
        yield maker, batch_service, activated, config
    finally:
        async with maker() as db:
            await db.execute(
                delete(AggregatedData).where(
                    AggregatedData.dashboard_id == activated.dashboard_id
                )
            )
            await db.execute(
                delete(IngestionBatch).where(
                    IngestionBatch.context["dashboard_id"].astext
                    == str(activated.dashboard_id)
                )
            )
            await db.commit()


async def test_demo_date_mode_overlap_warns_digest_fences_cancel_and_confirms(
    demo_date_case,
):
    """Real Demo publication warns on shared dates, fences and continues."""
    from mkobi.dashboard_packages.demo.fixture import fixture_csv, fixture_rows
    from mkobi.models.ingestion_batch import (
        BatchLoadRequest,
        overlap_report_digest,
    )
    from mkobi.utils.exceptions import AppException

    maker, batch_service, activated, config = demo_date_case
    case = (maker, batch_service, activated, config)
    payload = gzip.compress(fixture_csv())
    dashboard_id = activated.dashboard_id

    first_batch = await _demo_batch_upload(maker, batch_service, dashboard_id, payload)
    first = await run(case, first_batch)
    assert first.status == State.COMPLETED, first.error
    first_report = await overlap_report_of(case, first_batch.id)
    assert first_report["level"] == "none"
    assert first_report["confirmation_required"] is False
    after_first = await snapshot(case)
    assert after_first[1].published_revision == 1

    warned_batch = await _demo_batch_upload(maker, batch_service, dashboard_id, payload)
    warned = await run(case, warned_batch)
    assert warned.status == State.AWAITING_CONFIRMATION, warned.error
    assert warned.overlap is not None
    assert warned.overlap.level is OverlapLevel.DATE_OVERLAP
    assert warned.overlap.confirmation_required is True
    report = await overlap_report_of(case, warned_batch.id)
    assert report["level"] == "date_overlap"
    assert report["confirmation_required"] is True
    assert report["overlapping_dates"] == sorted({
        row["Date"] for row in fixture_rows()
    })
    assert warned.overlap.digest == overlap_report_digest(report)

    async with maker() as db:
        with pytest.raises(AppException):
            await batch_service.load(
                dashboard_id,
                warned_batch.id,
                BatchLoadRequest(
                    generation=warned.generation,
                    warning_revision=warned.warning_revision,
                    report_digest="0" * 64,
                ),
                db,
            )
        await db.rollback()
        cancelled = await batch_service.cancel(dashboard_id, warned_batch.id, db)
    assert cancelled.status == State.CANCELLED
    after_cancel = await snapshot(case)
    assert after_cancel[0] == after_first[0]
    assert after_cancel[1].published_revision == after_first[1].published_revision

    confirmed_batch = await _demo_batch_upload(
        maker, batch_service, dashboard_id, payload
    )
    confirmed_warned = await run(case, confirmed_batch)
    assert confirmed_warned.status == State.AWAITING_CONFIRMATION
    assert confirmed_warned.overlap is not None
    async with maker() as db:
        loaded = await batch_service.load(
            dashboard_id,
            confirmed_batch.id,
            BatchLoadRequest(
                generation=confirmed_warned.generation,
                warning_revision=confirmed_warned.warning_revision,
                report_digest=confirmed_warned.overlap.digest,
            ),
            db,
        )
    completed = await run(case, loaded)
    assert completed.status == State.COMPLETED, completed.error
    after_confirm = await snapshot(case)
    assert after_confirm[1].published_revision == 2
    assert after_confirm[1].reset_epoch == after_first[1].reset_epoch
