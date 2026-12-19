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
    starter as starter_module,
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
_RELEASE_GRANTS_ARTEFACT = (
    Path(__file__).resolve().parents[2]
    / "docker"
    / "init-scripts"
    / "shared"
    / "app-role-grants.sql"
)
_RELEASE_FIXTURE = (
    Path(__file__).resolve().parent / "release_projection_v14_fixture.json"
)
_PREVIOUS_HEAD = "000000000013"
_SUBJECT_REVISION = "000000000014"
_HEAD_REVISION = "000000000015"
_CATALOG = "public.dashboard_template_releases"
_CATALOG_PRIVILEGES = ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE")
_PROTECTED_PRIVILEGES = ("INSERT", "UPDATE", "DELETE", "TRUNCATE")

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
    admin_maker: async_sessionmaker[AsyncSession]
    admin_engine: AsyncEngine
    admin_url: str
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


def _release_fixture_rows() -> list[dict[str, Any]]:
    """Return the independent revision-000014 release projection fixture."""
    return json.loads(_RELEASE_FIXTURE.read_text(encoding="utf-8"))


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
    admin_engine = create_async_engine(admin_url)
    admin_maker = async_sessionmaker(admin_engine, expire_on_commit=False)
    # The migration/release principal is the role that runs Alembic (the
    # configured admin principal in deployment), not the runtime application
    # role. Migrations therefore keep relation ownership and admission authority.
    migration = Config("alembic.ini")
    migration.set_main_option("sqlalchemy.url", admin_url)
    try:
        yield ScratchDatabase(
            maker=maker,
            engine=engine,
            admin_maker=admin_maker,
            admin_engine=admin_engine,
            admin_url=admin_url,
            migration=migration,
        )
    finally:
        await admin_engine.dispose()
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


def _runtime_role() -> str:
    """Return the configured application runtime role."""
    return get_config().database.user


async def _release_rows_snapshot(engine: AsyncEngine) -> tuple[str, ...]:
    async with engine.connect() as connection:
        result = await connection.execute(
            text(
                "SELECT to_jsonb(t)::text FROM dashboard_template_releases t "
                "ORDER BY package_key, version"
            )
        )
        return tuple(str(value) for (value,) in result.all())


def _quote_role(role: str) -> str:
    """Quote a role identifier for the live test SQL."""
    return '"' + role.replace('"', '""') + '"'


async def _catalog_privileges(engine: AsyncEngine) -> dict[str, bool]:
    """Read the current user's real privileges on the release catalog."""
    columns = ", ".join(
        f"has_table_privilege(current_user, '{_CATALOG}', '{privilege}')"
        for privilege in _CATALOG_PRIVILEGES
    )
    async with engine.connect() as connection:
        row = (await connection.execute(text(f"SELECT {columns}"))).one()
    return dict(zip(_CATALOG_PRIVILEGES, (bool(value) for value in row), strict=True))


async def _artefact_release_block(runtime_role: str) -> str:
    """Return the canonical artefact's guarded release-catalog grant block."""
    source = _RELEASE_GRANTS_ARTEFACT.read_text(encoding="utf-8")
    start = source.index("DO $release_catalog$")
    end = source.index("$release_catalog$;", start) + len("$release_catalog$;")
    return source[start:end].replace("mkobi_app", _quote_role(runtime_role))


async def _apply_artefact_release_block(engine: AsyncEngine, runtime_role: str) -> None:
    """Execute the canonical artefact's guarded release-catalog block."""
    block = await _artefact_release_block(runtime_role)
    async with engine.begin() as connection:
        await connection.execute(text(block))


async def _reconcile_release_grants(scratch: ScratchDatabase) -> None:
    """Run the starter's deployment reconciliation entry point."""
    reconcile = getattr(starter_module, "reconcile_template_release_privileges", None)
    assert reconcile is not None, "starter reconciliation entry point is missing"
    await reconcile(scratch.admin_url, _runtime_role())


