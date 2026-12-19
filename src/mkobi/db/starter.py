"""Database schema reproduction module.

Asynchronous database initialization and migration management.
Automatically checks database state on FastAPI startup
and applies Alembic migrations according to the environment.

Privilege sources differ by tier. The main (development and production)
database's role privileges are granted by the Docker init scripts under
``docker/init-scripts/``, which run once when the PostgreSQL data volume is
first initialised. This module grants nothing on the main database; the
application-role grants issued here apply only to a test database this module
has just recreated, whose volume does not go through those scripts.
"""

import asyncio
import logging
import re
import sys
import uuid
from datetime import datetime, timedelta
from typing import Any, cast
from urllib.parse import urlparse, urlunparse

from alembic.config import Config
from asyncpg.exceptions import InvalidPasswordError
from sqlalchemy import DDL, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from alembic import command
from mkobi.config import (
    LOGS_RETENTION_DAYS_DEFAULT,
    get_config,
    is_valid_email_address,
    is_weak_admin_password,
    is_weak_admin_username,
)
from mkobi.core.security import hash_password
from mkobi.db.test_database_lock import (
    acquire_test_database_recreate_lock,
    release_test_database_recreate_lock,
)
from mkobi.models.enums import EnvironmentEnum, ProcessingStatus, UserRole
from mkobi.utils.validators import canonical_email

logger = logging.getLogger(__name__)

# The runtime role may read the admission-controlled template release catalog
# but must never mutate it; inserts are admitted only to the migration/release
# principal that owns the relation (or is a member of its owner role).
RELEASE_CATALOG_TABLE = "public.dashboard_template_releases"
RELEASE_CATALOG_READ_PRIVILEGE = "SELECT"
RELEASE_CATALOG_PROTECTED_PRIVILEGES: tuple[str, ...] = (
    "INSERT",
    "UPDATE",
    "DELETE",
    "TRUNCATE",
)

# The 90-day processing-log purge runs once from startup, not on the reconciler
# tick (D6). It is chunked so one long DELETE cannot hold a lock on a large
# table, and capped per run so a first start against a very large backlog stays
# bounded; the remainder is removed by a later restart. Both are internal,
# documented bounds, not operator controls, and neither adds a new setting.
PROCESSING_LOG_PURGE_CHUNK_SIZE: int = 1_000
PROCESSING_LOG_PURGE_MAX_ROWS_PER_RUN: int = 10_000

# Timeout constants for DB operations
DB_CONNECT_TIMEOUT = 10.0
DB_HEALTH_CHECK_TIMEOUT = 5.0

# Deliberate divergence of the starter's GRANT engine from the application
# engine. These are not settings: the starter engine is a start-up engine and
# its values are pinned here so a future change to either engine is a visible
# diff rather than an accident of SQLAlchemy's defaults.
#
# A DROP/CREATE DATABASE statement requires an AUTOCOMMIT connection, and the
# starter must not share the application engine: putting start-up reads on the
# request pool would expose them to a pool timeout during cold start, the worst
# possible moment. That is the reason for a second engine, not its size.
#
# The small pool is free only because the starter's five call sites run
# sequentially. If one is ever made concurrent, this ceiling becomes a second,
# unconfigured budget rather than a start-up spike. Note also that
# DatabaseStarter._main_engine is disposed only in shutdown(), so it counts
# toward the steady-state budget, not merely start-up.
STARTER_POOL_PRE_PING = True
STARTER_POOL_RECYCLE_SECONDS = 300
STARTER_POOL_SIZE = 5
STARTER_MAX_OVERFLOW = 10
STARTER_POOL_TIMEOUT_SECONDS = 30


class DatabaseNotFoundError(Exception):
    """Database not found."""


class SchemaNotFoundError(Exception):
    """Database schema not found."""


class UnsafeTestDatabaseRecreationError(Exception):
    """Refusal to recreate a database that is not a guarded test database.

    Raised when destructive recreation is requested outside the test tier or
    against a name that does not match the test-database naming convention.
    """


class UnsafeTemplateReleasePrivilegesError(Exception):
    """Refusal to serve while the runtime role can mutate the release catalog.

    Raised during startup verification when the configured application role
    holds a write privilege on ``dashboard_template_releases`` or lacks its
    required read privilege.
    """


def release_catalog_reconcile_sql(runtime_role: str) -> str:
    """Return idempotent, guarded SQL that restores read-only release grants.

    The statement is a no-op before the release table exists and safe to re-run
    after migrations, restores or bootstrap re-applications. The role name is a
    configured identifier, quoted once for the identifier and escaped for the
    dynamic ``EXECUTE`` literal.
    """
    quoted_role = '"' + runtime_role.replace('"', '""') + '"'
    role_literal = quoted_role.replace("'", "''")
    revoke_privileges = ", ".join(RELEASE_CATALOG_PROTECTED_PRIVILEGES)
    return (
        "DO $release_catalog$\n"
        "BEGIN\n"
        f"    IF to_regclass('{RELEASE_CATALOG_TABLE}') IS NOT NULL THEN\n"
        f"        EXECUTE 'REVOKE {revoke_privileges} ON TABLE "
        f"{RELEASE_CATALOG_TABLE} FROM {role_literal}';\n"
        f"        EXECUTE 'GRANT {RELEASE_CATALOG_READ_PRIVILEGE} ON TABLE "
        f"{RELEASE_CATALOG_TABLE} TO {role_literal}';\n"
        "    END IF;\n"
        "END\n"
        "$release_catalog$"
    )


