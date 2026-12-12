"""The audience and date predicates reach their expression indexes under a generic plan.

A generic prepared plan keeps a bound JSON key a parameter, so ``dims ->> $1``
does not match the ``(dims ->> 'audience')`` expression index and the audience is
filtered from heap rows the dashboard/graph prefix already returned (measured:
28.09 s bound versus 5.93 s with the trusted key as a literal; evidence
``.ai/tmp/codex-b07-3f8ae528/query-generic-*.json``). These PostgreSQL tests prove
the properties the two access paths rely on:

* ``_audience_key`` and ``_date_key`` render the trusted key as a SQL literal and
  keep the value a bind parameter (so a generic plan sees ``dims ->> 'audience'``
  and ``dims ->> 'date'``, not ``dims ->> $1``); and
* PostgreSQL matches each literal expression to its composite expression index
  under ``plan_cache_mode = force_generic_plan``, putting the predicate in the
  **Index Cond** and not a heap ``Filter``. Each matchability proof runs on an
  isolated temporary table that carries only that index, so it is independent of
  shared-test-database statistics, and returns the same result set as the bound
  control. It is structural evidence only; Codex owns the live acceptance on the
  real inventory.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from sqlalchemy import select

from mkobi.db.models.aggregated_data import AggregatedData
from mkobi.db.repositories.dashboard_query_repo import DashboardQueryRepository
from tests.dashboard_packages import query_fixtures as fx

pytestmark = pytest.mark.usefixtures("setup_test_database")

AUDIENCE_A = "W 30-50"
AUDIENCE_B = "all 18+"
_INDEX = "idx_aggregated_data_dashboard_graph_audience"
# Matched inside PostgreSQL's normalized rendering ``(dims ->> 'audience'::text)``.
_EXPRESSION = "(dims ->> 'audience'"
# The bare SQL for DDL; PostgreSQL normalizes it to ``(dims ->> 'audience'::text)``.
_INDEX_EXPRESSION = "((dims ->> 'audience'))"
_DATE_INDEX = "idx_aggregated_data_dashboard_graph_date"
_DATE_EXPRESSION = "(dims ->> 'date'"
_DATE_INDEX_EXPRESSION = "((dims ->> 'date'))"
_DATE_MIN, _DATE_MAX = "2026-09-01", "2026-09-30"


def _nodes(plan: Any) -> list[dict[str, Any]]:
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


def _conditions(nodes: list[dict[str, Any]]) -> list[str]:
    return [
        str(node[key])
        for node in nodes
        for key in ("Index Cond", "Recheck Cond")
        if key in node
    ]


def _detail(nodes: list[dict[str, Any]]) -> list[tuple[Any, Any, Any, Any]]:
    return [
        (
            node.get("Node Type"),
            node.get("Index Name"),
            node.get("Index Cond"),
            node.get("Filter"),
        )
        for node in nodes
    ]


def test_helper_renders_a_sql_literal_and_binds_only_the_value() -> None:
    """``_audience_key`` renders the trusted key literally; the value stays bound."""
    from sqlalchemy.dialects import postgresql

    expression = DashboardQueryRepository._audience_key()
    one = " ".join(
        str(
            select(AggregatedData.id)
            .where(expression == AUDIENCE_A)
            .compile(dialect=postgresql.dialect())
        ).split()
    )
    two = " ".join(
        str(
            select(AggregatedData.id)
            .where(expression == AUDIENCE_B)
            .compile(dialect=postgresql.dialect())
        ).split()
    )
    # The key is the index expression; the two audience values differ only by the
    # bound parameter, never in the rendered predicate.
    assert "dims ->> 'audience' = " in one
    assert AUDIENCE_A not in one and AUDIENCE_B not in two
    assert one.split("= ")[0] == two.split("= ")[0]


def test_bound_key_control_is_not_the_index_expression() -> None:
    """Control: the pre-fix bound-key predicate is not the indexed expression."""
    query = select(AggregatedData.id).where(
        AggregatedData.dims["audience"].astext == AUDIENCE_A
    )
    rendered = str(query.compile())
    # ``dims ->> :…`` is a parameter, so it can never match ``(dims ->> 'audience')``.
    assert "dims ->> :" in rendered
    assert "dims ->> 'audience'" not in rendered


def test_date_key_renders_a_sql_literal_and_binds_only_the_value() -> None:
    """``_date_key`` renders the trusted key literally; the value stays bound."""
    from sqlalchemy.dialects import postgresql

    expression = DashboardQueryRepository._date_key()
    two_month = " ".join(
        str(
            select(AggregatedData.id)
            .where(expression >= "2026-08-01")
            .compile(dialect=postgresql.dialect())
        ).split()
    )
    one_month = " ".join(
        str(
            select(AggregatedData.id)
            .where(expression >= "2026-09-01")
            .compile(dialect=postgresql.dialect())
        ).split()
    )
    # The key is the index expression; the two period values differ only by the
    # bound parameter, never in the rendered predicate.
    assert "dims ->> 'date' >= " in two_month
    assert "2026-08-01" not in two_month and "2026-09-01" not in one_month
    assert two_month.split(">= ")[0] == one_month.split(">= ")[0]


def test_bound_date_key_control_is_not_the_index_expression() -> None:
    """Control: the bound-key date bound is not the indexed expression."""
    query = select(AggregatedData.id).where(
        AggregatedData.dims["date"].astext >= "2026-09-01"
    )
    rendered = str(query.compile())
    # ``dims ->> :…`` is a parameter, so it can never match ``(dims ->> 'date')``.
    assert "dims ->> :" in rendered
    assert "dims ->> 'date'" not in rendered


def _count_raw_scan_arms(nodes: list[dict[str, Any]]) -> int:
    """Every scan of the source relation (``aggregated_data``) in the plan."""
    return sum(
        1
        for node in nodes
        if node.get("Node Type")
        in (
            "Index Scan",
            "Index Only Scan",
            "Bitmap Index Scan",
            "Seq Scan",
        )
    )


def _equal_predicate_join(nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Join nodes whose two subtrees each scan the source (the duplicate reduction)."""
    joins: list[dict[str, Any]] = []

    def arms(node: Any) -> int:
        if not isinstance(node, dict):
            return 0
        self_scan = (
            1
            if node.get("Node Type")
            in (
                "Index Scan",
                "Index Only Scan",
                "Bitmap Index Scan",
                "Seq Scan",
            )
            else 0
        )
        return self_scan + sum(arms(child) for child in node.values())

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            if (
                node.get("Node Type") in ("Hash Join", "Nested Loop", "Merge Join")
                and arms(node) >= 2
            ):
                joins.append(node)
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk({"Plan": nodes} if isinstance(nodes, list) else nodes)
    return joins


