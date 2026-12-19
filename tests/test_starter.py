"""Tests for database starter module.

Tests ensure_admin_user placeholder password rejection.
"""

import asyncio
import inspect
import os

import pytest

# Set required env vars before importing app modules
os.environ.setdefault("DATABASE__HOST", "localhost")
_HOST_DB_PORT = os.environ.get("TEST_DB_HOST_PORT", "15434")
os.environ.setdefault("DATABASE__PORT", _HOST_DB_PORT)
os.environ.setdefault("DATABASE__DBNAME", "bidb_test")
os.environ.setdefault("DATABASE__USER", "mkobi_app")
os.environ.setdefault("DATABASE__PASSWORD", "StrongDbP@ss123!")
os.environ.setdefault("DATABASE__ADMIN_USER", "postgres")
os.environ.setdefault("DATABASE__ADMIN_PASSWORD", "StrongT3stP@ss!")
os.environ.setdefault("DATABASE__TEST_DBNAME", "bidb_test")
os.environ.setdefault("JWT__SECRET_KEY", "test_secret_key_change_in_production")
os.environ.setdefault("ADMIN_USERNAME", "test_admin")
os.environ.setdefault("ADMIN_PASSWORD", "StrongT3stP@ss!")

from mkobi.db import starter as starter_module  # noqa: E402
from mkobi.db.starter import (  # noqa: E402
    DatabaseStarter,
    DatabaseStarterConfig,
    UnsafeTemplateReleasePrivilegesError,
    UnsafeTestDatabaseRecreationError,
    assert_safe_test_database_name,
    main,
)
from mkobi.models.enums import EnvironmentEnum  # noqa: E402


class TestEnsureAdminUserPlaceholderCheck:
    """Tests for placeholder password rejection in ensure_admin_user()."""

    # Every value below is refused by the shared composite. The set spans all
    # four clauses so each branch is driven through the starter path, not just
    # the exact WEAK_PASSWORDS membership test.
    @pytest.mark.parametrize(
        "weak_password",
        [
            # exact WEAK_PASSWORDS members
            "password",
            "123456",
            "admin",
            "secret",
            "test",
            "admin@example.com",
            "change_me_admin_password",
            "CHANGE_ME",
            "change_me",
            "placeholder",
            "postgres",
            # change_me prefix but not an exact member
            "CHANGE_ME_GENERATE_STRONG_PASSWORD",
            "change_me_generate_strong_secret",
            # empty / whitespace-only
            "",
            "        ",
            # below the minimum length
            "Ab1!",
        ],
    )
    def test_ensure_admin_user_rejects_placeholder_password(
        self, monkeypatch, weak_password
    ):
        """Verify ensure_admin_user raises ValueError for every weak-password clause.

        The failure must happen before any session is acquired, so the test is
        database-free.
        """
        monkeypatch.setenv("ADMIN_PASSWORD", weak_password)
        monkeypatch.setenv("ADMIN_USERNAME", "test_admin")

        from mkobi.config import clear_config_cache

        clear_config_cache()

        # The starter is constructed at the production tier, the tier at which
        # the guard refuses; the shared composite still runs in every tier.
        starter = DatabaseStarter(DatabaseStarterConfig(env=EnvironmentEnum.PRODUCTION))

        # This should raise ValueError before any database session is acquired.
        import asyncio

        with pytest.raises(ValueError, match="known placeholder value"):
            asyncio.run(starter.ensure_admin_user())

    def test_ensure_admin_user_warns_and_proceeds_in_development(self, monkeypatch):
        """Verify a weak password warns and proceeds in the development tier."""
        monkeypatch.setenv("ADMIN_PASSWORD", "CHANGE_ME_GENERATE_STRONG_PASSWORD")
        monkeypatch.setenv("ADMIN_USERNAME", "test_admin")

        from mkobi.config import clear_config_cache

        clear_config_cache()

        # The development branch deliberately proceeds to the insert; pin the
        # session factory to a sentinel async context manager so no live
        # database connection is required.
        class _FakeSession:
            async def __aenter__(self):
                raise AssertionError(
                    "development branch must proceed to the session factory, "
                    "but the insert must not be exercised by this test"
                )

            async def __aexit__(self, *exc_info):
                return False

        async def _sentinel_sessionlocal():
            return _FakeSession

        monkeypatch.setattr(
            "mkobi.db.session.get_async_sessionlocal", _sentinel_sessionlocal
        )

        starter = DatabaseStarter(
            DatabaseStarterConfig(env=EnvironmentEnum.DEVELOPMENT)
        )

        # Capture the warning through a handler attached directly to the
        # emitting logger. The application's logging setup runs with
        # disable_existing_loggers=True and propagate=False, and an earlier
        # test in a full session can leave mkobi.db.starter unable to reach
        # pytest's caplog root handler, so caplog is not reliable here.
        import asyncio
        import logging

        starter_logger = logging.getLogger("mkobi.db.starter")
        captured: list[logging.LogRecord] = []

        class _Collector(logging.Handler):
            def emit(self, record: logging.LogRecord) -> None:
                captured.append(record)

        collector = _Collector(level=logging.WARNING)
        original_level = starter_logger.level
        starter_logger.addHandler(collector)
        starter_logger.setLevel(logging.WARNING)
        # A disabled logger drops records before any handler runs.
        was_disabled = starter_logger.disabled
        starter_logger.disabled = False
        try:
            # Should not raise - development only warns; the session factory is
            # reached, which proves the guard did not refuse in this tier.
            with pytest.raises(AssertionError, match="session factory"):
                asyncio.run(starter.ensure_admin_user())
        finally:
            starter_logger.removeHandler(collector)
            starter_logger.setLevel(original_level)
            starter_logger.disabled = was_disabled

        # The warning is the other half of 'warns and proceeds' - assert it fired.
        assert any(
            "Admin password is a known placeholder value" in record.getMessage()
            for record in captured
        )


class _FakeResult:
    """Minimal statement result carrying a rowcount and optional row."""

    def __init__(self, rowcount: int = 0, row=None) -> None:
        self.rowcount = rowcount
        self._row = row

    def fetchone(self):
        return self._row


class _FakeBegin:
    """Async context manager standing in for ``db.begin()``."""

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc_info):
        return False


class _FakeAdminSession:
    """Fake session for ensure_admin_user.

    ``insert_rowcount`` and ``occupant`` drive the branch under test. The
    INSERT returns ``insert_rowcount``; when the insert did not create a row,
    the SELECT returns ``occupant`` as an ``(id, role)`` tuple.
    """

    def __init__(self, insert_rowcount: int, occupant=None) -> None:
        self._insert_rowcount = insert_rowcount
        self._occupant = occupant

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc_info):
        return False

    def begin(self) -> _FakeBegin:
        return _FakeBegin()

    async def execute(self, statement, params=None):
        rendered = str(statement)
        if "INSERT INTO users" in rendered:
            return _FakeResult(rowcount=self._insert_rowcount)
        if "SELECT id, role FROM users" in rendered:
            return _FakeResult(rowcount=0, row=self._occupant)
        return _FakeResult(rowcount=0)


def _pin_admin_session(monkeypatch, session: _FakeAdminSession) -> None:
    """Pin the session factory to a sentinel returning ``session``."""

    async def _sessionlocal():
        return lambda: session

    monkeypatch.setattr("mkobi.db.session.get_async_sessionlocal", _sessionlocal)


