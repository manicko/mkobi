"""The implied ISO-text date bounds change the plan, never the rows.

``DashboardQueryRepository.row_conditions`` emits, beside every typed date
predicate, the ISO-text bound on the same stored key (and the ``[Y-01-01,
Y-12-31]`` text range beside the profile-year predicate). The bounds are
*implied* only because the write path stores ``date.isoformat()``; that is a
write-path convention, not a database constraint. These tests prove the three
properties the change rests on:

* the inventory satisfies the precondition — every stored date is a zero-padded
  ISO date, so text order is chronological order;
* the added bounds never change the row set a chart reads: for each scope the
  full predicate set and the shipped typed-only set select the same rows with
  every value equal at 1e-6; and
* a malformed stored date still raises explicitly instead of being silently
  dropped by the text bound.

The one shape the precondition excludes is a non-zero-padded value such as
``'2026-1-5'`` that the typed bound would accept but whose *text* sorts outside
the period, which no verified inventory may contain (``SELECT count(*) FROM
aggregated_data WHERE dims->>'date' !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$'`` must be
0). The malformed-date test therefore uses a value inside the text window, which
is exactly the class the bound cannot hide.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from mkobi.db.models.aggregated_data import AggregatedData
from mkobi.db.repositories.dashboard_query_repo import (
    DashboardQueryRepository,
    RowScope,
)
from tests.dashboard_packages import query_fixtures as fx

pytestmark = pytest.mark.usefixtures("setup_test_database")

_DATE_KEY = "dims ->> 'date'"
_ISO_DATE = r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$"


def _rendered(condition: Any) -> str:
    """The condition as PostgreSQL would see it, with bound values still bound."""
    return " ".join(str(condition.compile(dialect=postgresql.dialect())).split())


def _is_text_date_bound(condition: Any) -> bool:
    """Whether a condition is one of the added ISO-text date bounds."""
    return _DATE_KEY in _rendered(condition)


def _scopes() -> list[tuple[str, RowScope, int, int]]:
    """One scope per shape the repository builds, with its independent numbers.

    The fixture stores five rows per graph: three dated 2026-01-05/2026-01-12 and
    two dated 2025-01-06. Each expected row count is that literal, never a value
    read from the query under test. The last number is the count of implied
    ISO-text bounds the scope must add: one per interval endpoint and two for a
    profile year.
    """
    audience = fx.AUDIENCE
    measure = fx.MEASURES[0]
    return [
        ("no period", RowScope(audience=audience, measure=measure), 5, 0),
        (
            "prior year only",
            RowScope(
                audience=audience,
                measure=measure,
                date_start=date(2025, 1, 1),
                date_end=date(2025, 12, 31),
            ),
            2,
            2,
        ),
        (
            "current month",
            RowScope(
                audience=audience,
                measure=measure,
                date_start=date(2026, 1, 1),
                date_end=date(2026, 1, 31),
            ),
            3,
            2,
        ),
        (
            "single inclusive day",
            RowScope(
                audience=audience,
                measure=measure,
                date_start=date(2026, 1, 5),
                date_end=date(2026, 1, 5),
            ),
            1,
            2,
        ),
        (
            "both Python date limits",
            RowScope(
                audience=audience,
                measure=measure,
                date_start=date.min,
                date_end=date.max,
            ),
            5,
            2,
        ),
        (
            "interval plus profile year",
            RowScope(
                audience=audience,
                measure=measure,
                date_start=date(2026, 1, 1),
                date_end=date(2026, 12, 31),
                profile_year=2026,
            ),
            3,
            4,
        ),
        (
            "profile year inside a wider interval",
            RowScope(
                audience=audience,
                measure=measure,
                date_start=date(2025, 1, 1),
                date_end=date(2026, 12, 31),
                profile_year=2025,
            ),
            2,
            4,
        ),
        (
            "profile year only",
            RowScope(audience=audience, measure=measure, profile_year=2026),
            3,
            2,
        ),
    ]


async def _rows(
    maker: async_sessionmaker[AsyncSession], conditions: list[Any]
) -> list[tuple[Any, ...]]:
    """Select the stored rows one predicate set reaches, ordered by identity."""
    statement = (
        select(
            AggregatedData.id,
            AggregatedData.dims["date"].astext,
            AggregatedData.metrics[fx.MEASURES[0]].astext,
            AggregatedData.metrics[fx.MEASURES[2]].astext,
        )
        .where(*conditions)
        .order_by(AggregatedData.id)
    )
    async with maker() as db:
        return [tuple(row) for row in (await db.execute(statement)).all()]


def _assert_same_value(left: Any, right: Any) -> None:
    """Two stored measure readings agree at 1e-6 (or are both absent)."""
    if left is None or right is None:
        assert left == right
        return
    assert abs(float(left) - float(right)) <= 1e-6, (left, right)


def _assert_same_rows(
    candidate: list[tuple[Any, ...]], shipped: list[tuple[Any, ...]]
) -> None:
    assert len(candidate) == len(shipped), (candidate, shipped)
    for with_bound, without_bound in zip(candidate, shipped, strict=True):
        assert with_bound[0] == without_bound[0]
        assert with_bound[1] == without_bound[1]
        _assert_same_value(with_bound[2], without_bound[2])
        _assert_same_value(with_bound[3], without_bound[3])


async def test_the_inventory_contains_no_malformed_stored_date(
    managed_query_env: Any,
) -> None:
    """Precondition: the stored inventory has zero values outside the ISO shape."""
    maker = managed_query_env[0]
    async with maker() as db:
        offending = await db.scalar(
            text("SELECT count(*) FROM aggregated_data WHERE dims->>'date' !~ :shape"),
            {"shape": _ISO_DATE},
        )
    assert offending == 0, (
        "a stored date outside the zero-padded ISO shape would be silently "
        "dropped by the implied text bound; exclude it before shipping"
    )


async def test_the_implied_bounds_never_change_the_row_set(
    managed_query_env: Any,
) -> None:
    """Full predicates and the shipped typed-only set select the same rows at 1e-6.

    The removed conditions are exactly the added text bounds (identified by the
    literal key in their compiled form), so this compares the candidate statement
    with the statement the repository issued before the change.
    """
    maker, _actor, _service, result = managed_query_env
    repo = DashboardQueryRepository()
    graph_id = next(iter(result.binding.runtime_ids.graphs.values()))
    dashboard_id = result.dashboard_id

    for label, scope, expected, implied in _scopes():
        full = repo.row_conditions(graph_id, dashboard_id, scope)
        typed_only = [
            condition for condition in full if not _is_text_date_bound(condition)
        ]
        assert len(full) - len(typed_only) == implied, label
        candidate = await _rows(maker, full)
        shipped = await _rows(maker, typed_only)
        assert len(candidate) == expected, label
        _assert_same_rows(candidate, shipped)


async def test_a_malformed_stored_date_still_fails_explicitly(
    managed_query_env: Any,
) -> None:
    """A calendar-invalid date inside the text window raises, never a silent zero.

    ``'2026-02-31'`` passes the ISO shape and the text window, so the typed cast
    is evaluated and PostgreSQL refuses it — the explicit failure
    ``_typed_date`` promises. The precondition test above is what keeps the
    converse (a non-zero-padded value sorting outside the window) out of the
    inventory.
    """
    maker, _actor, _service, result = managed_query_env
    repo = DashboardQueryRepository()
    graph_id = next(iter(result.binding.runtime_ids.graphs.values()))
    dashboard_id = result.dashboard_id
    async with maker() as db:
        db.add(
            AggregatedData(
                dashboard_id=dashboard_id,
                graph_id=graph_id,
                dims={"date": "2026-02-31", "audience": fx.AUDIENCE, "brand": "A"},
                metrics={fx.MEASURES[0]: 1.0},
            )
        )
        await db.commit()

    scope = RowScope(
        audience=fx.AUDIENCE,
        measure=fx.MEASURES[0],
        date_start=date(2026, 2, 1),
        date_end=date(2026, 3, 31),
    )
    conditions = repo.row_conditions(graph_id, dashboard_id, scope)
    with pytest.raises(DBAPIError) as failure:
        await _rows(maker, conditions)
    assert "2026-02-31" in str(failure.value)


async def test_text_key_bounds_equal_typed_comparison_bounds(
    managed_query_env: Any,
) -> None:
    """The index-supported text bounds equal a typed min/max over the same rows.

    The period control's bounds now aggregate the stored ISO-8601 text key and
    cast only the two scalars, so this pins the ordering equivalence the change
    rests on *and* fails if the row-level typed cast is reintroduced: the
    aggregate must read ``min(dims ->> 'date')`` directly, never
    ``min(CAST(... AS DATE))`` (which matches no index expression). The expected
    values are literals read independently from the fixture, never from the
    statement under test.
    """
    maker, _actor, _service, result = managed_query_env
    repo = DashboardQueryRepository()
    graph_id = next(iter(result.binding.runtime_ids.graphs.values()))
    dashboard_id = result.dashboard_id
    scope = RowScope(audience=fx.AUDIENCE, measure=fx.MEASURES[0])

    async with maker() as db:
        with fx.capture_query_reads(maker) as reads:
            text_bounds = await repo._observed_bounds(graph_id, dashboard_id, scope, db)
        typed = (
            await db.execute(
                select(
                    func.min(repo._typed_date()),
                    func.max(repo._typed_date()),
                ).where(*repo.row_conditions(graph_id, dashboard_id, scope))
            )
        ).one()

    typed_bounds = [bound.isoformat() for bound in typed if bound is not None]
    assert text_bounds == typed_bounds == ["2025-01-06", "2026-01-12"]

    assert len(reads) == 1, reads
    sql = " ".join(reads[0].sql.split())
    # Scalar cast around the aggregate result, text key inside the aggregate.
    assert "CAST(min(dims ->> 'date') AS DATE)" in sql, sql
    assert "CAST(max(dims ->> 'date') AS DATE)" in sql, sql
    # A row-level cast would render as ``min(CAST(... AS DATE))`` and defeat the
    # index; its absence is what this test protects.
    assert "min(CAST(" not in sql and "max(CAST(" not in sql, sql


async def test_malformed_extremal_stored_date_still_fails_explicitly(
    managed_query_env: Any,
) -> None:
    """A malformed date that becomes a bound is still refused, never returned.

    The bounds aggregate casts only its two scalar results, so the *extremal*
    stored value — the one that would be returned as a bound — is still cast and
    a malformed value raises. A malformed value that is neither the text minimum
    nor the text maximum is not inspected by this index-supported aggregate;
    ``test_the_inventory_contains_no_malformed_stored_date`` guards the stored
    shape instead of a scan that would defeat the index.
    """
    maker, _actor, _service, result = managed_query_env
    repo = DashboardQueryRepository()
    graph_id = next(iter(result.binding.runtime_ids.graphs.values()))
    dashboard_id = result.dashboard_id
    async with maker() as db:
        db.add(
            AggregatedData(
                dashboard_id=dashboard_id,
                graph_id=graph_id,
                dims={"date": "2026-02-31", "audience": fx.AUDIENCE, "brand": "A"},
                metrics={fx.MEASURES[0]: 1.0},
            )
        )
        await db.commit()

    scope = RowScope(audience=fx.AUDIENCE, measure=fx.MEASURES[0])
    async with maker() as db:
        with pytest.raises(DBAPIError) as failure:
            await repo._observed_bounds(graph_id, dashboard_id, scope, db)
    assert "2026-02-31" in str(failure.value)


def capture_period_bounds_statement(reads: list[fx.QueryRead]) -> fx.QueryRead:
    """The one statement ``_observed_bounds`` issued, never a rebuilt select.

    The production method is the only thing that knows its own statement: it
    aggregates the stored text key through ``min``/``max`` and casts the two
    scalar results. A test that rebuilds the select can silently drop those
    casts and then "assert the plan" of a statement production never runs.
    """
    (statement,) = reads
    sql = " ".join(statement.sql.split())
    assert "min(" in sql and "max(" in sql, sql
    return statement


async def explain_period_bounds(
    maker: async_sessionmaker[AsyncSession], statement: fx.QueryRead
) -> str:
    """``EXPLAIN (ANALYZE, BUFFERS)`` the captured statement with its own values."""
    named, parameters = fx.explain_statement(statement)
    async with maker() as db:
        return "\n".join(
            str(row[0])
            for row in (
                await db.execute(
                    text("EXPLAIN (ANALYZE, BUFFERS) " + named), parameters
                )
            ).all()
        )


async def test_period_bounds_statement_is_the_captured_production_statement(
    managed_query_env: Any,
) -> None:
    """The plan check below must plan the statement production actually issues.

    This is the identity half, enabled on the fixture: the captured statement is
    an aggregate over the stored text key with a scalar cast on each result, so
    the plan assertion cannot be satisfied by a hand-written select that plans a
    different query.
    """
    maker, _actor, _service, result = managed_query_env
    repo = DashboardQueryRepository()
    graph_id = next(iter(result.binding.runtime_ids.graphs.values()))
    dashboard_id = result.dashboard_id
    context = RowScope(audience=None, measure=fx.MEASURES[0])
    async with maker() as db:
        with fx.capture_query_reads(maker) as reads:
            await repo._observed_bounds(graph_id, dashboard_id, context, db)

    sql = " ".join(capture_period_bounds_statement(reads).sql.split())
    assert "CAST(min(dims ->> 'date') AS DATE)" in sql, sql
    assert "CAST(max(dims ->> 'date') AS DATE)" in sql, sql
    # The row-level cast is what defeats the index; the scalar cast is the fix.
    assert "min(CAST(" not in sql and "max(CAST(" not in sql, sql


@pytest.mark.skip(
    reason=(
        "The five-row fixture cannot steer the planner: a sequential scan of "
        "aggregated_data is cheaper than an index scan at this size, so the plan "
        "assertion would fail for a reason unrelated to the statement's "
        "sargability. The same assertion runs enabled on the documented 269,892-row "
        "count in tests/dashboard_packages/test_managed_options_latency_benchmark.py"
        "::test_period_bounds_statement_uses_the_date_index_at_the_documented_count, "
        "which reports the chosen node and index; the real store's plan is recorded "
        "in .ai/research/dai-01-option-read-benchmark.md. Owner: DAI-01 implementor. "
        "Scheduled removal 2027-01-31, or when this fixture seeds the documented "
        "row count."
    )
)
async def test_period_bounds_statement_uses_the_date_index(
    managed_query_env: Any,
) -> None:
    """EXPLAIN the period-control statement; it must use the date index.

    The statement is the exact one ``_observed_bounds`` issued (captured from the
    connection, casts included), so the assertion cannot be met by a
    slightly different select.
    """
    maker, _actor, _service, result = managed_query_env
    repo = DashboardQueryRepository()
    graph_id = next(iter(result.binding.runtime_ids.graphs.values()))
    dashboard_id = result.dashboard_id
    context = RowScope(audience=None, measure=fx.MEASURES[0])
    async with maker() as db:
        with fx.capture_query_reads(maker) as reads:
            await repo._observed_bounds(graph_id, dashboard_id, context, db)
    plan = await explain_period_bounds(maker, capture_period_bounds_statement(reads))
    assert "idx_aggregated_data_dashboard_graph_date" in plan, plan
    assert "Seq Scan on aggregated_data" not in plan, plan
