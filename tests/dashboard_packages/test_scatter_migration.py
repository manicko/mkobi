"""Rehearse the additive enum revision and its refusing downgrade.

Revision ``000000000001`` adds the ``scatter`` graph type without rewriting the
baseline or existing graph data. PostgreSQL cannot remove an enum label in place,
so its reverse can only move the stamp. The downgrade therefore refuses to cross
the revision while a ``graphs.type = 'scatter'`` row exists, before any reversing
statement, instead of leaving rows the previous revision cannot represent.

These tests provision disposable databases on the shared test cluster: they
rehearse the forward path, the refusal with a full schema/data fingerprint that
proves every earlier reverse rolled back, the clean reset when no scatter row
exists, and the offline-only source contract. No development data is touched.
"""

from __future__ import annotations

import ast
import asyncio
import importlib.util
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from alembic.config import Config
from sqlalchemy import inspect, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from alembic import command
from mkobi.config import get_config
from mkobi.db.models.graphs import Graph
from mkobi.db.starter import DatabaseStarter, DatabaseStarterConfig
from mkobi.models.enums import EnvironmentEnum, GraphType

_VERSION_FILE = (
    Path(__file__).resolve().parents[2]
    / "alembic"
    / "versions"
    / ("000000000001_add_scatter_graph_type.py")
)
_BASELINE = "000000000000"
# Revision 000000000014 adds the required template-release reference and the
# fail-closed cutover preflight; these retrieval/downgrade tests pin the last
# pre-cutover revision so their existing dashboard fixture stays representable.
_PRE_TEMPLATE_RELEASE_HEAD = "000000000013"

_VERSION_QUERY = text("SELECT version_num FROM alembic_version ORDER BY 1")
_GRAPHS_ROWS = text("SELECT to_jsonb(g)::text FROM graphs g ORDER BY 1")
_GRAPH_TYPE_LABELS = text(
    "SELECT enumlabel FROM pg_enum "
    "JOIN pg_type ON pg_enum.enumtypid = pg_type.oid "
    "WHERE pg_type.typname = 'graph_type' "
    "ORDER BY pg_enum.enumsortorder"
)
_RELATIONS = text(
    "SELECT c.relname || ':' || c.relkind::text "
    "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
    "WHERE n.nspname = 'public' "
    "AND c.relkind IN ('r', 'p', 'v', 'm', 'S', 'f') "
    "ORDER BY 1"
)
_INGESTION_INDEXES = text(
    "SELECT indexname || '=' || indexdef FROM pg_indexes "
    "WHERE schemaname = 'public' AND tablename = 'ingestion_batches' "
    "ORDER BY 1"
)


@dataclass(frozen=True)
class ScratchDatabase:
    """A disposable database and the Alembic configuration that targets it."""

    maker: async_sessionmaker[AsyncSession]
    engine: AsyncEngine
    migration: Config


@dataclass(frozen=True)
class ScatterFingerprint:
    """Everything a refused downgrade could change, across the whole chain."""

    version: tuple[str, ...]
    graphs: tuple[str, ...]
    graph_type_labels: tuple[str, ...]
    relations: tuple[str, ...]
    ingestion_indexes: tuple[str, ...]