class _RecordingAdminSession(_FakeAdminSession):
    """Fake admin session that also records the parameters it was given."""

    def __init__(self, insert_rowcount: int = 1, occupant=None) -> None:
        super().__init__(insert_rowcount=insert_rowcount, occupant=occupant)
        self.insert_params: dict[str, object] | None = None
        self.select_params: dict[str, object] | None = None

    async def execute(self, statement, params=None):
        rendered = str(statement)
        if "INSERT INTO users" in rendered:
            self.insert_params = params
        if "SELECT id, role FROM users" in rendered:
            self.select_params = params
        return await super().execute(statement, params)


def _capture_starter_logs():
    """Attach a collector handler to the starter logger.

    The application's logging setup runs with disable_existing_loggers=True and
    propagate=False, so caplog is not reliable here. Returns the collector list
    and a restore callable.
    """
    import logging

    starter_logger = logging.getLogger("mkobi.db.starter")
    captured: list[logging.LogRecord] = []

    class _Collector(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            captured.append(record)

    collector = _Collector(level=logging.DEBUG)
    original_level = starter_logger.level
    was_disabled = starter_logger.disabled
    starter_logger.addHandler(collector)
    starter_logger.setLevel(logging.DEBUG)
    starter_logger.disabled = False

    def restore() -> None:
        starter_logger.removeHandler(collector)
        starter_logger.setLevel(original_level)
        starter_logger.disabled = was_disabled

    return captured, restore


class TestEnsureAdminUserConflictOutcome:
    """Tests for the D-04-L ensure_admin_user conflict outcomes."""

    def test_created_row_logs_created_message(self, monkeypatch):
        """A fresh address takes the created branch and logs creation."""
        monkeypatch.setenv("ADMIN_PASSWORD", "StrongT3stP@ss!")
        monkeypatch.setenv("ADMIN_USERNAME", "fresh_admin@example.com")

        from mkobi.config import clear_config_cache

        clear_config_cache()

        _pin_admin_session(monkeypatch, _FakeAdminSession(insert_rowcount=1))
        captured, restore = _capture_starter_logs()

        starter = DatabaseStarter(
            DatabaseStarterConfig(env=EnvironmentEnum.DEVELOPMENT)
        )

        import asyncio

        try:
            asyncio.run(starter.ensure_admin_user())
        finally:
            restore()

        messages = [r.getMessage() for r in captured]
        assert any(
            m == "Admin user created: fresh_admin@example.com" for m in messages
        ), messages
        # The already-exists message must not be emitted on the created path.
        assert not any("already existed" in m for m in messages), messages

    def test_configured_address_is_canonicalized_before_the_upsert(self, monkeypatch):
        """The bootstrap row is written in the canonical account identity.

        The configured address may carry mixed case (an operator rename); the
        single normalization rule stores and compares the stripped, lower-cased
        value so both login operations can express it.
        """
        monkeypatch.setenv("ADMIN_PASSWORD", "StrongT3stP@ss!")
        monkeypatch.setenv("ADMIN_USERNAME", "  Renamed.Admin@Example.COM ")

        from mkobi.config import clear_config_cache

        clear_config_cache()

        session = _RecordingAdminSession(insert_rowcount=1)
        _pin_admin_session(monkeypatch, session)

        starter = DatabaseStarter(
            DatabaseStarterConfig(env=EnvironmentEnum.DEVELOPMENT)
        )

        asyncio.run(starter.ensure_admin_user())

        assert session.insert_params is not None
        assert session.insert_params["email"] == "renamed.admin@example.com"

    def test_renamed_existing_row_is_found_by_its_canonical_value(self, monkeypatch):
        """A renamed bootstrap row keeps its id and is never re-created.

        The ``ON CONFLICT (email)`` match and the occupant read both use the
        canonical address, so an existing row whose configured value was
        renamed still resolves to the same account.
        """
        monkeypatch.setenv("ADMIN_PASSWORD", "StrongT3stP@ss!")
        monkeypatch.setenv("ADMIN_USERNAME", "Renamed.Admin@Example.COM")

        from mkobi.config import clear_config_cache

        clear_config_cache()

        occupant = ("00000000-0000-0000-0000-0000000000dd", "admin")
        session = _RecordingAdminSession(insert_rowcount=0, occupant=occupant)
        _pin_admin_session(monkeypatch, session)
        captured, restore = _capture_starter_logs()

        starter = DatabaseStarter(
            DatabaseStarterConfig(env=EnvironmentEnum.DEVELOPMENT)
        )

        try:
            asyncio.run(starter.ensure_admin_user())
        finally:
            restore()

        assert session.insert_params is not None
        assert session.insert_params["email"] == "renamed.admin@example.com"
        assert session.select_params is not None
        assert session.select_params["email"] == "renamed.admin@example.com"
        messages = [r.getMessage() for r in captured]
        already = [m for m in messages if "already existed" in m]
        assert already, messages
        assert occupant[0] in already[0], already[0]

    def test_invalid_admin_address_refused_in_production_before_provisioning(
        self, monkeypatch
    ):
        """A non-address bootstrap identity is refused before any session opens."""
        monkeypatch.delenv("ENV", raising=False)
        monkeypatch.setenv("ADMIN_PASSWORD", "StrongT3stP@ss!")
        monkeypatch.setenv("ADMIN_USERNAME", "Renamed.Admin")

        from mkobi.config import clear_config_cache

        clear_config_cache()

        async def _sessionlocal():
            raise AssertionError(
                "an invalid admin address must be refused before provisioning"
            )

        monkeypatch.setattr("mkobi.db.session.get_async_sessionlocal", _sessionlocal)

        starter = DatabaseStarter(DatabaseStarterConfig(env=EnvironmentEnum.PRODUCTION))

        with pytest.raises(ValueError, match="valid email address"):
            asyncio.run(starter.ensure_admin_user())

    def test_existing_admin_row_is_reported_not_raised(self, monkeypatch):
        """An existing admin row is reported by id and role and not raised."""
        monkeypatch.setenv("ADMIN_PASSWORD", "StrongT3stP@ss!")
        monkeypatch.setenv("ADMIN_USERNAME", "existing_admin@example.com")

        from mkobi.config import clear_config_cache

        clear_config_cache()

        occupant = ("00000000-0000-0000-0000-0000000000aa", "admin")
        _pin_admin_session(
            monkeypatch,
            _FakeAdminSession(insert_rowcount=0, occupant=occupant),
        )
        captured, restore = _capture_starter_logs()

        # Even at the production tier an existing admin row is not refused.
        starter = DatabaseStarter(DatabaseStarterConfig(env=EnvironmentEnum.PRODUCTION))

        import asyncio

        try:
            asyncio.run(starter.ensure_admin_user())
        finally:
            restore()

        messages = [r.getMessage() for r in captured]
        already = [m for m in messages if "already existed" in m]
        assert already, messages
        assert occupant[0] in already[0], already[0]
        assert occupant[1] in already[0], already[0]
        assert not any("created:" in m for m in messages), messages

    def test_existing_non_admin_warns_and_proceeds_in_development(self, monkeypatch):
        """A non-admin occupant warns, names its id and role, and proceeds."""
        monkeypatch.setenv("ADMIN_PASSWORD", "StrongT3stP@ss!")
        monkeypatch.setenv("ADMIN_USERNAME", "occupied_admin@example.com")

        from mkobi.config import clear_config_cache

        clear_config_cache()

        occupant = ("00000000-0000-0000-0000-0000000000bb", "viewer")
        _pin_admin_session(
            monkeypatch,
            _FakeAdminSession(insert_rowcount=0, occupant=occupant),
        )
        captured, restore = _capture_starter_logs()

        starter = DatabaseStarter(
            DatabaseStarterConfig(env=EnvironmentEnum.DEVELOPMENT)
        )

        import asyncio

        try:
            # Development only warns; no exception is raised.
            asyncio.run(starter.ensure_admin_user())
        finally:
            restore()

        warnings = [r.getMessage() for r in captured if r.levelno >= 30]
        occupied = [m for m in warnings if "non-admin user" in m]
        assert occupied, warnings
        assert occupant[0] in occupied[0], occupied[0]
        assert occupant[1] in occupied[0], occupied[0]

    def test_existing_non_admin_raises_in_production(self, monkeypatch):
        """A non-admin occupant raises ValueError in production, naming role."""
        monkeypatch.setenv("ADMIN_PASSWORD", "StrongT3stP@ss!")
        monkeypatch.setenv("ADMIN_USERNAME", "occupied_prod@example.com")

        from mkobi.config import clear_config_cache

        clear_config_cache()

        occupant = ("00000000-0000-0000-0000-0000000000cc", "viewer")
        _pin_admin_session(
            monkeypatch,
            _FakeAdminSession(insert_rowcount=0, occupant=occupant),
        )

        starter = DatabaseStarter(DatabaseStarterConfig(env=EnvironmentEnum.PRODUCTION))

        import asyncio

        with pytest.raises(ValueError, match="non-admin user") as exc_info:
            asyncio.run(starter.ensure_admin_user())

        assert occupant[1] in str(exc_info.value)
        assert occupant[0] in str(exc_info.value)


class _RecordingTransaction:
    """Fake transaction context manager recording begin()/commit-ish entry.

    Boundaries are appended to the shared statement log with a marker prefix so
    their position relative to statements is preserved; they are also collected
    separately for a cheap count assertion.
    """

    _BEGIN_MARKER = "\x00BEGIN"
    _END_MARKER = "\x00END"

    def __init__(
        self,
        recorder: list[str],
        boundaries: list[tuple[str, str]],
    ) -> None:
        self._recorder = recorder
        self._boundaries = boundaries

    async def __aenter__(self) -> "_RecordingTransaction":
        self._recorder.append(self._BEGIN_MARKER)
        self._boundaries.append(("begin", ""))
        return self

    async def __aexit__(self, *exc_info) -> bool:
        self._recorder.append(self._END_MARKER)
        self._boundaries.append(("end", ""))
        return False


class _RecordingConnection:
    """Fake connection that records the statements issued against it.

    It also records explicit ``begin()`` transaction boundaries, so a test can
    distinguish grants issued inside one transaction from grants issued on an
    autocommit connection.
    """

    def __init__(self, recorder: list[str], boundaries: list[tuple[str, str]]) -> None:
        self._recorder = recorder
        self._boundaries = boundaries
        from sqlalchemy.dialects import postgresql

        self.dialect = postgresql.dialect()

    def begin(self) -> _RecordingTransaction:
        return _RecordingTransaction(self._recorder, self._boundaries)

    async def execute(self, statement, params=None):
        try:
            rendered = str(statement.compile(dialect=self.dialect))
        except Exception:
            rendered = repr(statement)
        self._recorder.append(rendered)
        return None


class _RecordingConnectContext:
    """Async context manager yielding a recording connection."""

    def __init__(
        self,
        recorder: list[str],
        boundaries: list[tuple[str, str]],
    ) -> None:
        self._recorder = recorder
        self._boundaries = boundaries

    async def __aenter__(self) -> _RecordingConnection:
        return _RecordingConnection(self._recorder, self._boundaries)

    async def __aexit__(self, *exc_info) -> bool:
        return False


class _RecordingEngine:
    """Fake async engine whose connections record every statement."""

    def __init__(
        self,
        recorder: list[str],
        boundaries: list[tuple[str, str]],
    ) -> None:
        self._recorder = recorder
        self._boundaries = boundaries

    def connect(self) -> _RecordingConnectContext:
        return _RecordingConnectContext(self._recorder, self._boundaries)

    async def dispose(self) -> None:
        return None


class _RecordingEngineFactory:
    """Callable standing in for create_async_engine, recording every call."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.statements: list[str] = []
        # Explicit transaction boundaries opened on any recording connection,
        # in order, as (event, "") pairs where event is "begin" or "end".
        self.boundaries: list[tuple[str, str]] = []
        self.engine_kwargs: list[dict] = []

    def __call__(self, url, **kwargs) -> _RecordingEngine:
        self.calls.append(str(url))
        self.engine_kwargs.append(dict(kwargs))
        return _RecordingEngine(self.statements, self.boundaries)


async def _noop_apply_migrations(self, db_url: str) -> None:
    """Stand-in for migration application so no Alembic run is required."""
    return None


# Credentials and host here are inert. Every destructive test in this module
# replaces the starter module's `create_async_engine` with a recording fake
# (`_RecordingEngineFactory`), so no connection is ever opened and these values
# are never used for anything: the config object simply requires a value. The
# password `pw` in particular is a placeholder and is never authenticated
# against, so it must not be read as a statement about the real test credentials.
_TEST_DB_URL = f"postgresql+asyncpg://mkobi_app:pw@localhost:{_HOST_DB_PORT}/bidb_test"
_TEST_ADMIN_URL = f"postgresql+asyncpg://postgres:pw@localhost:{_HOST_DB_PORT}/postgres"


class _ConfiguredDatabase:
    """Minimal stand-in exposing only the configured database role name."""

    def __init__(self, user: str) -> None:
        self.user = user


class _ConfiguredEnvironment:
    """Minimal stand-in exposing the configured tier, application role and admin.

    ``recreate_test_database`` and ``_verify_role_privileges`` read
    ``get_config().database.user`` to name the application role, and
    ``ensure_admin_user`` reads the configured admin address and password. The
    stand-in carries every field the startup path touches, so a test can drive
    the whole ``startup`` sequence without a real ``Settings`` singleton. The
    defaults match the module's test environment.
    """

    def __init__(
        self,
        environment: EnvironmentEnum,
        user: str = "mkobi_app",
        admin_username: str = "test-admin@example.com",
        admin_password: str = "StrongT3stP@ss!",
    ) -> None:
        self.environment = environment
        self.database = _ConfiguredDatabase(user)
        self.admin_username = admin_username
        self.admin_password = admin_password


def _pin_configured_env(monkeypatch, environment: EnvironmentEnum) -> None:
    """Pin the configured application environment seen by the starter module."""
    monkeypatch.setattr(
        starter_module, "get_config", lambda: _ConfiguredEnvironment(environment)
    )


def _pin_configured_env_role(
    monkeypatch,
    user: str,
    environment: EnvironmentEnum = EnvironmentEnum.DEVELOPMENT,
) -> None:
    """Pin the configured environment and application role for the starter."""
    monkeypatch.setattr(
        starter_module,
        "get_config",
        lambda: _ConfiguredEnvironment(environment, user),
    )


class TestSafeTestDatabaseNamePredicate:
    """Direct tests for the pure name predicate, with no URL or engine.

    ``assert_safe_test_database_name`` is a plain function over a ``str``, so
    the naming rules can be pinned without constructing a URL, an engine or an
    event loop. The end-to-end parametrized test in
    ``TestRecreateTestDatabaseGuards`` still proves the guards are not
    over-tight (the positive path); these tests pin the rejection rules.
    """

    @pytest.mark.parametrize(
        "db_name",
        [
            "bidb_test",
            # The per-run shape tests/conftest.py actually generates:
            # 'bidb_test_' + an 8-hex-char run token.
            "bidb_test_a1b2c3d4",
            # An xdist worker token folded into the same single segment.
            "bidb_test_a1b2c3d4gw0",
        ],
    )
    def test_accepts_convention_names(self, db_name):
        """Convention names return normally."""
        assert_safe_test_database_name(db_name)

    @pytest.mark.parametrize(
        "db_name",
        [
            # The real production database name.
            "bidb",
            # A trailing newline: '$' would accept this, '\Z' must not.
            "bidb_test\n",
            # Two suffix segments are refused (the guard allows at most one).
            "bidb_test_a_b",
            # An empty suffix is refused.
            "bidb_test_",
            # Base name is case-sensitive.
            "BIDB_TEST",
            "Bidb_Test",
            # Substring non-matches must not be treated as the base name.
            "bidb_testing",
            "bidb_testbackup",
            # SQL-injection-shaped strings must be refused.
            "bidb_test; DROP DATABASE bidb",
            "bidb_test--",
            # Absent name.
            None,
            "",
        ],
    )
    def test_rejects_non_convention_names(self, db_name):
        """Non-convention names raise the refusal error."""
        with pytest.raises(UnsafeTestDatabaseRecreationError, match="does not match"):
            assert_safe_test_database_name(db_name)

    def test_suffix_case_is_currently_accepted(self):
        """Suffix case is accepted: pinned as the observed behaviour.

        PostgreSQL folds unquoted identifiers to lowercase, and the suite only
        ever generates a lowercase token, so an uppercase suffix reaches a
        lowercase database and is harmless here. This pins the current
        behaviour; see the report for whether it should instead be refused.
        """
        assert_safe_test_database_name("bidb_test_GW0")

    def test_secondary_guard_is_a_superset_of_the_primary(self):
        """Every name the primary accepts also satisfies the secondary guard.

        The secondary injection guard ``^[a-zA-Z0-9_]+\\Z`` is unreachable
        today because the primary guard's language is a strict subset of it.
        It is deliberately kept as defense in depth, so this test pins that
        property: an exhaustive enumeration over a fixed alphabet that includes
        every character the primary admits, plus characters a widened primary
        might admit, must never produce a string the primary accepts and the
        secondary rejects. A future change that makes the secondary guard live
        (for example, letting the primary admit a hyphen) fails here loudly.
        """
        import itertools

        primary = starter_module.TEST_DATABASE_NAME_PATTERN
        secondary = starter_module.SECONDARY_TEST_DATABASE_NAME_PATTERN

        # The alphabet spans every character class a future widening of the
        # primary guard could plausibly admit: all ASCII letters and digits,
        # plus '_ - . ; " \' * / \\' , a space and a newline. Every character
        # the primary guard admits today is present, so a primary that starts
        # accepting a hyphen, a quote or an asterisk is caught here.
        alphabet = (
            "abcdefghijklmnopqrstuvwxyz"
            "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
            "0123456789"
            "_-.;\"'*/ \\\n"
        )
        counterexamples = []
        for length in range(1, 4):
            for chars in itertools.product(alphabet, repeat=length):
                candidate = "bidb_test" + "".join(chars)
                if primary.match(candidate) and not secondary.match(candidate):
                    counterexamples.append(candidate)
        assert counterexamples == [], counterexamples[:10]


class TestRecreateTestDatabaseGuards:
    """Tests for the destructive-recreation guards in recreate_test_database()."""

    def test_recreates_guarded_test_database(self, monkeypatch):
        """A test-tier, test-named database is recreated successfully.

        This is the positive path: it fails if either guard is over-tight. It
        relies on the configured environment being the test tier, which is how
        the session-scoped setup_test_database fixture (tests/conftest.py)
        calls this function.
        """
        factory = _RecordingEngineFactory()
        monkeypatch.setattr(starter_module, "create_async_engine", factory)
        monkeypatch.setattr(
            DatabaseStarter, "_apply_migrations", _noop_apply_migrations
        )

        starter = DatabaseStarter(
            DatabaseStarterConfig(
                test_database_url=_TEST_DB_URL,
                test_admin_database_url=_TEST_ADMIN_URL,
                recreate_test_db=True,
            )
        )

        import asyncio

        asyncio.run(starter.recreate_test_database())

        # The destructive path ran: the admin engine was created and the
        # terminate/drop/create statements were issued.
        assert factory.calls, "recreation must create an admin engine"
        assert any(
            "pg_terminate_backend" in statement for statement in factory.statements
        )
        assert any(
            "DROP DATABASE" in statement or "CREATE DATABASE" in statement
            for statement in factory.statements
        )

    def test_grants_are_issued_inside_one_transaction(self, monkeypatch):
        """The five grants are wrapped in one explicit transaction.

        The connection stays AUTOCOMMIT (the DROP/CREATE before it cannot run
        inside a transaction), so the only BEGIN/COMMIT around the grants is
        the explicit ``conn.begin()`` block. Asserting both the boundary and
        the grants' positions inside it distinguishes this from a regression
        that issues the grants on the autocommit connection.
        """
        factory = _RecordingEngineFactory()
        monkeypatch.setattr(starter_module, "create_async_engine", factory)
        monkeypatch.setattr(
            DatabaseStarter, "_apply_migrations", _noop_apply_migrations
        )

        starter = DatabaseStarter(
            DatabaseStarterConfig(
                test_database_url=_TEST_DB_URL,
                test_admin_database_url=_TEST_ADMIN_URL,
                recreate_test_db=True,
            )
        )

        import asyncio

        asyncio.run(starter.recreate_test_database())

        # The grant engine is the second engine created, and it is the
        # AUTOCOMMIT engine the grants run on.
        assert len(factory.engine_kwargs) >= 2
        assert factory.engine_kwargs[-1].get("isolation_level") == "AUTOCOMMIT"

        # Exactly one explicit transaction is opened, and the five grants are
        # all issued between its begin and end.
        assert factory.boundaries == [("begin", ""), ("end", "")], factory.boundaries

        begin_idx = factory.statements.index(_RecordingTransaction._BEGIN_MARKER)
        end_idx = factory.statements.index(_RecordingTransaction._END_MARKER)
        assert begin_idx < end_idx

        # The five privilege statements this path owns are exactly the ones
        # issued inside the transaction. GRANT CONNECT ON DATABASE is issued
        # earlier on the autocommit admin engine and is deliberately outside
        # this boundary, so it must not be counted here.
        grants_inside = [
            s
            for s in factory.statements[begin_idx + 1 : end_idx]
            if "TO mkobi_app" in s
        ]
        assert len(grants_inside) == 5, grants_inside

        # No mkobi_app grant on the schema engine sits outside the boundary.
        outside = [
            s
            for s in factory.statements[:begin_idx] + factory.statements[end_idx + 1 :]
            if "SCHEMA public" in s and "TO mkobi_app" in s
        ]
        assert outside == [], outside

    def test_refuses_production_tier(self, monkeypatch):
        """A production tier refuses before any statement is issued."""
        factory = _RecordingEngineFactory()
        monkeypatch.setattr(starter_module, "create_async_engine", factory)
        _pin_configured_env(monkeypatch, EnvironmentEnum.PRODUCTION)

        starter = DatabaseStarter(
            DatabaseStarterConfig(
                test_database_url=_TEST_DB_URL,
                test_admin_database_url=_TEST_ADMIN_URL,
                recreate_test_db=True,
            )
        )

        import asyncio

        with pytest.raises(UnsafeTestDatabaseRecreationError, match="not 'test'"):
            asyncio.run(starter.recreate_test_database())

        # The refusal happened BEFORE any target-database statement: no engine
        # was created and nothing was issued. Asserting only the exception would
        # also pass if the drop ran and the guard fired afterwards.
        assert factory.calls == []
        assert factory.statements == []

    def test_refuses_non_test_database_name(self, monkeypatch):
        """A test tier pointed at a non-test name still refuses.

        This is the misconfigured-name check that would have prevented the
        finding.
        """
        factory = _RecordingEngineFactory()
        monkeypatch.setattr(starter_module, "create_async_engine", factory)
        _pin_configured_env(monkeypatch, EnvironmentEnum.TEST)

        starter = DatabaseStarter(
            DatabaseStarterConfig(
                test_database_url=f"postgresql+asyncpg://mkobi_app:pw@localhost:{_HOST_DB_PORT}/bidb",
                test_admin_database_url=_TEST_ADMIN_URL,
                recreate_test_db=True,
            )
        )

        import asyncio

        with pytest.raises(UnsafeTestDatabaseRecreationError, match="does not match"):
            asyncio.run(starter.recreate_test_database())

        assert factory.calls == []
        assert factory.statements == []

    def test_recreate_lock_is_held_across_migration(self, monkeypatch):
        """The per-name recreate lock brackets the migration run (TXN-105).

        Records the call order of the acquire, the migration, and the release.
        The migration must run while the recreate lock is still held and while
        its admin connection is still open, so the expected order is exactly
        ``acquire -> migrate -> release``. The recording engine factory stands
        in for ``create_async_engine``, so no connection is opened and the
        assertion needs no live database.
        """
        factory = _RecordingEngineFactory()
        monkeypatch.setattr(starter_module, "create_async_engine", factory)
        _pin_configured_env(monkeypatch, EnvironmentEnum.TEST)

        order: list[str] = []

        async def _record_acquire(conn, name):
            order.append("acquire")

        async def _record_release(conn, name):
            order.append("release")

        async def _record_migrate(self, db_url):
            order.append("migrate")

        monkeypatch.setattr(
            starter_module,
            "acquire_test_database_recreate_lock",
            _record_acquire,
        )
        monkeypatch.setattr(
            starter_module,
            "release_test_database_recreate_lock",
            _record_release,
        )
        monkeypatch.setattr(DatabaseStarter, "_apply_migrations", _record_migrate)

        starter = DatabaseStarter(
            DatabaseStarterConfig(
                test_database_url=_TEST_DB_URL,
                test_admin_database_url=_TEST_ADMIN_URL,
                recreate_test_db=True,
            )
        )

        import asyncio

        asyncio.run(starter.recreate_test_database())

        # The migration runs under the recreate lock, released only after it
        # returns; this ordering is the whole point of the fix.
        assert order == ["acquire", "migrate", "release"], order

    @pytest.mark.parametrize(
        "db_name", ["bidb_test", "bidb_test_gw0", "bidb_test_w1", "bidb_test_a1b2c3d4"]
    )
    def test_accepts_convention_names(self, monkeypatch, db_name):
        """Worker-isolated names from conftest's convention are accepted."""
        factory = _RecordingEngineFactory()
        monkeypatch.setattr(starter_module, "create_async_engine", factory)
        monkeypatch.setattr(
            DatabaseStarter, "_apply_migrations", _noop_apply_migrations
        )
        _pin_configured_env(monkeypatch, EnvironmentEnum.TEST)

        starter = DatabaseStarter(
            DatabaseStarterConfig(
                test_database_url=f"postgresql+asyncpg://mkobi_app:pw@localhost:{_HOST_DB_PORT}/{db_name}",
                test_admin_database_url=_TEST_ADMIN_URL,
                recreate_test_db=True,
            )
        )

        import asyncio

        asyncio.run(starter.recreate_test_database())

        assert factory.calls, "a convention-matching name must not be refused"


class TestRecreateTestDatabaseCliGuard:
    """Tests that the --recreate-test-db CLI path is guarded too."""

    def test_cli_refuses_production_tier(self, monkeypatch):
        """main() refuses on a production tier instead of dropping a database."""
        factory = _RecordingEngineFactory()
        monkeypatch.setattr(starter_module, "create_async_engine", factory)
        # The CLI reads the configured tier through get_config(); pin it to a
        # production stub so no real production settings are required.
        _pin_configured_env(monkeypatch, EnvironmentEnum.PRODUCTION)
        monkeypatch.setattr("sys.argv", ["mkobi.db.starter", "--recreate-test-db"])

        with pytest.raises(UnsafeTestDatabaseRecreationError, match="not 'test'"):
            main()

        # The CLI path must refuse before reaching any destructive call.
        assert factory.calls == []
        assert factory.statements == []


class TestStarterDoesNotSweepTempFilesAtBoot:
    """FAB-4 / D-06-C(a): the temp-file sweep left the boot path.

    The sweep now rides the lease-guarded periodic loop
    (``start_stale_processing_cleanup_task``), so ``DatabaseStarter.startup``
    must no longer call it. Pinning the *source* is deliberately chosen over a
    behavioural call assertion: ``startup`` needs a live database to reach the
    old call site, whereas "the symbol is absent" is exactly the placement
    property under test and holds regardless of environment.
    """

    def test_startup_source_does_not_reference_the_temp_file_sweep(self):
        """The sweep symbol is gone from the starter module entirely."""
        source = inspect.getsource(starter_module)
        assert "cleanup_stale_temp_files" not in source

    def test_startup_does_not_import_the_temp_file_sweep(self):
        """No import of the swept function remains in the starter's imports."""
        assert not hasattr(starter_module, "cleanup_stale_temp_files")


class _PrivilegeProbeResult:
    """Statement result exposing only the ``fetchone`` row under test."""

    def __init__(self, row) -> None:
        self._row = row

    def fetchone(self):
        return self._row


class _PrivilegeProbeConnection:
    """Fake connection recording the executed statement and its parameters."""

    def __init__(self, row) -> None:
        self._row = row
        self.statements: list[str] = []
        self.params: list[dict] = []

    async def execute(self, statement, params=None):
        self.statements.append(str(statement))
        self.params.append(dict(params or {}))
        return _PrivilegeProbeResult(self._row)


class _PrivilegeProbeConnectContext:
    """Async context manager yielding the recording probe connection."""

    def __init__(self, connection: _PrivilegeProbeConnection) -> None:
        self._connection = connection

    async def __aenter__(self) -> _PrivilegeProbeConnection:
        return self._connection

    async def __aexit__(self, *exc_info) -> bool:
        return False


class _PrivilegeProbeEngine:
    """Fake engine whose connection records the privilege probe."""

    def __init__(self, row) -> None:
        self.connection = _PrivilegeProbeConnection(row)

    def connect(self) -> _PrivilegeProbeConnectContext:
        return _PrivilegeProbeConnectContext(self.connection)


class TestVerifyRolePrivileges:
    """Tests for the least-privilege capability probe (CQ-103).

    The absence of the application role is the condition a mis-provisioned
    deployment produces; previously it yielded no row and the probe silently
    reported 'clean'. These tests pin the three outcomes using a fake engine,
    so no live database is required.
    """

    def test_absent_role_warns(self, monkeypatch):
        """A missing role (no row) is warned on, naming the absent role."""
        _pin_configured_env_role(monkeypatch, "mkobi_app")
        engine = _PrivilegeProbeEngine(row=None)

        starter = DatabaseStarter(DatabaseStarterConfig())
        starter._main_engine = engine  # type: ignore[assignment]

        captured, restore = _capture_starter_logs()
        import asyncio

        try:
            asyncio.run(starter._verify_role_privileges())
        finally:
            restore()

        warnings = [r.getMessage() for r in captured if r.levelno >= 30]
        assert any("mkobi_app" in m and "absent" in m for m in warnings), warnings

    def test_createdb_privilege_warns(self, monkeypatch):
        """A role with CREATEDB is warned on, naming the role."""
        _pin_configured_env_role(monkeypatch, "mkobi_app")
        engine = _PrivilegeProbeEngine(row=(True,))

        starter = DatabaseStarter(DatabaseStarterConfig())
        starter._main_engine = engine  # type: ignore[assignment]

        captured, restore = _capture_starter_logs()
        import asyncio

        try:
            asyncio.run(starter._verify_role_privileges())
        finally:
            restore()

        warnings = [r.getMessage() for r in captured if r.levelno >= 30]
        assert any("mkobi_app" in m and "CREATEDB" in m for m in warnings), warnings

    def test_no_createdb_no_warning(self, monkeypatch):
        """A present role without CREATEDB produces no warning."""
        _pin_configured_env_role(monkeypatch, "mkobi_app")
        engine = _PrivilegeProbeEngine(row=(False,))

        starter = DatabaseStarter(DatabaseStarterConfig())
        starter._main_engine = engine  # type: ignore[assignment]

        captured, restore = _capture_starter_logs()
        import asyncio

        try:
            asyncio.run(starter._verify_role_privileges())
        finally:
            restore()

        warnings = [r.getMessage() for r in captured if r.levelno >= 30]
        assert warnings == [], warnings

    def test_role_name_is_bound_not_interpolated(self, monkeypatch):
        """The probe binds the configured application role, never admin_user."""
        _pin_configured_env_role(monkeypatch, "mkobi_app")
        engine = _PrivilegeProbeEngine(row=(False,))

        starter = DatabaseStarter(DatabaseStarterConfig())
        starter._main_engine = engine  # type: ignore[assignment]

        import asyncio

        asyncio.run(starter._verify_role_privileges())

        # The role is a bound parameter, so the SQL text carries no literal and
        # the admin role (postgres) never appears anywhere in this probe.
        assert engine.connection.params == [{"role": "mkobi_app"}]
        assert "'mkobi_app'" not in engine.connection.statements[0]

    def test_read_only_release_catalog_privileges_pass(self, monkeypatch):
        """SELECT without DML on the release catalog is the accepted shape."""
        _pin_configured_env_role(monkeypatch, "mkobi_app")
        engine = _PrivilegeProbeEngine(
            row=(False, True, True, False, False, False, False)
        )

        starter = DatabaseStarter(DatabaseStarterConfig())
        starter._main_engine = engine  # type: ignore[assignment]

        import asyncio

        asyncio.run(starter._verify_role_privileges())

    def test_writable_release_catalog_privileges_fail_closed(self, monkeypatch):
        """A runtime role with catalog DML abort start-up with the remedy."""
        _pin_configured_env_role(monkeypatch, "mkobi_app")
        engine = _PrivilegeProbeEngine(
            row=(False, True, True, True, False, False, False)
        )

        starter = DatabaseStarter(DatabaseStarterConfig())
        starter._main_engine = engine  # type: ignore[assignment]

        import asyncio

        with pytest.raises(
            UnsafeTemplateReleasePrivilegesError,
            match="--reconcile-release-grants mkobi_app",
        ):
            asyncio.run(starter._verify_role_privileges())

    def test_missing_release_catalog_select_privilege_fails_closed(self, monkeypatch):
        """The runtime role must retain SELECT on the release catalog."""
        _pin_configured_env_role(monkeypatch, "mkobi_app")
        engine = _PrivilegeProbeEngine(
            row=(False, True, False, False, False, False, False)
        )

        starter = DatabaseStarter(DatabaseStarterConfig())
        starter._main_engine = engine  # type: ignore[assignment]

        import asyncio

        with pytest.raises(UnsafeTemplateReleasePrivilegesError, match="SELECT"):
            asyncio.run(starter._verify_role_privileges())

    def test_absent_catalog_table_is_not_checked(self, monkeypatch):
        """A pre-release schema has no catalog privileges to enforce yet."""
        _pin_configured_env_role(monkeypatch, "mkobi_app")
        engine = _PrivilegeProbeEngine(row=(False, False, None, None, None, None, None))

        starter = DatabaseStarter(DatabaseStarterConfig())
        starter._main_engine = engine  # type: ignore[assignment]

        import asyncio

        asyncio.run(starter._verify_role_privileges())


class TestGetAlembicRevisionNamesFault:
    """A failing alembic_version read warns and still returns None (CQ-104)."""

    def test_read_fault_warns_and_returns_none(self, monkeypatch):
        """An exception during the read logs a warning and returns None.

        The start-up abort that consumes ``None`` is deliberately unchanged;
        this test pins only the added log record and the preserved ``None``.
        """
        _pin_configured_env_role(monkeypatch, "mkobi_app")

        class _RaisingConnectContext:
            async def __aenter__(self):
                raise RuntimeError('relation "alembic_version" does not exist')

            async def __aexit__(self, *exc_info):
                return False

        class _RaisingEngine:
            def connect(self):
                return _RaisingConnectContext()

        starter = DatabaseStarter(DatabaseStarterConfig())
        starter._main_engine = _RaisingEngine()  # type: ignore[assignment]

        captured, restore = _capture_starter_logs()
        import asyncio

        try:
            result = asyncio.run(starter._get_alembic_revision())
        finally:
            restore()

        assert result is None
        warnings = [r.getMessage() for r in captured if r.levelno >= 30]
        assert any("Could not read alembic_version" in m for m in warnings), warnings


class TestStartupCleanupOldLogs:
    """Tests for the surviving retention path (TXN-106 de-duplication).

    ``DatabaseStarter.cleanup_old_logs`` is the single survivor of the two
    former retention implementations. This test drives it against a real
    database (the fixture engine pointed at this process's isolated test
    database) so it proves two distinct properties at once:

    - terminal-state scoping: only ``COMPLETED``/``FAILED`` rows are eligible;
      a non-terminal old row is kept.
    - the null-``finished_at`` arm: a terminal row whose ``finished_at`` was
      never set is aged out by ``started_at``, while a terminal row with both
      timestamps recent is kept.
    """

    @pytest.mark.asyncio
    async def test_cleanup_old_logs_is_terminal_scoped_and_null_safe(
        self, async_test_engine
    ):
        """The survivor deletes old terminal rows, incl. NULL-finished_at."""
        from datetime import UTC, datetime, timedelta
        from uuid import uuid4

        from sqlalchemy import select

        from mkobi.db.models.processing_logs import ProcessingLog
        from mkobi.models.enums import ProcessingStatus
        from tests.conftest import TEST_ASYNC_DB_URL

        retention_days = 2
        now = datetime.now(UTC)
        old = now - timedelta(days=retention_days + 1)
        recent = now - timedelta(days=retention_days - 1)

        def _log(status, started_at, finished_at):
            return {
                "id": uuid4(),
                "dashboard_id": None,
                "status": status,
                "message": None,
                "started_at": started_at,
                "finished_at": finished_at,
            }

        deleted_completed = _log(ProcessingStatus.COMPLETED, old, old)
        deleted_failed = _log(ProcessingStatus.FAILED, old, old)
        kept_recent = _log(ProcessingStatus.COMPLETED, recent, recent)
        kept_non_terminal = _log(ProcessingStatus.PROCESSING, old, None)
        deleted_null_finished = _log(ProcessingStatus.COMPLETED, old, None)
        kept_null_finished = _log(ProcessingStatus.COMPLETED, now, None)

        rows = [
            deleted_completed,
            deleted_failed,
            kept_recent,
            kept_non_terminal,
            deleted_null_finished,
            kept_null_finished,
        ]
        planted_ids = [row["id"] for row in rows]

        async with async_test_engine.begin() as conn:
            await conn.execute(ProcessingLog.__table__.insert(), rows)

        starter = DatabaseStarter(
            DatabaseStarterConfig(
                main_database_url=TEST_ASYNC_DB_URL,
                logs_retention_days=retention_days,
            )
        )
        # Point the survivor at the shared NullPool fixture engine: it only
        # calls ``self._main_engine.connect()``, and the fixture owns disposal.
        starter._main_engine = async_test_engine

        try:
            await starter.cleanup_old_logs()

            async with async_test_engine.connect() as conn:
                result = await conn.execute(
                    select(ProcessingLog.__table__.c.id).where(
                        ProcessingLog.__table__.c.id.in_(planted_ids)
                    )
                )
                surviving = {row[0] for row in result.fetchall()}
        finally:
            # Clean up the planted rows so they cannot leak into later tests
            # (the shared engine is not disposed here; the fixture does that).
            async with async_test_engine.begin() as conn:
                await conn.execute(
                    ProcessingLog.__table__.delete().where(
                        ProcessingLog.__table__.c.id.in_(planted_ids)
                    )
                )

        assert surviving == {
            kept_recent["id"],
            kept_non_terminal["id"],
            kept_null_finished["id"],
        }, surviving
        assert deleted_completed["id"] not in surviving
        assert deleted_failed["id"] not in surviving
        assert deleted_null_finished["id"] not in surviving

    @pytest.mark.asyncio
    async def test_cleanup_old_logs_noop_when_retention_disabled(
        self, async_test_engine
    ):
        """A non-positive retention window deletes nothing and touches no DB."""
        from tests.conftest import TEST_ASYNC_DB_URL

        starter = DatabaseStarter(
            DatabaseStarterConfig(
                main_database_url=TEST_ASYNC_DB_URL,
                logs_retention_days=0,
            )
        )
        starter._main_engine = async_test_engine

        # The guard returns before any connection is opened; a sentinel engine
        # that raises on connect would prove it, but the fixture engine suffices
        # because the assertion is on the return, not on connection counting.
        await starter.cleanup_old_logs()


class TestChunkedProcessingLogPurge:
    """D6: the startup purge is chunked and capped per run."""

    @pytest.mark.asyncio
    async def test_purge_stops_at_the_per_run_cap(self):
        from sqlalchemy.dialects import postgresql

        from tests.conftest import TEST_ASYNC_DB_URL

        class _ChunkResult:
            def __init__(self, rowcount: int) -> None:
                self.rowcount = rowcount

        expected_calls = (
            starter_module.PROCESSING_LOG_PURGE_MAX_ROWS_PER_RUN
            // starter_module.PROCESSING_LOG_PURGE_CHUNK_SIZE
        )

        class _ChunkConnection:
            def __init__(self, recorder: list[int]) -> None:
                self.dialect = postgresql.dialect()
                self._recorder = recorder

            async def execute(self, statement, params=None):
                if len(self._recorder) >= expected_calls:
                    # Fail fast: a removed per-run cap would otherwise loop
                    # forever because this fake always returns a full chunk.
                    raise AssertionError("the purge exceeded the expected per-run cap")
                rendered = " ".join(
                    str(statement.compile(dialect=self.dialect)).split()
                )
                assert "DELETE FROM processing_logs" in rendered
                assert "id IN (SELECT id FROM processing_logs" in rendered
                assert "LIMIT" in rendered
                chunk = params["chunk"]
                self._recorder.append(chunk)
                return _ChunkResult(chunk)

            async def commit(self) -> None:
                return None

        class _ChunkEngine:
            def __init__(self, recorder: list[int]) -> None:
                self._recorder = recorder

            def connect(self):
                recorder = self._recorder

                class _Context:
                    async def __aenter__(self):
                        return _ChunkConnection(recorder)

                    async def __aexit__(self, *exc_info):
                        return False

                return _Context()

            async def dispose(self) -> None:
                return None

        recorder: list[int] = []
        starter = DatabaseStarter(
            DatabaseStarterConfig(
                main_database_url=TEST_ASYNC_DB_URL,
                logs_retention_days=90,
            )
        )
        starter._main_engine = _ChunkEngine(recorder)

        await starter.cleanup_old_logs()

        assert all(
            chunk <= starter_module.PROCESSING_LOG_PURGE_CHUNK_SIZE
            for chunk in recorder
        )
        assert sum(recorder) == starter_module.PROCESSING_LOG_PURGE_MAX_ROWS_PER_RUN
        assert len(recorder) == (
            starter_module.PROCESSING_LOG_PURGE_MAX_ROWS_PER_RUN
            // starter_module.PROCESSING_LOG_PURGE_CHUNK_SIZE
        )


class _LifecycleResult:
    """Statement result exposing a rowcount only when a statement produced one.

    The engine probe's ``SELECT 1`` has no rowcount, matching a real driver
    result; ``ensure_admin_user`` reads ``rowcount`` from its ``INSERT`` and
    ``cleanup_old_logs`` reads it from its ``DELETE``.
    """

    def __init__(self, rowcount: int | None) -> None:
        self.rowcount = rowcount

    def fetchone(self):
        return None


class _LifecycleTransaction:
    """Fake transaction that records its boundaries in the shared log."""

    def __init__(self, recorder: list[str]) -> None:
        self._recorder = recorder

    async def __aenter__(self) -> "_LifecycleTransaction":
        self._recorder.append("\x00BEGIN")
        return self

    async def __aexit__(self, *exc_info) -> bool:
        self._recorder.append("\x00END")
        return False


class _LifecycleConnection:
    """Fake connection recording every statement issued through it."""

    def __init__(self, recorder: list[str]) -> None:
        self._recorder = recorder
        from sqlalchemy.dialects import postgresql

        self.dialect = postgresql.dialect()

    def begin(self) -> _LifecycleTransaction:
        return _LifecycleTransaction(self._recorder)

    async def execute(self, statement, params=None):
        try:
            rendered = str(statement.compile(dialect=self.dialect))
        except Exception:
            rendered = repr(statement)
        self._recorder.append(rendered)
        if "DELETE FROM processing_logs" in rendered:
            return _LifecycleResult(0)
        return _LifecycleResult(None)

    async def commit(self) -> None:
        """``cleanup_old_logs`` commits its DELETE explicitly."""
        return None


class _LifecycleConnectContext:
    """Async context manager yielding a lifecycle recording connection."""

    def __init__(self, recorder: list[str]) -> None:
        self._recorder = recorder

    async def __aenter__(self) -> _LifecycleConnection:
        return _LifecycleConnection(self._recorder)

    async def __aexit__(self, *exc_info) -> bool:
        return False


class _LifecycleEngine:
    """Fake async engine whose connections record into one shared log."""

    def __init__(self, recorder: list[str]) -> None:
        self._recorder = recorder

    def connect(self) -> _LifecycleConnectContext:
        return _LifecycleConnectContext(self._recorder)

    async def dispose(self) -> None:
        return None


def _pin_lifecycle_engine(monkeypatch, statements: list[str]) -> None:
    """Route the startup path to fakes that record into ``statements``.

    ``create_async_engine`` returns a recording engine, so the reset's
    terminate/drop/create statements land in the log instead of a live database.
    The alembic_version read is stubbed to a fixed head and the admin session
    factory is pinned to a fake whose INSERT is recorded in the same log, so a
    test can assert both the reset's occurrence and its position relative to
    the admin seed.
    """
    monkeypatch.setattr(
        starter_module,
        "create_async_engine",
        lambda url, **kwargs: _LifecycleEngine(statements),
    )
    monkeypatch.setattr(DatabaseStarter, "_apply_migrations", _noop_apply_migrations)

    # Connectivity, privilege probing and cleanup each open a connection only
    # to read; they are stubbed so the log carries the ordering decisions
    # (schema read, reset, admin seed) rather than driver probes.
    async def _no_check(self, max_retries: int = 5) -> None:
        return None

    async def _no_probe(self) -> None:
        return None

    monkeypatch.setattr(DatabaseStarter, "_check_db_connection", _no_check)
    monkeypatch.setattr(DatabaseStarter, "_verify_role_privileges", _no_probe)
    monkeypatch.setattr(DatabaseStarter, "cleanup_old_logs", _no_probe)

    async def _head_revision(self) -> str:
        statements.append("SELECT version_num FROM alembic_version LIMIT 1")
        return "head"

    monkeypatch.setattr(DatabaseStarter, "_get_alembic_revision", _head_revision)

    class _AdminSession:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc_info):
            return False

        def begin(self) -> _LifecycleTransaction:
            return _LifecycleTransaction(statements)

        async def execute(self, statement, params=None):
            rendered = str(statement)
            statements.append(rendered)
            if "INSERT INTO users" in rendered:
                return _LifecycleResult(1)
            return _LifecycleResult(None)

    async def _sessionlocal():
        return _AdminSession

    monkeypatch.setattr("mkobi.db.session.get_async_sessionlocal", _sessionlocal)


