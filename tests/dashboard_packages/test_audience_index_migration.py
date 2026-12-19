"""Rehearse the audience expression-index revision on a real PostgreSQL database.

The revision is in-transaction by policy (``docs/09-database/migration-index-policy.md``
sections 1 and 5): it creates ``idx_aggregated_data_dashboard_graph_audience`` with
``CREATE INDEX IF NOT EXISTS``, is a no-op when the valid index exists, and refuses
a populated table whose index is absent or INVALID with a typed error naming the
out-of-band concurrent operator step. These tests exercise the forward, reverse
and refusal behaviour on disposable databases; no development data is touched.
"""

from __future__ import annotations

import ast
import asyncio
import importlib.util
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from alembic.config import Config
from sqlalchemy import inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from alembic import command
from mkobi.config import get_config
from mkobi.db.starter import DatabaseStarter, DatabaseStarterConfig
from mkobi.models.enums import EnvironmentEnum

pytestmark = pytest.mark.usefixtures("setup_test_database")

_REVISION = "000000000003"
_PARENT = "000000000002"
_INDEX = "idx_aggregated_data_dashboard_graph_audience"
_TABLE = "aggregated_data"
_EXPRESSION = "(dims ->> 'audience')"
_VERSION = (
    Path(__file__).resolve().parents[2]
    / "alembic"
    / "versions"
    / (f"{_REVISION}_add_aggregate_audience_index.py")
)