async def reconcile_template_release_privileges(
    admin_database_url: str,
    runtime_role: str,
) -> None:
    """Reconcile the runtime role's release-catalog grants under the admin role.

    Must run against the database as the migration/release principal (the role
    that owns ``dashboard_template_releases``). Re-running is idempotent and is
    the migration/release path's remedy for fresh, upgraded, restored and
    already-migrated databases alike.
    """
    if not admin_database_url:
        raise ValueError(
            "Admin database URL is required to reconcile release catalog grants"
        )
    if not runtime_role:
        raise ValueError("Runtime role name is required to reconcile release grants")
    engine = create_async_engine(admin_database_url, isolation_level="AUTOCOMMIT")
    try:
        async with engine.connect() as connection:
            await connection.execute(text(release_catalog_reconcile_sql(runtime_role)))
    finally:
        await engine.dispose()


_PRIVILEGE_PROBE_SQL = text(
    "SELECT "
    "(SELECT rolcreatedb FROM pg_roles WHERE rolname = :role), "
    f"to_regclass('{RELEASE_CATALOG_TABLE}') IS NOT NULL, "
    "CASE WHEN "
    f"to_regclass('{RELEASE_CATALOG_TABLE}') IS NOT NULL "
    "AND EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :role) "
    f"THEN has_table_privilege(:role, '{RELEASE_CATALOG_TABLE}', "
    f"'{RELEASE_CATALOG_READ_PRIVILEGE}') END, "
    + ", ".join(
        "CASE WHEN "
        f"to_regclass('{RELEASE_CATALOG_TABLE}') IS NOT NULL "
        "AND EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :role) "
        f"THEN has_table_privilege(:role, '{RELEASE_CATALOG_TABLE}', "
        f"'{privilege}') END"
        for privilege in RELEASE_CATALOG_PROTECTED_PRIVILEGES
    )
)


def assert_safe_test_database_name(db_name: str | None) -> None:
    """Refuse a database name that is not a guarded test-database name.

    Pure predicate over an already-parsed database name: it touches no URL, no
    engine and no connection, so it is reachable from a test directly. It is
    the fine-grained member of the two recreation gates and is called only
    after the environment-tier gate, so a refusal happens before any engine is
    created.

    Args:
        db_name: The database name to check, or ``None``/empty when the URL
            carried no database segment.

    Raises:
        UnsafeTestDatabaseRecreationError: If the name is absent or does not
            match ``TEST_DATABASE_NAME_PATTERN``.
    """
    if not db_name or not TEST_DATABASE_NAME_PATTERN.match(str(db_name)):
        raise UnsafeTestDatabaseRecreationError(
            "Refusing to recreate database "
            f"'{db_name}': name does not match the test-database "
            f"convention '{TEST_DATABASE_NAME_PATTERN.pattern}'. "
            "Rename the database to a test name or set the test tier explicitly."
        )


# Test database naming convention shared with tests/conftest.py: the base name
# is 'bidb_test' and per-run (and pytest-xdist worker) isolation appends a
# single '_<token>' suffix, e.g. 'bidb_test_a1b2c3d4'. Recreation is refused
# unless the target name matches. The pattern is anchored with '\Z' rather than
# '$': Python's '$' also matches immediately before a trailing newline, so
# '$' would accept 'bidb_test\n', while '\Z' matches only at the true end of
# the string.
TEST_DATABASE_NAME_PATTERN = re.compile(r"^bidb_test(_[A-Za-z0-9]+)?\Z")

# Secondary injection guard applied to the already-parsed database name just
# before it is interpolated into DDL. It is unreachable today because the
# primary guard's language is a strict subset of it; it is kept as defense in
# depth. Exposed as a module-level constant so a test can bind the subset
# property to the production pattern rather than to a local copy that could
# silently diverge.
SECONDARY_TEST_DATABASE_NAME_PATTERN = re.compile(r"^[a-zA-Z0-9_]+\Z")


class DatabaseStarterConfig:
    """Database starter configuration."""

    def __init__(
        self,
        env: EnvironmentEnum = EnvironmentEnum.DEVELOPMENT,
        main_database_url: str | None = None,
        test_database_url: str | None = None,
        test_admin_database_url: str | None = None,
        auto_migrate: bool = False,
        alembic_ini_path: str = "alembic.ini",
        recreate_test_db: bool = False,
        logs_retention_days: int = LOGS_RETENTION_DAYS_DEFAULT,
    ) -> None:
        self.env = env
        self.main_database_url = main_database_url
        self.test_database_url = test_database_url
        self.test_admin_database_url = test_admin_database_url
        self.auto_migrate = auto_migrate
        self.alembic_ini_path = alembic_ini_path
        self.recreate_test_db = recreate_test_db
        self.logs_retention_days = logs_retention_days


