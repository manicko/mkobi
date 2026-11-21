"""The audience predicate reaches the expression index under a generic plan.

A generic prepared plan keeps a bound JSON key a parameter, so ``dims ->> $1``
does not match the ``(dims ->> 'audience')`` expression index and the audience is
filtered from heap rows the dashboard/graph prefix already returned (measured:
28.09 s bound versus 5.93 s with the trusted key as a literal; evidence
``.ai/tmp/codex-b07-3f8ae528/query-generic-*.json``). These PostgreSQL tests prove
the two properties the fix relies on:

* ``_audience_key`` renders the trusted key as a SQL literal and keeps the value
  a bind parameter (so a generic plan sees ``dims ->> 'audience'``, not
  ``dims ->> $1``); and
* PostgreSQL matches that literal expression to the composite expression index
  under ``plan_cache_mode = force_generic_plan``, putting the audience in the
  **Index Cond** and not a heap ``Filter``. The matchability proof runs on an
  isolated temporary table that carries only that index, so it is independent of
  shared-test-database statistics. It is structural evidence only; Codex owns the
  live acceptance on the real inventory.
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
        (node.get("Node Type"), node.get("Index Name"), node.get("Index Cond"), node.get("Filter"))
        for node in nodes
    ]


def test_helper_renders_a_sql_literal_and_binds_only_the_value() -> None:
    """``_audience_key`` renders the trusted key literally; the value stays bound."""
    from sqlalchemy.dialects import postgresql

    expression = DashboardQueryRepository._audience_key()
    one = " ".join(
        str(select(AggregatedData.id).where(expression == AUDIENCE_A)
            .compile(dialect=postgresql.dialect())).split()
    )
    two = " ".join(
        str(select(AggregatedData.id).where(expression == AUDIENCE_B)
            .compile(dialect=postgresql.dialect())).split()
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


def _count_raw_scan_arms(nodes: list[dict[str, Any]]) -> int:
    """Every scan of the source relation (``aggregated_data``) in the plan."""
    return sum(
        1 for node in nodes
        if node.get("Node Type") in (
            "Index Scan", "Index Only Scan", "Bitmap Index Scan", "Seq Scan",
        )
    )


def _equal_predicate_join(nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Join nodes whose two subtrees each scan the source (the duplicate reduction)."""
    joins: list[dict[str, Any]] = []

    def arms(node: Any) -> int:
        if not isinstance(node, dict):
            return 0
        self_scan = 1 if node.get("Node Type") in (
            "Index Scan", "Index Only Scan", "Bitmap Index Scan", "Seq Scan",
        ) else 0
        return self_scan + sum(arms(child) for child in node.values())

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            if node.get("Node Type") in ("Hash Join", "Nested Loop", "Merge Join") and arms(node) >= 2:
                joins.append(node)
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk({"Plan": nodes} if isinstance(nodes, list) else nodes)
    return joins


async def _explain_executed(maker: Any, sql: str, parameters: tuple[Any, ...]) -> list[dict[str, Any]]:
    """EXPLAIN one captured statement on the real database and return its plan nodes."""
    async with maker() as db:
        connection = (await (await db.connection()).get_raw_connection()).driver_connection
        rows = await connection.fetch(f"EXPLAIN (FORMAT JSON) {sql}", *parameters)
    payload = rows[0][0]
    if isinstance(payload, (str, bytes, bytearray)):
        payload = json.loads(payload)
    plan = payload[0]["Plan"] if isinstance(payload, list) else payload["Plan"]
    return _nodes(plan)


@pytest.mark.parametrize(
    "code",
    ["G05", "G06", "G08", "G10"],
)
async def test_profile_and_annual_shares_scan_the_source_once(
    managed_query_env: Any, code: str,
) -> None:
    """Each profile-share statement reduces the filtered rows in one scan arm.

    The pre-fix plan reduced the same filtered raw rows twice — one arm per
    segment and one for the group total — under a join on the
    ``(group_kind, group_value)`` key (evidence ``query-plans.json``). The window
    reduction derives the group total from the grouped rows, so the count and the
    bounded fetch each read ``aggregated_data`` exactly once; the plan shows a
    ``WindowAgg`` chain over a single scan, never two separately reduced source
    branches beneath a join. Whether the planner reaches the audience expression
    index or a cheaper prefix index on the tiny fixture is a cost choice, so the
    assertion is the arm count, not the index name; the expression index's
    ``Index Cond`` match is proven separately in this module on the 149 probe.
    """
    maker, _actor, service, result = managed_query_env
    chart_id = fx.chart_id_for(result.binding.snapshot, code)
    with fx.capture_query_reads(maker) as reads:
        response = await service.query(
            result.dashboard_id,
            fx.scoped_request(
                audience=fx.AUDIENCE, profile_year=2026, chart_ids=[chart_id],
            ),
        )
    assert response.charts[0].status.value in ("complete", "output_limit")
    # The chart's own reduction is the statement that resolves the segment/group
    # columns; its count has no LIMIT and its fetch carries ``LIMIT $n``.
    share_reads = [r for r in reads if "group_kind" in r.sql or "group_value" in r.sql]
    assert len(share_reads) >= 2, [r.sql[:120] for r in reads]
    for read in share_reads:
        nodes = await _explain_executed(maker, read.sql, read.parameters)
        assert not _equal_predicate_join(nodes), _detail(nodes)
        assert _count_raw_scan_arms(nodes) == 1, _detail(nodes)


@pytest.mark.parametrize("audience", [AUDIENCE_A, AUDIENCE_B])
async def test_generic_plan_indexes_the_audience_expression(
    async_session_maker: Any, audience: str,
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
    assert any(_EXPRESSION in condition for condition in _conditions(nodes)), _detail(nodes)
    assert any(node.get("Index Name") == _INDEX for node in nodes), _detail(nodes)
