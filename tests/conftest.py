"""Common fixtures for tests."""

import os
import re
import tempfile
import time
from collections.abc import AsyncIterator, Callable, Coroutine
from datetime import timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

_WORKER_ID_PATTERN = re.compile(r"gw[0-9]+\Z")
_POSTGRES_IDENTIFIER_MAX_BYTES = 63


def _resolve_run_token(explicit_token: str | None) -> str:
    """Validate an explicit token before it can name any test resource."""
    if explicit_token is None:
        return uuid4().hex[:8]
    if not explicit_token.isascii() or not explicit_token.isalnum():
        raise ValueError(
            "MKOBI_TEST_RUN_ID must contain only ASCII letters and digits."
        )
    if _WORKER_ID_PATTERN.search(explicit_token.lower()):
        raise ValueError(
            "MKOBI_TEST_RUN_ID cannot end with an xdist worker identifier."
        )
    return explicit_token


def _get_worker_suffix() -> str:
    """Return an xdist worker segment or an empty segment for the controller."""
    worker_id = os.environ.get("PYTEST_XDIST_WORKER", "")
    if not worker_id:
        return ""
    if not _WORKER_ID_PATTERN.fullmatch(worker_id):
        raise ValueError(
            "PYTEST_XDIST_WORKER must use the local xdist form gw<number>."
        )
    return f"_{worker_id}"


# Resolve ownership once at import. A caller-supplied run token can be shared
# by the controller and workers, so each worker appends its own segment.
RUN_TOKEN = _resolve_run_token(os.environ.get("MKOBI_TEST_RUN_ID"))
WORKER_SUFFIX = _get_worker_suffix()


def _compute_test_db_name(run_token: str, worker_suffix: str) -> str:
    """Compute this process's isolated test database name.

    The name is ``bidb_test_`` plus a per-run token plus the xdist worker id.
    The run token comes from ``MKOBI_TEST_RUN_ID`` when the caller supplies one
    (validated at import), otherwise from a fresh uuid4.
    The worker id is concatenated into the same single token with its leading
    underscore stripped, never joined with ``_``: the production guard accepts
    exactly one optional ``_[A-Za-z0-9]+`` segment, so a second segment would
    be refused.

    This must be resolved once, at module import, before any ``mkobi`` module
    is imported: ``TEST_ASYNC_DB_URL`` (a module-level constant) is built from
    the memoised ``get_config()`` singleton, so both ``DATABASE__DBNAME`` and
    ``DATABASE__TEST_DBNAME`` must be in ``os.environ`` before that import.

    Warning: ``MKOBI_TEST_RUN_ID`` lets a caller force two runs onto the same
    database. Two concurrent runs sharing one value are mutually destructive:
    the first to finish drops the database the second is still using, because
    the teardown guard proves only that this process created the database, not
    that it is the sole user. Give concurrent runs distinct tokens.
    """
    database_name = f"bidb_test_{run_token}{worker_suffix.removeprefix('_')}"
    if len(database_name) > _POSTGRES_IDENTIFIER_MAX_BYTES:
        raise ValueError("The test database name exceeds PostgreSQL's 63-byte limit.")
    return database_name


def _staging_directory_name(run_token: str, worker_suffix: str) -> str:
    """Keep tokens distinct on case-insensitive staging filesystems."""
    if run_token != run_token.lower():
        # The marker cannot occur in a raw token and separates the encodings.
        run_token = f"_{run_token.encode('ascii').hex()}"
    return f"mkobi_test_uploads_{run_token}{worker_suffix}"


# Resolved once at import time; reused by the hook and every fixture below.
TEST_DB_NAME = _compute_test_db_name(RUN_TOKEN, WORKER_SUFFIX)

# Per-run root for every upload staging path the harness resolves. It lives in
# the system temp directory, so it is scratch space by construction and never
# the developer's real application directories. The session-end sweep and every
# upload test read paths under it, which is what stops a host-side pytest run
# from deleting files the running dev app staged for upload.
#
# The base is a module-level symbol so the ownership guard below can be tested
# with a monkeypatched base next to monkeypatched roots.
HARNESS_STAGING_BASE = Path(tempfile.gettempdir())
TEST_RUN_ROOT = HARNESS_STAGING_BASE / _staging_directory_name(RUN_TOKEN, WORKER_SUFFIX)

# Per-run broker queue the real-broker tests enqueue onto. The production queue
# name (`DEFAULT_QUEUE_NAME`) is shared by every process on the broker, so a
# drain there can settle a concurrent run's job; this name carries the same run
# token and worker segment as the database and staging root.
TEST_RUN_QUEUE_NAME = f"mkobi_test_{RUN_TOKEN}{WORKER_SUFFIX}"


def _configure_upload_staging_isolation() -> None:
    """Redirect this run's upload staging bases (TC-5, TEST-108).

    ``cleanup_stale_temp_files`` reads two bases, both derived from the single
    configured staging root:

    1. ``config.upload_temp_dir`` (``Settings.upload.temp_dir``), the flat
       compatibility base. ``UPLOAD__TEMP_DIR`` overrides it, and the override
       is assigned UNCONDITIONALLY (not ``setdefault``): a developer or CI value
       pre-set in the environment -- the dev compose ships one to
       app/rq-worker -- would otherwise win and let the session-end
       ``max_age_hours=0`` sweep delete CSVs in a real staging directory. The
       test process must be hermetic, so its value always loses.
    2. the per-user residence ``<config.upload.temp_dir>/users/<uuid>``. It needs
       no separate redirect: it is a child of the configured root that
       ``UPLOAD__TEMP_DIR`` already points at ``TEST_RUN_ROOT / "legacy"``.

    ``platformdirs.user_cache_dir`` is still redirected, but only as an explicit
    per-run COMPAT base for the legacy platformdirs surface that some tests pin
    (task 318). It is a child of ``TEST_RUN_ROOT``, never of
    ``HARNESS_STAGING_BASE``, so two concurrent worktree suites cannot collide
    on one compat directory. It is no longer the sweep's per-user base: the
    sweep reads ``<config.upload.temp_dir>/users``. The compat directory is
    created eagerly so the assertions that pin its existence hold.
    """
    import platformdirs

    TEST_RUN_ROOT.mkdir(parents=True, exist_ok=True)
    (TEST_RUN_ROOT / "legacy").mkdir(parents=True, exist_ok=True)
    compat_base = TEST_RUN_ROOT / "cache"
    compat_base.mkdir(parents=True, exist_ok=True)

    os.environ["UPLOAD__TEMP_DIR"] = str(TEST_RUN_ROOT / "legacy")

    _session_compat_dir_patch = pytest.MonkeyPatch()
    _session_compat_dir_patch.setattr(
        platformdirs,
        "user_cache_dir",
        lambda *args, **kwargs: str(compat_base),
    )


