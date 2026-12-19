"""Rehearse revision ``000000000008`` (canonical account identities).

The revision is a data-only rewrite of ``users.email`` and
``registration_requests.email`` with a read-only preflight. These tests
rehearse it without ever touching the shared test schema:

* every database fixture runs in a **uniquely named, disposable database**
  provisioned through the repository's documented test-database recreation
  path (the starter creates it, grants the application role and migrates it to
  ``000000000007``), and drops it in a ``finally``;
* the collision and invalid-address fixtures therefore exist only inside that
  throwaway database; nothing mixed-case or colliding is left behind;
* where no database is needed, the revision's pure planner functions are
  exercised directly (the module is loaded from its file, not through Alembic).

The one test that reads the shared schema is the final smoke check: after the
suite's normal upgrade-to-head, every stored address in both identity tables
must already be canonical.
"""

from __future__ import annotations

import asyncio
import importlib.util
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from alembic.config import Config
from sqlalchemy import select, text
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
from mkobi.core.security import hash_password
from mkobi.db.models.registration_request import RegistrationRequest
from mkobi.db.models.user import User
from mkobi.db.repositories.registration_request_repo import (
    RegistrationRequestRepository,
)
from mkobi.db.repositories.user_repo import UserRepository
from mkobi.db.starter import DatabaseStarter, DatabaseStarterConfig
from mkobi.models.enums import (
    DashboardPermission,
    EnvironmentEnum,
    RegistrationStatus,
    UserRole,
)
from mkobi.services.auth_service import AuthService

_PREVIOUS_HEAD = "000000000007"
_SUBJECT_REVISION = "000000000008"
_VERSION_FILE = (
    Path(__file__).resolve().parents[1]
    / "alembic"
    / "versions"
    / "000000000008_canonicalize_account_email.py"
)

_USERS = "users"
_REQUESTS = "registration_requests"
_EMAIL_COLUMN = "email"

_INSERT_USER = text(
    "INSERT INTO users (id, email, password_hash, role, is_active) "
    "VALUES (:id, :email, :password_hash, CAST(:role AS user_role), :is_active)"
)
_INSERT_REQUEST = text(
    "INSERT INTO registration_requests "
    "(id, email, status, requested_by_ip, reviewed_by, reviewed_at) "
    "VALUES (:id, :email, CAST(:status AS registration_status), NULL, "
    ":reviewed_by, NULL)"
)
_INSERT_DASHBOARD = text(
    "INSERT INTO dashboards (id, name, description, config, created_by) "
    "VALUES (:id, :name, NULL, '{}'::jsonb, :created_by)"
)
_INSERT_ACCESS = text(
    "INSERT INTO dashboard_access (user_id, dashboard_id, permission) "
    "VALUES (:user_id, :dashboard_id, CAST(:permission AS dashboard_permission_level))"
)
_SNAPSHOT = text(
    "SELECT 'user:' || id || ':' || email || ':' || password_hash || ':' "
    "|| role::text || ':' || is_active::text FROM users "
    "UNION ALL "
    "SELECT 'request:' || id || ':' || email || ':' || status::text || ':' "
    "|| coalesce(reviewed_by::text, '') FROM registration_requests "
    "ORDER BY 1"
)


@dataclass(frozen=True)
class ScratchDatabase:
    """A disposable database and the Alembic configuration targeting it."""

    maker: async_sessionmaker[AsyncSession]
    engine: AsyncEngine
    migration: Config


