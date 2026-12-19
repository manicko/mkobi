"""Rehearse the ingestion paging-index revision on a real PostgreSQL database.

The revision is in-transaction by policy (``docs/09-database/migration-index-policy.md``
sections 1 and 8): it creates ``ix_ingestion_paging`` with ``CREATE INDEX IF
NOT EXISTS``, is a no-op when the valid index exists, and refuses a populated
table whose index is absent or INVALID with a typed error naming the out-of-band
concurrent operator step. These tests exercise the forward, reverse, refusal and
pagination-parity behaviour on disposable databases; no development data is
touched.

The index is an access path only: the two reconciler keyset queries keep their
SQL, so the parity test asserts that the ordered ``(updated_at, id)`` pages are
identical with and without the index.
"""

from __future__ import annotations

import ast
import asyncio
import importlib.util
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from alembic.config import Config
from sqlalchemy import text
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
from mkobi.db.models.ingestion_batch import IngestionBatch
from mkobi.db.repositories.ingestion_batch_repo import IngestionBatchRepository
from mkobi.db.starter import DatabaseStarter, DatabaseStarterConfig
from mkobi.models.enums import EnvironmentEnum

pytestmark = pytest.mark.usefixtures("setup_test_database")

_REVISION = "000000000007"
_PARENT = "000000000006"
_INDEX = "ix_ingestion_paging"
_TABLE = "ingestion_batches"
_BATCHES = "ingestion_batches"
_VERSION = (
    Path(__file__).resolve().parents[2]
    / "alembic"
    / "versions"
    / (f"{_REVISION}_add_ingestion_batch_paging_index.py")
)

_BATCH_COLUMNS = (
    "id, context, expected_members, status, created_at, updated_at, "
    "admission_deadline, expires_at, generation, job_id, attempts, "
    "incoming_dates, cleanup_status"
)
_BATCH_VALUES = (
    ":id, '{}'::jsonb, 1, :status, :created_at, :updated_at, "
    ":admission_deadline, :expires_at, 1, :job_id, 0, '[]'::jsonb, :cleanup_status"
)
_INSERT_BATCH = text(
    f"INSERT INTO ingestion_batches ({_BATCH_COLUMNS}) VALUES ({_BATCH_VALUES})"
)
_INDEX_NAMES = text(
    "SELECT indexname FROM pg_indexes "
    "WHERE schemaname = 'public' AND tablename = :table ORDER BY indexname"
)