def _host_test_database_port() -> str:
    """The host port a host-native pytest run reaches the test database on.

    ``docker/docker-compose.test.yml`` publishes the test database on
    ``${TEST_DB_HOST_PORT:-15434}``, so a host run must follow the same value.
    An explicit ``DATABASE__PORT`` always wins (``setdefault`` leaves it alone),
    and a ``TEST_DB_HOST_PORT`` exported by the shell is honoured before the
    15434 default, mirroring the Compose expression exactly.
    """
    return os.environ.get("TEST_DB_HOST_PORT", "15434")


def _apply_test_environment() -> None:
    """Set the environment variables the test process depends on.
    Every variable here is assigned with ``setdefault`` except the two database
    names, the upload temp dir, the data-volume reserve and the queue waiting
    budget, which are assigned unconditionally: ``docker/docker-compose.test.yml``
    hardcodes ``bidb_test`` for both database names on the ``test-app`` service, so
    a ``setdefault`` would always lose and every run would collide on the same
    database; a pre-set ``UPLOAD__TEMP_DIR`` must not redirect test writes -- or
    the session-end sweep -- to a real staging directory (see
    ``_configure_upload_staging_isolation``); a non-zero
    ``UPLOAD__DATA_VOLUME_RESERVE_BYTES`` would make the upload preflight
    depend on the host's free space; and an ambient
    ``QUEUE__WAITING_BUDGET_SECONDS`` (the documented production value derives
    depth 4) would run every non-gate intake test against the shared, never-drained
    queue at the production depth. Both database names are set because the
    database URL used by the health tests is built from ``DATABASE__DBNAME``.
    """
    os.environ.setdefault("ENV", "test")
    os.environ.setdefault("DATABASE__HOST", "localhost")
    os.environ.setdefault("DATABASE__PORT", _host_test_database_port())
    os.environ.setdefault("DATABASE__USER", "mkobi_app")
    os.environ.setdefault("DATABASE__PASSWORD", "test_app_password")
    os.environ.setdefault("DATABASE__ADMIN_USER", "postgres")
    os.environ.setdefault("DATABASE__ADMIN_PASSWORD", "test_password")
    os.environ.setdefault("ADMIN_USERNAME", "test-admin@example.com")
    os.environ.setdefault("ADMIN_PASSWORD", "test-password-for-integration-tests")
    os.environ.setdefault("JWT__SECRET_KEY", "test_secret_key_change_in_production")
    os.environ.setdefault("REDIS__HOST", "localhost")
    os.environ.setdefault("REDIS__PORT", "6379")
    os.environ.setdefault("RECREATE_TEST_DB", "true")
    # The admission gate reads the SHARED ``rq:queue:default`` list, which the
    # harness itself never drains (a drain there could settle a concurrent run's
    # job) and which therefore accumulates stale jobs across runs. Tests that are
    # not about the gate must not be refused because of that ambient depth, so the
    # test tier runs with a very large waiting budget: the derived depth is far
    # above any residue and the gate admits. The refusal behaviour is proven
    # explicitly with a dedicated queue and a realistic depth (see
    # ``tests/test_task_queue.py`` and the gate cases in the legacy/batch suites).
    # Assigned unconditionally - see docstring. Never setdefault: an ambient
    # ``QUEUE__WAITING_BUDGET_SECONDS`` (the documented production value is 3600,
    # i.e. depth 4) would otherwise win and every non-gate intake test would run
    # against the never-drained shared queue at the production depth.
    os.environ["QUEUE__WAITING_BUDGET_SECONDS"] = "36000000"
    # Redirect BOTH upload staging bases under this run's root; see the helper.
    _configure_upload_staging_isolation()
    # Assigned unconditionally - see docstring. Never setdefault.
    os.environ["DATABASE__DBNAME"] = TEST_DB_NAME
    os.environ["DATABASE__TEST_DBNAME"] = TEST_DB_NAME
    # Disable the upload free-space reserve so the suite never depends on host
    # disk headroom. The dedicated preflight tests set a reserve and patch
    # ``shutil.disk_usage`` instead.
    os.environ["UPLOAD__DATA_VOLUME_RESERVE_BYTES"] = "0"
    # Disable the aggregate retained-byte budget for the same reason: the
    # hermetic tier must not measure a host staging root or depend on a 50 GiB
    # default. The dedicated budget tests set a positive value on their own
    # settings copy. ENV=test is a non-guarded tier, so zero is accepted.
    os.environ["UPLOAD__DATA_VOLUME_BUDGET_BYTES"] = "0"


# Set required environment variables before ANY mkobi module imports.
# This must be at the very top of this file before other imports.
_apply_test_environment()

# Set only after setup_test_database succeeds. The bound drop keeps the exact
# database and admin connection settings used for recreation.
_owned_database_drop: Callable[[], Coroutine[None, None, None]] | None = None


def pytest_load_initial_conftests(early_config, parser, args):
    """Pytest hook that runs before conftest.py is fully loaded.

    This ensures environment variables are set before ANY test modules
    are imported during collection.
    """
    # Reuse the name resolved at module import; recomputing would mint a second
    # token and silently break per-run isolation.
    _apply_test_environment()


# Import config module - this will create the singleton with test env vars
from mkobi.config import Settings, clear_config_cache, get_config  # noqa: E402, F401

