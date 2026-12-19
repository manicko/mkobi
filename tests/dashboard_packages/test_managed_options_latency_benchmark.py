"""Committed options-only latency harness on the documented dataset shape.

The milestone's server-side target is a **200 ms p95** on an options-only read
(`chart_ids: []`). This module makes that target reproducible rather than
assumed: it seeds the documented dataset's shape at its declared row count, pins
the contract the read must keep, and reports a run set instead of a best run.

**Dataset.** The documented Theiss store holds 269,892 rows for one graph
(dashboard ``b6c559c8``, graph ``9ca87ec3``) over 1,070 days (2024-01-01 …
2026-12-05), 3 audiences, 9 categories and 59 brands. The harness reproduces
that shape at exactly 269,892 rows: a uniform synthetic series over the same
day range, the same three audience labels, 59 brands and 9 categories, with a
``segment`` split that makes every stored ``dims`` document unique. The real
store's rows are unevenly distributed (89,964 per audience, category shares from
46,650 to 1,956); the synthetic series is deliberately uniform, and every number
this harness reports is therefore *the documented shape*, not the production
distribution.

**Cost.** One bulk server-side insert plus ``ANALYZE`` (a few minutes in this
container: the 269,892-row insert with its seven indexes dominates), then a
bounded run set. The read itself issues four statements: three vocabulary groups
and the period bounds statement (tasks 371 and 372). The measured run set and
its runtime are recorded in ``.ai/research/dai-01-option-read-benchmark.md``.

**Cache protocol.** Three discarded warm-up runs, then the measured runs on the
same engine and session factory: PostgreSQL shared buffers, the asyncpg
prepared-statement path and the package binding are warm for every measured run;
nothing is dropped between runs, and no other client is running in this
container. Parameters are the shipped read's own.

**Percentile definition.** Nearest-rank on the ascending measured sample:
``p95 = values[ceil(0.95 * n) - 1]``; the median is the middle value for an odd
count and the mean of the two middle values for an even one, stated with the run
set so the definition travels with the numbers.

**A miss is reported, never tuned away.** This module asserts the contract and
prints the run set; it deliberately does not assert the 200 ms threshold, because
raising a timeout, dropping a statement's guarantee or narrowing the scope to
reach a number is exactly what the task forbids. The verdict lives in
``.ai/research/dai-01-option-read-benchmark.md``.
"""

from __future__ import annotations

import json
import math
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from typing import Any

import pytest
from sqlalchemy import distinct, event, func, select, text
from sqlalchemy.engine import Connection, ExecutionContext
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from mkobi.db.models.aggregated_data import AggregatedData
from mkobi.db.repositories.dashboard_query_repo import (
    DashboardQueryRepository,
    RowScope,
)
from mkobi.models.dashboard_query import (
    DashboardPackageQueryRequest,
    QueryOptionControl,
)
from tests.dashboard_packages import query_fixtures as fx
from tests.dashboard_packages.test_dashboard_query_date_bound import (
    capture_period_bounds_statement,
    explain_period_bounds,
)

pytestmark = pytest.mark.usefixtures("setup_test_database")

#: The documented store's row count for the observed graph.
DOCUMENTED_ROW_COUNT = 269_892
#: The documented store's calendar span (inclusive), 1,070 days.
DOCUMENTED_DAYS = 1_070
#: The documented store's audience labels, in a fixed order.
DOCUMENTED_AUDIENCES = ("W 30-50", "W 50+", "all 18+")
#: The documented store's category and brand cardinalities.
DOCUMENTED_CATEGORIES = 9
DOCUMENTED_BRANDS = 59
#: Task 378's server-side target for the options-only read.
TARGET_P95_MS = 200.0

#: Discarded warm-up runs, then the measured sample.
WARMUP_RUNS = 3
MEASURED_RUNS = 15

#: ``segment`` values that make every stored ``dims`` document unique.
_SEGMENTS = ("segment1", "segment2")
#: 1,070 days x 3 audiences x 59 brands x 2 segments = 378,780 unique slots.
_SLOTS_PER_SEGMENT = DOCUMENTED_DAYS * len(DOCUMENTED_AUDIENCES) * DOCUMENTED_BRANDS