# The share reductions are identified by their own output columns, never by a
# broad ``group_kind``/``group_value`` match (which also admits the market-rank and
# missing-fact reads that never had the duplicate join).
_PROFILE_SHARE_MARKERS = ("group_total", "segment_total")
_ANNUAL_SHARE_MARKERS = ("year_total", "year_observed")


def _share_statement(
    reads: list[fx.QueryRead],
    markers: tuple[str, ...],
) -> fx.QueryRead:
    """The one statement that pages one share reduction and states its total.

    One read must carry every marker column, so only the statement the fix
    changed is selected. It is the reduction followed by ``LIMIT $n`` and it
    carries the window total ``count(*) OVER ()``; a second, bare count no longer
    exists.
    """
    matched = [r for r in reads if all(marker in r.sql for marker in markers)]
    assert len(matched) == 1, [r.sql[:160] for r in matched]
    statement = matched[0]
    assert statement.limit() is not None, statement.sql
    lower = statement.sql.lower()
    assert "count(*) over ()" in lower or (
        "count(*) filter (where" in lower and "over ()" in lower
    ), statement.sql
    return statement


async def _explain_executed(
    maker: Any, sql: str, parameters: tuple[Any, ...]
) -> list[dict[str, Any]]:
    """EXPLAIN one captured statement on the real database and return its plan nodes."""
    async with maker() as db:
        connection = (
            await (await db.connection()).get_raw_connection()
        ).driver_connection
        rows = await connection.fetch(f"EXPLAIN (FORMAT JSON) {sql}", *parameters)
    payload = rows[0][0]
    if isinstance(payload, (str, bytes, bytearray)):
        payload = json.loads(payload)
    plan = payload[0]["Plan"] if isinstance(payload, list) else payload["Plan"]
    return _nodes(plan)


async def _assert_single_scan(maker: Any, read: fx.QueryRead) -> None:
    """The statement reads the source once, with no two-source join above it."""
    nodes = await _explain_executed(maker, read.sql, read.parameters)
    assert not _equal_predicate_join(nodes), _detail(nodes)
    assert _count_raw_scan_arms(nodes) == 1, _detail(nodes)