# Clear any cached config from previous imports and initialize with test env vars
clear_config_cache()
_config = get_config()

# Validate that JWT secret key is set before proceeding
if _config.jwt.secret_key is None:
    raise RuntimeError(
        "JWT__SECRET_KEY must be set in environment before tests run. "
        f"Current value: {repr(_config.jwt.secret_key)}"
    )


def pytest_sessionstart(session):
    """Ensure config is properly initialized at session start.

    This hook runs after conftest.py is loaded but before any tests run,
    ensuring all imports have access to the correct test configuration.
    It also announces the upload staging root this process owns.
    """
    from mkobi.config import clear_config_cache, get_config

    # Re-clear and reinitialize to ensure clean state after any early imports
    clear_config_cache()
    config = get_config()

    if config.jwt.secret_key is None:
        raise RuntimeError(
            "JWT__SECRET_KEY must be set in environment before tests run. "
            f"Current value: {repr(config.jwt.secret_key)}"
        )

    _announce_owned_staging_root(session)


def _announce_owned_staging_root(session) -> None:
    """Announce this process's staging root through every available channel.

    The terminal reporter is used when it is registered because it is the only
    channel that is visible on a passing run; the logger line still reaches the
    captured log when the reporter is absent or captures the output.
    """
    import logging

    logger = logging.getLogger(__name__)
    message = (
        f"Test run {RUN_TOKEN} (worker {WORKER_SUFFIX or 'controller'}) owns "
        f"upload staging root {TEST_RUN_ROOT}"
    )
    logger.info(message)

    plugin_manager = getattr(getattr(session, "config", None), "pluginmanager", None)
    terminal = (
        plugin_manager.getplugin("terminalreporter")
        if plugin_manager is not None
        else None
    )
    if terminal is not None:
        terminal.write_line(message)


def _resolve_sweep_bases() -> tuple[Path, Path]:
    """Resolve the two bases ``cleanup_stale_temp_files`` will read.

    Mirrors the sweep's own reads: the flat compatibility base from
    ``config.upload_temp_dir`` and the per-user residence
    ``<config.upload.temp_dir>/users``. Both are children of this run's
    configured staging root, so the session-end guard below checks exactly what
    the sweep will touch rather than a re-derived approximation.
    """
    from mkobi.config import get_config
    from mkobi.utils.file_utils import USERS_SEGMENT

    config = get_config()
    legacy_dir = Path(config.upload_temp_dir)
    per_user_base = Path(config.upload.temp_dir) / USERS_SEGMENT
    return legacy_dir, per_user_base


def _sweep_is_confined() -> tuple[bool, str]:
    """Report whether both sweep bases are under ``TEST_RUN_ROOT``.

    The session-end sweep runs with ``max_age_hours=0`` -- it deletes every
    ``*.csv*`` candidate regardless of age. If either base escaped the per-run
    root (for example a pre-set ``UPLOAD__TEMP_DIR`` survived), the sweep would
    delete files in a real staging directory. This guard makes that impossible:
    it inspects the same two bases the sweep reads -- the flat compatibility base
    and the per-user ``users`` residence under it -- and refuses the sweep when
    either lies outside ``TEST_RUN_ROOT``.

    Returns:
        tuple: ``(confined, offending_path)``. Both resolved bases must lie
            within the resolved root. The first escaping base is reported.
    """
    run_root = TEST_RUN_ROOT.resolve()
    for base in _resolve_sweep_bases():
        if not base.resolve().is_relative_to(run_root):
            return False, str(base)
    return True, ""


def _staging_root_removal_refusal() -> str:
    """Return why this run's staging root must not be removed, or ``""``.

    The removal is destructive and recursive, so it is allowed only when the
    configured base and the owned root are exactly what this process expects:

    - the staging base still resolves to itself (a redirected temp directory is
      refused, because its real target is unknown);
    - the root still resolves to itself (a link or redirection is refused);
    - the resolved root is a direct child of the resolved base (no component
      escapes the base);
    - the root's name is exactly ``_staging_directory_name(RUN_TOKEN,
      WORKER_SUFFIX)``, so a sibling or another process's root is never a
      candidate.
    """
    base = HARNESS_STAGING_BASE
    root = TEST_RUN_ROOT

    resolved_base = base.resolve()
    if resolved_base != base:
        return f"staging base {base} is redirected to {resolved_base}"

    resolved_root = root.resolve()
    if resolved_root != root:
        return f"staging root {root} is redirected to {resolved_root}"

    if resolved_root.parent != resolved_base:
        return f"staging root {root} is not a direct child of {base}"

    expected_name = _staging_directory_name(RUN_TOKEN, WORKER_SUFFIX)
    if resolved_root.name != expected_name:
        return f"staging root {root} is not named {expected_name}"

    return ""


def _remove_owned_staging_root() -> None:
    """Remove exactly this process's staging tree, or refuse and log why.

    Best-effort by design: a removal failure is logged and swallowed so the
    database teardown that follows still runs. A hard kill never reaches this
    code, so a leftover root remains a manual-recovery case.
    """
    import logging
    import shutil

    logger = logging.getLogger(__name__)

    refusal = _staging_root_removal_refusal()
    if refusal:
        logger.warning("Refusing to remove upload staging root: %s", refusal)
        return

    try:
        shutil.rmtree(TEST_RUN_ROOT)
    except FileNotFoundError:
        return
    except Exception as error:
        logger.warning(
            "Failed to remove upload staging root %s: %s", TEST_RUN_ROOT, error
        )
        return

    logger.info("Removed upload staging root %s", TEST_RUN_ROOT)