async def _guc_insert_error(
    engine: AsyncEngine, insert_sql: str, params: dict[str, Any]
) -> tuple[BaseException, str | None]:
    """Attempt the old session-GUC bypass and report its refusal."""
    with pytest.raises(Exception) as excinfo:
        async with engine.begin() as connection:
            await connection.execute(
                text(
                    "SELECT set_config('mkobi.template_release_authority', "
                    "'migration', true)"
                )
            )
            await connection.execute(text(insert_sql), params)
    return excinfo.value, _sqlstate(excinfo.value)


async def _application_writes_work_outside_catalog(engine: AsyncEngine) -> None:
    """Prove the runtime role keeps ordinary DML on non-catalog tables."""
    layout_id = uuid4()
    await _execute(
        engine,
        "INSERT INTO layouts (id, name, definition) "
        "VALUES (:id, 'list499_layout', '{}'::jsonb)",
        {"id": layout_id},
    )
    await _execute(
        engine,
        "UPDATE layouts SET name = 'list499_updated' WHERE id = :id",
        {"id": layout_id},
    )
    assert (
        await _scalar(
            engine,
            "SELECT name FROM layouts WHERE id = :id",
            {"id": layout_id},
        )
        == "list499_updated"
    )
    await _execute(engine, "DELETE FROM layouts WHERE id = :id", {"id": layout_id})
    assert (
        await _scalar(
            engine,
            "SELECT count(*) FROM layouts WHERE id = :id",
            {"id": layout_id},
        )
        == 0
    )


async def _assert_runtime_catalog_denied(scratch: ScratchDatabase) -> None:
    """Assert the runtime role has SELECT only and every write is denied."""
    runtime_role = _runtime_role()
    privileges = await _catalog_privileges(scratch.engine)
    assert privileges == {
        "SELECT": True,
        "INSERT": False,
        "UPDATE": False,
        "DELETE": False,
        "TRUNCATE": False,
    }, privileges
    async with scratch.engine.connect() as connection:
        row = (
            await connection.execute(
                text(
                    "SELECT id, version FROM dashboard_template_releases "
                    "WHERE package_key = 'theiss'"
                )
            )
        ).one()
    release_id, version = row[0], row[1]
    before_count = await _scalar(
        scratch.engine, "SELECT count(*) FROM dashboard_template_releases"
    )
    probe_id = uuid4()
    insert_sql = (
        "INSERT INTO dashboard_template_releases ("
        "id, package_key, schema_version, version, processor_key, "
        "processor_version, release_digest, definition"
        ") VALUES ("
        ":id, 'probe499', 1, '1.0.0', 'probe499_v1', 1, :digest, '{}'::jsonb)"
    )
    insert_params = {"id": probe_id, "digest": uuid4().hex.ljust(64, "0")}
    for statement, params in (
        (insert_sql, insert_params),
        (
            "UPDATE dashboard_template_releases SET version = '9.9.9' WHERE id = :id",
            {"id": release_id},
        ),
        ("DELETE FROM dashboard_template_releases WHERE id = :id", {"id": release_id}),
        ("TRUNCATE dashboard_template_releases", {}),
    ):
        error, state = await _expect_sql_error(scratch.engine, statement, params)
        assert state == "42501", (statement, state, error)
        assert "permission denied" in str(error).lower(), (statement, error)
    guc_error, guc_state = await _guc_insert_error(
        scratch.engine, insert_sql, insert_params
    )
    assert guc_state == "42501", guc_error
    assert "permission denied" in str(guc_error).lower(), guc_error
    assert (
        await _scalar(
            scratch.engine, "SELECT count(*) FROM dashboard_template_releases"
        )
        == before_count
    )
    assert (
        await _scalar(
            scratch.engine,
            "SELECT version FROM dashboard_template_releases WHERE id = :id",
            {"id": release_id},
        )
        == version
    )
    assert runtime_role
    await _application_writes_work_outside_catalog(scratch.engine)