def _migration_module() -> Any:
    """Load the revision as a module without running it through Alembic."""
    spec = importlib.util.spec_from_file_location("paging_index_revision", _VERSION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@dataclass(frozen=True)
class ScratchDatabase:
    """A disposable database and the Alembic configuration that targets it."""

    maker: async_sessionmaker[AsyncSession]
    engine: AsyncEngine
    migration: Config


@asynccontextmanager
async def _managed_database(start_revision: str) -> AsyncIterator[ScratchDatabase]:
    """Provision a uniquely named paging-index database at ``start_revision``.

    The database is recreated through the starter's guarded path and migrated to
    ``start_revision`` before any row is inserted. For ``000000000007`` that
    means the revision builds the index on an **empty** table (the populated
    guard is silent) before the caller seeds; seeding first would be refused by
    the very behaviour under test.
    """
    config = get_config()
    name = "bidb_test_pagingidx" + uuid4().hex[:8]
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
        await asyncio.to_thread(command.upgrade, provisioning, start_revision)

    starter._apply_migrations = migrate_to_start_revision
    await starter.recreate_test_database()
    engine = create_async_engine(admin_url)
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


async def _index_names(engine: AsyncEngine) -> set[str]:
    async with engine.connect() as connection:
        result = await connection.execute(_INDEX_NAMES, {"table": _BATCHES})
        return {str(name) for (name,) in result.all()}


async def _create_concurrently(engine: AsyncEngine, statement: str) -> None:
    """Run one ``CREATE INDEX CONCURRENTLY`` statement outside any transaction."""
    async with engine.connect() as connection:
        await connection.execution_options(isolation_level="AUTOCOMMIT")
        await connection.execute(text(statement))


async def _insert_batch(
    maker: async_sessionmaker[AsyncSession],
    *,
    status: str = "admitting",
    cleanup_status: str = "pending",
) -> UUID:
    """Insert one batch row satisfied by every live CHECK; return its id."""
    batch_id = uuid4()
    now = datetime.now(UTC)
    async with maker() as db:
        await db.execute(
            _INSERT_BATCH,
            {
                "id": batch_id,
                "status": status,
                "created_at": now - timedelta(hours=1),
                "updated_at": now,
                "admission_deadline": now,
                "expires_at": now + timedelta(hours=2),
                "job_id": f"job-{batch_id.hex}",
                "cleanup_status": cleanup_status,
            },
        )
        await db.commit()
    return batch_id


# --- Deterministic parity fixture -------------------------------------------
#
# 50 rows share each ``updated_at`` so ties cross page boundaries for small
# limits, and the status cycle keeps every eligibility class populated:
#   * non-terminal       -> recovery_candidates sees it, cleanup_candidates does not
#   * terminal, cleanup  -> cleanup_candidates sees it (cleanup_status unfinished)
#     unfinished
#   * terminal, cleanup  -> excluded by both (cleanup_status completed)
#     completed

_PARITY_ROWS = 250
_ROWS_PER_TIMESTAMP = 50
_PARITY_BASE = datetime(2026, 1, 1, tzinfo=UTC)
_NON_TERMINAL = (
    "admitting",
    "queued",
    "preparing",
    "awaiting_confirmation",
    "publishing",
)
_TERMINAL_UNFINISHED = (
    ("completed", "pending"),
    ("failed", "failed"),
    ("cancelled", "pending"),
)


@dataclass(frozen=True)
class ParityRow:
    """One deterministic seed row shared by the 006 and 007 databases."""

    id: UUID
    status: str
    cleanup_status: str
    updated_at: datetime


def _parity_rows() -> list[ParityRow]:
    """The fixed, deterministic seed: same ids/timestamps/statuses in both DBs."""
    rows: list[ParityRow] = []
    for index in range(_PARITY_ROWS):
        batch_id = UUID(f"00000000-0000-0000-0000-{index:012d}")
        updated_at = _PARITY_BASE + timedelta(seconds=index // _ROWS_PER_TIMESTAMP)
        group = index % 10
        if group < 5:
            status = _NON_TERMINAL[group]
            cleanup_status = "pending"
        elif group < 8:
            status, cleanup_status = _TERMINAL_UNFINISHED[group - 5]
        else:
            status, cleanup_status = ("completed", "completed")
        rows.append(
            ParityRow(
                id=batch_id,
                status=status,
                cleanup_status=cleanup_status,
                updated_at=updated_at,
            )
        )
    return rows


async def _seed_parity_rows(maker: async_sessionmaker[AsyncSession]) -> None:
    rows = _parity_rows()
    params = [
        {
            "id": row.id,
            "status": row.status,
            "created_at": row.updated_at - timedelta(hours=1),
            "updated_at": row.updated_at,
            "admission_deadline": row.updated_at,
            "expires_at": row.updated_at + timedelta(hours=2),
            "job_id": f"job-{row.id.hex}",
            "cleanup_status": row.cleanup_status,
        }
        for row in rows
    ]
    async with maker() as db:
        await db.execute(_INSERT_BATCH, params)
        await db.commit()
        await db.execute(text(f"ANALYZE {_BATCHES}"))
        await db.commit()


@dataclass(frozen=True)
class EligibleSets:
    """The expected ordered pairs for each candidate query in one database."""

    recovery: list[tuple[datetime, UUID]]
    cleanup: list[tuple[datetime, UUID]]


async def _expected_pairs(maker: async_sessionmaker[AsyncSession]) -> EligibleSets:
    """The full ordered result of each query (a very large single page)."""
    repo = IngestionBatchRepository()
    async with maker() as db:
        recovery = await repo.recovery_candidates(db, limit=1_000_000)
    async with maker() as db:
        cleanup = await repo.cleanup_candidates(db, limit=1_000_000)
    return EligibleSets(
        recovery=[(batch.updated_at, batch.id) for batch in recovery],
        cleanup=[(batch.updated_at, batch.id) for batch in cleanup],
    )


async def _drain(
    maker: async_sessionmaker[AsyncSession],
    method: str,
    limit: int,
) -> list[list[tuple[datetime, UUID]]]:
    """Drain a candidate query page by page; each page is an ordered pair list."""
    repo = IngestionBatchRepository()
    fetch = getattr(repo, method)
    pages: list[list[tuple[datetime, UUID]]] = []
    after: tuple[datetime, UUID] | None = None
    while True:
        async with maker() as db:
            batch_page = await fetch(db, limit=limit, after=after)
        pairs = [(batch.updated_at, batch.id) for batch in batch_page]
        if not pairs:
            break
        pages.append(pairs)
        after = pairs[-1]
        if len(pairs) < limit:
            break
    return pages


def _flatten(pages: list[list[tuple[datetime, UUID]]]) -> list[tuple[datetime, UUID]]:
    return [pair for page in pages for pair in page]


# --- Contract and model parity ----------------------------------------------


def test_revision_links_to_its_parent_and_never_issues_concurrently() -> None:
    """The revision is chained to ``000000000006`` and carries no CONCURRENTLY."""
    module = _migration_module()
    assert module.revision == _REVISION
    assert module.down_revision == _PARENT
    create = " ".join(str(module._create_statement()).split())
    assert create == (
        f"CREATE INDEX IF NOT EXISTS {_INDEX} ON {_TABLE} (updated_at, id)"
    )
    # The only executable DDL is the in-transaction shape; the concurrent form is
    # named only in prose and in the operator guidance string (policy 1.1-1.2).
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


def test_model_declares_the_same_index_as_the_revision() -> None:
    """The model's declared index and the revision's statement describe one index."""
    module = _migration_module()
    assert module.INDEX_NAME == _INDEX
    assert module.TABLE_NAME == _TABLE
    declared = {
        index.name: tuple(column.name for column in index.columns)
        for index in IngestionBatch.__table__.indexes
        if index.name == _INDEX
    }
    assert declared == {_INDEX: ("updated_at", "id")}
    create = " ".join(str(module._create_statement()).split())
    assert "ON ingestion_batches (updated_at, id)" in create


# --- Forward / reverse behaviour --------------------------------------------


async def test_upgrade_on_empty_table_creates_a_valid_index() -> None:
    """Starting at 006 with zero rows, the upgrade builds a valid+ready index."""
    async with _managed_database(_PARENT) as scratch:
        assert await _index_state(scratch.engine) is None
        assert await _version(scratch.engine) == _PARENT

        await _upgrade(scratch.migration, _REVISION)

        state = await _index_state(scratch.engine)
        assert state is not None, "upgrade did not create the paging index"
        assert state["indisvalid"] is True and state["indisready"] is True
        assert "updated_at" in state["indexdef"] and "id" in state["indexdef"]
        assert await _version(scratch.engine) == _REVISION


async def test_downgrade_drops_only_the_new_index_and_reupgrade_restores_it() -> None:
    """Downgrade removes exactly the paging index; re-upgrade restores it."""
    async with _managed_database(_PARENT) as scratch:
        before = await _index_names(scratch.engine)
        assert _INDEX not in before
        # The three pre-existing ingestion indexes and both unique keys are present.
        assert before == {
            "ingestion_batches_pkey",
            "ingestion_batches_job_id_key",
            "ix_ingestion_recovery",
            "ix_ingestion_dashboard",
            "ix_ingestion_cleanup",
        }

        await _upgrade(scratch.migration, _REVISION)
        assert _INDEX in await _index_names(scratch.engine)
        assert await _version(scratch.engine) == _REVISION

        await _downgrade(scratch.migration, _PARENT)
        assert await _index_names(scratch.engine) == before
        assert await _index_state(scratch.engine) is None
        assert await _version(scratch.engine) == _PARENT

        await _upgrade(scratch.migration, _REVISION)
        state = await _index_state(scratch.engine)
        assert state is not None and state["indisvalid"] is True


# --- Refusals ----------------------------------------------------------------


async def test_populated_table_without_the_index_is_refused_by_the_typed_guard() -> (
    None
):
    """A populated table refuses an in-transaction build, naming the operator step."""
    async with _managed_database(_PARENT) as scratch:
        await _insert_batch(scratch.maker)
        module = _migration_module()

        with pytest.raises(RuntimeError) as refusal:
            await _upgrade(scratch.migration, _REVISION)
        assert (
            type(refusal.value).__name__
            == module.PagingIndexRequiresOutOfBandBuild.__name__
        )
        message = str(refusal.value)
        assert _INDEX in message
        assert "CREATE INDEX CONCURRENTLY" in message
        assert "docs/09-database/migration-index-policy.md" in message
        assert await _index_state(scratch.engine) is None
        assert await _version(scratch.engine) == _PARENT


async def test_invalid_leftover_index_is_never_accepted() -> None:
    """An INVALID leftover is refused (typed), never silently accepted."""
    async with _managed_database(_PARENT) as scratch:
        # Two rows sharing one status make a unique concurrent build fail, leaving
        # exactly the INVALID/not-ready fingerprint of an interrupted build.
        await _insert_batch(scratch.maker, status="admitting")
        await _insert_batch(scratch.maker, status="admitting")
        assert await _index_state(scratch.engine) is None
        with pytest.raises(IntegrityError):
            await _create_concurrently(
                scratch.engine,
                f"CREATE UNIQUE INDEX CONCURRENTLY {_INDEX} "
                "ON ingestion_batches (status)",
            )
        state = await _index_state(scratch.engine)
        assert state is not None
        assert state["indisvalid"] is False, (
            "the failed concurrent build must leave INVALID"
        )

        module = _migration_module()
        with pytest.raises(RuntimeError) as refusal:
            await _upgrade(scratch.migration, _REVISION)
        assert (
            type(refusal.value).__name__
            == module.PagingIndexRequiresOutOfBandBuild.__name__
        )
        assert "INVALID" in str(refusal.value)
        # The version never advanced, and the invalid index was never accepted.
        assert await _version(scratch.engine) == _PARENT
        state = await _index_state(scratch.engine)
        assert state is not None and state["indisvalid"] is False


# --- Pagination parity -------------------------------------------------------


async def test_pagination_is_identical_with_and_without_the_index() -> None:
    """The ordered pages are identical with and without the paging index.

    Both arms read the head schema (the ORM now carries the later overlap
    columns); one database drops ``ix_ingestion_paging`` so its query has no
    ordered access path. The index is an access-path-only change, so granting the
    planner an ordered path must not reorder, duplicate or skip a single
    ``(updated_at, id)`` pair — including pages that cross a 50-row timestamp tie
    and a cursor taken from the middle of one.
    """
    async with _managed_database("heads") as base_db:
        async with _managed_database("heads") as indexed_db:
            # The parity arm reads the same head schema without the paging index.
            async with base_db.engine.begin() as connection:
                await connection.execute(
                    text("DROP INDEX IF EXISTS ix_ingestion_paging")
                )
            await _seed_parity_rows(base_db.maker)
            await _seed_parity_rows(indexed_db.maker)

            expected_base = await _expected_pairs(base_db.maker)
            expected_indexed = await _expected_pairs(indexed_db.maker)
            assert expected_base == expected_indexed
            assert expected_base.recovery, "recovery_candidates returned no rows"
            assert expected_base.cleanup, "cleanup_candidates returned no rows"

            # Terminal-completed rows are excluded by both queries.
            completed = {
                row.id
                for row in _parity_rows()
                if row.status == "completed" and row.cleanup_status == "completed"
            }
            assert completed
            assert all(pair[1] not in completed for pair in expected_base.recovery)
            assert all(pair[1] not in completed for pair in expected_base.cleanup)

            for method, expected in (
                ("recovery_candidates", expected_base.recovery),
                ("cleanup_candidates", expected_base.cleanup),
            ):
                for limit in (1, 3, 100):
                    base_pages = await _drain(base_db.maker, method, limit)
                    indexed_pages = await _drain(indexed_db.maker, method, limit)
                    # Identical page-by-page and concatenated.
                    assert base_pages == indexed_pages, (method, limit)
                    flat = _flatten(indexed_pages)
                    assert flat == expected, (method, limit)
                    # No page exceeds the cap; no row duplicated.
                    assert all(len(page) <= limit for page in base_pages), (
                        method,
                        limit,
                    )
                    assert len(set(flat)) == len(flat), (method, limit)

                # Cursor-less first page and a cursor from the middle of a tie.
                middle = expected[_ROWS_PER_TIMESTAMP // 2]
                repo = IngestionBatchRepository()
                fetch = getattr(repo, method)
                for after in (None, middle):
                    async with base_db.maker() as db:
                        base_page = await fetch(db, limit=3, after=after)
                    async with indexed_db.maker() as db:
                        indexed_page = await fetch(db, limit=3, after=after)
                    assert [(batch.updated_at, batch.id) for batch in base_page] == [
                        (batch.updated_at, batch.id) for batch in indexed_page
                    ], (
                        method,
                        after is None,
                    )