def pytest_sessionfinish(session, exitstatus):
    """Clean up temporary files after all tests complete.

    This hook ensures that temp files created during tests are cleaned up
    even if tests fail or are interrupted. Deletes all CSV files from the
    upload temp directory, but only after the guard proves both bases the
    sweep reads are confined to this run's staging root. The owned root itself
    is then removed, and the database drop runs regardless of that outcome.
    """
    import logging

    logger = logging.getLogger(__name__)

    try:
        confined, offending = _sweep_is_confined()
        if not confined:
            # A base escaped the per-run root: refuse the destructive sweep
            # rather than delete files in a real staging directory.
            logger.warning(
                "Skipping session-end temp cleanup: sweep base %s is outside the "
                "per-run root %s",
                offending,
                TEST_RUN_ROOT,
            )
        else:
            from mkobi.services.file_cleanup import cleanup_stale_temp_files

            # max_age_hours=0 means delete all files immediately regardless of
            # age. The result is a CleanupResult; read its ``deleted`` count. No
            # ceiling is enforced here (the sweep applies none), so this session
            # cleanup cannot inherit an inherited byte/count limit.
            result = cleanup_stale_temp_files(max_age_hours=0)

            if result.deleted > 0:
                logger.info(
                    "Cleaned up %d temp files after test session", result.deleted
                )
    except Exception as e:
        # Log cleanup failures but don't fail the test session
        logger.warning("Failed to clean up temp files after test session: %s", e)

    _remove_owned_staging_root()
    _drop_test_database_if_owned()


def _drop_test_database_if_owned() -> None:
    """Drop the database this process created, if it created one.

    Guarded by ``_owned_database_drop`` because ``pytest_sessionfinish`` runs in
    every process - including an xdist controller that never called
    ``setup_test_database`` - and an unguarded session-end drop would destroy
    another process's database. Ownership is that bound drop plus the per-name
    advisory lock the starter takes around the drop.

    The drop goes through the single guarded starter path
    (``DatabaseStarter.drop_test_database``), which applies the environment
    gate, the name gate, the secondary pattern and the per-name advisory lock
    exactly as the creation path does. This process's own
    ``bidb_test_<token><worker_id>`` is addressed using the same starter as
    ``setup_test_database``. A failed drop is logged and swallowed so it can
    never fail the session.
    """
    global _owned_database_drop

    if _owned_database_drop is None:
        return

    import asyncio
    import logging

    logger = logging.getLogger(__name__)

    try:
        asyncio.run(_owned_database_drop())
        _owned_database_drop = None
    except Exception as e:
        # The drop is best-effort; never fail the session because of it.
        logger.warning("Failed to drop test database %s: %s", TEST_DB_NAME, e)


def pytest_configure(config):
    """Ensure config is properly initialized before tests run."""
    # Config should already be initialized above, this is just a sanity check
    _ = _config  # noqa: F841


# Import models for metadata registration (after config is initialized)
# Import security functions (after config is initialized)
from mkobi.core.security import (  # noqa: E402, F401
    ATOMIC_RATE_LIMIT_SCRIPT,
    AsyncRateLimiter,
    create_access_token,
    create_refresh_token,
    hash_password,
)
from mkobi.db.models import (  # noqa: E402, F401
    AggregatedData,
    Dashboard,
    DashboardAccess,
    Filter,
    Graph,
    Layout,
    ProcessingConfig,
    ProcessingLog,
    RegistrationRequest,
    User,
)
from mkobi.db.repositories.user_repo import UserRepository  # noqa: E402, F401
from mkobi.models.enums import UserRole  # noqa: E402


def build_test_access_token(
    data: dict[str, Any],
    *,
    session_started_at: int | None = None,
    absolute_expiry: int | None = None,
    expires_delta: timedelta | None = None,
) -> str:
    """Mint an access token, optionally pinned to a specific session origin.

    The shared seam for tests that need a chosen origin or family deadline.
    Call sites that only need a valid token keep calling
    :func:`mkobi.core.security.create_access_token`, which mints the origin from
    the clock by default, so no hand-built token needs editing.
    """
    return create_access_token(
        data,
        expires_delta=expires_delta,
        session_started_at=session_started_at,
        absolute_expiry=absolute_expiry,
    )


def build_test_refresh_token(
    data: dict[str, Any],
    *,
    session_started_at: int | None = None,
    absolute_expiry: int | None = None,
) -> str:
    """Mint a refresh token, optionally pinned to a specific session origin."""
    return create_refresh_token(
        data,
        session_started_at=session_started_at,
        absolute_expiry=absolute_expiry,
    )


def _build_isolated_test_db_url() -> str:
    """Build the test database URL for this process's isolated database.

    ``TEST_DATABASE_URL`` already carries the per-run (and per-worker) database
    name via ``DATABASE__TEST_DBNAME``; this rewrites the path to that name so
    the URL is explicit and independent of any inherited path segment.
    """
    from urllib.parse import urlparse, urlunparse

    base_url = str(_config.TEST_DATABASE_URL)
    if not base_url:
        raise RuntimeError("TEST_DATABASE_URL not configured")

    parsed = urlparse(base_url)
    return urlunparse(parsed._replace(path=f"/{TEST_DB_NAME}"))


# URL of this process's isolated test database.
TEST_ASYNC_DB_URL = _build_isolated_test_db_url()