async def _assert_owner_guard_and_immutability(scratch: ScratchDatabase) -> None:
    """Prove migration-principal admission and the existing immutability rules."""
    runtime_role = _runtime_role()
    owner = await _scalar(
        scratch.admin_engine,
        "SELECT relowner::regrole::text FROM pg_class "
        "WHERE oid = 'public.dashboard_template_releases'::regclass",
    )
    admin_user = await _scalar(scratch.admin_engine, "SELECT current_user")
    assert owner == admin_user
    assert owner != runtime_role
    is_member = await _scalar(
        scratch.admin_engine,
        "SELECT pg_has_role(:role, "
        "(SELECT relowner FROM pg_class "
        "WHERE oid = 'public.dashboard_template_releases'::regclass), 'MEMBER')",
        {"role": runtime_role},
    )
    assert is_member is False
    function_body = await _scalar(
        scratch.admin_engine,
        "SELECT pg_get_functiondef("
        "'mkobi_dashboard_template_release_guard()'::regprocedure)",
    )
    assert "pg_has_role" in function_body
    assert "template_release_authority" not in function_body
    assert "current_setting" not in function_body.lower()

    release_id = await _scalar(
        scratch.engine,
        "SELECT id FROM dashboard_template_releases WHERE package_key = 'theiss'",
    )
    assert release_id is not None
    probe_id = uuid4()
    insert_sql = (
        "INSERT INTO dashboard_template_releases ("
        "id, package_key, schema_version, version, processor_key, "
        "processor_version, release_digest, definition"
        ") VALUES ("
        ":id, 'owner_probe499', 1, '1.0.0', 'owner_probe499_v1', 1, "
        ":digest, '{}'::jsonb)"
    )
    params = {"id": probe_id, "digest": uuid4().hex.ljust(64, "0")}
    await _execute(scratch.admin_engine, insert_sql, params)
    assert (
        await _scalar(
            scratch.engine,
            "SELECT count(*) FROM dashboard_template_releases WHERE id = :id",
            {"id": probe_id},
        )
        == 1
    )
    for statement, statement_params in (
        (
            "UPDATE dashboard_template_releases SET version = '9.9.9' WHERE id = :id",
            {"id": release_id},
        ),
        (
            "DELETE FROM dashboard_template_releases WHERE id = :id",
            {"id": release_id},
        ),
        (
            "UPDATE dashboard_template_releases SET version = '9.9.9' WHERE id = :id",
            {"id": probe_id},
        ),
        (
            "DELETE FROM dashboard_template_releases WHERE id = :id",
            {"id": probe_id},
        ),
    ):
        error, state = await _expect_sql_error(
            scratch.admin_engine, statement, statement_params
        )
        assert state == "42501", (statement, state, error)
        assert "immutable" in str(error)
    direct_truncate_error, direct_truncate_state = await _expect_sql_error(
        scratch.admin_engine, "TRUNCATE dashboard_template_releases"
    )
    assert direct_truncate_state == "0A000", direct_truncate_error
    truncate_error, truncate_state = await _expect_sql_error(
        scratch.admin_engine, "TRUNCATE dashboard_template_releases CASCADE"
    )
    assert truncate_state == "42501", truncate_error
    assert "immutable" in str(truncate_error)

    # Even when the runtime role temporarily receives DML, the owner-based guard
    # still refuses its self-asserted session-GUC admission.
    quoted_runtime = _quote_role(runtime_role)
    async with scratch.admin_engine.begin() as connection:
        await connection.execute(
            text(
                f"GRANT INSERT, UPDATE, DELETE, TRUNCATE ON TABLE {_CATALOG} "
                f"TO {quoted_runtime}"
            )
        )
    guc_params = {"id": uuid4(), "digest": uuid4().hex.ljust(64, "0")}
    guc_error, guc_state = await _guc_insert_error(
        scratch.engine, insert_sql, guc_params
    )
    assert guc_state == "42501", guc_error
    assert "admitted only by the versioned migration authority" in str(guc_error)
    assert (
        await _scalar(
            scratch.engine,
            "SELECT count(*) FROM dashboard_template_releases WHERE id = :id",
            {"id": guc_params["id"]},
        )
        == 0
    )
    # Re-reconcile to restore the read-only catalog after the probe grant.
    await _reconcile_release_grants(scratch)
    assert await _catalog_privileges(scratch.engine) == {
        "SELECT": True,
        "INSERT": False,
        "UPDATE": False,
        "DELETE": False,
        "TRUNCATE": False,
    }