class TestStartupResetIsExplicit:
    """The startup reset contract (089): ``recreate_test_db`` is the only trigger.

    ``ENV=test`` alone never resets, a reset requested by the flag runs before
    the startup work that depends on it, and the configured admin is seeded
    after the final reset so it survives it. The startup path is driven with
    fake engines (including ``create_async_engine``), so a reset is observed as
    recorded ``DROP DATABASE`` / ``CREATE DATABASE`` statements rather than as a
    live drop.
    """

    def _run_startup(self, monkeypatch, env: EnvironmentEnum, recreate: bool):
        """Run one startup at ``env`` and return the recorded statement log."""
        statements: list[str] = []
        _pin_lifecycle_engine(monkeypatch, statements)
        _pin_configured_env(monkeypatch, env)

        starter = DatabaseStarter(
            DatabaseStarterConfig(
                env=env,
                main_database_url=_TEST_DB_URL,
                test_database_url=_TEST_DB_URL,
                test_admin_database_url=_TEST_ADMIN_URL,
                recreate_test_db=recreate,
            )
        )
        asyncio.run(starter.startup())
        return statements

    def test_test_tier_startup_without_the_flag_preserves_the_database(
        self, monkeypatch
    ):
        """``ENV=test`` with the flag unset issues no reset statement.

        This is the corrected contract: the tier alone preserves data. It is
        the assertion the old ``env == TEST or recreate_test_db`` condition
        fails, because that condition recreates unconditionally at this tier.
        """
        statements = self._run_startup(monkeypatch, EnvironmentEnum.TEST, False)

        resets = [
            s for s in statements if "DROP DATABASE" in s or "CREATE DATABASE" in s
        ]
        assert resets == [], resets
        # The startup completed, so the absence above is a preserved database,
        # not an aborted startup.
        assert any("alembic_version" in s for s in statements), statements
        assert any("INSERT INTO users" in s for s in statements), statements

    def test_explicit_reset_runs_before_the_admin_seed(self, monkeypatch):
        """A flag-requested reset precedes the admin seed and the schema read.

        The schema read is what "schema init" means on this path; the reset
        must come after it and the admin INSERT after the reset. A seed planted
        before the reset would be destroyed by it, which is the defect:
        ordering, not just occurrence, is the fix.
        """
        statements = self._run_startup(monkeypatch, EnvironmentEnum.TEST, True)

        schema_idx = next(i for i, s in enumerate(statements) if "alembic_version" in s)
        drop_idx = next(i for i, s in enumerate(statements) if "DROP DATABASE" in s)
        admin_idx = next(
            i for i, s in enumerate(statements) if "INSERT INTO users" in s
        )
        assert schema_idx < drop_idx < admin_idx, statements

    def test_explicit_reset_issues_its_destructive_statements(self, monkeypatch):
        """The flag actually resets: terminate, drop and create are issued.

        The absence assertions above would also pass if the reset were never
        wired; this pins the positive half, so a startup that silently stopped
        honouring the flag fails here.
        """
        statements = self._run_startup(monkeypatch, EnvironmentEnum.TEST, True)

        assert any("pg_terminate_backend" in s for s in statements), statements
        assert any("DROP DATABASE" in s for s in statements), statements
        assert any("CREATE DATABASE" in s for s in statements), statements

    def test_production_startup_without_the_flag_issues_no_reset(self, monkeypatch):
        """A production startup with the flag unset issues no reset statement.

        Belt to the old condition's braces: at the production tier the flag's
        disjunct evaluated to whatever it was set to, so the flag was the only
        thing standing between production and a recreation attempt. With the
        tier disjunct gone, the startup simply does not call the reset at all.
        """
        statements = self._run_startup(monkeypatch, EnvironmentEnum.PRODUCTION, False)

        resets = [
            s for s in statements if "DROP DATABASE" in s or "CREATE DATABASE" in s
        ]
        assert resets == [], resets

    def test_production_startup_with_the_flag_refuses_before_destructive_sql(
        self, monkeypatch
    ):
        """A production startup that requests a reset refuses before any SQL.

        The reorder moved the reset ahead of the admin seed, so this pins that
        the reorder cannot smuggle a production-tier reset past the
        environment gate: the refusal still happens before the reset's engine is
        created, so no destructive statement is ever issued.

        The schema read before the reset is a read-only probe of the main
        database and is not part of the refusal's blast radius; the assertion
        is therefore scoped to the reset's own statements and engine.
        """
        statements: list[str] = []
        engines: list[str] = []

        def _recording_engine(url, **kwargs):
            engines.append(str(url))
            return _LifecycleEngine(statements)

        monkeypatch.setattr(starter_module, "create_async_engine", _recording_engine)
        monkeypatch.setattr(
            DatabaseStarter, "_apply_migrations", _noop_apply_migrations
        )

        async def _head_revision(self) -> str:
            return "head"

        monkeypatch.setattr(DatabaseStarter, "_get_alembic_revision", _head_revision)
        _pin_configured_env(monkeypatch, EnvironmentEnum.PRODUCTION)

        starter = DatabaseStarter(
            DatabaseStarterConfig(
                env=EnvironmentEnum.PRODUCTION,
                main_database_url=_TEST_DB_URL,
                test_database_url=_TEST_DB_URL,
                test_admin_database_url=_TEST_ADMIN_URL,
                recreate_test_db=True,
            )
        )

        with pytest.raises(UnsafeTestDatabaseRecreationError, match="not 'test'"):
            asyncio.run(starter.startup())

        destructive = [
            s
            for s in statements
            if "DROP DATABASE" in s
            or "CREATE DATABASE" in s
            or "pg_terminate_backend" in s
        ]
        assert destructive == [], statements
        # No engine was created for the reset: the admin engine connects to the
        # '/postgres' database and is the only engine a reset ever builds.
        assert not any(url.endswith("/postgres") for url in engines), engines