class MockRedis:
    """In-memory Redis double that models expiry against an injectable clock.

    Every command that can observe a key (``get``, ``exists``, ``ttl``,
    ``incr``, ``delete``) prunes an expired key first, so a deadline is
    observable without sleeping. ``_deadlines`` holds absolute expiry instants on
    the injected clock and is the expiry authority; ``_ttls`` keeps the
    configured duration that consumers assert on, and neither replaces the other.
    A key written straight into ``_data`` by a test has no deadline and is
    therefore persistent, exactly like a real Redis key without a TTL.

    ``clock`` defaults to ``time.monotonic``. A test that needs a deterministic
    deadline injects a controllable callable; zero-argument construction stays
    valid for the many consumers that only need counting behaviour.
    """

    def __init__(self, clock: Callable[[], float] | None = None) -> None:
        self._clock: Callable[[], float] = clock or time.monotonic
        self._data: dict[str, object] = {}
        self._ttls: dict[str, float] = {}
        self._deadlines: dict[str, float] = {}

    def _prune(self, key: str) -> None:
        """Drop ``key`` once its absolute deadline has been reached.

        The comparison is ``>=`` because a key expires at the instant its
        deadline arrives, not one tick later.
        """
        deadline = self._deadlines.get(key)
        if deadline is not None and self._clock() >= deadline:
            self._data.pop(key, None)
            self._ttls.pop(key, None)
            self._deadlines.pop(key, None)

    async def get(self, key):
        self._prune(key)
        return self._data.get(key)

    async def getdel(self, key):
        """Atomically read and delete a key, mirroring Redis ``GETDEL``.

        The application claims a delegated credential locator with this command,
        so the double must expose it. Read and delete happen in one call with no
        ``await`` in between, which is what makes exactly one concurrent claimant
        observe the value.
        """
        if key not in self._data:
            return None
        value = self._data.pop(key)
        self._ttls.pop(key, None)
        return value

    async def set(self, key, value, ex=None):
        """Set a value, replacing any previous deadline.

        A plain ``SET`` clears the key's TTL; ``ex`` installs a fresh one,
        mirroring Redis where ``SET`` without ``KEEPTTL`` discards the old
        expiry.
        """
        self._data[key] = value
        self._deadlines.pop(key, None)
        self._ttls.pop(key, None)
        if ex is not None:
            self._deadlines[key] = self._clock() + ex
            self._ttls[key] = ex

    async def exists(self, key):
        """Check if key exists in mock Redis."""
        self._prune(key)
        return 1 if key in self._data else 0

    async def delete(self, key):
        """Delete a key, returning the number of keys removed.

        Mirrors redis-py: ``DEL`` returns the count of keys that existed. The
        token-revocation clear path uses this directly, so the double must expose
        it, not only the queued ``MockPipeline.delete``. An expired key is pruned
        first, so deleting it reports ``0`` as a real server would.
        """
        self._prune(key)
        if key not in self._data:
            return 0
        del self._data[key]
        self._ttls.pop(key, None)
        self._deadlines.pop(key, None)
        return 1

    async def setex(self, key, ttl, value):
        """Set key with TTL in mock Redis: value plus absolute deadline."""
        self._data[key] = value
        self._ttls[key] = ttl
        self._deadlines[key] = self._clock() + ttl

    async def eval(self, script, numkeys, *keys_and_args):
        """Execute the server-side scripts the application uses.

        Two Lua scripts exist, and both must be modelled because a single
        ``eval`` entry point serves them:

        * the monotonic user-revocation marker write
          (``core.security._REVOKE_ALL_USER_TOKENS_SCRIPT``), a compare-and-set
          that must be atomic against concurrent writers: a candidate at or
          before the stored value is ignored (its TTL may only be extended), a
          later candidate replaces the value;
        * the atomic rate-limit primitive (``ATOMIC_RATE_LIMIT_SCRIPT``): a
          blocked request never increments and gives a bucket with no recorded
          expiry a bounded lifetime while retaining its count, while an allowed
          request increments and sets expiry only when the bucket had none.

        The script is dispatched on the shipped product constants so the double
        cannot silently model a script the adapters no longer call. Any other
        script raises rather than silently doing the wrong thing.
        """
        from mkobi.core.security import _REVOKE_ALL_USER_TOKENS_SCRIPT

        if script.strip() == _REVOKE_ALL_USER_TOKENS_SCRIPT.strip():
            keys = keys_and_args[:numkeys]
            argv = keys_and_args[numkeys:]
            key = keys[0]
            candidate = int(argv[0])
            ttl = int(argv[1])
            current = self._data.get(key)
            if current is not None:
                try:
                    existing = int(current)
                except (TypeError, ValueError):
                    # A legacy unparseable value reads as fail-closed; overwrite
                    # it with the timestamped value, exactly as the script's SET
                    # does.
                    existing = None
                if existing is not None and candidate <= existing:
                    if self._ttls.get(key, -1) < ttl:
                        self._ttls[key] = ttl
                    return 0
            self._data[key] = str(candidate)
            self._ttls[key] = ttl
            return 1
        if script == ATOMIC_RATE_LIMIT_SCRIPT:
            if numkeys != 1:
                raise NotImplementedError("MockRedis.eval models exactly one key")
            key, max_attempts, ttl = keys_and_args
            limit = int(max_attempts)
            window = int(ttl)
            current = int(self._data.get(key, "0") or "0")
            if current >= limit:
                if key not in self._ttls:
                    self._ttls[key] = window
                remaining = int(self._ttls.get(key, window))
                return [0, remaining if remaining > 0 else window]
            self._data[key] = str(current + 1)
            if key not in self._ttls:
                self._ttls[key] = window
            return [1, 0]
        raise NotImplementedError("MockRedis.eval does not model this script")

    def pipeline(self, transaction=True):
        return MockPipeline(self)

    async def incr(self, key):
        """Increment a counter, keeping any deadline the key already has."""
        self._prune(key)
        val = int(self._data.get(key, 0)) + 1
        self._data[key] = str(val)
        return val

    async def expire(self, key, ttl):
        """Install a deadline on an existing key; a missing key is unchanged."""
        self._prune(key)
        if key not in self._data:
            return
        self._ttls[key] = ttl
        self._deadlines[key] = self._clock() + ttl

    async def ttl(self, key):
        """Return the remaining lifetime with the Redis TTL sentinels.

        ``-2`` means the key is missing, ``-1`` that it exists without a TTL.
        Otherwise the remaining whole seconds are returned rounded down.
        """
        self._prune(key)
        if key not in self._data:
            return -2
        deadline = self._deadlines.get(key)
        if deadline is None:
            return -1
        return int(deadline - self._clock())

    async def execute(self):
        pass

    async def close(self):
        pass

    def clear(self):
        """Clear all stored data and expiry state for test isolation.

        The deadline map is reset with the data: a residual deadline would prune
        a key re-seeded after the reset and make the isolation time-dependent.
        """
        self._data = {}
        self._ttls = {}
        self._deadlines = {}