async def test_fresh_install_projects_every_registered_release_and_required_fk():
    async with _managed_database("base") as scratch:
        await _upgrade(scratch.migration, "head")
        assert await _version(scratch.engine) == (_HEAD_REVISION,)
        expected = _release_fixture_rows()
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
                assert str(row[0]) == expected_row["id"]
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
        assert await _version(scratch.engine) == (_HEAD_REVISION,)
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
        ) == len(_release_fixture_rows())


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
        assert await _version(scratch.engine) == (_HEAD_REVISION,)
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
        ) == len(_release_fixture_rows())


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
            assert await _version(scratch.engine) == (_HEAD_REVISION,)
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
            assert await _version(scratch.engine) == (_HEAD_REVISION,)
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
        assert await _version(scratch.engine) == (_HEAD_REVISION,)
        await _reconcile_release_grants(scratch)
        await _assert_runtime_catalog_denied(scratch)
        await _assert_owner_guard_and_immutability(scratch)


async def test_fresh_install_reconciles_runtime_role_read_only_release_catalog():
    async with _managed_database("head") as scratch:
        assert await _version(scratch.engine) == (_HEAD_REVISION,)
        await _assert_runtime_catalog_denied(scratch)
        await _assert_owner_guard_and_immutability(scratch)
        await _apply_artefact_release_block(scratch.admin_engine, _runtime_role())
        await _apply_artefact_release_block(scratch.admin_engine, _runtime_role())
        await _assert_runtime_catalog_denied(scratch)


async def test_upgrade_from_pre_release_revision_gains_read_only_catalog_grants():
    async with _managed_database(_PREVIOUS_HEAD) as scratch:
        runtime_role = _runtime_role()
        # The artefact is safely a no-op before revision 000000000014 creates
        # the catalog table.
        await _apply_artefact_release_block(scratch.admin_engine, runtime_role)
        await _upgrade(scratch.migration, "head")
        assert await _version(scratch.engine) == (_HEAD_REVISION,)
        # The restricted grants arrive through reconciliation after migration;
        # re-applying them is idempotent and preserves SELECT.
        await _reconcile_release_grants(scratch)
        await _reconcile_release_grants(scratch)
        await _apply_artefact_release_block(scratch.admin_engine, runtime_role)
        await _assert_runtime_catalog_denied(scratch)
        await _assert_owner_guard_and_immutability(scratch)


async def test_existing_release_revision_database_gains_owner_guard_and_grants():
    async with _managed_database(_SUBJECT_REVISION) as scratch:
        runtime_role = _runtime_role()
        assert await _version(scratch.engine) == (_SUBJECT_REVISION,)
        # Reproduce an already-installed database carrying the previous
        # session-GUC guard and broad runtime DML grants.
        legacy_guard_sql = """
        CREATE OR REPLACE FUNCTION mkobi_dashboard_template_release_guard()
        RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'INSERT' THEN
                IF coalesce(
                    current_setting('mkobi.template_release_authority', true), ''
                ) <> 'migration' THEN
                    RAISE EXCEPTION
                        'dashboard_template_releases rows are admitted only by the versioned migration authority'
                        USING ERRCODE = '42501';
                END IF;
                RETURN NEW;
            END IF;
            RAISE EXCEPTION 'dashboard_template_releases rows are immutable'
                USING ERRCODE = '42501';
        END;
        $$
        """
        quoted_runtime = _quote_role(runtime_role)
        async with scratch.admin_engine.begin() as connection:
            await connection.execute(text(legacy_guard_sql))
            await connection.execute(
                text(
                    f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE {_CATALOG} "
                    f"TO {quoted_runtime}"
                )
            )
        assert (await _catalog_privileges(scratch.engine))["INSERT"] is True

        await _upgrade(scratch.migration, "head")
        assert await _version(scratch.engine) == (_HEAD_REVISION,)
        await _reconcile_release_grants(scratch)
        await _reconcile_release_grants(scratch)
        await _apply_artefact_release_block(scratch.admin_engine, runtime_role)
        await _assert_runtime_catalog_denied(scratch)
        await _assert_owner_guard_and_immutability(scratch)


