"""Rehearse managed-ingestion schema migration without touching development data.

Revision ``000000000006`` replaces the two deployment-count ceilings with storage
bounds (``expected_members >= 1``, ``ordinal >= 0``) and adds the nullable
``accepted_execution_policy`` column. Alembic 1.18.4 does not autogenerate CHECK
constraints, so ``alembic check`` cannot prove this change: these tests read the
live ``pg_get_constraintdef`` text, retain more than 64 members on real
PostgreSQL, and refuse a lossy downgrade without mutating schema or data.
"""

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
from sqlalchemy import CheckConstraint, func, inspect, select, text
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
from mkobi.db.models.access import DashboardAccess
from mkobi.db.models.dashboard import Dashboard
from mkobi.db.models.graphs import Graph
from mkobi.db.models.ingestion_batch import IngestionBatch, IngestionBatchMember
from mkobi.db.models.user import User
from mkobi.db.starter import DatabaseStarter, DatabaseStarterConfig
from mkobi.models.enums import DashboardPermission, EnvironmentEnum, GraphType, UserRole

_PREVIOUS_HEAD = "000000000005"
_SUBJECT_REVISION = "000000000006"
_VERSION_FILE = (
    Path(__file__).resolve().parents[2]
    / "alembic"
    / "versions"
    / (f"{_SUBJECT_REVISION}_relax_managed_batch_inventory_constraints.py")
)

_BATCHES = "ingestion_batches"
_MEMBERS = "ingestion_batch_members"
_POLICY_COLUMN = "accepted_execution_policy"
_BATCH_COUNT_CONSTRAINT = "ck_ingestion_members_count"
_MEMBER_ORDINAL_CONSTRAINT = "ck_ingestion_member_ordinal"
_BATCH_COUNT_EXPRESSION = "expected_members >= 1"
_MEMBER_ORDINAL_EXPRESSION = "ordinal >= 0"

_BATCH_COLUMNS = (
    "id, context, expected_members, status, created_at, updated_at, "
    "admission_deadline, expires_at, generation, job_id, attempts, "
    "incoming_dates, cleanup_status"
)
_BATCH_VALUES = (
    ":id, '{}'::jsonb, :expected_members, 'admitting', now(), now(), "
    "now() + interval '1 hour', now() + interval '2 hours', 1, :job_id, 0, "
    "'[]'::jsonb, 'pending'"
)
_INSERT_BATCH = text(
    f"INSERT INTO ingestion_batches ({_BATCH_COLUMNS}) VALUES ({_BATCH_VALUES})"
)
_INSERT_BATCH_WITH_POLICY = text(
    f"INSERT INTO ingestion_batches ({_BATCH_COLUMNS}, {_POLICY_COLUMN}) "
    f"VALUES ({_BATCH_VALUES}, CAST(:policy AS jsonb))"
)
_INSERT_MEMBER = text(
    "INSERT INTO ingestion_batch_members ("
    "id, batch_id, ordinal, filename, original_reference, status, "
    "prepared_references, retired_references"
    ") VALUES ("
    ":id, :batch_id, :ordinal, :filename, :reference, 'declared', "
    "'[]'::jsonb, '[]'::jsonb"
    ")"
)
_CHECK_DEFINITION = text(
    "SELECT pg_get_constraintdef(con.oid) "
    "FROM pg_constraint con "
    "JOIN pg_class rel ON rel.oid = con.conrelid "
    "WHERE con.contype = 'c' AND rel.relname = :table AND con.conname = :name"
)
_CONSTRAINT_FINGERPRINT = text(
    "SELECT rel.relname || '.' || con.conname || '=' || pg_get_constraintdef(con.oid) "
    "FROM pg_constraint con "
    "JOIN pg_class rel ON rel.oid = con.conrelid "
    "WHERE rel.relname IN (:batches, :members) "
    "ORDER BY 1"
)
_COLUMN_FINGERPRINT = text(
    "SELECT table_name || '.' || column_name || ':' || data_type || ':' "
    "|| is_nullable || ':' || coalesce(column_default, '') "
    "FROM information_schema.columns "
    "WHERE table_schema = 'public' AND table_name IN (:batches, :members) "
    "ORDER BY 1"
)
_INDEX_FINGERPRINT = text(
    "SELECT tablename || '.' || indexname || '=' || indexdef "
    "FROM pg_indexes "
    "WHERE schemaname = 'public' AND tablename IN (:batches, :members) "
    "ORDER BY 1"
)
_ROW_FINGERPRINT = text(
    "SELECT 'batch:' || to_jsonb(b)::text FROM ingestion_batches b "
    "UNION ALL "
    "SELECT 'member:' || to_jsonb(m)::text FROM ingestion_batch_members m "
    "ORDER BY 1"
)