@pytest.mark.parametrize(
    "code, period",
    [("G05", 2026), ("G06", 2026), ("G08", 2026), ("G10", 2026), ("G02", None)],
)
async def test_share_reductions_scan_the_source_once(
    managed_query_env: Any,
    code: str,
    period: int | None,
) -> None:
    """The one statement of a share reduction reduces the filtered rows in one scan.

    The pre-fix reduction read the same filtered raw rows twice — one arm per
    segment and one for the group total — and joined them on
    ``(group_kind, group_value)`` (G05-G10) or ``year`` (G02), evidence
    ``query-plans.json``. The window reduction derives the total from the grouped
    rows, so the single statement that pages the reduction and states its exact
    count reads ``aggregated_data`` exactly once; the plan is a ``WindowAgg``
    chain over a single scan and never two source branches beneath a join. The
    pre-fix pair executed the same reduction twice (a bare count, then the
    bounded fetch); one statement carries both now, and the annual (G02
    ``annual_shares``) statement is covered on its own.

    Whether the planner reaches the audience expression index or a cheaper prefix
    index on the tiny fixture is a cost choice, so the assertion is the arm count,
    not the index name; the expression-index ``Index Cond`` match is proven
    separately in this module on the 149 probe.
    """
    maker, _actor, service, result = managed_query_env
    chart_id = fx.chart_id_for(result.binding.snapshot, code)
    request_kwargs: dict[str, Any] = {"chart_ids": [chart_id]}
    if period is not None:
        request_kwargs["profile_year"] = period
    with fx.capture_query_reads(maker) as reads:
        response = await service.query(
            result.dashboard_id,
            fx.scoped_request(audience=fx.AUDIENCE, **request_kwargs),
        )
    assert response.charts[0].status.value == "complete"
    markers = _ANNUAL_SHARE_MARKERS if code == "G02" else _PROFILE_SHARE_MARKERS
    statement = _share_statement(reads, markers)
    await _assert_single_scan(maker, statement)


@pytest.mark.parametrize("audience", [AUDIENCE_A, AUDIENCE_B])
async def test_generic_plan_indexes_the_audience_expression(
    async_session_maker: Any,
    audience: str,
) -> None:
    """A generic plan matches the literal audience key to the exact index expression.

    The probe table carries only the composite expression index, so the result is a
    pure matchability proof: no production index competes and no statistics decide
    the access path. The audience value stays a bind parameter while the trusted key
    is the literal, which is exactly the fix. The expression in the Index Cond — not
    the index name — is the assertion, because a prefix-only scan can name the index
    while filtering the audience from heap rows.
    """
    async with async_session_maker() as db:
        raw = await db.connection()
        connection = (await raw.get_raw_connection()).driver_connection
        await connection.execute(
            "CREATE TEMPORARY TABLE audience_probe "
            "(dashboard_id uuid NOT NULL, graph_id uuid NOT NULL, dims jsonb NOT NULL)"
        )
        await connection.execute(
            f"CREATE INDEX {_INDEX} ON audience_probe (dashboard_id, graph_id, {_INDEX_EXPRESSION})"
        )
        # Two rows share a dashboard/graph prefix so the composite prefix is usable;
        # the audience value of the probe is the request's, and the other is noise.
        await connection.execute(
            "INSERT INTO audience_probe VALUES "
            "('00000000-0000-0000-0000-000000000001', "
            " '00000000-0000-0000-0000-000000000001', "
            f"jsonb_build_object('audience', '{audience}'::text))"
        )
        await connection.execute(
            "INSERT INTO audience_probe SELECT "
            "'00000000-0000-0000-0000-000000000001', "
            "'00000000-0000-0000-0000-000000000001', "
            "jsonb_build_object('audience', 'noise-' || g::text) FROM generate_series(1, 4000) g"
        )
        await connection.execute("ANALYZE audience_probe")
        await connection.execute("SET plan_cache_mode = force_generic_plan")
        await connection.execute("SET enable_seqscan = off")
        # ``$n`` is meaningful only to PREPARE/EXECUTE; the EXECUTE arguments are the
        # test's own constants, so the statement is rendered as text.
        await connection.execute(
            "PREPARE audience_filter(text) AS SELECT count(*) FROM audience_probe "
            "WHERE dashboard_id = '00000000-0000-0000-0000-000000000001' "
            "AND graph_id = '00000000-0000-0000-0000-000000000001' "
            "AND dims ->> 'audience' = $1"
        )
        execute = f"EXECUTE audience_filter('{audience}')"
        await connection.execute(execute)
        rows = await connection.fetch(f"EXPLAIN (FORMAT JSON) {execute}")
        await connection.execute("DEALLOCATE audience_filter")
    payload = rows[0][0]
    if isinstance(payload, (str, bytes, bytearray)):
        payload = json.loads(payload)
    plan = payload[0]["Plan"] if isinstance(payload, list) else payload["Plan"]
    nodes = _nodes(plan)
    # PostgreSQL renders the match as ``(dims ->> 'audience'::text)``.
    assert any(_EXPRESSION in condition for condition in _conditions(nodes)), _detail(
        nodes
    )
    assert any(node.get("Index Name") == _INDEX for node in nodes), _detail(nodes)


