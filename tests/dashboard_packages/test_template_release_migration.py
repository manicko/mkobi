"""Rehearse the template-release projection, cutover preflight and guards.

Every test provisions disposable scratch databases on the shared test cluster;
the shared test database is never seeded with dashboards before migration.
"""

from __future__ import annotations

import ast
import asyncio
import importlib.util
import json
import types
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, redirect_stdout
from dataclasses import dataclass
from io import StringIO
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from alembic import command
from mkobi.config import get_config
from mkobi.dashboard_packages.registry import package_available
from mkobi.db import (
    template_cutover_preflight as preflight,
    template_release_projection as projection,
)
from mkobi.db.starter import DatabaseStarter, DatabaseStarterConfig
from mkobi.models.enums import EnvironmentEnum
from mkobi.utils.exceptions import AppException

_REVISION_FILE = (
    Path(__file__).resolve().parents[2]
    / "alembic"
    / "versions"
    / "000000000014_add_dashboard_template_release_projection.py"
)
_PREVIOUS_HEAD = "000000000013"
_SUBJECT_REVISION = "000000000014"

_VERSION = text("SELECT version_num FROM alembic_version ORDER BY 1")
_RELATIONS = text(
    "SELECT c.relname || ':' || c.relkind::text "
    "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
    "WHERE n.nspname = 'public' "
    "AND c.relkind IN ('r', 'p', 'v', 'm', 'S', 'f') ORDER BY 1"
)
_COLUMNS = text(
    "SELECT table_name || '.' || column_name || ':' || data_type || ':' "
    "|| is_nullable || ':' || coalesce(column_default, '') "
    "FROM information_schema.columns WHERE table_schema = 'public' ORDER BY 1"
)
_CONSTRAINTS = text(
    "SELECT rel.relname || '.' || con.conname || '=' "
    "|| pg_get_constraintdef(con.oid) "
    "FROM pg_constraint con JOIN pg_class rel ON rel.oid = con.conrelid "
    "JOIN pg_namespace n ON n.oid = rel.relnamespace "
    "WHERE n.nspname = 'public' ORDER BY 1"
)
_INDEXES = text(
    "SELECT tablename || '.' || indexname || '=' || indexdef "
    "FROM pg_indexes WHERE schemaname = 'public' ORDER BY 1"
)
_TRIGGERS = text(
    "SELECT c.relname || '.' || t.tgname "
    "FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid "
    "JOIN pg_namespace n ON n.oid = c.relnamespace "
    "WHERE n.nspname = 'public' AND NOT t.tgisinternal ORDER BY 1"
)
_FUNCTIONS = text(
    "SELECT p.proname FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
    "WHERE n.nspname = 'public' ORDER BY 1"
)
_ROW_TABLES = (
    "users",
    "dashboards",
    "graphs",
    "layouts",
    "filters",
    "dashboard_access",
    "dashboard_filters",
    "processing_configs",
    "processing_logs",
    "ingestion_batches",
    "alembic_version",
)


@dataclass(frozen=True)
class ScratchDatabase:
    maker: async_sessionmaker[AsyncSession]
    engine: AsyncEngine
    migration: Config


@dataclass(frozen=True)
class DatabaseFingerprint:
    relations: tuple[str, ...]
    columns: tuple[str, ...]
    constraints: tuple[str, ...]
    indexes: tuple[str, ...]
    triggers: tuple[str, ...]
    functions: tuple[str, ...]
    rows: tuple[str, ...]