@dataclass(frozen=True)
class ScratchDatabase:
    """A disposable database and the Alembic configuration that targets it."""

    maker: async_sessionmaker[AsyncSession]
    engine: AsyncEngine
    migration: Config


@dataclass(frozen=True)
class SchemaFingerprint:
    """Every durable difference a migration attempt could leave behind."""

    constraints: tuple[str, ...]
    columns: tuple[str, ...]
    indexes: tuple[str, ...]
    rows: tuple[str, ...]


def _migration_module() -> Any:
    """Load the revision as a module without running it through Alembic."""
    spec = importlib.util.spec_from_file_location(
        "batch_storage_revision", _VERSION_FILE
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@asynccontextmanager
async def _managed_database(start_revision: str) -> AsyncIterator[ScratchDatabase]:
    """Provision a uniquely named database at ``start_revision``.

    ``"base"`` leaves the schema empty so a test can rehearse a fresh install;
    every other value goes through the starter's recreation path, which
    recreates the database, grants the application role and migrates it.
    """
    config = get_config()
    name = "bidb_test_batchstorage" + uuid4().hex[:8]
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


async def _version(engine: AsyncEngine) -> str:
    async with engine.connect() as connection:
        return str(
            await connection.scalar(text("SELECT version_num FROM alembic_version"))
        )


async def _check_definition(engine: AsyncEngine, table: str, name: str) -> str:
    """Read the live CHECK text PostgreSQL recorded, not just its behaviour."""
    async with engine.connect() as connection:
        definition = await connection.scalar(
            _CHECK_DEFINITION, {"table": table, "name": name}
        )
    assert definition is not None, f"{table}.{name} has no live CHECK definition"
    return str(definition)


async def _columns(engine: AsyncEngine, table: str) -> list[dict[str, Any]]:
    async with engine.connect() as connection:
        return await connection.run_sync(lambda c: inspect(c).get_columns(table))


async def _column(engine: AsyncEngine, table: str, name: str) -> dict[str, Any]:
    for column in await _columns(engine, table):
        if column["name"] == name:
            return column
    raise AssertionError(f"{table}.{name} does not exist")


def _orm_check_expression(table: Any, name: str) -> str:
    """The ORM's declared expression for ``name`` (its own source of truth)."""
    for constraint in table.constraints:
        if isinstance(constraint, CheckConstraint) and constraint.name == name:
            return str(constraint.sqltext)
    raise AssertionError(f"the ORM declares no CHECK named {name}")


def _closes_at_end(definition: str) -> bool:
    depth = 0
    for position, character in enumerate(definition):
        if character == "(":
            depth += 1
        elif character == ")":
            depth -= 1
            if depth == 0:
                return position == len(definition) - 1
    return False


def _unwrap_check(definition: str) -> str:
    """Normalize a ``pg_get_constraintdef`` rendering to its bare expression."""
    normalized = " ".join(definition.split())
    if normalized.startswith("CHECK "):
        normalized = normalized.removeprefix("CHECK ").strip()
    while normalized.startswith("(") and _closes_at_end(normalized):
        normalized = normalized[1:-1].strip()
    return normalized


def _batch_params(batch_id: UUID, expected_members: int) -> dict[str, Any]:
    return {
        "id": batch_id,
        "expected_members": expected_members,
        "job_id": f"job-{batch_id.hex}",
    }


async def _insert_batch(
    maker: async_sessionmaker[AsyncSession],
    *,
    expected_members: int,
    member_count: int,
    policy: dict[str, Any] | None = None,
    policy_column: bool = True,
) -> UUID:
    """Insert one batch and ``member_count`` contiguous members; return its id.

    ``policy_column`` is false for a batch written against the previous
    revision, whose table has no ``accepted_execution_policy`` yet.
    """
    batch_id = uuid4()
    statement = _INSERT_BATCH_WITH_POLICY if policy_column else _INSERT_BATCH
    params = _batch_params(batch_id, expected_members)
    if policy_column:
        params["policy"] = None if policy is None else json.dumps(policy)
    async with maker() as db:
        await db.execute(statement, params)
        for ordinal in range(member_count):
            await db.execute(
                _INSERT_MEMBER,
                {
                    "id": uuid4(),
                    "batch_id": batch_id,
                    "ordinal": ordinal,
                    "filename": f"member-{ordinal}.csv",
                    "reference": f"reference-{ordinal}",
                },
            )
        await db.commit()
    return batch_id


async def _insert_member(
    maker: async_sessionmaker[AsyncSession],
    batch_id: UUID,
    *,
    ordinal: int,
    reference: str,
) -> None:
    async with maker() as db:
        await db.execute(
            _INSERT_MEMBER,
            {
                "id": uuid4(),
                "batch_id": batch_id,
                "ordinal": ordinal,
                "filename": f"{reference}.csv",
                "reference": reference,
            },
        )
        await db.commit()


async def _member_count(maker: async_sessionmaker[AsyncSession], batch_id: UUID) -> int:
    async with maker() as db:
        count = await db.scalar(
            select(func.count())
            .select_from(IngestionBatchMember)
            .where(IngestionBatchMember.batch_id == batch_id)
        )
    return int(count or 0)


async def _fingerprint(engine: AsyncEngine) -> SchemaFingerprint:
    """Snapshot constraints, columns, indexes and rows of both relations."""
    params = {"batches": _BATCHES, "members": _MEMBERS}
    async with engine.connect() as connection:

        async def _texts(statement: Any) -> tuple[str, ...]:
            result = await connection.execute(statement, params)
            return tuple(str(value) for (value,) in result.all())

        return SchemaFingerprint(
            constraints=await _texts(_CONSTRAINT_FINGERPRINT),
            columns=await _texts(_COLUMN_FINGERPRINT),
            indexes=await _texts(_INDEX_FINGERPRINT),
            rows=await _texts(_ROW_FINGERPRINT),
        )


async def test_upgrade_and_downgrade_preserve_existing_dashboard_graph_and_access():
    """Existing dashboard data survives through revision ``000000000006``, both directions."""
    config = get_config()
    name = "bidb_test_b03" + uuid4().hex[:12]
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

    async def migrate_previous(db_url):
        migration = Config("alembic.ini")
        migration.set_main_option("sqlalchemy.url", db_url)
        await asyncio.to_thread(command.upgrade, migration, "000000000001")

    starter._apply_migrations = migrate_previous
    engine = create_async_engine(url)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    actor, dashboard_id, graph_id = uuid4(), uuid4(), uuid4()
    migration = Config("alembic.ini")
    migration.set_main_option("sqlalchemy.url", admin_url)
    try:
        await starter.recreate_test_database()
        async with maker() as db:
            db.add(
                User(
                    id=actor,
                    email=f"{actor}@migration.example",
                    password_hash="unused",
                    role=UserRole.ADMIN,
                )
            )
            await db.flush()
            await db.execute(
                text(
                    "INSERT INTO dashboards (id, name, created_by, config) "
                    "VALUES (:id, :name, :created_by, CAST(:config AS jsonb))"
                ),
                {
                    "id": dashboard_id,
                    "name": "Existing managed migration",
                    "created_by": actor,
                    "config": json.dumps({"graph_types": ["bar"]}),
                },
            )
            await db.flush()
            db.add(
                Graph(
                    id=graph_id,
                    dashboard_id=dashboard_id,
                    name="Existing graph",
                    type=GraphType.BAR,
                    dimensions=[],
                    metrics=[],
                    config={},
                )
            )
            db.add(
                DashboardAccess(
                    user_id=actor,
                    dashboard_id=dashboard_id,
                    permission=DashboardPermission.ADMIN,
                )
            )
            await db.commit()
        await asyncio.to_thread(command.upgrade, migration, _SUBJECT_REVISION)
        async with engine.connect() as connection:
            tables = await connection.run_sync(lambda c: inspect(c).get_table_names())
            assert {"ingestion_batches", "ingestion_batch_members"} <= set(tables)
            enums = await connection.run_sync(lambda c: inspect(c).get_enums())
            assert next(
                e["labels"] for e in enums if e["name"] == "ingestion_member_status"
            ) == [
                "declared",
                "uploaded",
                "preparing",
                "prepared",
                "completed",
                "failed",
            ]
        async with maker() as db:
            graph_row = (
                await db.execute(select(Graph.name).where(Graph.id == graph_id))
            ).scalar_one()
            assert graph_row == "Existing graph"
            assert (
                await db.scalar(
                    select(Dashboard.created_by).where(Dashboard.id == dashboard_id)
                )
                == actor
            )
            assert (
                await db.scalar(
                    select(DashboardAccess.permission).where(
                        DashboardAccess.dashboard_id == dashboard_id
                    )
                )
                == DashboardPermission.ADMIN
            )
        await asyncio.to_thread(command.downgrade, migration, "000000000001")
        async with engine.connect() as connection:
            tables = await connection.run_sync(lambda c: inspect(c).get_table_names())
            assert (
                "ingestion_batches" not in tables
                and "ingestion_batch_members" not in tables
            )
            enums = await connection.run_sync(lambda c: inspect(c).get_enums())
            assert not any(e["name"].startswith("ingestion_") for e in enums)
        async with maker() as db:
            assert (
                await db.scalar(select(Graph.id).where(Graph.id == graph_id))
                is not None
            )
        await asyncio.to_thread(command.upgrade, migration, _SUBJECT_REVISION)
    finally:
        await engine.dispose()
        await starter.drop_test_database()


async def test_fresh_install_publishes_the_relaxed_inventory_contract() -> None:
    """An empty database migrated to revision ``000000000006`` carries the new bounds and column."""
    async with _managed_database("base") as scratch:
        await _upgrade(scratch.migration, _SUBJECT_REVISION)
        assert await _version(scratch.engine) == _SUBJECT_REVISION

        batch_definition = await _check_definition(
            scratch.engine, _BATCHES, _BATCH_COUNT_CONSTRAINT
        )
        ordinal_definition = await _check_definition(
            scratch.engine, _MEMBERS, _MEMBER_ORDINAL_CONSTRAINT
        )
        assert _unwrap_check(batch_definition) == _BATCH_COUNT_EXPRESSION
        assert _unwrap_check(ordinal_definition) == _MEMBER_ORDINAL_EXPRESSION
        # The live text and the ORM declaration are one contract: drift in the
        # too-permissive *or* the too-restrictive direction fails here, which is
        # exactly what `alembic check` cannot see.
        assert _unwrap_check(batch_definition) == _unwrap_check(
            _orm_check_expression(IngestionBatch.__table__, _BATCH_COUNT_CONSTRAINT)
        )
        assert _unwrap_check(ordinal_definition) == _unwrap_check(
            _orm_check_expression(
                IngestionBatchMember.__table__, _MEMBER_ORDINAL_CONSTRAINT
            )
        )

        policy = await _column(scratch.engine, _BATCHES, _POLICY_COLUMN)
        assert policy["nullable"] is True
        assert policy["default"] is None


async def test_upgrade_from_previous_head_retains_legacy_rows_and_null_policy() -> None:
    """A 64-member legacy batch survives, and new admissions may exceed 64."""
    async with _managed_database(_PREVIOUS_HEAD) as scratch:
        legacy_id = await _insert_batch(
            scratch.maker,
            expected_members=64,
            member_count=64,
            policy_column=False,
        )
        await _upgrade(scratch.migration, _SUBJECT_REVISION)
        assert await _version(scratch.engine) == _SUBJECT_REVISION

        async with scratch.maker() as db:
            # Read only the columns that exist at this revision (`000000000006`):
            # the head ORM now carries later columns (`overlap_report`,
            # `confirmed_report_digest`) that this chain does not add yet.
            legacy = (
                await db.execute(
                    select(
                        IngestionBatch.expected_members,
                        IngestionBatch.accepted_execution_policy,
                    ).where(IngestionBatch.id == legacy_id)
                )
            ).one_or_none()
            assert legacy is not None
            assert legacy.expected_members == 64
            assert legacy.accepted_execution_policy is None
            ordinals = (
                await db.scalars(
                    select(IngestionBatchMember.ordinal).where(
                        IngestionBatchMember.batch_id == legacy_id
                    )
                )
            ).all()
        assert sorted(ordinals) == list(range(64))
        assert await _member_count(scratch.maker, legacy_id) == 64

        # The storage bound no longer encodes the deployment ceiling: an
        # inventory above the legacy maximum is accepted and readable.
        large_id = await _insert_batch(
            scratch.maker, expected_members=100, member_count=100
        )
        assert await _member_count(scratch.maker, large_id) == 100
        async with scratch.maker() as db:
            assert (
                await db.scalar(
                    select(func.max(IngestionBatchMember.ordinal)).where(
                        IngestionBatchMember.batch_id == large_id
                    )
                )
                == 99
            )

        with pytest.raises(IntegrityError):
            await _insert_batch(scratch.maker, expected_members=0, member_count=0)

        negative_ordinal_batch = await _insert_batch(
            scratch.maker, expected_members=1, member_count=0
        )
        with pytest.raises(IntegrityError):
            await _insert_member(
                scratch.maker,
                negative_ordinal_batch,
                ordinal=-1,
                reference="negative-order",
            )

        duplicate_batch = await _insert_batch(
            scratch.maker, expected_members=2, member_count=1
        )
        with pytest.raises(IntegrityError):
            await _insert_member(
                scratch.maker, duplicate_batch, ordinal=0, reference="other-order"
            )
        with pytest.raises(IntegrityError):
            await _insert_member(
                scratch.maker, duplicate_batch, ordinal=1, reference="reference-0"
            )


@pytest.mark.parametrize(
    ("case", "offending_relation"),
    [
        ("inventory", _MEMBERS),
        ("policy", _POLICY_COLUMN),
    ],
)
async def test_downgrade_refuses_lossy_inventory_without_any_change(
    case: str, offending_relation: str
) -> None:
    """A refused downgrade leaves the schema and the retained data identical."""
    async with _managed_database(_PREVIOUS_HEAD) as scratch:
        await _upgrade(scratch.migration, _SUBJECT_REVISION)
        if case == "inventory":
            await _insert_batch(scratch.maker, expected_members=65, member_count=65)
        else:
            await _insert_batch(
                scratch.maker,
                expected_members=2,
                member_count=2,
                policy={"version": 1},
            )
        before = await _fingerprint(scratch.engine)

        module = _migration_module()
        with pytest.raises(RuntimeError) as refusal:
            await _downgrade(scratch.migration, _PREVIOUS_HEAD)

        assert (
            type(refusal.value).__name__ == module.IncompatibleDowngradeRefused.__name__
        )
        message = str(refusal.value)
        assert offending_relation in message
        assert "No schema or data was changed" in message
        assert await _version(scratch.engine) == _SUBJECT_REVISION
        assert await _fingerprint(scratch.engine) == before


async def test_downgrade_restores_the_original_expressions_on_compatible_rows() -> None:
    """Compatible rows downgrade cleanly and the original bounds are enforced."""
    async with _managed_database(_PREVIOUS_HEAD) as scratch:
        original_batch_definition = await _check_definition(
            scratch.engine, _BATCHES, _BATCH_COUNT_CONSTRAINT
        )
        original_ordinal_definition = await _check_definition(
            scratch.engine, _MEMBERS, _MEMBER_ORDINAL_CONSTRAINT
        )

        await _upgrade(scratch.migration, _SUBJECT_REVISION)
        assert await _version(scratch.engine) == _SUBJECT_REVISION
        assert (
            _unwrap_check(
                await _check_definition(
                    scratch.engine, _BATCHES, _BATCH_COUNT_CONSTRAINT
                )
            )
            == _BATCH_COUNT_EXPRESSION
        )
        assert (
            _unwrap_check(
                await _check_definition(
                    scratch.engine, _MEMBERS, _MEMBER_ORDINAL_CONSTRAINT
                )
            )
            == _MEMBER_ORDINAL_EXPRESSION
        )

        batch_id = await _insert_batch(
            scratch.maker, expected_members=3, member_count=3
        )

        await _downgrade(scratch.migration, _PREVIOUS_HEAD)
        assert await _version(scratch.engine) == _PREVIOUS_HEAD
        assert _POLICY_COLUMN not in {
            column["name"] for column in await _columns(scratch.engine, _BATCHES)
        }
        # Byte-identical restoration: the captured previous-head text returns.
        assert (
            await _check_definition(scratch.engine, _BATCHES, _BATCH_COUNT_CONSTRAINT)
            == original_batch_definition
        )
        assert (
            await _check_definition(
                scratch.engine, _MEMBERS, _MEMBER_ORDINAL_CONSTRAINT
            )
            == original_ordinal_definition
        )
        assert await _member_count(scratch.maker, batch_id) == 3

        # The restored bounds are enforced, not merely printed.
        with pytest.raises(IntegrityError):
            await _insert_batch(
                scratch.maker,
                expected_members=65,
                member_count=0,
                policy_column=False,
            )
        legacy_ordinal_batch = await _insert_batch(
            scratch.maker,
            expected_members=1,
            member_count=0,
            policy_column=False,
        )
        with pytest.raises(IntegrityError):
            await _insert_member(
                scratch.maker, legacy_ordinal_batch, ordinal=64, reference="too-high"
            )

        await _upgrade(scratch.migration, _SUBJECT_REVISION)
        assert await _version(scratch.engine) == _SUBJECT_REVISION
        assert (await _column(scratch.engine, _BATCHES, _POLICY_COLUMN))[
            "nullable"
        ] is True
        assert await _member_count(scratch.maker, batch_id) == 3