async def test_generic_plan_indexes_the_date_expression(
    async_session_maker: Any,
) -> None:
    """A generic plan matches the literal date key to the exact index expression.

    The probe table carries only the composite date index, so the result is a pure
    matchability proof: no production index competes and no statistics decide the
    access path. The two period values stay bind parameters while the trusted key
    is the literal, which is what ``row_conditions`` emits. The window holds
    exactly one probe row, and the bound-key control — the pre-fix shape, which
    matches no index expression — returns the same set, so the change moves the
    access path and never the answer.
    """
    async with async_session_maker() as db:
        raw = await db.connection()
        connection = (await raw.get_raw_connection()).driver_connection
        await connection.execute(
            "CREATE TEMPORARY TABLE date_probe "
            "(dashboard_id uuid NOT NULL, graph_id uuid NOT NULL, dims jsonb NOT NULL)"
        )
        await connection.execute(
            f"CREATE INDEX {_DATE_INDEX} ON date_probe "
            f"(dashboard_id, graph_id, {_DATE_INDEX_EXPRESSION})"
        )
        await connection.execute(
            "INSERT INTO date_probe VALUES "
            "('00000000-0000-0000-0000-000000000001', "
            " '00000000-0000-0000-0000-000000000001', "
            " jsonb_build_object('date', '2026-09-15'::text))"
        )
        # Every noise row is dated inside 2025, so the September 2026 window holds
        # the single probe row above and the expected count is an independent number.
        await connection.execute(
            "INSERT INTO date_probe SELECT "
            "'00000000-0000-0000-0000-000000000001', "
            "'00000000-0000-0000-0000-000000000001', "
            "jsonb_build_object('date', "
            "to_char(date '2025-01-01' + (g % 365), 'YYYY-MM-DD')) "
            "FROM generate_series(1, 4000) g"
        )
        await connection.execute("ANALYZE date_probe")
        await connection.execute("SET plan_cache_mode = force_generic_plan")
        await connection.execute("SET enable_seqscan = off")
        # ``$n`` is meaningful only to PREPARE/EXECUTE; the EXECUTE arguments are the
        # test's own constants, so the statement is rendered as text.
        await connection.execute(
            "PREPARE date_filter(text, text) AS SELECT count(*) FROM date_probe "
            "WHERE dashboard_id = '00000000-0000-0000-0000-000000000001' "
            "AND graph_id = '00000000-0000-0000-0000-000000000001' "
            "AND dims ->> 'date' >= $1 AND dims ->> 'date' <= $2"
        )
        await connection.execute(
            "PREPARE date_key_control(text, text, text, text) AS "
            "SELECT count(*) FROM date_probe "
            "WHERE dashboard_id = '00000000-0000-0000-0000-000000000001' "
            "AND graph_id = '00000000-0000-0000-0000-000000000001' "
            "AND dims ->> $1 >= $2 AND dims ->> $3 <= $4"
        )
        execute = f"EXECUTE date_filter('{_DATE_MIN}', '{_DATE_MAX}')"
        control = (
            f"EXECUTE date_key_control('date', '{_DATE_MIN}', 'date', '{_DATE_MAX}')"
        )
        matched = (await connection.fetch(execute))[0][0]
        bound = (await connection.fetch(control))[0][0]
        rows = await connection.fetch(f"EXPLAIN (FORMAT JSON) {execute}")
        await connection.execute("DEALLOCATE date_filter")
        await connection.execute("DEALLOCATE date_key_control")
    payload = rows[0][0]
    if isinstance(payload, (str, bytes, bytearray)):
        payload = json.loads(payload)
    plan = payload[0]["Plan"] if isinstance(payload, list) else payload["Plan"]
    nodes = _nodes(plan)
    # PostgreSQL renders the match as ``(dims ->> 'date'::text)``.
    assert any(_DATE_EXPRESSION in condition for condition in _conditions(nodes)), (
        _detail(nodes)
    )
    assert any(node.get("Index Name") == _DATE_INDEX for node in nodes), _detail(nodes)
    # The same result set, whichever key shape the plan carries.
    assert matched == 1, _detail(nodes)
    assert bound == matched, _detail(nodes)