_MEASURES = {
    "RtgPerSum": 1.0,
    "StandRtgPerSum": 1.0,
    "SalesRtgPerSum": 1.0,
    "StandSalesRtgPerSum": 1.0,
}


def _seed_statement() -> Any:
    """One server-side insert of the declared series at the documented count.

    Every stored ``dims`` document is unique: the day, audience, brand and
    segment are an injection of the row index, and every other key is a
    function of those, so the unique ``dims::text`` index accepts the series.
    """
    return text(
        """
        INSERT INTO aggregated_data (dashboard_id, graph_id, dims, metrics)
        SELECT
          :dashboard_id,
          :graph_id,
          jsonb_build_object(
            'date', to_char(DATE '2024-01-01' + (i % :days), 'YYYY-MM-DD'),
            'audience', (CAST(:audiences AS text[]))[((i / :days) % 3) + 1],
            'brand', 'B' || lpad((((i / :audience_stride) % :brands) + 1)::text, 2, '0'),
            'category', 'Cat ' || (
              (((i / :audience_stride) % :brands) % :categories) + 1)::text,
            'segment', (CAST(:segments AS text[]))[CASE WHEN i / :slots < 1 THEN 1 ELSE 2 END],
            'channel', 'C' || (
              (((i / :audience_stride) % :brands) % 3) + 1)::text,
            'duration_seconds', (10 + (i % 20))::float8,
            'ad_type', 'T' || ((i % 4) + 1)::text,
            'distribution', 'D' || ((i % 5) + 1)::text,
            'prime_status', CASE WHEN i % 2 = 0 THEN 'Prime' ELSE 'Unknown' END,
            'position', 'P' || ((i % 7) + 1)::text
          ),
          CAST(:metrics AS jsonb)
        FROM generate_series(0, :rows - 1) AS i
        """
    )


async def seed_documented_dataset(
    maker: async_sessionmaker[AsyncSession],
    dashboard_id: Any,
    graph_id: Any,
    admin_maker: async_sessionmaker[AsyncSession],
) -> None:
    """Replace the dashboard's stored rows with the documented-shape series."""
    async with maker() as db:
        await db.execute(
            text("DELETE FROM aggregated_data WHERE dashboard_id = :dashboard_id"),
            {"dashboard_id": dashboard_id},
        )
        await db.execute(
            _seed_statement(),
            {
                "dashboard_id": dashboard_id,
                "graph_id": graph_id,
                "rows": DOCUMENTED_ROW_COUNT,
                "days": DOCUMENTED_DAYS,
                "audiences": list(DOCUMENTED_AUDIENCES),
                "segments": list(_SEGMENTS),
                "brands": DOCUMENTED_BRANDS,
                "categories": DOCUMENTED_CATEGORIES,
                "audience_stride": DOCUMENTED_DAYS,
                "slots": _SLOTS_PER_SEGMENT,
                "metrics": json.dumps(_MEASURES),
            },
        )
        await db.commit()
    # The planner's choice must come from real statistics, never from an
    # empty relation's defaults. Task 499 migrations run as admin, so the
    # owner-only ANALYZE runs through the admin connection after DML commits.
    async with admin_maker() as db:
        await db.execute(text("ANALYZE aggregated_data"))
        await db.commit()


def _characteristic(value: float, digits: int = 1) -> float:
    return round(value, digits)


def run_set(durations_ms: list[float]) -> dict[str, float | int]:
    """Count, median, p95, min and max over one ascending sample (nearest rank)."""
    ordered = sorted(durations_ms)
    count = len(ordered)
    middle = count // 2
    median = (
        ordered[middle] if count % 2 else (ordered[middle - 1] + ordered[middle]) / 2
    )
    rank = math.ceil(0.95 * count)
    return {
        "count": count,
        "median_ms": _characteristic(median),
        "p95_ms": _characteristic(ordered[rank - 1]),
        "min_ms": _characteristic(ordered[0]),
        "max_ms": _characteristic(ordered[-1]),
        "spread_ms": _characteristic(ordered[-1] - ordered[0]),
    }


def _statement_kind(sql: str) -> str:
    """The option read's statement classes by the operator that distinguishes them."""
    if "unnest(" in sql:
        return "vocabulary"
    if "count(DISTINCT" in sql:
        return "coverage"
    return "bounds"