def _migration_module() -> Any:
    spec = importlib.util.spec_from_file_location(
        "template_release_revision", _REVISION_FILE
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@asynccontextmanager
async def _managed_database(
    start_revision: str = "base",
) -> AsyncIterator[ScratchDatabase]:
    config = get_config()
    name = "bidb_test_tmpl" + uuid4().hex[:10]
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

    async def migrate_to_start(db_url: str) -> None:
        provisioning = Config("alembic.ini")
        provisioning.set_main_option("sqlalchemy.url", db_url)
        if start_revision != "base":
            await asyncio.to_thread(command.upgrade, provisioning, start_revision)

    starter._apply_migrations = migrate_to_start
    await starter.recreate_test_database()
    engine = create_async_engine(url)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    migration = Config("alembic.ini")
    migration.set_main_option("sqlalchemy.url", url)
    try:
        yield ScratchDatabase(maker=maker, engine=engine, migration=migration)
    finally:
        await engine.dispose()
        await starter.drop_test_database()


async def _upgrade(
    migration: Config, target: str = "head", *, entries: tuple[str, ...] = ()
) -> None:
    migration.cmd_opts = types.SimpleNamespace(x=list(entries))
    await asyncio.to_thread(command.upgrade, migration, target)


async def _downgrade(migration: Config, target: str) -> None:
    await asyncio.to_thread(command.downgrade, migration, target)


async def _version(engine: AsyncEngine) -> tuple[str, ...]:
    async with engine.connect() as connection:
        result = await connection.execute(_VERSION)
        return tuple(str(value) for (value,) in result.all())


async def _texts(connection: Any, statement: Any) -> tuple[str, ...]:
    result = await connection.execute(statement)
    return tuple(str(value) for (value,) in result.all())


async def _fingerprint(engine: AsyncEngine) -> DatabaseFingerprint:
    async with engine.connect() as connection:
        relations = await _texts(connection, _RELATIONS)
        row_parts: list[str] = []
        for table in _ROW_TABLES:
            if f"{table}:r" not in relations:
                continue
            result = await connection.execute(
                text(f"SELECT '{table}:' || to_jsonb(t)::text FROM {table} t")
            )
            row_parts.extend(str(value) for (value,) in result.all())
        return DatabaseFingerprint(
            relations=relations,
            columns=await _texts(connection, _COLUMNS),
            constraints=await _texts(connection, _CONSTRAINTS),
            indexes=await _texts(connection, _INDEXES),
            triggers=await _texts(connection, _TRIGGERS),
            functions=await _texts(connection, _FUNCTIONS),
            rows=tuple(sorted(row_parts)),
        )


async def _execute(
    engine: AsyncEngine, sql: str, params: dict[str, Any] | None = None
) -> None:
    async with engine.begin() as connection:
        await connection.execute(text(sql), params or {})


async def _scalar(
    engine: AsyncEngine, sql: str, params: dict[str, Any] | None = None
) -> Any:
    async with engine.connect() as connection:
        return await connection.scalar(text(sql), params or {})


async def _seed_dashboard(
    engine: AsyncEngine,
    *,
    dashboard_id: UUID,
    name: str,
    config: dict[str, Any],
) -> None:
    await _execute(
        engine,
        "INSERT INTO dashboards (id, name, config) "
        "VALUES (:id, :name, CAST(:config AS jsonb))",
        {"id": dashboard_id, "name": name, "config": json.dumps(config)},
    )


async def _seed_disposable_with_children(
    engine: AsyncEngine,
    *,
    dashboard_id: UUID,
    name: str,
    config: dict[str, Any],
) -> dict[str, UUID]:
    ids = {
        "user": uuid4(),
        "graph": uuid4(),
        "filter": uuid4(),
        "layout": uuid4(),
        "log": uuid4(),
    }
    async with engine.begin() as connection:
        await connection.execute(
            text(
                "INSERT INTO users (id, email, password_hash, role) "
                "VALUES (:id, :email, 'unused', 'admin')"
            ),
            {"id": ids["user"], "email": f"{ids['user']}@cutover.example"},
        )
        await connection.execute(
            text(
                "INSERT INTO layouts (id, name, definition) "
                "VALUES (:id, 'shared_layout_keep', '{}'::jsonb)"
            ),
            {"id": ids["layout"]},
        )
        await connection.execute(
            text(
                "INSERT INTO filters (id, name, type, config) "
                "VALUES (:id, 'targetaudience', 'multiselect', '{}'::jsonb)"
            ),
            {"id": ids["filter"]},
        )
        await connection.execute(
            text(
                "INSERT INTO dashboards (id, name, config, layout_id) "
                "VALUES (:id, :name, CAST(:config AS jsonb), :layout_id)"
            ),
            {
                "id": dashboard_id,
                "name": name,
                "config": json.dumps(config),
                "layout_id": ids["layout"],
            },
        )
        await connection.execute(
            text(
                "INSERT INTO graphs (id, dashboard_id, name, type, config, "
                "dimensions, metrics) VALUES (:id, :dashboard_id, 'Owned graph', "
                "'bar', '{}'::jsonb, '[]'::jsonb, '[]'::jsonb)"
            ),
            {"id": ids["graph"], "dashboard_id": dashboard_id},
        )
        await connection.execute(
            text(
                "INSERT INTO dashboard_access (user_id, dashboard_id, permission) "
                "VALUES (:user_id, :dashboard_id, 'admin')"
            ),
            {"user_id": ids["user"], "dashboard_id": dashboard_id},
        )
        await connection.execute(
            text(
                "INSERT INTO dashboard_filters (dashboard_id, filter_id) "
                "VALUES (:dashboard_id, :filter_id)"
            ),
            {"dashboard_id": dashboard_id, "filter_id": ids["filter"]},
        )
        await connection.execute(
            text(
                "INSERT INTO processing_configs (dashboard_id, settings) "
                "VALUES (:dashboard_id, '{}'::jsonb)"
            ),
            {"dashboard_id": dashboard_id},
        )
        await connection.execute(
            text(
                "INSERT INTO processing_logs (id, dashboard_id, status) "
                "VALUES (:id, :dashboard_id, 'completed')"
            ),
            {"id": ids["log"], "dashboard_id": dashboard_id},
        )
    return ids


async def _seed_processing_log(
    engine: AsyncEngine,
    *,
    log_id: UUID,
    status: str,
    dashboard_id: UUID | None = None,
) -> None:
    await _execute(
        engine,
        "INSERT INTO processing_logs (id, dashboard_id, status) "
        "VALUES (:id, :dashboard_id, CAST(:status AS processing_status))",
        {"id": log_id, "dashboard_id": dashboard_id, "status": status},
    )


async def _seed_batch(
    engine: AsyncEngine,
    *,
    batch_id: UUID,
    status: str,
    cleanup_status: str = "completed",
    dashboard_id: UUID | None = None,
) -> str:
    job_id = f"batch-job-{batch_id}"
    await _execute(
        engine,
        "INSERT INTO ingestion_batches ("
        "id, dashboard_id, context, expected_members, status, created_at, "
        "updated_at, admission_deadline, expires_at, generation, job_id, "
        "attempts, incoming_dates, cleanup_status"
        ") VALUES ("
        ":id, :dashboard_id, '{}'::jsonb, 1, "
        "CAST(:status AS ingestion_batch_status), now(), now(), "
        "now() + interval '1 hour', now() + interval '2 hours', 1, :job_id, "
        "0, '[]'::jsonb, CAST(:cleanup_status AS ingestion_cleanup_status)"
        ")",
        {
            "id": batch_id,
            "dashboard_id": dashboard_id,
            "status": status,
            "job_id": job_id,
            "cleanup_status": cleanup_status,
        },
    )
    return job_id


def _sqlstate(error: BaseException) -> str | None:
    current: object | None = error
    seen = 0
    while current is not None and seen < 8:
        state = getattr(current, "sqlstate", None) or getattr(current, "pgcode", None)
        if state:
            return str(state)
        current = getattr(current, "orig", None) or current.__cause__
        seen += 1
    return None


async def _expect_sql_error(
    engine: AsyncEngine, sql: str, params: dict[str, Any] | None = None
) -> tuple[BaseException, str | None]:
    with pytest.raises(Exception) as excinfo:
        await _execute(engine, sql, params)
    return excinfo.value, _sqlstate(excinfo.value)


async def _expect_refusal(
    migration: Config,
    refusal_type: type[BaseException],
    *,
    entries: tuple[str, ...] = (),
) -> str:
    with pytest.raises(refusal_type) as excinfo:
        await _upgrade(migration, "head", entries=entries)
    return str(excinfo.value)


async def test_fresh_install_projects_every_registered_release_and_required_fk():
    async with _managed_database("base") as scratch:
        await _upgrade(scratch.migration, "head")
        assert await _version(scratch.engine) == (_SUBJECT_REVISION,)
        expected = projection.registered_release_rows()
        assert {row["package_key"] for row in expected} == {"theiss", "demo"}
        # Every tier installs the same repository projection; Demo's scope is
        # only runtime selection policy.
        assert package_available("demo", EnvironmentEnum.PRODUCTION) is False
        async with scratch.maker() as db:
            rows = (
                await db.execute(
                    text(
                        "SELECT id, package_key, schema_version, version, "
                        "processor_key, processor_version, release_digest, "
                        "definition FROM dashboard_template_releases"
                    )
                )
            ).all()
            by_key = {str(row[1]): row for row in rows}
            for expected_row in expected:
                row = by_key[expected_row["package_key"]]
                assert row[0] == expected_row["id"]
                assert row[2] == expected_row["schema_version"]
                assert row[3] == expected_row["version"]
                assert row[4] == expected_row["processor_key"]
                assert row[5] == expected_row["processor_version"]
                assert row[6] == expected_row["release_digest"]
                assert row[7] == expected_row["definition"]
                assert row[7]["manifest"]["append_policy"] == "date_only"
        assert await _scalar(scratch.engine, "SELECT count(*) FROM dashboards") == 0
        fingerprint = await _fingerprint(scratch.engine)
        assert "dashboard_template_releases:r" in fingerprint.relations
        assert any(
            column.startswith("dashboard_template_releases.release_digest:")
            for column in fingerprint.columns
        )
        assert "dashboards.template_release_id:uuid:NO:" in fingerprint.columns
        assert any(
            "fk_dashboards_template_release_id=FOREIGN KEY "
            "(template_release_id) REFERENCES dashboard_template_releases(id) "
            "ON DELETE RESTRICT" in constraint
            for constraint in fingerprint.constraints
        )
        assert any(
            "uq_dashboard_template_releases_digest=UNIQUE (release_digest)" in item
            for item in fingerprint.constraints
        )
        assert any(
            "uq_dashboard_template_releases_package_version=UNIQUE "
            "(package_key, version)" in item
            for item in fingerprint.constraints
        )
        assert any(
            "dashboards.idx_dashboards_template_release_id" in item
            for item in fingerprint.indexes
        )
        assert (
            "dashboard_template_releases.trg_dashboard_template_release_guard"
            in fingerprint.triggers
        )
        assert (
            "dashboard_template_releases.trg_dashboard_template_release_no_truncate"
            in fingerprint.triggers
        )
        assert "mkobi_dashboard_template_release_guard" in fingerprint.functions
        assert "mkobi_dashboard_template_release_no_truncate" in fingerprint.functions


async def test_empty_current_schema_upgrade_installs_projection_without_mutation():
    async with _managed_database(_PREVIOUS_HEAD) as scratch:
        await _execute(
            scratch.engine,
            "INSERT INTO filters (name, type, config) "
            "VALUES ('global_keep', 'multiselect', '{}'::jsonb)",
        )
        await _execute(
            scratch.engine,
            "INSERT INTO layouts (name, definition) "
            "VALUES ('shared_keep', '{}'::jsonb)",
        )
        await _upgrade(scratch.migration, "head")
        assert await _version(scratch.engine) == (_SUBJECT_REVISION,)
        assert await _scalar(scratch.engine, "SELECT count(*) FROM dashboards") == 0
        assert (
            await _scalar(
                scratch.engine,
                "SELECT count(*) FROM filters WHERE name = 'global_keep'",
            )
            == 1
        )
        assert (
            await _scalar(
                scratch.engine,
                "SELECT count(*) FROM layouts WHERE name = 'shared_keep'",
            )
            == 1
        )
        assert await _scalar(
            scratch.engine, "SELECT count(*) FROM dashboard_template_releases"
        ) == len(projection.registered_release_rows())


@pytest.mark.parametrize(
    ("name", "config"),
    [
        ("test_media_dash", {"graph_types": ["bar"]}),
        ("retained_disposable", {"graph_types": ["bar"], "filters": []}),
        (
            "already_managed",
            {
                "graph_types": ["bar"],
                "package_binding": {"package_key": "theiss", "version": "2.0.0"},
            },
        ),
    ],
)
async def test_attested_disposable_is_replaced_and_globals_survive(
    name: str, config: dict[str, Any], monkeypatch
):
    async with _managed_database(_PREVIOUS_HEAD) as scratch:
        dashboard_id = uuid4()
        ids = await _seed_disposable_with_children(
            scratch.engine, dashboard_id=dashboard_id, name=name, config=config
        )

        def absent(job_id, *, task_id, dashboard_id):
            return "absent"

        monkeypatch.setattr("mkobi.core.task_queue.legacy_delivery_status_sync", absent)
        await _upgrade(
            scratch.migration,
            "head",
            entries=(f"attested_dashboard_id={dashboard_id}",),
        )
        assert await _version(scratch.engine) == (_SUBJECT_REVISION,)
        assert await _scalar(scratch.engine, "SELECT count(*) FROM dashboards") == 0
        for table in (
            "graphs",
            "dashboard_access",
            "dashboard_filters",
            "processing_configs",
            "processing_logs",
        ):
            assert await _scalar(scratch.engine, f"SELECT count(*) FROM {table}") == 0
        assert (
            await _scalar(
                scratch.engine,
                "SELECT count(*) FROM filters WHERE id = :id",
                {"id": ids["filter"]},
            )
            == 1
        )
        assert (
            await _scalar(
                scratch.engine,
                "SELECT count(*) FROM layouts WHERE id = :id",
                {"id": ids["layout"]},
            )
            == 1
        )
        assert await _scalar(
            scratch.engine, "SELECT count(*) FROM dashboard_template_releases"
        ) == len(projection.registered_release_rows())


@pytest.mark.parametrize(
    ("entries", "fragment"),
    [
        ((), "no operator attestation"),
        (("attested_dashboard_id=not-a-uuid",), "not a valid UUID"),
        (("attested_dashboard_id=",), "attestation value is empty"),
        (("attested_dashboard_id",), "no UUID value"),
    ],
)
async def test_missing_or_malformed_attestation_refuses_before_mutation(
    entries: tuple[str, ...], fragment: str
):
    async with _managed_database(_PREVIOUS_HEAD) as scratch:
        dashboard_id = uuid4()
        await _seed_dashboard(
            scratch.engine,
            dashboard_id=dashboard_id,
            name="test_media_dash",
            config={"graph_types": ["bar"]},
        )
        before = await _fingerprint(scratch.engine)
        message = await _expect_refusal(
            scratch.migration,
            preflight.DisposableAttestationRequired,
            entries=entries,
        )
        assert str(dashboard_id) in message
        assert fragment in message
        assert "Unresolved identity finding" in message
        assert await _fingerprint(scratch.engine) == before
        assert await _version(scratch.engine) == (_PREVIOUS_HEAD,)


@pytest.mark.parametrize("case", ["foreign", "name_only", "duplicate"])
async def test_mismatched_or_duplicate_attestation_refuses_before_mutation(case):
    async with _managed_database(_PREVIOUS_HEAD) as scratch:
        dashboard_id = uuid4()
        await _seed_dashboard(
            scratch.engine,
            dashboard_id=dashboard_id,
            name="test_media_dash",
            config={"graph_types": ["bar"]},
        )
        before = await _fingerprint(scratch.engine)
        if case == "foreign":
            entries = (f"attested_dashboard_id={uuid4()}",)
            fragment = "does not match that exact UUID"
        elif case == "name_only":
            entries = (f"attested_dashboard_id={uuid4()}",)
            fragment = "Name, seed shape and previous mode never prove identity"
        else:
            entries = (
                f"attested_dashboard_id={dashboard_id}",
                f"attested_dashboard_id={uuid4()}",
            )
            fragment = "duplicate attestation arguments"
        message = await _expect_refusal(
            scratch.migration,
            preflight.DisposableAttestationRequired,
            entries=entries,
        )
        assert str(dashboard_id) in message
        assert fragment in message
        assert await _fingerprint(scratch.engine) == before


@pytest.mark.parametrize("with_attestation", [False, True])
async def test_unexpected_multiple_dashboards_refuse_before_mutation(
    with_attestation: bool,
):
    async with _managed_database(_PREVIOUS_HEAD) as scratch:
        first_id, second_id = uuid4(), uuid4()
        await _seed_dashboard(
            scratch.engine,
            dashboard_id=first_id,
            name="disposable_generic",
            config={"graph_types": ["bar"]},
        )
        await _seed_dashboard(
            scratch.engine,
            dashboard_id=second_id,
            name="unexpected_managed",
            config={
                "graph_types": ["bar"],
                "package_binding": {"package_key": "theiss"},
            },
        )
        before = await _fingerprint(scratch.engine)
        entries = (f"attested_dashboard_id={first_id}",) if with_attestation else ()
        message = await _expect_refusal(
            scratch.migration,
            preflight.UnexpectedDashboardInventory,
            entries=entries,
        )
        assert "holds 2 dashboards" in message
        assert str(first_id) in message and str(second_id) in message
        assert await _fingerprint(scratch.engine) == before
        assert await _version(scratch.engine) == (_PREVIOUS_HEAD,)


@pytest.mark.parametrize("status", ["started", "uploaded", "queued", "processing"])
async def test_nonterminal_processing_logs_refuse_before_mutation(status: str):
    async with _managed_database(_PREVIOUS_HEAD) as scratch:
        log_id = uuid4()
        await _seed_processing_log(scratch.engine, log_id=log_id, status=status)
        before = await _fingerprint(scratch.engine)
        message = await _expect_refusal(scratch.migration, preflight.PendingGenericWork)
        assert str(log_id) in message
        assert status in message
        assert "non-terminal" in message
        assert await _fingerprint(scratch.engine) == before


async def test_pending_jobs_refuse_even_with_attested_dashboard():
    async with _managed_database(_PREVIOUS_HEAD) as scratch:
        dashboard_id = uuid4()
        await _seed_dashboard(
            scratch.engine,
            dashboard_id=dashboard_id,
            name="test_media_dash",
            config={"graph_types": ["bar"]},
        )
        log_id = uuid4()
        await _seed_processing_log(
            scratch.engine,
            log_id=log_id,
            status="processing",
            dashboard_id=dashboard_id,
        )
        before = await _fingerprint(scratch.engine)
        message = await _expect_refusal(
            scratch.migration,
            preflight.PendingGenericWork,
            entries=(f"attested_dashboard_id={dashboard_id}",),
        )
        assert str(log_id) in message
        assert await _fingerprint(scratch.engine) == before


@pytest.mark.parametrize(
    ("status", "cleanup_status"),
    [
        ("admitting", "completed"),
        ("queued", "completed"),
        ("preparing", "completed"),
        ("awaiting_confirmation", "completed"),
        ("publishing", "completed"),
        ("completed", "pending"),
        ("failed", "running"),
        ("cancelled", "failed"),
    ],
)
async def test_nonterminal_batches_and_cleanup_refuse_before_mutation(
    status: str, cleanup_status: str
):
    async with _managed_database(_PREVIOUS_HEAD) as scratch:
        batch_id = uuid4()
        await _seed_batch(
            scratch.engine,
            batch_id=batch_id,
            status=status,
            cleanup_status=cleanup_status,
        )
        before = await _fingerprint(scratch.engine)
        message = await _expect_refusal(scratch.migration, preflight.PendingGenericWork)
        assert str(batch_id) in message
        assert status in message or cleanup_status in message
        assert await _fingerprint(scratch.engine) == before


@pytest.mark.parametrize(
    ("state", "blocked"),
    [
        ("pending", True),
        ("running", True),
        ("present", True),
        ("unavailable", True),
        ("absent", False),
        ("terminal", False),
    ],
)
async def test_legacy_queue_delivery_fence(state: str, blocked: bool, monkeypatch):
    async with _managed_database(_PREVIOUS_HEAD) as scratch:
        log_id = uuid4()
        await _seed_processing_log(scratch.engine, log_id=log_id, status="completed")
        calls: list[tuple[str, str, str]] = []

        def status(job_id, *, task_id, dashboard_id):
            calls.append((job_id, task_id, dashboard_id))
            return state

        monkeypatch.setattr("mkobi.core.task_queue.legacy_delivery_status_sync", status)
        if blocked:
            before = await _fingerprint(scratch.engine)
            message = await _expect_refusal(
                scratch.migration, preflight.PendingGenericWork
            )
            assert state in message
            assert str(log_id) in message
            assert await _fingerprint(scratch.engine) == before
        else:
            await _upgrade(scratch.migration, "head")
            assert await _version(scratch.engine) == (_SUBJECT_REVISION,)
        assert calls == [(f"legacy-upload-{log_id}", str(log_id), "")]


@pytest.mark.parametrize(
    ("state", "blocked"),
    [
        ("pending", True),
        ("running", True),
        ("present", True),
        ("unavailable", True),
        ("absent", False),
        ("terminal", False),
    ],
)
async def test_batch_queue_delivery_fence(state: str, blocked: bool, monkeypatch):
    async with _managed_database(_PREVIOUS_HEAD) as scratch:
        batch_id = uuid4()
        job_id = await _seed_batch(
            scratch.engine,
            batch_id=batch_id,
            status="completed",
            cleanup_status="completed",
        )
        calls: list[tuple[UUID, int, str]] = []

        def status(candidate_id, generation, candidate_job_id):
            calls.append((candidate_id, generation, candidate_job_id))
            return state

        monkeypatch.setattr("mkobi.core.task_queue.batch_delivery_status_sync", status)
        if blocked:
            before = await _fingerprint(scratch.engine)
            message = await _expect_refusal(
                scratch.migration, preflight.PendingGenericWork
            )
            assert state in message
            assert str(batch_id) in message
            assert await _fingerprint(scratch.engine) == before
        else:
            await _upgrade(scratch.migration, "head")
            assert await _version(scratch.engine) == (_SUBJECT_REVISION,)
        assert calls == [(batch_id, 1, job_id)]


async def test_default_delivery_probes_use_the_sealed_helpers(monkeypatch):
    legacy_calls: list[tuple[str, str, str]] = []
    batch_calls: list[tuple[UUID, int, str]] = []
    derived_calls: list[str] = []

    def legacy_job_id(task_id: str) -> str:
        derived_calls.append(task_id)
        return f"derived-{task_id}"

    def legacy_status(job_id: str, *, task_id: str, dashboard_id: str):
        legacy_calls.append((job_id, task_id, dashboard_id))
        return "absent"

    def batch_status(candidate_id: UUID, generation: int, job_id: str):
        batch_calls.append((candidate_id, generation, job_id))
        return "terminal"

    monkeypatch.setattr("mkobi.core.task_queue.legacy_job_id", legacy_job_id)
    monkeypatch.setattr(
        "mkobi.core.task_queue.legacy_delivery_status_sync", legacy_status
    )
    monkeypatch.setattr(
        "mkobi.core.task_queue.batch_delivery_status_sync", batch_status
    )
    probes = preflight.default_delivery_probes()
    log_id = uuid4()
    assert (
        probes.legacy(
            preflight.ProcessingLogCandidate(
                id=log_id, dashboard_id=None, status="completed"
            )
        )
        == "absent"
    )
    assert derived_calls == [str(log_id)]
    assert legacy_calls == [(f"derived-{log_id}", str(log_id), "")]
    dashboard_id = uuid4()
    assert (
        probes.legacy(
            preflight.ProcessingLogCandidate(
                id=uuid4(), dashboard_id=dashboard_id, status="completed"
            )
        )
        == "absent"
    )
    assert legacy_calls[-1][2] == str(dashboard_id)
    batch = preflight.IngestionBatchCandidate(
        id=uuid4(),
        dashboard_id=None,
        status="completed",
        cleanup_status="completed",
        generation=2,
        job_id="persisted-job",
    )
    assert probes.batch(batch) == "terminal"
    assert batch_calls == [(batch.id, 2, "persisted-job")]


async def test_direct_sql_dashboard_reference_guards():
    async with _managed_database("base") as scratch:
        await _upgrade(scratch.migration, "head")
        release_id = await _scalar(
            scratch.engine,
            "SELECT id FROM dashboard_template_releases WHERE package_key = 'theiss'",
        )
        assert release_id is not None
        missing_error, missing_state = await _expect_sql_error(
            scratch.engine, "INSERT INTO dashboards (name) VALUES ('missing')"
        )
        assert missing_state == "23502"
        assert "template_release_id" in str(missing_error)
        null_error, null_state = await _expect_sql_error(
            scratch.engine,
            "INSERT INTO dashboards (name, template_release_id) "
            "VALUES ('null_release', NULL)",
        )
        assert null_state == "23502"
        assert "template_release_id" in str(null_error)
        unknown_error, unknown_state = await _expect_sql_error(
            scratch.engine,
            "INSERT INTO dashboards (name, template_release_id) "
            "VALUES ('unknown_release', :rid)",
            {"rid": uuid4()},
        )
        assert unknown_state == "23503"
        assert (
            "unknown_release" in str(unknown_error)
            or "foreign key" in str(unknown_error).lower()
        )
        await _execute(
            scratch.engine,
            "INSERT INTO dashboards (name, template_release_id) "
            "VALUES ('valid_release', :rid)",
            {"rid": release_id},
        )
        assert await _scalar(scratch.engine, "SELECT count(*) FROM dashboards") == 1
        update_error, update_state = await _expect_sql_error(
            scratch.engine,
            "UPDATE dashboards SET template_release_id = :rid "
            "WHERE name = 'valid_release'",
            {"rid": uuid4()},
        )
        assert update_state == "23503"
        assert (
            "valid_release" in str(update_error)
            or "foreign key" in str(update_error).lower()
        )


async def test_release_rows_are_immutable_and_admitted_only_by_migration_authority():
    async with _managed_database("base") as scratch:
        await _upgrade(scratch.migration, "head")
        release_id = await _scalar(
            scratch.engine,
            "SELECT id FROM dashboard_template_releases WHERE package_key = 'theiss'",
        )
        assert release_id is not None
        direct_truncate_error, direct_truncate_state = await _expect_sql_error(
            scratch.engine, "TRUNCATE dashboard_template_releases"
        )
        assert direct_truncate_state == "0A000"
        assert "dashboard_template_releases" in str(direct_truncate_error)
        truncate_error, truncate_state = await _expect_sql_error(
            scratch.engine, "TRUNCATE dashboard_template_releases CASCADE"
        )
        assert truncate_state == "42501"
        assert "immutable" in str(truncate_error)
        await _execute(
            scratch.engine,
            "INSERT INTO dashboards (name, template_release_id) "
            "VALUES ('references_release', :rid)",
            {"rid": release_id},
        )
        for statement, params in (
            (
                "UPDATE dashboard_template_releases SET version = '9.9.9' "
                "WHERE id = :rid",
                {"rid": release_id},
            ),
            (
                "UPDATE dashboard_template_releases SET definition = '{}'::jsonb "
                "WHERE id = :rid",
                {"rid": release_id},
            ),
            (
                "UPDATE dashboard_template_releases SET release_digest = "
                "repeat('a', 64) WHERE id = :rid",
                {"rid": release_id},
            ),
            (
                "DELETE FROM dashboard_template_releases WHERE id = :rid",
                {"rid": release_id},
            ),
        ):
            error, state = await _expect_sql_error(scratch.engine, statement, params)
            assert state == "42501", (statement, error)
            assert "immutable" in str(error)
        referenced_truncate_error, referenced_truncate_state = await _expect_sql_error(
            scratch.engine, "TRUNCATE dashboard_template_releases CASCADE"
        )
        assert referenced_truncate_state == "42501"
        assert "immutable" in str(referenced_truncate_error)
        assert await _scalar(
            scratch.engine,
            "SELECT count(*) FROM dashboard_template_releases",
        ) == len(projection.registered_release_rows())
        assert await _scalar(scratch.engine, "SELECT count(*) FROM dashboards") == 1

        new_id = uuid4()
        insert_sql = (
            "INSERT INTO dashboard_template_releases ("
            "id, package_key, schema_version, version, processor_key, "
            "processor_version, release_digest, definition"
            ") VALUES ("
            ":id, 'probe', 1, '1.0.0', 'probe_v1', 1, :digest, '{}'::jsonb)"
        )
        params = {"id": new_id, "digest": "b" * 64}
        error, state = await _expect_sql_error(scratch.engine, insert_sql, params)
        assert state == "42501"
        assert "admitted only by the versioned migration authority" in str(error)

        async with scratch.engine.begin() as connection:
            await connection.execute(
                text(
                    "SELECT set_config('mkobi.template_release_authority', "
                    "'migration', true)"
                )
            )
            await connection.execute(text(insert_sql), params)
            await connection.execute(
                text("SELECT set_config('mkobi.template_release_authority', '', true)")
            )
        assert (
            await _scalar(
                scratch.engine,
                "SELECT count(*) FROM dashboard_template_releases WHERE id = :id",
                {"id": new_id},
            )
            == 1
        )
        async with scratch.engine.connect() as connection:
            setting = await connection.scalar(
                text("SELECT current_setting('mkobi.template_release_authority', true)")
            )
        assert setting in (None, "")


async def test_repository_requires_release_and_rejects_generic_release_edit():
    from mkobi.db.repositories.dashboard_repo import DashboardRepository
    from mkobi.db.repositories.dashboard_template_release_repo import (
        DashboardTemplateReleaseRepository,
    )
    from mkobi.models.enums import ErrorCode
    from tests.template_release_support import DEMO_RELEASE_ID, THEISS_RELEASE_ID

    async with _managed_database("base") as scratch:
        await _upgrade(scratch.migration, "head")
        repo = DashboardRepository()
        async with scratch.maker() as db:
            with pytest.raises(AppException) as refusal:
                await repo.create(db, name="no_release")
            assert refusal.value.code == ErrorCode.VALIDATION_ERROR
            await db.rollback()
            dashboard = await repo.create(
                db,
                name="release_backed",
                template_release_id=THEISS_RELEASE_ID,
            )
            assert dashboard is not None
            await db.flush()
            with pytest.raises(AppException) as refusal:
                await repo.update(dashboard.id, db, template_release_id=DEMO_RELEASE_ID)
            assert refusal.value.code == ErrorCode.VALIDATION_ERROR
            await db.rollback()
            dashboard = await repo.create(
                db,
                name="release_backed_update",
                template_release_id=THEISS_RELEASE_ID,
            )
            assert dashboard is not None
            await db.flush()
            assert await repo.update_template_release(dashboard.id, DEMO_RELEASE_ID, db)
            await db.commit()
        async with scratch.maker() as db:
            stored = await db.scalar(
                text(
                    "SELECT template_release_id FROM dashboards "
                    "WHERE name = 'release_backed_update'"
                )
            )
            assert stored == DEMO_RELEASE_ID
        for method in ("create", "update", "delete"):
            assert not hasattr(DashboardTemplateReleaseRepository, method)


async def test_downgrade_refuses_with_dashboard_and_restores_empty_parent():
    async with _managed_database(_PREVIOUS_HEAD) as scratch:
        parent = await _fingerprint(scratch.engine)
        await _upgrade(scratch.migration, "head")
        assert await _version(scratch.engine) == (_SUBJECT_REVISION,)
        await _downgrade(scratch.migration, _PREVIOUS_HEAD)
        assert await _version(scratch.engine) == (_PREVIOUS_HEAD,)
        assert await _fingerprint(scratch.engine) == parent

    async with _managed_database(_PREVIOUS_HEAD) as scratch:
        await _upgrade(scratch.migration, "head")
        release_id = await _scalar(
            scratch.engine,
            "SELECT id FROM dashboard_template_releases WHERE package_key = 'theiss'",
        )
        assert release_id is not None
        await _execute(
            scratch.engine,
            "INSERT INTO dashboards (name, template_release_id) "
            "VALUES ('retained', :rid)",
            {"rid": release_id},
        )
        before = await _fingerprint(scratch.engine)
        with pytest.raises(preflight.IncompatibleDowngradeRefused) as refusal:
            await _downgrade(scratch.migration, _PREVIOUS_HEAD)
        message = str(refusal.value)
        assert "Refusing to downgrade 000000000014 to 000000000013" in message
        assert "1 row" in message
        assert await _fingerprint(scratch.engine) == before


async def test_offline_sql_renders_without_preflight_or_broker():
    unreachable = "postgresql+asyncpg://invalid:invalid@127.0.0.1:1/invalid"
    upgrade_config = Config("alembic.ini")
    upgrade_config.set_main_option("sqlalchemy.url", unreachable)
    output = StringIO()
    with redirect_stdout(output):
        await asyncio.to_thread(
            command.upgrade,
            upgrade_config,
            f"{_PREVIOUS_HEAD}:{_SUBJECT_REVISION}",
            sql=True,
        )
    rendered = output.getvalue()
    assert "CREATE TABLE dashboard_template_releases" in rendered
    assert "INSERT INTO dashboard_template_releases" in rendered
    assert "fk_dashboards_template_release_id" in rendered
    assert "attested_dashboard_id" not in rendered

    downgrade_config = Config("alembic.ini")
    downgrade_config.set_main_option("sqlalchemy.url", unreachable)
    down_output = StringIO()
    with redirect_stdout(down_output):
        await asyncio.to_thread(
            command.downgrade,
            downgrade_config,
            f"{_SUBJECT_REVISION}:{_PREVIOUS_HEAD}",
            sql=True,
        )
    down_rendered = down_output.getvalue()
    assert "DROP TABLE IF EXISTS dashboard_template_releases" in down_rendered


def test_migration_source_opens_with_offline_guards():
    tree = ast.parse(
        _REVISION_FILE.read_text(encoding="utf-8"), filename=str(_REVISION_FILE)
    )
    for function_name in ("upgrade", "downgrade"):
        function = next(
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef) and node.name == function_name
        )
        statements = [
            statement
            for statement in function.body
            if not (
                isinstance(statement, ast.Expr)
                and isinstance(statement.value, ast.Constant)
                and isinstance(statement.value.value, str)
            )
        ]
        guard = statements[0]
        assert isinstance(guard, ast.If), (
            f"{function_name} must open with the offline guard"
        )
        assert "is_offline_mode" in ast.unparse(guard.test)
        assert any(isinstance(statement, ast.Return) for statement in guard.body)
        guarded = "\n".join(ast.unparse(statement) for statement in guard.body)
        assert "get_bind" not in guarded and "LOCK" not in guarded
        remainder = "\n".join(ast.unparse(statement) for statement in statements[1:])
        assert "is_offline_mode" not in remainder
        if function_name == "upgrade":
            assert "run_cutover_preflight" in remainder
        else:
            assert "IncompatibleDowngradeRefused" in remainder
            assert "LOCK TABLE dashboards" in remainder