def _migration_module() -> Any:
    """Load the revision as a module without running it through Alembic."""
    spec = importlib.util.spec_from_file_location("audience_index_revision", _VERSION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


async def _insert_published_rows(maker: async_sessionmaker[AsyncSession]) -> None:
    """Insert one published dashboard/graph with two audience rows at the parent."""
    dashboard_id, graph_id = uuid4(), uuid4()
    async with maker() as db:
        await db.execute(
            text(
                "INSERT INTO dashboards (id, name, config) VALUES (:id, :name, '{}'::jsonb)"
            ),
            {"id": dashboard_id, "name": f"audience rehearsal {dashboard_id}"},
        )
        await db.execute(
            text(
                "INSERT INTO graphs (id, dashboard_id, name, type, dimensions, metrics, config) "
                "VALUES (:id, :dashboard_id, :name, 'bar', '[]'::jsonb, '[]'::jsonb, '{}'::jsonb)"
            ),
            {"id": graph_id, "dashboard_id": dashboard_id, "name": "audience graph"},
        )
        for audience, day in (("W 30-50", "2026-01-05"), ("all 18+", "2026-01-12")):
            await db.execute(
                text(
                    "INSERT INTO aggregated_data (dashboard_id, graph_id, dims, metrics) "
                    "VALUES (:dashboard_id, :graph_id, "
                    "jsonb_build_object('date', CAST(:day AS text), "
                    "'audience', CAST(:audience AS text)), '{}'::jsonb)"
                ),
                {
                    "dashboard_id": dashboard_id,
                    "graph_id": graph_id,
                    "day": day,
                    "audience": audience,
                },
            )
        await db.commit()
        await db.execute(text(f"ANALYZE {_TABLE}"))
        await db.commit()


async def _index_state(engine: AsyncEngine) -> dict[str, Any] | None:
    async with engine.connect() as connection:
        row = (
            await connection.execute(
                text(
                    "SELECT i.indisvalid, i.indisready, pg_get_indexdef(i.indexrelid) "
                    "FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid "
                    "WHERE c.relname = :name"
                ),
                {"name": _INDEX},
            )
        ).first()
    if row is None:
        return None
    return {
        "indisvalid": bool(row[0]),
        "indisready": bool(row[1]),
        "indexdef": str(row[2]),
    }


async def _version(engine: AsyncEngine) -> str:
    async with engine.connect() as connection:
        return str(
            await connection.scalar(text("SELECT version_num FROM alembic_version"))
        )


async def _create_concurrently(engine: AsyncEngine, statement: str) -> None:
    """Run one ``CREATE INDEX CONCURRENTLY`` statement outside any transaction."""
    async with engine.connect() as connection:
        await connection.execution_options(isolation_level="AUTOCOMMIT")
        await connection.execute(text(statement))


async def _autocommit_execute(engine: AsyncEngine, statement: str) -> None:
    """Run one autocommit statement (DDL/DML committed immediately)."""
    async with engine.connect() as connection:
        await connection.execution_options(isolation_level="AUTOCOMMIT")
        await connection.execute(text(statement))


async def _upgrade(config: Config, target: str) -> None:
    await asyncio.to_thread(command.upgrade, config, target)


async def _downgrade(config: Config, target: str) -> None:
    await asyncio.to_thread(command.downgrade, config, target)


@pytest.fixture
async def scratch_database() -> Any:
    """A disposable, uniquely named database at revision ``000000000002``."""
    config = get_config()
    name = "bidb_test_audienceidx" + uuid4().hex[:8]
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

    async def migrate_parent(db_url: str) -> None:
        parent = Config("alembic.ini")
        parent.set_main_option("sqlalchemy.url", db_url)
        await asyncio.to_thread(command.upgrade, parent, _PARENT)

    starter._apply_migrations = migrate_parent
    await starter.recreate_test_database()
    engine = create_async_engine(admin_url)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    migration = Config("alembic.ini")
    migration.set_main_option("sqlalchemy.url", admin_url)
    url_parts = (maker, engine, migration)
    try:
        yield url_parts
    finally:
        await engine.dispose()
        await starter.drop_test_database()


def test_revision_links_to_its_parent_and_never_issues_concurrently() -> None:
    """The revision is chained to ``000000000002`` and carries no CONCURRENTLY."""
    module = _migration_module()
    assert module.revision == _REVISION
    assert module.down_revision == _PARENT
    create = " ".join(str(module._create_statement()).split())
    assert create == (
        f"CREATE INDEX IF NOT EXISTS {_INDEX} "
        f"ON {_TABLE} (dashboard_id, graph_id, {_EXPRESSION})"
    )
    # The only executable DDL is the in-transaction shape; the concurrent form is
    # named only in prose and in the operator guidance string (policy 1.1-1.2).
    create = " ".join(str(module._create_statement()).split())
    assert create == (
        f"CREATE INDEX IF NOT EXISTS {_INDEX} "
        f"ON {_TABLE} (dashboard_id, graph_id, {_EXPRESSION})"
    )
    assert "CONCURRENTLY" not in create
    tree = ast.parse(_VERSION.read_text(encoding="utf-8"))
    ddl = [
        ast.unparse(call)
        for call in ast.walk(tree)
        if isinstance(call, ast.Call)
        and isinstance(call.func, ast.Attribute)
        and call.func.attr == "execute"
        and isinstance(call.func.value, ast.Name)
        and call.func.value.id == "op"
    ]
    assert ddl == [
        "op.execute(_create_statement())",
        "op.execute(f'DROP INDEX IF EXISTS {INDEX_NAME}')",
        "op.execute(_create_statement())",
    ], ddl
    assert all("CONCURRENTLY" not in statement for statement in ddl)


def test_revision_declares_the_model_expression() -> None:
    """The migration's expression and the model's declared index are identical."""
    from mkobi.db.models.aggregated_data import AggregatedData

    module = _migration_module()
    assert module.INDEX_NAME == _INDEX
    assert module.INDEX_EXPRESSION == _EXPRESSION
    declared = {
        index.name: " ".join(str(index.expressions[2].text).split())
        for index in AggregatedData.__table__.indexes
        if index.name == _INDEX
    }
    # The model uses PostgreSQL's normalized rendering so ``alembic check`` sees no
    # drift; the two differ only by the redundant ``::text`` cast PostgreSQL adds.
    assert declared == {_INDEX: "(dims ->> 'audience'::text)"}
    assert declared[_INDEX].replace("::text", "") == _EXPRESSION


async def test_upgrade_creates_a_valid_index_and_downgrade_removes_it(
    scratch_database: tuple[async_sessionmaker[AsyncSession], AsyncEngine, Config],
) -> None:
    """Upgrade builds the valid expression index; downgrade drops it."""
    _, engine, migration = scratch_database
    assert await _index_state(engine) is None

    await _upgrade(migration, _REVISION)
    state = await _index_state(engine)
    assert state is not None, "upgrade did not create the audience index"
    assert state["indisvalid"] is True and state["indisready"] is True
    # PostgreSQL normalizes ``dims ->> 'audience'`` to ``dims ->> 'audience'::text``.
    assert "dims ->> 'audience'" in state["indexdef"]
    async with engine.connect() as connection:
        indexes = await connection.run_sync(
            lambda c: inspect(c).get_indexes("aggregated_data")
        )
    assert any(index["name"] == _INDEX for index in indexes)
    assert await _version(engine) == _REVISION

    await _downgrade(migration, _PARENT)
    assert await _index_state(engine) is None
    async with engine.connect() as connection:
        indexes = await connection.run_sync(
            lambda c: inspect(c).get_indexes("aggregated_data")
        )
    assert await _version(engine) == _PARENT
    # Every pre-existing index survives the reverse unchanged.
    assert {index["name"] for index in indexes} == {
        "idx_aggregated_data_dashboard_graph",
        "idx_aggregated_data_dashboard_id",
        "idx_aggregated_data_graph_id",
        "idx_aggregated_data_dims_gin",
        "uq_aggregated_data_dashboard_graph_dims",
    }
    await _upgrade(migration, _REVISION)
    state = await _index_state(engine)
    assert state is not None and state["indisvalid"] is True


async def test_upgrade_is_a_no_op_when_the_valid_index_already_exists(
    scratch_database: tuple[async_sessionmaker[AsyncSession], AsyncEngine, Config],
) -> None:
    """An out-of-band concurrent build makes the revision a state no-op."""
    maker, engine, migration = scratch_database
    await _insert_published_rows(maker)
    await _create_concurrently(
        engine,
        f"CREATE INDEX CONCURRENTLY {_INDEX} "
        f"ON aggregated_data (dashboard_id, graph_id, {_EXPRESSION})",
    )
    pre = await _index_state(engine)
    assert pre is not None and pre["indisvalid"] is True

    await _upgrade(migration, _REVISION)
    post = await _index_state(engine)
    assert post is not None and post["indisvalid"] is True
    assert post["indexdef"] == pre["indexdef"]
    assert await _version(engine) == _REVISION


async def test_populated_table_without_the_index_is_refused_by_the_typed_guard(
    scratch_database: tuple[async_sessionmaker[AsyncSession], AsyncEngine, Config],
) -> None:
    """A populated table refuses an in-transaction build, naming the operator step.

    Alembic loads the revision through its own module machinery, so the typed
    error is matched by class name rather than by an identity from a second load.
    """
    maker, engine, migration = scratch_database
    await _insert_published_rows(maker)
    module = _migration_module()

    with pytest.raises(RuntimeError) as refusal:
        await _upgrade(migration, _REVISION)
    assert (
        type(refusal.value).__name__
        == module.AudienceIndexRequiresOutOfBandBuild.__name__
    )
    message = str(refusal.value)
    assert "CREATE INDEX CONCURRENTLY" in message
    assert _INDEX in message
    assert "docs/09-database/migration-index-policy.md" in message
    assert await _index_state(engine) is None
    assert await _version(engine) == _PARENT


async def test_invalid_index_is_never_accepted(
    scratch_database: tuple[async_sessionmaker[AsyncSession], AsyncEngine, Config],
) -> None:
    """An INVALID leftover is refused (typed), never silently accepted."""
    maker, engine, migration = scratch_database
    await _insert_published_rows(maker)
    module = _migration_module()

    # A distinct extra row makes these two (dashboard_id, graph_id) pairs unique at
    # the prefix, so only the unique concurrent build below fails, leaving exactly
    # the INVALID/not-ready fingerprint of an interrupted CREATE INDEX CONCURRENTLY.
    await _autocommit_execute(
        engine,
        "INSERT INTO aggregated_data (dashboard_id, graph_id, dims, metrics) "
        "SELECT dashboard_id, graph_id, "
        "jsonb_build_object('date', '2026-01-19', 'audience', 'extra'), "
        "'{}'::jsonb FROM aggregated_data LIMIT 1",
    )
    assert await _index_state(engine) is None
    with pytest.raises(IntegrityError):
        await _create_concurrently(
            engine,
            f"CREATE UNIQUE INDEX CONCURRENTLY {_INDEX} "
            "ON aggregated_data (dashboard_id, graph_id)",
        )
    state = await _index_state(engine)
    assert state is not None
    assert state["indisvalid"] is False, (
        "the failed concurrent build must leave an INVALID index"
    )

    with pytest.raises(RuntimeError) as refusal:
        await _upgrade(migration, _REVISION)
    assert (
        type(refusal.value).__name__
        == module.AudienceIndexRequiresOutOfBandBuild.__name__
    )
    assert "INVALID" in str(refusal.value)
    # The version never advanced past the parent while the index stayed invalid.
    assert await _version(engine) == _PARENT