def _migration_module() -> Any:
    """Load the revision as a module without running it through Alembic."""
    spec = importlib.util.spec_from_file_location(
        "canonical_email_revision", _VERSION_FILE
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@asynccontextmanager
async def _managed_database(start_revision: str) -> AsyncIterator[ScratchDatabase]:
    """Provision a uniquely named database at ``start_revision``.

    The starter's recreation path drops/creates the scratch database, grants
    the application role and migrates it. The database is dropped in the
    ``finally`` so no fixture survives the test.
    """
    config = get_config()
    name = "bidb_test_identity" + uuid4().hex[:8]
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


async def _snapshot(engine: AsyncEngine) -> list[str]:
    """Every durable identity value an attempted rewrite could have changed."""
    async with engine.connect() as connection:
        rows = (await connection.execute(_SNAPSHOT)).all()
    return [str(row[0]) for row in rows]


async def _insert_user(
    engine: AsyncEngine,
    email: str,
    *,
    role: str = "viewer",
    password_hash: str = "fixed-test-hash",
) -> UUID:
    row_id = uuid4()
    async with engine.begin() as connection:
        await connection.execute(
            _INSERT_USER,
            {
                "id": row_id,
                "email": email,
                "password_hash": password_hash,
                "role": role,
                "is_active": True,
            },
        )
    return row_id


async def _insert_request(
    engine: AsyncEngine,
    email: str,
    *,
    status: str = "pending",
    reviewed_by: UUID | None = None,
) -> UUID:
    row_id = uuid4()
    async with engine.begin() as connection:
        await connection.execute(
            _INSERT_REQUEST,
            {
                "id": row_id,
                "email": email,
                "status": status,
                "reviewed_by": reviewed_by,
            },
        )
    return row_id


async def _insert_dashboard(engine: AsyncEngine, name: str, created_by: UUID) -> UUID:
    row_id = uuid4()
    async with engine.begin() as connection:
        await connection.execute(
            _INSERT_DASHBOARD,
            {"id": row_id, "name": name, "created_by": created_by},
        )
    return row_id


async def _insert_access(
    engine: AsyncEngine, user_id: UUID, dashboard_id: UUID
) -> None:
    async with engine.begin() as connection:
        await connection.execute(
            _INSERT_ACCESS,
            {
                "user_id": user_id,
                "dashboard_id": dashboard_id,
                "permission": DashboardPermission.VIEW.value,
            },
        )


# --- The frozen rule and the pure planner (no database) ---------------------


def test_frozen_rule_matches_the_application_writers() -> None:
    """The revision's inlined rule is the writers' rule, stated once."""
    from mkobi.utils.validators import canonical_email

    module = _migration_module()
    for value in (
        "  Admin@Example.COM ",
        "user@example.com",
        "MiXeD.Local@Example.Com",
    ):
        assert module.canonicalize_address(value) == canonical_email(value)


def test_revision_does_not_import_the_application_or_use_sql_lower() -> None:
    """The rule is frozen in the file: no application import, no SQL lower()."""
    source = _VERSION_FILE.read_text(encoding="utf-8")
    assert "from mkobi" not in source
    assert "import mkobi" not in source
    assert "func.lower" not in source


def test_planner_detects_collisions_and_hides_addresses() -> None:
    """Two case-variant rows collide; the refusal names ids, never addresses."""
    module = _migration_module()
    first, second = uuid4(), uuid4()
    plan = module.build_canonicalization_plan(
        [(first, "Collide@Example.com"), (second, "collide@example.com")],
        [],
    )

    assert plan.users.collision_groups == ((first, second),)
    assert not plan.is_clean
    message = module.refusal_message(plan)
    assert message is not None
    assert str(first) in message
    assert str(second) in message
    assert "Collide@Example.com" not in message
    assert "@" not in message


def test_planner_detects_invalid_addresses() -> None:
    """A structurally invalid stored address refuses without being repaired."""
    module = _migration_module()
    invalid = uuid4()
    plan = module.build_canonicalization_plan([(invalid, "Legacy.Admin")], [])

    assert plan.users.invalid_ids == (invalid,)
    message = module.refusal_message(plan)
    assert message is not None
    assert str(invalid) in message
    assert "not valid email addresses" in message


def test_planner_updates_only_non_canonical_rows() -> None:
    """Clean data maps mixed case and leaves already-canonical rows untouched."""
    module = _migration_module()
    mixed, canonical_user, mixed_request = uuid4(), uuid4(), uuid4()
    plan = module.build_canonicalization_plan(
        [
            (mixed, "  Alice.Smith@Example.COM "),
            (canonical_user, "bob@example.com"),
        ],
        [(mixed_request, "Pending.User@Example.COM")],
    )

    assert plan.is_clean
    assert plan.users.updates == ((mixed, "alice.smith@example.com"),)
    assert plan.registration_requests.updates == (
        (mixed_request, "pending.user@example.com"),
    )


def test_raise_for_refusal_is_silent_on_a_clean_plan() -> None:
    module = _migration_module()
    plan = module.build_canonicalization_plan([], [])
    assert plan.is_clean
    assert module.refusal_message(plan) is None
    module.raise_for_refusal(plan)


# --- Database rehearsals (disposable database per test) ---------------------


async def test_upgrade_refuses_a_user_collision_before_any_write() -> None:
    """A ``users`` case-variant collision aborts with zero rows written."""
    async with _managed_database(_PREVIOUS_HEAD) as scratch:
        first = await _insert_user(scratch.engine, "Collide.User@Example.COM")
        second = await _insert_user(scratch.engine, "collide.user@example.com")
        request_id = await _insert_request(scratch.engine, "keeper@example.com")
        before = await _snapshot(scratch.engine)

        module = _migration_module()
        with pytest.raises(RuntimeError) as refusal:
            await _upgrade(scratch.migration, _SUBJECT_REVISION)

        assert (
            type(refusal.value).__name__ == module.EmailCanonicalizationRefused.__name__
        )
        message = str(refusal.value)
        assert str(first) in message
        assert str(second) in message
        assert "@" not in message
        assert "No rows were written" in message
        # Nothing changed: not one identity row, not the version marker.
        assert await _version(scratch.engine) == _PREVIOUS_HEAD
        assert await _snapshot(scratch.engine) == before
        async with scratch.maker() as db:
            assert await db.get(RegistrationRequest, request_id) is not None


async def test_upgrade_refuses_a_registration_collision_before_any_write() -> None:
    """A collision confined to ``registration_requests`` still refuses."""
    async with _managed_database(_PREVIOUS_HEAD) as scratch:
        await _insert_user(scratch.engine, "keeper@example.com")
        first = await _insert_request(scratch.engine, "Taken@example.com")
        second = await _insert_request(scratch.engine, "taken@example.com")
        before = await _snapshot(scratch.engine)

        module = _migration_module()
        with pytest.raises(RuntimeError) as refusal:
            await _upgrade(scratch.migration, _SUBJECT_REVISION)

        assert (
            type(refusal.value).__name__ == module.EmailCanonicalizationRefused.__name__
        )
        message = str(refusal.value)
        assert str(first) in message
        assert str(second) in message
        assert await _version(scratch.engine) == _PREVIOUS_HEAD
        assert await _snapshot(scratch.engine) == before


async def test_upgrade_refuses_invalid_addresses_before_any_write() -> None:
    """An invalid legacy address in either table refuses with its row id."""
    async with _managed_database(_PREVIOUS_HEAD) as scratch:
        invalid_user = await _insert_user(scratch.engine, "Legacy.Admin")
        invalid_request = await _insert_request(scratch.engine, "not-an-address")
        before = await _snapshot(scratch.engine)

        module = _migration_module()
        with pytest.raises(RuntimeError) as refusal:
            await _upgrade(scratch.migration, _SUBJECT_REVISION)

        assert (
            type(refusal.value).__name__ == module.EmailCanonicalizationRefused.__name__
        )
        message = str(refusal.value)
        assert str(invalid_user) in message
        assert str(invalid_request) in message
        assert "not valid email addresses" in message
        assert await _version(scratch.engine) == _PREVIOUS_HEAD
        assert await _snapshot(scratch.engine) == before


async def test_upgrade_canonicalizes_both_tables_and_preserves_identity() -> None:
    """Mixed case becomes canonical; ids, hashes, roles, FKs and history stay."""
    async with _managed_database(_PREVIOUS_HEAD) as scratch:
        user_id = await _insert_user(
            scratch.engine,
            "  Alice.Smith@Example.COM ",
            role=UserRole.EDITOR.value,
            password_hash="fixed-editor-hash",
        )
        keeper_id = await _insert_user(scratch.engine, "bob@example.com")
        dashboard_id = await _insert_dashboard(
            scratch.engine, "Identity Dashboard", user_id
        )
        await _insert_access(scratch.engine, user_id, dashboard_id)
        request_id = await _insert_request(
            scratch.engine,
            "Pending.User@Example.COM",
            status=RegistrationStatus.APPROVED.value,
            reviewed_by=user_id,
        )

        await _upgrade(scratch.migration, _SUBJECT_REVISION)
        assert await _version(scratch.engine) == _SUBJECT_REVISION

        # Verify through SQL at the subject revision: revision 000000000014
        # later adds ``dashboards.template_release_id``, so the current ORM
        # entity (which includes that column) cannot select from this schema.
        async with scratch.engine.connect() as connection:
            user_row = (
                await connection.execute(
                    text(
                        "SELECT email, password_hash, role::text, is_active "
                        "FROM users WHERE id = :id"
                    ),
                    {"id": user_id},
                )
            ).one()
            assert user_row[0] == "alice.smith@example.com"
            assert user_row[1] == "fixed-editor-hash"
            assert user_row[2] == UserRole.EDITOR.value
            assert user_row[3] is True

            keeper_email = await connection.scalar(
                text("SELECT email FROM users WHERE id = :id"),
                {"id": keeper_id},
            )
            assert keeper_email == "bob@example.com"

            request_row = (
                await connection.execute(
                    text(
                        "SELECT email, status::text, reviewed_by "
                        "FROM registration_requests WHERE id = :id"
                    ),
                    {"id": request_id},
                )
            ).one()
            assert request_row[0] == "pending.user@example.com"
            assert request_row[1] == RegistrationStatus.APPROVED.value
            assert request_row[2] == user_id

            dashboard_row = (
                await connection.execute(
                    text("SELECT id, created_by FROM dashboards WHERE id = :id"),
                    {"id": dashboard_id},
                )
            ).one_or_none()
            assert dashboard_row is not None and dashboard_row[1] == user_id
            access_count = await connection.scalar(
                text(
                    "SELECT count(*) FROM dashboard_access "
                    "WHERE user_id = :user_id AND dashboard_id = :dashboard_id"
                ),
                {"user_id": user_id, "dashboard_id": dashboard_id},
            )
            assert access_count == 1

        # The existing byte-exact unique index still rejects the canonical value.
        with pytest.raises(IntegrityError):
            await _insert_user(scratch.engine, "alice.smith@example.com")


async def test_renamed_bootstrap_row_keeps_its_id_and_signs_in() -> None:
    """A mixed-case bootstrap row is canonicalized, keeps its id and signs in."""
    async with _managed_database(_PREVIOUS_HEAD) as scratch:
        password = "BootstrapPass123!"
        admin_id = await _insert_user(
            scratch.engine,
            "Renamed.Admin@Example.COM",
            role=UserRole.ADMIN.value,
            password_hash=hash_password(password),
        )

        await _upgrade(scratch.migration, _SUBJECT_REVISION)
        assert await _version(scratch.engine) == _SUBJECT_REVISION
        # Advance the disposable database to the current schema so the current
        # ORM entity (including later dashboard columns) can load the row.
        await _upgrade(scratch.migration, "head")

        async with scratch.maker() as db:
            stored = await db.get(User, admin_id)
            assert stored is not None
            assert stored.id == admin_id
            assert stored.email == "renamed.admin@example.com"
            assert stored.role == UserRole.ADMIN

            service = AuthService(UserRepository(), RegistrationRequestRepository())
            result = await service.login_user("RENAMED.ADMIN@example.com", password, db)

        assert result is not None
        assert result["user"].id == admin_id
        assert result["user"].email == "renamed.admin@example.com"


async def test_downgrade_is_an_explicit_noop_and_data_stays_canonical() -> None:
    """Downgrading moves the marker only; no lossy case "restore" is attempted."""
    async with _managed_database(_PREVIOUS_HEAD) as scratch:
        user_id = await _insert_user(scratch.engine, "Mixed.Case@Example.COM")

        await _upgrade(scratch.migration, _SUBJECT_REVISION)
        await _downgrade(scratch.migration, _PREVIOUS_HEAD)

        assert await _version(scratch.engine) == _PREVIOUS_HEAD
        # Revision 7/8 predates head-only dashboard columns, so verify the
        # stored identity through SQL rather than the current ORM entity.
        async with scratch.engine.connect() as connection:
            email = await connection.scalar(
                text("SELECT email FROM users WHERE id = :id"),
                {"id": user_id},
            )
        assert email == "mixed.case@example.com"

        # The revision is re-appliable and finds nothing left to rewrite.
        await _upgrade(scratch.migration, _SUBJECT_REVISION)
        assert await _version(scratch.engine) == _SUBJECT_REVISION
        async with scratch.engine.connect() as connection:
            email = await connection.scalar(
                text("SELECT email FROM users WHERE id = :id"),
                {"id": user_id},
            )
        assert email == "mixed.case@example.com"


async def test_shared_suite_schema_holds_only_canonical_emails(
    async_session_maker,
) -> None:
    """Smoke: the suite's normal upgrade-to-head left no non-canonical address."""
    module = _migration_module()
    async with async_session_maker() as session:
        user_emails = list((await session.scalars(select(User.email))).all())
        request_emails = list(
            (await session.scalars(select(RegistrationRequest.email))).all()
        )

    non_canonical = [
        address
        for address in (*user_emails, *request_emails)
        if module.canonicalize_address(address) != address
    ]
    assert non_canonical == []