class MockPipeline:
    """Mock pipeline that supports async with."""

    def __init__(self, redis_client):
        self._redis = redis_client
        self._commands = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def incr(self, key):
        return await self._redis.incr(key)

    async def expire(self, key, ttl):
        return await self._redis.expire(key, ttl)

    def get(self, key):
        """Queue GET command for later execution.

        Note: Redis-py pipeline commands are synchronous (just queue),
        only execute() is async.
        """
        self._commands.append(("get", key))

    def exists(self, key):
        """Queue EXISTS command for later execution.

        Mirrors redis-py: the command is queued synchronously and only
        ``execute`` is awaited. The revocation pipeline relies on this.
        """
        self._commands.append(("exists", key))

    def delete(self, key):
        """Queue DELETE command for later execution.

        Note: Redis-py pipeline commands are synchronous (just queue),
        only execute() is async.
        """
        self._commands.append(("delete", key))

    async def execute(self):
        """Execute all queued commands and return results.

        Returns list of results matching the order of queued commands. Commands
        are replayed against the underlying client rather than reading its store
        directly, so a test that monkeypatches ``get``/``exists`` to fault (as
        ``tests/test_revocation_store_outage.py`` does) injects the fault through
        a pipeline exactly as it does through a direct call. ``delete`` is
        replayed the same way, so it shares the client's value, duration and
        deadline bookkeeping instead of removing ``_data`` alone.
        """
        results = []
        for cmd_type, key in self._commands:
            if cmd_type == "get":
                results.append(await self._redis.get(key))
            elif cmd_type == "exists":
                results.append(await self._redis.exists(key))
            elif cmd_type == "delete":
                results.append(await self._redis.delete(key))
        self._commands.clear()
        return results


@pytest.fixture(autouse=True)
def _reset_config_cache():
    """Reset the settings singleton around every test.

    ``mkobi.config`` memoises Settings in a module-level ``_settings`` and
    exposes ``clear_config_cache()`` as the only reset. A test that mutates
    ``os.environ`` and clears the cache mid-test leaves the singleton built from
    its throwaway values; ``monkeypatch`` restores the environment, but nothing
    restored the cache. Every later test then read the previous test's
    configuration, including a foreign ``JWT__SECRET_KEY``.

    Setup discards any cache inherited from a previous test, so the suite's
    canonical configuration - the environment captured at import by the setup
    block above - is what this test sees regardless of ordering.
    Teardown restores the environment snapshot taken at setup and rebuilds the
    singleton from it, so the cache cannot survive a test and the next test
    starts from the baseline rather than from ``None`` reconstructed out of a
    mutated environment. Restoring the environment first is required: a test
    may write to ``os.environ`` directly, bypassing ``monkeypatch``, and that
    write is still present when this teardown runs, so rebuilding without the
    snapshot would read the mutated values and raise.

    The manual ``clear_config_cache()`` calls inside tests remain load-bearing:
    a test that mutates the environment and reads config mid-test needs the
    cache cleared before that read, which teardown cannot provide.
    """
    env_snapshot = dict(os.environ)
    clear_config_cache()
    get_config()
    _clear_redis_client_caches()
    yield
    os.environ.clear()
    os.environ.update(env_snapshot)
    clear_config_cache()
    get_config()
    _clear_redis_client_caches()


def _clear_redis_client_caches() -> None:
    """Discard the process-wide Redis client caches between tests.

    The factories are ``functools.cache``-decorated, so a client built by one
    test would otherwise be handed to the next. Tests that vary the Redis
    settings (``tests/test_redis_client_bound.py``) or assert on shutdown
    lifecycle need each test to start from an empty cache, exactly as
    ``clear_config_cache`` resets the settings singleton.

    The module attributes may already be replaced by the autouse
    ``_auto_mock_redis`` fixture, whose stand-ins carry no ``cache_clear``, so
    the real cached functions are captured at import time below and cleared
    through those references. Failures are ignored so a test environment without
    the caches (for example a partial import) does not break the reset.
    """
    for factory in (_REAL_ASYNC_REDIS_FACTORY, _REAL_SYNC_REDIS_FACTORY):
        cache_clear = getattr(factory, "cache_clear", None)
        if callable(cache_clear):
            cache_clear()


#: The invariant: the duration-pair cache is cleared around every test that
#: asserts it is cold, in any session shape.
@pytest.fixture(autouse=True)
def _clear_pairing_cache():
    """Keep the shared duration-pair cache cold around every test.

    ``mkobi.dashboard_packages.declarations._resolve_duration_pairs`` is a
    process-wide memo keyed on the immutable family/measure key. A test that
    replaces a definition or the cache must not hand its pairs to the next test,
    so the cache is cleared before and after every test in the suite -- the two
    preparation tests in ``tests/dashboard_packages`` assert exactly this.

    Declared here, at the root, and no longer in
    ``tests/dashboard_packages/conftest.py`` where it used to live: pytest
    registers a conftest's autouse fixtures against the directory node that loaded
    that conftest, so a mixed session that collects a module from
    ``tests/dashboard_packages``, then a module from elsewhere under ``tests/``,
    then another module from ``tests/dashboard_packages`` builds a **second**
    directory node for that path; the conftest is already imported by path, so
    nothing registers for the second node and every item under it silently loses
    the fixture from its closure. Observed at ``ee0b35da`` with ``--setup-show``:
    ``test_preparation_resolves_each_distinct_chart_measure_tuple_once`` ran with
    only ``_auto_mock_redis``/``_reset_config_cache`` in its closure, read 0/1
    because the cache was warm, and passed the moment it ran alone. The root
    directory node is created once per session, so a fixture declared here cannot
    be separated from an item by collection order.
    """
    from mkobi.dashboard_packages import declarations

    declarations._resolve_duration_pairs.cache_clear()
    try:
        yield
    finally:
        declarations._resolve_duration_pairs.cache_clear()


# Captured at import time, before any fixture can patch the module.
try:
    from mkobi.core.redis_client import (
        get_async_redis_client as _REAL_ASYNC_REDIS_FACTORY,
        get_redis_client as _REAL_SYNC_REDIS_FACTORY,
    )
except Exception:  # pragma: no cover - defensive for partial environments
    _REAL_ASYNC_REDIS_FACTORY = None
    _REAL_SYNC_REDIS_FACTORY = None