@contextmanager
def timed_statements(maker: async_sessionmaker[AsyncSession]) -> Iterator[list[Any]]:
    """Per-statement wall time of the reads issued inside the block."""
    engine = maker.kw["bind"].sync_engine
    running: list[float] = []
    timings: list[tuple[str, float]] = []

    def before(
        _connection: Connection,
        _cursor: Any,
        _statement: str,
        _parameters: Any,
        _context: ExecutionContext,
        _executemany: bool,
    ) -> None:
        running.append(time.perf_counter())

    def after(
        _connection: Connection,
        _cursor: Any,
        statement: str,
        _parameters: Any,
        _context: ExecutionContext,
        _executemany: bool,
    ) -> None:
        started = running.pop() if running else time.perf_counter()
        if "aggregated_data" in statement and statement.lstrip().lower().startswith(
            "select"
        ):
            timings.append((statement, (time.perf_counter() - started) * 1000.0))

    event.listen(engine, "before_cursor_execute", before)
    event.listen(engine, "after_cursor_execute", after)
    try:
        yield timings
    finally:
        event.remove(engine, "before_cursor_execute", before)
        event.remove(engine, "after_cursor_execute", after)


def _options_request() -> Any:
    """The shipped client's options-only body, as declared in the research note.

    One audience (the documented store's first label), one selected brand and one
    selected category (so every predicate slot is exercised), and all seven
    controls of the shipped store.
    """
    return DashboardPackageQueryRequest(
        chart_ids=[],
        audience=DOCUMENTED_AUDIENCES[0],
        entity_scope={
            "dimension_mode": "brand",
            "category_ids": ["Cat 1"],
            "entity_ids": ["B01"],
        },
        profile_year=2026,
        options=[
            QueryOptionControl(control_id="category"),
            QueryOptionControl(control_id="audience"),
            QueryOptionControl(control_id="entity_ids"),
            QueryOptionControl(control_id="profile-year"),
            QueryOptionControl(control_id="period"),
            QueryOptionControl(control_id="dimension_mode"),
            QueryOptionControl(control_id="rating"),
        ],
    )


async def _run_once(service: Any, dashboard_id: Any) -> float:
    started = time.perf_counter()
    await service.query(dashboard_id, _options_request())
    return (time.perf_counter() - started) * 1000.0


def _plan_nodes(node: Any) -> list[dict[str, Any]]:
    """Every plan node in one EXPLAIN JSON tree, root first."""
    found: list[dict[str, Any]] = []
    if isinstance(node, dict):
        if "Node Type" in node:
            found.append(node)
        for value in node.values():
            found.extend(_plan_nodes(value))
    elif isinstance(node, list):
        for value in node:
            found.extend(_plan_nodes(value))
    return found


def _as_json_payload(raw: Any) -> dict[str, Any]:
    """Decode one ``EXPLAIN (FORMAT JSON)`` scalar into its plan payload."""
    payload = raw
    if isinstance(payload, (str, bytes, bytearray)):
        payload = json.loads(payload)
    if isinstance(payload, list):
        payload = payload[0]
    return payload


_PLAN_FIELDS = (
    ("Relation Name", "relation"),
    ("Index Name", "index"),
    ("Index Cond", "index_cond"),
    ("Recheck Cond", "recheck_cond"),
    ("Filter", "filter"),
    ("Rows Removed by Filter", "rows_removed_by_filter"),
    ("Actual Startup Time", "startup_ms"),
    ("Actual Total Time", "total_ms"),
    ("Sort Key", "sort_key"),
    ("Sort Space Type", "sort_space_type"),
    ("Sort Space Used", "sort_space_used"),
    ("Workers Planned", "workers_planned"),
    ("Workers Launched", "workers_launched"),
    ("Shared Hit Blocks", "shared_hit_blocks"),
    ("Shared Read Blocks", "shared_read_blocks"),
    ("Temp Read Blocks", "temp_read_blocks"),
    ("Temp Written Blocks", "temp_written_blocks"),
)
_BUFFER_FIELDS = (
    "Shared Hit Blocks",
    "Shared Read Blocks",
    "Shared Dirtied Blocks",
    "Shared Written Blocks",
    "Local Hit Blocks",
    "Local Read Blocks",
    "Temp Read Blocks",
    "Temp Written Blocks",
)