async def test_revision_000014_projects_frozen_rows_online_and_offline(monkeypatch):
    fixture = _release_fixture_rows()
    calls: list[str] = []

    def varied_registered_rows():
        calls.append("registered_release_rows")
        altered = json.loads(json.dumps(fixture))
        altered[-1]["version"] = "9.9.9"
        return altered

    def forbidden_live_resolver(*args, **kwargs):
        calls.append("load_package_release")
        raise AssertionError("the revision must not consult the live registry")

    async with _managed_database(_PREVIOUS_HEAD) as scratch:
        monkeypatch.setattr(
            projection, "registered_release_rows", varied_registered_rows
        )
        monkeypatch.setattr(
            "mkobi.dashboard_packages.registry.trusted_packages",
            lambda: ("theiss", "demo", "extra"),
        )
        monkeypatch.setattr(
            "mkobi.dashboard_packages.registry.load_package_release",
            forbidden_live_resolver,
        )
        monkeypatch.setattr(
            "mkobi.db.template_release_projection.load_package_release",
            forbidden_live_resolver,
        )
        await _upgrade(scratch.migration, _SUBJECT_REVISION)
        assert await _version(scratch.engine) == (_SUBJECT_REVISION,)
        assert calls == []
        async with scratch.admin_engine.connect() as connection:
            rows = (
                await connection.execute(
                    text(
                        "SELECT id, package_key, schema_version, version, "
                        "processor_key, processor_version, release_digest, definition "
                        "FROM dashboard_template_releases ORDER BY package_key"
                    )
                )
            ).all()
        assert len(rows) == len(fixture)
        by_key = {str(row[1]): row for row in rows}
        for expected in fixture:
            row = by_key[expected["package_key"]]
            assert str(row[0]) == expected["id"]
            assert row[2] == expected["schema_version"]
            assert row[3] == expected["version"]
            assert row[4] == expected["processor_key"]
            assert row[5] == expected["processor_version"]
            assert row[6] == expected["release_digest"]
            assert row[7] == expected["definition"]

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
        assert calls == []
        assert "template_release_authority" not in rendered
        assert "set_config" not in rendered
        for expected in fixture:
            assert f"'{expected['id']}'::uuid" in rendered
            assert f"'{expected['release_digest']}'" in rendered
            canonical = json.dumps(
                expected["definition"],
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=False,
            )
            escaped = canonical.replace("'", "''")
            assert escaped in rendered


async def test_revision_000014_preserves_exact_rows_and_refuses_conflicts():
    module = _migration_module()
    frozen = getattr(module, "FROZEN_RELEASE_ROWS", None)
    assert frozen is not None
    fixture = _release_fixture_rows()
    async with _managed_database(_PREVIOUS_HEAD) as scratch:
        await _upgrade(scratch.migration, _SUBJECT_REVISION)
        before = await _release_rows_snapshot(scratch.admin_engine)
        assert len(before) == len(fixture)

        async with scratch.admin_engine.begin() as connection:
            await connection.run_sync(
                lambda sync_connection: module._install_releases(
                    sync_connection, frozen
                )
            )
        assert await _release_rows_snapshot(scratch.admin_engine) == before

        identity_conflict = json.loads(json.dumps(fixture[-1]))
        identity_conflict["id"] = uuid4()
        identity_conflict["release_digest"] = "f" * 64
        content_conflict = json.loads(json.dumps(fixture[0]))
        content_conflict["id"] = UUID(content_conflict["id"])
        content_conflict["definition"]["tampered"] = True
        for conflict in (identity_conflict, content_conflict):
            with pytest.raises(preflight.IncompatibleReleaseProjection):
                async with scratch.admin_engine.begin() as connection:
                    await connection.run_sync(
                        lambda sync_connection, row=conflict: module._install_releases(
                            sync_connection, [row]
                        )
                    )
            assert await _release_rows_snapshot(scratch.admin_engine) == before


def test_revision_000014_pins_rows_without_live_registry_dependency():
    source = _REVISION_FILE.read_text(encoding="utf-8")
    assert "FROZEN_RELEASE_ROWS" in source
    assert "registered_release_rows" not in source
    assert "load_package_release" not in source
    assert "trusted_packages" not in source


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
        assert await _version(scratch.engine) == (_HEAD_REVISION,)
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
    assert "template_release_authority" not in rendered
    assert "set_config" not in rendered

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