@pytest.fixture(autouse=True)
def _auto_mock_redis(monkeypatch):
    """Auto-mock the Redis client for every test, so no real server is needed.

    This fixture is always active. It monkeypatches
    ``mkobi.core.redis_client.get_async_redis_client`` and ``get_redis_client``
    to hand out one shared in-memory :class:`MockRedis` instance.

    It does NOT bypass rate limiting. ``SECB-2`` removed the service-owned
    limiter and this fixture never patches ``check_rate_limit``: route rate
    limiting is built per request from ``get_async_redis_client()``, which this
    fixture already replaces with the mock.
    """
    mock_redis_client = MockRedis()

    import mkobi.core.redis_client as redis_client_module

    def mock_get_async_redis_client():
        return mock_redis_client

    def mock_get_redis_client():
        return mock_redis_client

    monkeypatch.setattr(
        redis_client_module, "get_async_redis_client", mock_get_async_redis_client
    )
    monkeypatch.setattr(redis_client_module, "get_redis_client", mock_get_redis_client)


@pytest.fixture
def mock_redis(monkeypatch):
    """Opt-in: hand tests a MockRedis over ``get_async_redis_client``.

    Monkeypatches ``mkobi.core.redis_client.get_async_redis_client`` to return a
    fresh in-memory :class:`MockRedis`, for tests that want their own instance
    rather than the autouse one.

    It does NOT bypass rate limiting. The service-owned limiter was removed
    (SECB-2) and this fixture never patches ``check_rate_limit``; the route's
    per-request limiter reads the mocked ``get_async_redis_client``.
    """
    mock_redis_client = MockRedis()

    # Patch get_async_redis_client to return mock
    import mkobi.core.redis_client as redis_client_module

    def mock_get_async_redis_client():
        return mock_redis_client

    monkeypatch.setattr(
        redis_client_module, "get_async_redis_client", mock_get_async_redis_client
    )


@pytest.fixture
def strict_redis(monkeypatch):
    """Opt-in: a stateful MockRedis with the real rate limiter left in place.

    Hands the route's per-request limiter a fresh, state-tracking
    :class:`MockRedis` through ``get_async_redis_client`` so counting behaviour
    can be exercised without a real Redis server. It patches nothing else: the
    service and its limiter are constructed by their real code paths.
    """
    mock_redis_client = MockRedis()

    # Patch get_async_redis_client to return mock
    import mkobi.core.redis_client as redis_client_module

    def mock_get_async_redis_client():
        return mock_redis_client

    monkeypatch.setattr(
        redis_client_module, "get_async_redis_client", mock_get_async_redis_client
    )

    yield mock_redis_client


@pytest.fixture(scope="session")
async def setup_test_database() -> AsyncIterator[str]:
    """Fixture to set up test database before tests run.

    Uses pytest-asyncio event loop to avoid loop conflicts.
    Recreates the test database and applies migrations.
    This fixture has session scope to run once before all tests.
    When running with xdist, each worker gets its own isolated database.

    The database name is the module-level ``TEST_DB_NAME`` resolved at import;
    every process (and worker) owns a distinct database, so recreating it here
    cannot terminate another process's connections or drop its database.
    """
    global _owned_database_drop

    from urllib.parse import urlparse, urlunparse

    from mkobi.config import clear_config_cache, get_config
    from mkobi.db.starter import DatabaseStarter, DatabaseStarterConfig

    clear_config_cache()
    config = get_config()

    # Build isolated database URLs for this process's own database.
    parsed_main = urlparse(str(config.DATABASE_URL))
    isolated_test_url = urlunparse(parsed_main._replace(path=f"/{TEST_DB_NAME}"))

    parsed_admin = urlparse(str(config.test_admin_database_url))
    isolated_admin_url = urlunparse(parsed_admin._replace(path=f"/{TEST_DB_NAME}"))

    starter_config = DatabaseStarterConfig(
        main_database_url=config.DATABASE_URL,
        test_database_url=isolated_test_url,
        test_admin_database_url=isolated_admin_url,
        recreate_test_db=True,
    )
    starter = DatabaseStarter(starter_config)
    await starter.recreate_test_database()
    _owned_database_drop = starter.drop_test_database
    yield isolated_test_url


@pytest.fixture(scope="session")
async def async_test_engine(setup_test_database: str) -> AsyncIterator[AsyncEngine]:
    """Fixture for creating async test DB engine.

    Uses NullPool to prevent connection pooling issues in tests:
    - Avoids zombie connections
    - Prevents "database is being accessed by other users" errors
    - Eliminates asyncpg stale connection issues
    - Reduces intermittent CI failures
    """
    engine = create_async_engine(
        setup_test_database,
        echo=False,
        pool_pre_ping=True,
        poolclass=NullPool,
    )
    yield engine
    await engine.dispose()


@pytest.fixture(scope="session")
async def async_session_maker(async_test_engine):
    """Fixture for creating async session factory."""
    async_session = async_sessionmaker(
        async_test_engine, class_=AsyncSession, expire_on_commit=False
    )
    return async_session


@pytest.fixture(scope="session")
async def admin_async_test_engine(
    setup_test_database: str,
) -> AsyncIterator[AsyncEngine]:
    """Owner-role engine for this process's isolated test database.

    Task 499 applies migrations as the admin principal, so migrated tables and
    indexes belong to that role. Owner-only maintenance such as ``ANALYZE`` and
    ``gin_clean_pending_list`` runs here after application DML commits.
    """
    from urllib.parse import urlparse, urlunparse

    config = get_config()
    parsed_admin = urlparse(str(config.test_admin_database_url))
    isolated_admin_url = urlunparse(parsed_admin._replace(path=f"/{TEST_DB_NAME}"))
    engine = create_async_engine(
        isolated_admin_url,
        echo=False,
        pool_pre_ping=True,
        poolclass=NullPool,
    )
    yield engine
    await engine.dispose()