def _plan_summary(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """The chosen plan nodes and their work counters, in plan order."""
    summary: list[dict[str, Any]] = []
    for node in _plan_nodes(payload.get("Plan", {})):
        entry: dict[str, Any] = {
            "node_type": node.get("Node Type"),
            "actual_rows": node.get("Actual Rows"),
            "actual_loops": node.get("Actual Loops"),
        }
        for source, name in _PLAN_FIELDS:
            if source in node:
                entry[name] = node[source]
        summary.append(entry)
    return summary


def _buffer_counters(payload: dict[str, Any]) -> dict[str, Any]:
    """The root node's inclusive buffer and temporary-space counters."""
    nodes = _plan_nodes(payload.get("Plan", {}))
    root = nodes[0] if nodes else {}
    return {
        name.lower().replace(" ", "_"): int(root[name])
        for name in _BUFFER_FIELDS
        if root.get(name) is not None
    }


def _explained(payload: dict[str, Any]) -> dict[str, Any]:
    """The plan and work counters one ``EXPLAIN (ANALYZE, BUFFERS)`` payload states."""
    return {
        "planning_ms": payload.get("Planning Time"),
        "execution_ms": payload.get("Execution Time"),
        "buffers": _buffer_counters(payload),
        "nodes": _plan_summary(payload),
    }


def _jsonable(value: object) -> object:
    """One captured parameter value in a JSON-serialisable form."""
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    return str(value)


def _vocabulary_label(sql: str) -> str:
    """Identify the vocabulary group a captured statement serves."""
    if "EXTRACT(year FROM" in sql:
        return "brand+year"
    if "ARRAY[dims ->> 'audience']" in sql:
        return "audience"
    return "category"


def _option_group_inputs(
    service: Any,
    definition: Any,
    request: Any,
) -> tuple[list[dict[str, Any]], RowScope | None]:
    """The request's grouped option contexts and its period context, without SQL.

    This mirrors ``_option_pages``' grouping using the production context and
    key functions, so each captured vocabulary statement can be paired with the
    eligibility predicate it was built from.
    """
    scope_base = service._base_scope(request, definition)
    controls = {control.id: control for control in definition.filters}
    groups: list[dict[str, Any]] = []
    positions: dict[tuple[object, ...], int] = {}
    bounds_context: RowScope | None = None
    for page_request in request.options:
        control = controls[page_request.control_id]
        dim_key = service._data_vocabulary_key(control, request.entity_scope)
        if dim_key is None:
            continue
        context = service._option_context(control, scope_base)
        if dim_key == "date":
            bounds_context = context
            continue
        finite = (
            dim_key == "year"
            and context.entity_scope is not None
            and (
                context.date_start in (date.min, date.max)
                or context.date_end in (date.min, date.max)
            )
        )
        key = service._option_context_key(context, finite)
        if key not in positions:
            positions[key] = len(groups)
            groups.append({"context": context, "finite": finite, "dim_keys": []})
        groups[positions[key]]["dim_keys"].append(dim_key)
    return groups, bounds_context


async def _option_cardinality(
    maker: async_sessionmaker[AsyncSession],
    repo: DashboardQueryRepository,
    graph_id: Any,
    dashboard_id: Any,
    context: RowScope,
    *,
    finite_date_bounds: bool = False,
    dim_keys: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Eligible rows and complete value cardinalities under one option context."""
    async with maker() as db:
        conditions = repo.row_conditions(
            graph_id,
            dashboard_id,
            context,
            finite_date_bounds=finite_date_bounds,
        )
        eligible = await db.scalar(
            select(func.count()).select_from(AggregatedData).where(*conditions)
        )
        complete: dict[str, int] = {}
        for dim_key in dim_keys:
            expression = repo._option_value_expression(dim_key)
            values = await db.scalar(
                select(func.count(distinct(expression)))
                .select_from(AggregatedData)
                .where(*conditions, expression.is_not(None))
            )
            complete[dim_key] = int(values or 0)
    return {"eligible_rows": int(eligible or 0), "complete_values": complete}


async def _explain_json(
    maker: async_sessionmaker[AsyncSession], read: fx.QueryRead
) -> dict[str, Any]:
    """``EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)`` the captured statement."""
    named, parameters = fx.explain_statement(read)
    async with maker() as db:
        raw = (
            await db.execute(
                text("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + named),
                parameters,
            )
        ).scalar_one()
    return _as_json_payload(raw)


async def _print_statement_diagnosis(
    maker: async_sessionmaker[AsyncSession],
    service: Any,
    result: Any,
    graph_id: Any,
) -> None:
    """Capture the exact statements, cardinalities, plans and work counters.

    The run set reports the envelope; this diagnostic attributes it to each
    production statement: query count and shape, bound input values, eligible
    row and complete value cardinality of each option context, the planner's
    chosen nodes and work counters, and the per-statement wall time. It runs
    after the measured sample on the same warm, freshly seeded dataset.
    """
    request = _options_request()
    with fx.capture_query_reads(maker) as reads, timed_statements(maker) as timings:
        await service.query(result.dashboard_id, request)
    timed = [milliseconds for _sql, milliseconds in timings]
    assert len(reads) == len(timed) == 4, (len(reads), len(timed))
    timed_reads = list(zip(reads, timed, strict=True))

    groups, bounds_context = _option_group_inputs(
        service, result.binding.snapshot, request
    )
    repo = DashboardQueryRepository()
    async with maker() as db:
        table_rows = int(
            await db.scalar(text("SELECT count(*) FROM aggregated_data")) or 0
        )
        graph_rows = int(
            await db.scalar(
                select(func.count())
                .select_from(AggregatedData)
                .where(
                    AggregatedData.dashboard_id == result.dashboard_id,
                    AggregatedData.graph_id == graph_id,
                )
            )
            or 0
        )
    vocabulary = [
        (read, milliseconds)
        for read, milliseconds in timed_reads
        if "unnest(" in read.sql
    ]
    bounds = [
        (read, milliseconds)
        for read, milliseconds in timed_reads
        if "unnest(" not in read.sql
    ]
    assert len(vocabulary) == len(groups) == 3, (len(vocabulary), len(groups))
    assert len(bounds) == 1, len(bounds)
    assert bounds_context is not None
    labels = [_vocabulary_label(read.sql) for read, _ in vocabulary]
    assert labels == ["category", "audience", "brand+year"], labels
    assert ["+".join(group["dim_keys"]) for group in groups] == labels

    print(
        "504-QUERY-SHAPE "
        + json.dumps(
            {
                "table_rows": table_rows,
                "graph_rows": graph_rows,
                "row_count": DOCUMENTED_ROW_COUNT,
                "query_count": len(reads),
                "vocabulary_statements": len(vocabulary),
                "bounds_statements": len(bounds),
                "request_controls": [
                    page_request.control_id for page_request in request.options
                ],
            },
            sort_keys=True,
        )
    )

    bounds_read, bounds_ms = bounds[0]
    bounds_cardinality = await _option_cardinality(
        maker, repo, graph_id, result.dashboard_id, bounds_context
    )
    entries = [
        {
            "label": "bounds",
            "statement_ms": _characteristic(bounds_ms),
            "sql": " ".join(bounds_read.sql.split()),
            "parameters": [_jsonable(value) for value in bounds_read.parameters],
            "transferred_rows": bounds_read.transferred_rows,
            **bounds_cardinality,
            **_explained(await _explain_json(maker, bounds_read)),
        }
    ]
    for label, group, (read, milliseconds) in zip(
        labels, groups, vocabulary, strict=True
    ):
        cardinality = await _option_cardinality(
            maker,
            repo,
            graph_id,
            result.dashboard_id,
            group["context"],
            finite_date_bounds=group["finite"],
            dim_keys=tuple(group["dim_keys"]),
        )
        entries.append({
            "label": label,
            "statement_ms": _characteristic(milliseconds),
            "sql": " ".join(read.sql.split()),
            "parameters": [_jsonable(value) for value in read.parameters],
            "transferred_rows": read.transferred_rows,
            **cardinality,
            **_explained(await _explain_json(maker, read)),
        })
    for entry in entries:
        print("504-DIAGNOSIS " + json.dumps(entry, sort_keys=True))


async def test_options_only_read_latency_on_the_documented_shape(
    managed_query_env: Any,
    admin_async_session_maker: async_sessionmaker[AsyncSession],
) -> None:
    """Benchmark the options-only read at the documented row count.

    The run set and the per-statement split are printed as one JSON line for the
    research note; the assertions here are the contract, never the latency.
    """
    maker, _actor, service, result = managed_query_env
    graph_id = result.binding.runtime_ids.graphs[
        result.binding.snapshot.layout.sections[0].chart_ids[0]
    ]
    await seed_documented_dataset(
        maker, result.dashboard_id, graph_id, admin_async_session_maker
    )

    for _ in range(WARMUP_RUNS):
        await _run_once(service, result.dashboard_id)

    durations: list[float] = []
    split: list[tuple[str, float]] = []
    for index in range(MEASURED_RUNS):
        if index == MEASURED_RUNS - 1:
            with timed_statements(maker) as timings:
                durations.append(await _run_once(service, result.dashboard_id))
            split = list(timings)
        else:
            durations.append(await _run_once(service, result.dashboard_id))

    # The contract on the documented row count: three vocabulary groups and the
    # period bounds statement, and no coverage aggregate (tasks 371, 372).
    kinds = [_statement_kind(sql) for sql, _milliseconds in split]
    assert kinds.count("vocabulary") == 3, kinds
    assert kinds.count("bounds") == 1, kinds
    assert kinds.count("coverage") == 0, kinds

    per_kind: dict[str, float] = {}
    for sql, milliseconds in split:
        kind = _statement_kind(sql)
        per_kind[kind] = per_kind.get(kind, 0.0) + milliseconds
    statements_total = sum(per_kind.values())

    print(
        "378-BENCHMARK "
        + json.dumps(
            {
                "row_count": DOCUMENTED_ROW_COUNT,
                "run_set": run_set(durations),
                "instrumented_run_ms": _characteristic(durations[-1]),
                "statement_ms": {
                    kind: _characteristic(value) for kind, value in per_kind.items()
                },
                "statement_share": _characteristic(
                    100.0 * statements_total / durations[-1]
                ),
                "residual_share": _characteristic(
                    100.0 * per_kind.get("vocabulary", 0.0) / durations[-1]
                ),
                "target_p95_ms": TARGET_P95_MS,
                "verdict": (
                    "met" if run_set(durations)["p95_ms"] <= TARGET_P95_MS else "miss"
                ),
            },
            sort_keys=True,
        )
    )
    await _print_statement_diagnosis(maker, service, result, graph_id)


async def test_period_bounds_statement_uses_the_date_index_at_the_documented_count(
    managed_query_env: Any,
    admin_async_session_maker: async_sessionmaker[AsyncSession],
) -> None:
    """The bounds statement's plan on the documented row count is an index scan.

    The statement is the exact one ``_observed_bounds`` issues, captured from the
    connection (scalar casts included); the documented count is what lets the
    planner choose the expression index at all.
    """
    maker, _actor, _service, result = managed_query_env
    graph_id = result.binding.runtime_ids.graphs[
        result.binding.snapshot.layout.sections[0].chart_ids[0]
    ]
    await seed_documented_dataset(
        maker, result.dashboard_id, graph_id, admin_async_session_maker
    )

    repo = DashboardQueryRepository()
    context = RowScope(audience=None, measure=fx.MEASURES[0])
    async with maker() as db:
        with fx.capture_query_reads(maker) as reads:
            bounds = await repo._observed_bounds(
                graph_id, result.dashboard_id, context, db
            )

    statement = capture_period_bounds_statement(reads)
    plan = await explain_period_bounds(maker, statement)
    print("378-PLAN\n" + plan)
    assert "idx_aggregated_data_dashboard_graph_date" in plan, plan
    assert "Seq Scan on aggregated_data" not in plan, plan

    # The bounds are the same day range a typed comparison of the same rows gives.
    async with maker() as db:
        typed = (
            await db.execute(
                select(
                    func.min(repo._typed_date()),
                    func.max(repo._typed_date()),
                ).where(*repo.row_conditions(graph_id, result.dashboard_id, context))
            )
        ).one()
    assert bounds == [bound.isoformat() for bound in typed if bound is not None]
    assert bounds == ["2024-01-01", "2026-12-05"], bounds
