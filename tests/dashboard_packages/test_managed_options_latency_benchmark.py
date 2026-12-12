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
from typing import Any

import pytest
from sqlalchemy import event, func, select, text
from sqlalchemy.engine import Connection, ExecutionContext
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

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
        # The planner's choice must come from real statistics, never from an
        # empty relation's defaults.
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


async def test_options_only_read_latency_on_the_documented_shape(
    managed_query_env: Any,
) -> None:
    """Benchmark the options-only read at the documented row count.

    The run set and the per-statement split are printed as one JSON line for the
    research note; the assertions here are the contract, never the latency.
    """
    maker, _actor, service, result = managed_query_env
    graph_id = result.binding.runtime_ids.graphs[
        result.binding.snapshot.layout.sections[0].chart_ids[0]
    ]
    await seed_documented_dataset(maker, result.dashboard_id, graph_id)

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


async def test_period_bounds_statement_uses_the_date_index_at_the_documented_count(
    managed_query_env: Any,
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
    await seed_documented_dataset(maker, result.dashboard_id, graph_id)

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