class DatabaseStarter:
    """Main class for database initialization and migration management."""

    def __init__(self, config: DatabaseStarterConfig | None = None) -> None:
        self._config = config or DatabaseStarterConfig()
        self._main_engine: AsyncEngine | None = None

    async def _check_db_connection(self, max_retries: int = 5) -> None:
        """Check database connectivity with timeout and retry."""
        assert self._main_engine is not None
        for attempt in range(max_retries):
            try:
                async with asyncio.timeout(DB_CONNECT_TIMEOUT):
                    async with self._main_engine.connect() as conn:
                        await conn.execute(text("SELECT 1"))
                return
            except TimeoutError:
                if attempt < max_retries - 1:
                    delay = 2**attempt
                    logger.warning(
                        "DB connection attempt %d/%d timed out. Retrying in %ds...",
                        attempt + 1,
                        max_retries,
                        delay,
                    )
                    await asyncio.sleep(delay)
                else:
                    raise DatabaseNotFoundError(
                        "Database connection timed out"
                    ) from None
            except (InvalidPasswordError, OSError) as e:
                if attempt < max_retries - 1:
                    delay = 2**attempt
                    logger.warning(
                        "DB connection attempt %d/%d failed: %s. Retrying in %ds...",
                        attempt + 1,
                        max_retries,
                        e,
                        delay,
                    )
                    await asyncio.sleep(delay)
                else:
                    raise
            except Exception as e:
                logger.error("Main database not accessible: %s", e)
                raise DatabaseNotFoundError(f"Main database not accessible: {e}") from e

    async def _get_alembic_revision(self) -> str | None:
        """Get current alembic revision from database.

        Returns revision hash if schema is initialized, None otherwise.
        """
        if self._main_engine is None:
            return None
        try:
            # Query the alembic_version table directly to avoid asyncio.run issues
            from sqlalchemy import text

            async with self._main_engine.connect() as conn:
                result = await conn.execute(
                    text("SELECT version_num FROM alembic_version LIMIT 1")
                )
                row = result.fetchone()
                if row:
                    return cast(str, row[0])
            return None
        except Exception as e:
            # Name the real fault so the caller's start-up abort, whose remedy
            # text assumes a missing revision, is not read as the whole story:
            # a database that cannot be reached or has no alembic_version table
            # reaches the same abort but needs a different remedy. Returning
            # None is preserved so start-up ordering and the fatal path are
            # unchanged.
            logger.warning("Could not read alembic_version: %s", e)
            return None

    async def startup(self) -> None:
        """Main entry point for database initialization.

        Order: connectivity, optional migration, schema verification, then the
        reset if ``recreate_test_db`` requests one, then the admin seed. The
        reset is *explicit*: the test tier alone never triggers it, so two
        test-tier startups preserve data. The reset precedes every later step
        that writes to the database, so a requested reset is not undone and the
        admin it must not destroy is seeded after it.
        """
        logger.info("Starting database initialization...")

        # Check main database
        main_url = self._config.main_database_url or get_config().DATABASE_URL
        if not main_url:
            raise DatabaseNotFoundError("Main database URL not configured")

        # Create main engine with connection pool settings that deliberately
        # differ from the application engine; see the STARTER_* constants above.
        self._main_engine = create_async_engine(
            main_url,
            pool_pre_ping=STARTER_POOL_PRE_PING,
            pool_recycle=STARTER_POOL_RECYCLE_SECONDS,
            pool_size=STARTER_POOL_SIZE,
            max_overflow=STARTER_MAX_OVERFLOW,
            pool_timeout=STARTER_POOL_TIMEOUT_SECONDS,
        )
        assert self._main_engine is not None

        # Check database connectivity with timeout
        await self._check_db_connection()

        # Apply migrations if configured (this also creates the schema)
        if self._config.auto_migrate:
            await self._apply_migrations(main_url)

        # Verify role privileges (defense-in-depth for least-privilege)
        await self._verify_role_privileges()

        # Check if schema is properly initialized via alembic
        current_rev = await self._get_alembic_revision()
        if not current_rev:
            raise SchemaNotFoundError(
                "Database schema not initialized - no alembic revision found"
            )
        logger.info("Database schema initialized at revision: %s", current_rev)

        # Handle test database reset (explicitly requested only)
        if self._config.recreate_test_db:
            await self.recreate_test_database()

        # Ensure admin user exists. This sits after the optional reset above so
        # the configured admin is seeded into the database the process will
        # actually serve: a reset requested this run drops the database after
        # schema init, and a seed planted before it would be destroyed by it.
        await self.ensure_admin_user()

        # Run development seeders (provisions the managed Demo dashboard in dev)
        if self._config.env == EnvironmentEnum.DEVELOPMENT:
            from mkobi.db.dev_seeders import run_dev_seeders

            await run_dev_seeders()

        # Clean up old processing logs based on retention policy
        await self.cleanup_old_logs()

        logger.info("Database initialization completed successfully")

    async def recreate_test_database(self) -> None:
        """Recreate test database from scratch.

        Destructive operation: drops and recreates the configured test
        database. Guarded by two independent checks that both run before any
        statement is issued against the target database:

        1. Environment gate - refuses unless the configured environment is test.
        2. Name gate - refuses unless the target name matches the test-database
           naming convention.

        The ``recreate_test_db`` flag is the sole startup reset request: the
        test tier alone preserves data. The flag may select recreation within a
        test tier, but it may not authorise recreation in a production tier.

        Raises:
            UnsafeTestDatabaseRecreationError: If either guard refuses.
        """
        # Environment gate (coarse): the flag may select recreation within the
        # test tier, but it must never authorise it elsewhere. The configured
        # application environment is the authoritative process tier; the
        # injected starter env is only a convenience copy and is not trusted
        # here, so a test-tier process cannot be tricked into a production drop
        # by an injected env value.
        configured_env = get_config().environment
        if configured_env != EnvironmentEnum.TEST:
            raise UnsafeTestDatabaseRecreationError(
                "Refusing to recreate the test database: configured environment "
                f"is '{configured_env.value}', not '{EnvironmentEnum.TEST.value}'. "
                "Set ENV=test to allow destructive test-database recreation."
            )

        test_url = self._config.test_database_url or get_config().test_database_url
        admin_url = (
            self._config.test_admin_database_url or get_config().test_admin_database_url
        )
        if not test_url:
            logger.warning("Test database URL not configured, skipping")
            return

        # Parse the test URL to get the database name.
        parsed_url = make_url(test_url)
        db_name = parsed_url.database

        # Name gate (fine): stops a misconfigured environment tier from
        # targeting a non-test database. The check lives in a pure predicate so
        # it is testable without constructing a URL or an engine; it still runs
        # here, before engine creation, so a refusal precedes any connection.
        assert_safe_test_database_name(db_name)

        # Validate database name against safe pattern to prevent SQL injection.
        # '\Z' anchors at the true end of the string; '\Z' is required because
        # '$' would let a trailing newline through.
        if not SECONDARY_TEST_DATABASE_NAME_PATTERN.match(str(db_name)):
            raise ValueError(f"Invalid database name: {db_name}")

        logger.info("Recreating test database...")

        # Use admin URL for database creation (requires superuser privileges)
        if not admin_url:
            raise ValueError(
                "Admin database URL is required for test database recreation. "
                "Set DATABASE__ADMIN_USER and DATABASE__ADMIN_PASSWORD environment variables."
            )
        base_url = admin_url
        # Reconstruct URL pointing to postgres database for admin operations
        parsed_admin = urlparse(base_url)
        admin_base_url = urlunparse((
            parsed_admin.scheme,
            parsed_admin.netloc,
            "/postgres",  # Connect to postgres db for CREATE DATABASE
            None,
            None,
            None,
        ))

        # Create engine connected to 'postgres' database with autocommit
        admin_engine = create_async_engine(
            admin_base_url,
            isolation_level="AUTOCOMMIT",
        )

        # Drop and recreate test database
        try:
            async with admin_engine.connect() as conn:
                # NOTE: With PostgreSQL 18+ and builtin locale provider (C.UTF-8),
                # collation versions are immutable (fixed at '1') and never change.
                # No collation refresh is needed, unlike with libc provider.

                # Get properly quoted database name from the connection's dialect
                quoted_db_name = conn.dialect.identifier_preparer.quote(db_name)

                # Mutual exclusion for this database name, acquired after both
                # guards above and before the destructive terminate/drop below.
                # The guards prove the name is safe; this proves no other
                # process is recreating the same name right now. It is keyed by
                # the name, so differently named test databases do not serialise.
                # It is held across the terminate/drop/create, the schema
                # grants, and the _apply_migrations run below, and is released
                # in the finally only once the migration has returned; the
                # connection closing remains a backstop.
                await acquire_test_database_recreate_lock(conn, str(db_name))
                try:
                    # Terminate existing connections to the target database
                    await conn.execute(
                        text(
                            "SELECT pg_terminate_backend(pid) "
                            "FROM pg_stat_activity "
                            "WHERE datname = :db_name"
                        ),
                        {"db_name": db_name},
                    )

                    # Use DDL constructs with properly quoted identifier (defense-in-depth)
                    await conn.execute(
                        DDL(
                            "DROP DATABASE IF EXISTS %(name)s",
                            context={"name": quoted_db_name},
                        )
                    )
                    await conn.execute(
                        DDL(
                            "CREATE DATABASE %(name)s", context={"name": quoted_db_name}
                        )
                    )

                    # Grant CONNECT to the application role on the new test
                    # database. The role name is read from configuration (the
                    # application role DatabaseSettings.user); the connection
                    # here is the admin role, not the granted one. A role name
                    # is a SQL identifier, so DDL interpolation is used (as for
                    # the database name) with the name quoted through the
                    # connection's dialect preparer.
                    app_role = get_config().database.user
                    quoted_app_role = conn.dialect.identifier_preparer.quote(app_role)
                    await conn.execute(
                        DDL(
                            "GRANT CONNECT ON DATABASE %(name)s TO %(role)s",
                            context={"name": quoted_db_name, "role": quoted_app_role},
                        )
                    )

                    # Connect to the new DB to grant schema privileges. The
                    # engine is created AUTOCOMMIT so the GRANTs would otherwise
                    # commit one by one; only these five are wrapped in an
                    # explicit transaction so a half-applied privilege set
                    # cannot survive. The GRANTs are DDL/DCL and therefore
                    # transactional in PostgreSQL, so the explicit begin() is
                    # what makes the set atomic. This block stays under the
                    # recreate lock (it runs before the migration, which the
                    # application role can only apply once these schema grants
                    # exist).
                    test_admin_url = urlunparse((
                        parsed_admin.scheme,
                        parsed_admin.netloc,
                        f"/{db_name}",
                        None,
                        None,
                        None,
                    ))
                    test_admin_engine = create_async_engine(
                        test_admin_url, isolation_level="AUTOCOMMIT"
                    )
                    try:
                        async with test_admin_engine.connect() as grant_conn:
                            # One explicit transaction around the five grants:
                            # they either all commit or all roll back, so a
                            # partial application cannot surface later as a
                            # permission error whose only trace is a log line.
                            # The AUTOCOMMIT isolation above governs statements
                            # issued outside this block; the block itself is a
                            # real BEGIN ... COMMIT.
                            #
                            # The role name is the configured application role
                            # (DatabaseSettings.user), the single home for it,
                            # never a literal and never the admin role: the admin
                            # connection already owns the database and needs no
                            # grant. A role name is a SQL *identifier*, so it is
                            # quoted through the connection's dialect preparer
                            # (as quoted_db_name is) rather than bound as a
                            # value; text() would bind it as the literal $1 and
                            # PostgreSQL would reject 'TO $1'.
                            quoted_app_role = (
                                grant_conn.dialect.identifier_preparer.quote(app_role)
                            )
                            async with grant_conn.begin():
                                # Grant schema privileges to the application role
                                await grant_conn.execute(
                                    text(
                                        f"GRANT USAGE, CREATE ON SCHEMA public TO {quoted_app_role}"
                                    )
                                )
                                # Grant table and sequence privileges on existing objects
                                await grant_conn.execute(
                                    text(
                                        f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {quoted_app_role}"
                                    )
                                )
                                # Grant USAGE on all sequences in the schema
                                await grant_conn.execute(
                                    text(
                                        f"GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO {quoted_app_role}"
                                    )
                                )
                                # Set default privileges for future objects
                                await grant_conn.execute(
                                    text(
                                        f"ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {quoted_app_role}"
                                    )
                                )
                                await grant_conn.execute(
                                    text(
                                        f"ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE ON SEQUENCES TO {quoted_app_role}"
                                    )
                                )
                    finally:
                        await test_admin_engine.dispose()

                    # Apply migrations while the per-name recreate lock is still
                    # held: the migration's own advisory lock is a different key
                    # (MIGRATION_ADVISORY_LOCK_KEY), so without this the winner's
                    # terminate sweep could kill the loser's unguarded migration.
                    # The migration/release principal is the admin role, matching
                    # deployment: relation ownership and release admission belong
                    # to that principal, never to the runtime application role.
                    await self._apply_migrations(test_admin_url)
                    await reconcile_template_release_privileges(
                        test_admin_url, app_role
                    )
                finally:
                    await release_test_database_recreate_lock(conn, str(db_name))

            await admin_engine.dispose()
        except Exception as e:
            logger.error("Failed to recreate test database: %s", e)
            await admin_engine.dispose()
            raise

        logger.info("Test database recreated successfully")

    async def drop_test_database(self) -> None:
        """Drop the configured test database, guarded as recreation is.

        Destructive operation that issues only the terminate + ``DROP DATABASE
        IF EXISTS``; it does not create, grant, or migrate. Guarded by the same
        three checks ``recreate_test_database`` runs, all evaluated before the
        drop:

        1. Environment gate - refuses unless the configured environment is test.
        2. Name gate - refuses unless the target name matches the test-database
           naming convention.
        3. Secondary pattern - defense-in-depth check on the parsed name.

        The drop itself runs under the per-name advisory lock shared with
        recreation, so a concurrent recreate of the same name cannot interleave.

        The test harness registers this drop only after successful recreation.
        The caller establishes ownership, the lock serialises access, and the
        guards restrict the drop to a recognised test database.

        Raises:
            UnsafeTestDatabaseRecreationError: If either name gate refuses.
            ValueError: If the admin URL is missing or the name is invalid.
        """
        # Environment gate (coarse): mirrors recreate_test_database. Without it
        # the drop would be no safer than the inline path it replaces.
        configured_env = get_config().environment
        if configured_env != EnvironmentEnum.TEST:
            raise UnsafeTestDatabaseRecreationError(
                "Refusing to drop the test database: configured environment "
                f"is '{configured_env.value}', not '{EnvironmentEnum.TEST.value}'. "
                "Set ENV=test to allow destructive test-database drop."
            )

        test_url = self._config.test_database_url or get_config().test_database_url
        if not test_url:
            logger.warning("Test database URL not configured, skipping drop")
            return

        # Use admin URL for database drop (requires superuser privileges)
        admin_url = (
            self._config.test_admin_database_url or get_config().test_admin_database_url
        )
        if not admin_url:
            raise ValueError(
                "Admin database URL is required for test database drop. "
                "Set DATABASE__ADMIN_USER and DATABASE__ADMIN_PASSWORD environment variables."
            )

        # Parse the test URL to get the database name.
        parsed_url = make_url(test_url)
        db_name = parsed_url.database

        # Name gate (fine): stops a misconfigured environment tier from
        # targeting a non-test database. Runs before engine creation so a
        # refusal precedes any connection.
        assert_safe_test_database_name(db_name)

        # Validate database name against safe pattern to prevent SQL injection.
        # '\Z' anchors at the true end of the string; '\Z' is required because
        # '$' would let a trailing newline through.
        if not SECONDARY_TEST_DATABASE_NAME_PATTERN.match(str(db_name)):
            raise ValueError(f"Invalid database name: {db_name}")

        logger.info("Dropping test database...")

        # Reconstruct URL pointing to postgres database for admin operations
        parsed_admin = urlparse(admin_url)
        admin_base_url = urlunparse((
            parsed_admin.scheme,
            parsed_admin.netloc,
            "/postgres",  # Connect to postgres db for DROP DATABASE
            None,
            None,
            None,
        ))

        # Create engine connected to 'postgres' database with autocommit
        admin_engine = create_async_engine(
            admin_base_url,
            isolation_level="AUTOCOMMIT",
        )

        try:
            async with admin_engine.connect() as conn:
                # Get properly quoted database name from the connection's dialect
                quoted_db_name = conn.dialect.identifier_preparer.quote(db_name)

                # Mutual exclusion for this database name, acquired after both
                # guards above and before the destructive terminate/drop below.
                # Shared with recreation, so a drop and a recreate of the same
                # name serialise. Released in the finally below, and by
                # connection close as a backstop.
                await acquire_test_database_recreate_lock(conn, str(db_name))
                try:
                    # Terminate existing connections to the target database
                    await conn.execute(
                        text(
                            "SELECT pg_terminate_backend(pid) "
                            "FROM pg_stat_activity "
                            "WHERE datname = :db_name"
                        ),
                        {"db_name": db_name},
                    )

                    # Use DDL constructs with properly quoted identifier (defense-in-depth)
                    await conn.execute(
                        DDL(
                            "DROP DATABASE IF EXISTS %(name)s",
                            context={"name": quoted_db_name},
                        )
                    )
                finally:
                    await release_test_database_recreate_lock(conn, str(db_name))

            await admin_engine.dispose()
        except Exception as e:
            logger.error("Failed to drop test database: %s", e)
            await admin_engine.dispose()
            raise

        logger.info("Test database dropped successfully")

    async def _apply_migrations(self, db_url: str) -> None:
        """Apply Alembic migrations to the specified database.

        Advisory lock is acquired in alembic/env.py to prevent concurrent
        migrations in multi-instance deployments.
        """

        def _sync_migrate() -> None:
            """Synchronous migration function for to_thread."""
            alembic_ini = self._config.alembic_ini_path

            # Override the database URL in alembic config
            config = Config(alembic_ini)
            config.set_main_option("sqlalchemy.url", db_url)

            # Run migrations (advisory lock handled in alembic/env.py)
            command.upgrade(config, "head")

        safe_url = make_url(db_url).render_as_string(hide_password=True)
        logger.info("Running migrations for %s...", safe_url)
        await asyncio.to_thread(_sync_migrate)
        logger.info("Migrations applied successfully")

    async def ensure_admin_user(self) -> None:
        """Create admin user if it does not already exist.

        Idempotent — safe to run multiple times.
        Uses atomic UPSERT to avoid race conditions on concurrent startup.

        When the configured admin address is already occupied by a user whose
        role is not the admin role, the outcome is environment-scoped: a
        production tier refuses to start, a development tier warns and
        proceeds. The occupant's id and role are logged; no credential is.

        Raises:
            ValueError: If the admin password matches a known placeholder value,
                or if a production tier finds the address occupied by a
                non-admin user.
        """
        from mkobi.db.session import get_async_sessionlocal

        # Two explicit sources: the credential comes from the configuration
        # authority, the tier from the injected starter config. The configured
        # value is the account's sign-in identity, so it is written in the same
        # canonical form every writer and lookup uses; the ON CONFLICT (email)
        # upsert then matches an existing canonical row.
        admin_email = canonical_email(get_config().admin_username)
        admin_password = get_config().admin_password

        # Defense-in-depth: the configuration already refuses a weak password in
        # production, this guard restates the shared predicate at the point of
        # use so the two sites cannot diverge. In development a weak value only
        # warns.
        is_weak_password = is_weak_admin_password(admin_password)
        if is_weak_password and self._config.env == EnvironmentEnum.PRODUCTION:
            raise ValueError(
                "Admin password is a known placeholder value. "
                "Set ADMIN_PASSWORD to a strong, unique password."
            )
        if is_weak_password:
            logger.warning(
                "Admin password is a known placeholder value. "
                "Set ADMIN_PASSWORD to a strong, unique password for production."
            )

        # Warn if using an unusable username (not production due to config validation).
        if is_weak_admin_username(admin_email):
            logger.warning(
                "Using default admin username - set ADMIN_USERNAME environment variable"
            )

        # Defense-in-depth for the account identity: the deployed configuration
        # already refused an address the login predicate cannot express before
        # this method ran. Restated at the point of use so the bootstrap can
        # never create an account nobody can sign in as in a deployed tier; a
        # development checkout warns and proceeds, matching the password guard.
        if not is_valid_email_address(admin_email):
            message = (
                "Admin username is not a valid email address, so the bootstrap "
                "administrator could not sign in. Set ADMIN_USERNAME to the "
                "administrator's email address (for example admin@example.com)."
            )
            if self._config.env == EnvironmentEnum.PRODUCTION:
                raise ValueError(message)
            logger.warning(message)

        SessionLocal = await get_async_sessionlocal()

        async with SessionLocal() as db:
            async with db.begin():
                insert_result = await db.execute(
                    text(
                        "INSERT INTO users (id, email, password_hash, role, is_active) "
                        "VALUES (:id, :email, :password, :role, true) "
                        "ON CONFLICT (email) DO NOTHING"
                    ),
                    {
                        "id": str(uuid.uuid4()),
                        "email": admin_email,
                        "password": hash_password(admin_password),
                        "role": UserRole.ADMIN,
                    },
                )
                # No SAVEPOINT or nested transaction: the single begin() block is
                # the documented transaction shape. The insert's rowcount is read
                # here, inside the same block, so the read is part of the same
                # transaction as the write it describes.
                created = insert_result.rowcount > 0
                occupant: tuple[object, object] | None = None
                if not created:
                    # The conflict clause matched an existing row for this
                    # address. Query only the role (plus id, to name the
                    # occupant); do not fetch or compare password_hash.
                    existing = await db.execute(
                        text("SELECT id, role FROM users WHERE email = :email"),
                        {"email": admin_email},
                    )
                    row = existing.fetchone()
                    if row is not None:
                        occupant = (row[0], row[1])

            if created:
                logger.info("Admin user created: %s", admin_email)
            elif occupant is not None and occupant[1] == UserRole.ADMIN:
                logger.info(
                    "Admin user already existed: %s (id=%s, role=%s)",
                    admin_email,
                    occupant[0],
                    occupant[1],
                )
            elif occupant is not None:
                # The address is occupied by a non-admin user. Report the truth
                # in both tiers, but only production refuses to continue, the
                # same environment scoping as the weak-password guard above.
                message = (
                    "Admin address is occupied by a non-admin user: %s (id=%s, role=%s)"
                )
                if self._config.env == EnvironmentEnum.PRODUCTION:
                    raise ValueError(message % (admin_email, occupant[0], occupant[1]))
                logger.warning(message, admin_email, occupant[0], occupant[1])
            else:
                # A conflict was reported but no row could be read back. This
                # should not happen under a DO NOTHING conflict; log the truth
                # rather than claim a creation.
                logger.info("Admin user already existed: %s", admin_email)

    async def _verify_role_privileges(self) -> None:
        """Verify the application role does not have excessive privileges.

        Defense-in-depth for least-privilege. The configured application role
        name is the single home for the name checked here; it is passed as a
        bound parameter so it can never be read from a drifted literal. The
        probe is fail-open only on a probe failure; an absent role warns (an
        absent role is a mis-provisioned deployment). When the release catalog
        exists, the runtime role must be able to read it and must not hold any
        write privilege: the check is fail-closed so the application never
        serves traffic with an unreconciled catalog grant set.
        """
        assert self._main_engine is not None
        app_role = get_config().database.user
        row: Any = None
        try:
            async with self._main_engine.connect() as conn:
                result = await conn.execute(_PRIVILEGE_PROBE_SQL, {"role": app_role})
                row = result.fetchone()
        except Exception as e:
            logger.debug("Could not verify role privileges: %s", e)
            return
        if row is None:
            logger.warning(
                "Application role '%s' is absent from pg_roles - "
                "least-privilege could not be verified. "
                "Provision the role before serving traffic.",
                app_role,
            )
            return
        if row[0] is None:
            logger.warning(
                "Application role '%s' is absent from pg_roles - "
                "least-privilege could not be verified. "
                "Provision the role before serving traffic.",
                app_role,
            )
            return
        if row[0]:
            logger.warning(
                "%s has CREATEDB privilege - violates least-privilege. "
                "Run: ALTER ROLE %s NOCREATEDB;",
                app_role,
                app_role,
            )
        if len(row) < 2 + 1 + len(RELEASE_CATALOG_PROTECTED_PRIVILEGES):
            return
        catalog_exists = bool(row[1])
        if not catalog_exists:
            return
        catalog_privileges = dict(
            zip(
                (RELEASE_CATALOG_READ_PRIVILEGE, *RELEASE_CATALOG_PROTECTED_PRIVILEGES),
                (bool(value) for value in row[2:]),
                strict=True,
            )
        )
        missing = [
            privilege
            for privilege, granted in catalog_privileges.items()
            if privilege == RELEASE_CATALOG_READ_PRIVILEGE and not granted
        ]
        writable = [
            privilege
            for privilege in RELEASE_CATALOG_PROTECTED_PRIVILEGES
            if catalog_privileges[privilege]
        ]
        if missing or writable:
            raise UnsafeTemplateReleasePrivilegesError(
                f"Application role '{app_role}' privileges on "
                f"{RELEASE_CATALOG_TABLE} violate the read-only release catalog: "
                f"missing={missing}, writable={writable}. Re-run the "
                "migration/release reconciliation before serving traffic: "
                f"python -m mkobi.db.starter --reconcile-release-grants {app_role}"
            )

    async def cleanup_old_logs(self) -> None:
        """Clean up old processing logs based on retention policy.

        Deletes terminal rows (``COMPLETED``/``FAILED``) older than the
        configured retention window. ``finished_at`` is nullable, so a terminal
        row whose ``finished_at`` was never set is aged out by its
        ``started_at`` instead; a row with both timestamps NULL has no age
        anchor and is deliberately left untouched.

        The ``DELETE`` is chunked and capped per run: ``processing_logs`` lives
        on ``postgres_data``, outside the file budget, and this remains a
        restart-applied purge (D6), never a new tick schedule. The loop stops
        when a chunk returns fewer rows than requested or the per-run cap is
        reached; a remaining backlog is removed by a later restart.
        """
        if self._config.logs_retention_days <= 0:
            return

        cutoff_date = datetime.now() - timedelta(days=self._config.logs_retention_days)
        deleted_total = 0

        async with cast(AsyncEngine, self._main_engine).connect() as conn:
            while deleted_total < PROCESSING_LOG_PURGE_MAX_ROWS_PER_RUN:
                remaining_allowance = (
                    PROCESSING_LOG_PURGE_MAX_ROWS_PER_RUN - deleted_total
                )
                chunk = min(PROCESSING_LOG_PURGE_CHUNK_SIZE, remaining_allowance)
                result = await conn.execute(
                    text(
                        "DELETE FROM processing_logs WHERE id IN ("
                        "SELECT id FROM processing_logs "
                        "WHERE status IN (:completed_status, :failed_status) "
                        "AND (finished_at < :cutoff "
                        "     OR (finished_at IS NULL AND started_at < :cutoff)) "
                        "LIMIT :chunk)"
                    ),
                    {
                        "cutoff": cutoff_date,
                        "completed_status": ProcessingStatus.COMPLETED.value,
                        "failed_status": ProcessingStatus.FAILED.value,
                        "chunk": chunk,
                    },
                )
                await conn.commit()
                removed = int(result.rowcount or 0)
                deleted_total += removed
                if removed < chunk:
                    break

        if deleted_total > 0:
            logger.info("Cleaned up %d old processing logs", deleted_total)

    async def shutdown(self) -> None:
        """Dispose database engines on application shutdown."""
        if self._main_engine:
            await self._main_engine.dispose()
            self._main_engine = None
        logger.info("Database engines disposed")


async def _reconcile_release_grants_cli(runtime_role: str) -> None:
    """Run the release-catalog grant reconciliation against the configured DB."""
    config = get_config()
    admin_database_url = config.DATABASE_URL
    if not admin_database_url:
        raise ValueError("DATABASE_URL is required for --reconcile-release-grants")
    await reconcile_template_release_privileges(admin_database_url, runtime_role)


def main() -> None:
    """Entry point for database recreation and release grant reconciliation."""
    if "--recreate-test-db" in sys.argv:
        starter = DatabaseStarter()

        asyncio.run(starter.recreate_test_database())
    elif "--reconcile-release-grants" in sys.argv:
        index = sys.argv.index("--reconcile-release-grants")
        if index + 1 >= len(sys.argv) or not sys.argv[index + 1].strip():
            logger.error(
                "Usage: python -m mkobi.db.starter --reconcile-release-grants "
                "<runtime-role>"
            )
            raise SystemExit(2)
        asyncio.run(_reconcile_release_grants_cli(sys.argv[index + 1]))
    else:
        logger.error(
            "Usage: python -m mkobi.db.starter --recreate-test-db | "
            "--reconcile-release-grants <runtime-role>"
        )


if __name__ == "__main__":
    main()