@pytest.fixture(scope="session")
async def admin_async_session_maker(
    admin_async_test_engine: AsyncEngine,
) -> async_sessionmaker[AsyncSession]:
    """Owner-role session factory paired with ``async_session_maker``."""
    return async_sessionmaker(
        admin_async_test_engine, class_=AsyncSession, expire_on_commit=False
    )


@pytest.fixture(scope="function")
async def async_db_session(async_session_maker):
    """Fixture for creating async DB session for tests.

    Opens a nested transaction (SAVEPOINT) and rolls it back when the test
    ends. This isolates only work that stays inside that SAVEPOINT.

    It does not give full per-test isolation. ``Session.commit()`` inside a
    test commits the session's root transaction, and the fixture's rollback of
    the SAVEPOINT does not undo it: committed rows persist in the test database
    and are visible to later tests. Cross-test cleanup is therefore the test's
    responsibility. The ``delete(...)`` blocks shipped in tests that create
    such rows are load-bearing, not redundant, and must not be removed.
    """
    from sqlalchemy import event

    async with async_session_maker() as session:
        # Register a listener to start a new SAVEPOINT after each commit/rollback
        # This allows tests to use commit() while maintaining isolation
        # Note: Must listen on sync_session for AsyncSession
        @event.listens_for(session.sync_session, "after_transaction_end")
        def restart_savepoint(sess, trans):
            if trans.nested and not trans._parent.nested:
                # End the current nested transaction
                sess.begin_nested()

        # Start the initial SAVEPOINT
        await session.begin_nested()
        try:
            yield session
        finally:
            # Rollback to SAVEPOINT
            await session.rollback()
            await session.close()


@pytest.fixture(scope="session")
async def baseline_data(setup_test_database):
    """Load minimal reference data once per test session.

    This fixture is a placeholder for future reference data loading.
    Currently ensures the test database is properly initialized.
    """
    yield


@pytest.fixture
def mock_db():
    """Mock AsyncSession for unit tests that don't need a real database.

    Service methods now require db as a mandatory parameter.
    This fixture provides a MagicMock that satisfies the type checker
    for unit tests with mocked repositories.
    """
    from unittest.mock import AsyncMock

    return AsyncMock(spec=AsyncSession)


@pytest.fixture
async def async_client(async_db_session):
    """Fixture for creating async HTTP client.

    Overrides the get_db_dependency to use the test's session.
    This ensures the API and test use the same session.

    The identity-session factory is overridden too. Its override lends the
    fixture's transaction to the auth gate, so the gate reads exactly the rows
    the test can already see; the fixture keeps cleanup ownership and the gate
    never commits, rolls back or closes the lent session.
    """
    from contextlib import asynccontextmanager

    import httpx
    from httpx import ASGITransport

    from mkobi.api.deps import (
        get_db_dependency,
        get_identity_session_factory,
        get_redis_client_dependency,
        get_temp_password_store,
    )
    from mkobi.app import API_PREFIX
    from mkobi.core.temp_password_store import TempPasswordHolder, TempPasswordStore
    from mkobi.main import app

    # Override the database dependency to use test session
    async def override_get_db() -> AsyncSession:
        yield async_db_session

    app.dependency_overrides[get_db_dependency] = override_get_db

    @asynccontextmanager
    async def override_identity_session():
        """Lend the fixture's transaction; the fixture keeps cleanup ownership."""
        yield async_db_session

    def override_identity_session_factory():
        return override_identity_session

    app.dependency_overrides[get_identity_session_factory] = (
        override_identity_session_factory
    )

    # Create a mock Redis client for testing
    mock_redis = MockRedis()

    async def override_get_redis():
        return mock_redis

    app.dependency_overrides[get_redis_client_dependency] = override_get_redis

    # Override TempPasswordStore with ONE store per test over the same mock
    # Redis. The store's plaintext holder is process-local, so a fresh holder per
    # test keeps credentials from leaking between tests, while a single instance
    # per test lets a credential issued by one request be claimed by the next.
    # Production wiring (the lifespan-scoped store) is unchanged; only the
    # dependency is overridden.
    temp_password_store = TempPasswordStore(
        redis_client=mock_redis, holder=TempPasswordHolder()
    )

    def override_get_temp_password():
        return temp_password_store

    app.dependency_overrides[get_temp_password_store] = override_get_temp_password
    # Published so a test can seed or inspect the store the endpoints used.
    app.state.temp_password_store = temp_password_store

    # Store mock_redis on the app for access by tests
    app.state.mock_redis = mock_redis

    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url=f"http://testserver{API_PREFIX}"
    ) as client:
        yield client

    # Clear overrides after test
    app.dependency_overrides.clear()
    app.state.temp_password_store = None


@pytest.fixture
async def authenticated_client(async_client, auth_headers):
    """Returns HTTP client with authorization headers set."""
    async_client.headers.update(auth_headers)
    yield async_client


@pytest.fixture
async def test_user(async_db_session) -> dict[str, str | object]:
    """Creates test user and returns data with token."""
    unique_id = str(uuid4())[:8]

    # UserRepository doesn't store db - it's passed to each method
    repo = UserRepository()
    user = await repo.create(
        db=async_db_session,
        email=f"test_{unique_id}@example.com",
        password_hash=hash_password("TestPass123!"),
        role=UserRole.ADMIN,
    )
    # Commit the user so the API can see it
    await async_db_session.commit()

    token = create_access_token({"user_id": str(user.id), "email": user.email})

    return {
        "id": user.id,
        "email": user.email,
        "role": user.role,
        "token": token,
    }


@pytest.fixture
def auth_headers(test_user) -> dict[str, str]:
    """Returns authorization headers with JWT token."""
    return {"Authorization": f"Bearer {test_user['token']}"}


@pytest.fixture
def valid_csv_content() -> bytes:
    """CSV content large enough for libmagic to detect as text/csv."""
    header = "category,region,sales,profit,date,qty\n"
    rows = "\n".join(
        f"{chr(65 + i)},Region{i},{100 + i * 10},{25 + i * 5},2023-01-{i + 1:02d},{10 + i}"
        for i in range(10)
    )
    return (header + rows).encode("utf-8")
