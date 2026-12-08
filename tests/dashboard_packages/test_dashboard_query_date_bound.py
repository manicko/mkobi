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
from sqlalchemy import select, text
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