def _migration_module() -> Any:
    """Load the revision as a module without running it through Alembic."""
    spec = importlib.util.spec_from_file_location(
        "scatter_graph_revision", _VERSION_FILE
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@asynccontextmanager
async def _managed_database(start_revision: str) -> AsyncIterator[ScratchDatabase]:
    """Provision a uniquely named database migrated to ``start_revision``.

    ``"base"`` leaves the schema empty; any other value (a revision id or
    ``"head"``) goes through the starter's recreation path, which recreates the
    database, grants the application role and migrates it.
    """
    config = get_config()
    name = "bidb_test_scatter" + uuid4().hex[:8]
    url = (
        make_url(config.DATABASE_URL)
        .set(database=name)
        .render_as_string(hide_password=False)
    )
    admin_url = (
        make_url(config.test_admin_database_url)
        .set(database=name)
        .render_as_string(hide_password=False)
    )
    starter = DatabaseStarter(
        DatabaseStarterConfig(
            env=EnvironmentEnum.TEST,
            main_database_url=config.DATABASE_URL,
            test_database_url=url,
            test_admin_database_url=admin_url,
            recreate_test_db=True,
        )
    )

    async def migrate_to_start_revision(db_url: str) -> None:
        provisioning = Config("alembic.ini")
        provisioning.set_main_option("sqlalchemy.url", db_url)
        if start_revision != "base":
            await asyncio.to_thread(command.upgrade, provisioning, start_revision)

    starter._apply_migrations = migrate_to_start_revision
    await starter.recreate_test_database()
    engine = create_async_engine(url)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    migration = Config("alembic.ini")
    migration.set_main_option("sqlalchemy.url", admin_url)
    try:
        yield ScratchDatabase(maker=maker, engine=engine, migration=migration)
    finally:
        await engine.dispose()
        await starter.drop_test_database()


async def _upgrade(migration: Config, target: str) -> None:
    await asyncio.to_thread(command.upgrade, migration, target)


async def _downgrade(migration: Config, target: str) -> None:
    await asyncio.to_thread(command.downgrade, migration, target)


async def _insert_dashboard_and_graph(
    maker: async_sessionmaker[AsyncSession],
    *,
    name: str,
    graph_type: GraphType,
) -> tuple[UUID, UUID]:
    """Insert one dashboard and one graph of ``graph_type``; return their ids."""
    dashboard_id, graph_id = uuid4(), uuid4()
    async with maker() as db:
        await db.execute(
            text(
                "INSERT INTO dashboards (id, name, config) "
                "VALUES (:id, :name, CAST(:config AS jsonb))"
            ),
            {
                "id": dashboard_id,
                "name": f"{name} dashboard",
                "config": json.dumps({"graph_types": [graph_type.value]}),
            },
        )
        await db.flush()
        db.add(
            Graph(
                id=graph_id,
                dashboard_id=dashboard_id,
                name=name,
                type=graph_type,
                dimensions=[],
                metrics=[],
                config={},
            )
        )
        await db.commit()
    return dashboard_id, graph_id


async def _fingerprint(engine: AsyncEngine) -> ScatterFingerprint:
    """Snapshot the stamp, graph rows, enum labels, relations and batch indexes."""
    async with engine.connect() as connection:

        async def _texts(statement: Any) -> tuple[str, ...]:
            result = await connection.execute(statement)
            return tuple(str(value) for (value,) in result.all())

        return ScatterFingerprint(
            version=await _texts(_VERSION_QUERY),
            graphs=await _texts(_GRAPHS_ROWS),
            graph_type_labels=await _texts(_GRAPH_TYPE_LABELS),
            relations=await _texts(_RELATIONS),
            ingestion_indexes=await _texts(_INGESTION_INDEXES),
        )


async def test_existing_baseline_upgrade_retains_rows_and_allows_later_scatter():
    """The additive upgrade keeps the baseline row and accepts a later scatter."""
    async with _managed_database(_BASELINE) as scratch:
        dashboard_id, graph_id = await _insert_dashboard_and_graph(
            scratch.maker, name="Existing bar", graph_type=GraphType.BAR
        )
        await _upgrade(scratch.migration, _PRE_TEMPLATE_RELEASE_HEAD)
        async with scratch.maker() as db:
            existing = (
                await db.execute(
                    select(Graph.name, Graph.type).where(Graph.id == graph_id)
                )
            ).one()
            assert existing.name == "Existing bar" and existing.type == GraphType.BAR
            db.add(
                Graph(
                    dashboard_id=dashboard_id,
                    name="New scatter",
                    type=GraphType.SCATTER,
                    dimensions=[],
                    metrics=[],
                    config={},
                )
            )
            await db.commit()
        async with scratch.maker() as db:
            assert set(await db.scalars(select(Graph.type))) == {
                GraphType.BAR,
                GraphType.SCATTER,
            }


async def test_downgrade_refuses_while_a_scatter_graph_exists() -> None:
    """A refused downgrade leaves the stamp, every row and the whole schema identical.

    The fixture is migrated to ``head`` with no batch rows, so revision
    ``000000000001`` is always the revision that refuses. Because one migration
    transaction spans the whole chain down to ``base``, the unchanged fingerprint
    also proves that the stamp does not move and that the paging-index drop and
    every earlier reverse were rolled back.
    """
    async with _managed_database(_PRE_TEMPLATE_RELEASE_HEAD) as scratch:
        await _insert_dashboard_and_graph(
            scratch.maker, name="Scatter graph", graph_type=GraphType.SCATTER
        )
        before = await _fingerprint(scratch.engine)
        assert len(before.version) == 1, (
            "fixture must be migrated to a single head revision"
        )

        module = _migration_module()
        with pytest.raises(RuntimeError) as refusal:
            await _downgrade(scratch.migration, "base")

        assert (
            type(refusal.value).__name__ == module.IncompatibleDowngradeRefused.__name__
        )
        message = str(refusal.value)
        assert "graphs" in message
        assert "1 row" in message
        assert "No schema or data was changed" in message
        assert await _fingerprint(scratch.engine) == before


async def test_downgrade_to_base_succeeds_without_scatter_graphs() -> None:
    """With no scatter row the probe is clean and ``downgrade base`` resets the schema."""
    async with _managed_database(_PRE_TEMPLATE_RELEASE_HEAD) as scratch:
        await _insert_dashboard_and_graph(
            scratch.maker, name="Bar graph", graph_type=GraphType.BAR
        )

        await _downgrade(scratch.migration, "base")

        async with scratch.engine.connect() as connection:
            version_rows = await connection.scalar(
                text("SELECT count(*) FROM alembic_version")
            )
            assert version_rows == 0
            tables = await connection.run_sync(lambda c: inspect(c).get_table_names())
            enums = await connection.run_sync(lambda c: inspect(c).get_enums())
        assert {"graphs", "dashboards", "ingestion_batches"}.isdisjoint(tables)
        assert not any(enum["name"] == "graph_type" for enum in enums)


def test_downgrade_guards_offline_before_any_probe() -> None:
    """The reverse consults offline mode and returns before the lock or probe.

    Guards the operational property that ``alembic downgrade ... --sql`` does not
    gain a new crash: offline generation cannot probe a live table, so the guard
    must render only the stamp-only reverse.
    """
    tree = ast.parse(
        _VERSION_FILE.read_text(encoding="utf-8"), filename=str(_VERSION_FILE)
    )
    downgrade = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name == "downgrade"
    )
    statements = [
        statement
        for statement in downgrade.body
        if not (
            isinstance(statement, ast.Expr)
            and isinstance(statement.value, ast.Constant)
            and isinstance(statement.value.value, str)
        )
    ]
    guard = statements[0]
    assert isinstance(guard, ast.If), "downgrade must open with the offline guard"
    assert "is_offline_mode" in ast.unparse(guard.test)
    assert any(isinstance(statement, ast.Return) for statement in guard.body)

    guarded = "\n".join(ast.unparse(statement) for statement in guard.body)
    assert "get_bind" not in guarded and "LOCK" not in guarded

    remainder = "\n".join(ast.unparse(statement) for statement in statements[1:])
    assert "LOCK TABLE graphs" in remainder
    assert "_refuse_scatter_rows()" in remainder
    assert "is_offline_mode" not in remainder
