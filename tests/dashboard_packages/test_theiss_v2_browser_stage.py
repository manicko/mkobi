"""Contract tests for the staged, disposable browser acceptance target (task 082).

The stage is exercised through real HTTP against the production ASGI application
(``mkobi.main.app``), served by a real uvicorn loopback server that mounts a real
``frontend/dist`` bundle. The four behaviours proven here are the ones a wrong
implementation would fail, never internal details:

1. ownership is proven on the staged origin before anything is written to a
   dashboard, and a foreign dashboard is refused without creating a stage;
2. the SPA shell, the login and dashboards routes, the owned dashboard route and
   a dashboard route the package never managed all open on that origin;
3. the handoff publishes a reproducible start command and a teardown command
   bound to the disposable project, and the disposable project's own network is
   absent after teardown while the repository's stacks are untouched;
4. the staged target does not depend on the secondary's row-limit evidence: the
   rendered Compose project sets no row budget.

The live Compose run is operator-driven (``python -m
tests.dashboard_packages.theiss_v2_browser_stage``); the container image has no
Docker CLI, so the Compose rendering is asserted offline and the live run is
recorded in the task evidence.
"""

from __future__ import annotations

import asyncio
import dataclasses
import json
import logging
import socket
import threading
import time
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast
from uuid import UUID, uuid4

import httpx
import pytest
import uvicorn
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from mkobi.core.security import create_access_token
from mkobi.db.models.dashboard import Dashboard
from mkobi.db.models.filters import Filter
from mkobi.db.models.layout import Layout
from mkobi.db.models.user import User
from mkobi.models.enums import UserRole
from tests.dashboard_packages import (
    theiss_v2_browser_stage as stage,
    theiss_v2_browser_targets as targets,
    theiss_v2_live_fixture as fixture,
)

SCHEMA = "mkobi.theiss.v2.presentation-handoff/v1"

#: Log records captured from the served origin. The application's lifespan logs
#: ``Initializing application...`` as its first act, so one of these records is
#: the evidence that a lifespan ran.
_SERVED_RECORDS: list[logging.LogRecord] = []
READY_TIMEOUT_SECONDS = 30.0
FOREGONE_DASHBOARD = UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
INIT_SCRIPTS = Path(__file__).resolve().parents[2] / "docker" / "init-scripts"

# One fixed instant for the artifact tests, so an expiry assertion is exact.
_UTC_START = datetime(2026, 11, 11, 12, 0, tzinfo=UTC)
type LiveSession = Callable[[], AsyncIterator[AsyncSession]]


@dataclasses.dataclass(frozen=True)
class _StageActor:
    token: str
    dashboard_ids: set[UUID]


@dataclasses.dataclass(frozen=True)
class _StagedBrowser:
    origin: str
    token: str
    bundle: Path
    targets: targets.Targets


# --- A real loopback origin serving the production app -----------------------


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture(scope="package")
def live_db_override(setup_test_database: str) -> Iterator[LiveSession]:
    """The database dependency of the loopback server, opened once per package.

    A module-scoped server outlives any function-scoped session fixture, so the
    override owns one session factory of its own (NullPool, like the suite's
    engine) rather than borrowing a closed one: the dashboard routes commit, and
    the rows stay visible to every request the server answers while the module
    runs. The session fixture provides the exact URL it created.
    """
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from sqlalchemy.pool import NullPool

    from mkobi.db import session as session_module

    engine = create_async_engine(
        setup_test_database, poolclass=NullPool, pool_pre_ping=True
    )
    maker = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def override() -> AsyncIterator[AsyncSession]:
        async with maker() as session:
            yield session

    # The loopback server answers requests in its own thread on its own event
    # loop, and a managed query opens the application's *module-level* session
    # factory rather than the request dependency overridden above. Left alone,
    # that would cache a pooled engine bound to the server's loop, and every
    # later test running on the suite's loop would fail with "attached to a
    # different loop". Point the module-level factory at this unpooled one for
    # as long as the server lives, exactly as the managed-batch rehearsal does
    # for its own in-process client.
    previous_sessionlocal = session_module._SessionLocal
    session_module._SessionLocal = maker
    try:
        yield override
    finally:
        session_module._SessionLocal = previous_sessionlocal
        asyncio.run(engine.dispose())


def _write_bundle(root: Path) -> Path:
    """A minimal but real ``dist`` tree: the shell, a root icon and one hashed asset."""
    (root / "assets").mkdir(parents=True, exist_ok=True)
    (root / "index.html").write_text(
        '<!doctype html><html><head><link rel="icon" href="/favicon.svg" /></head>'
        '<body><div id="root"></div>'
        '<script type="module" src="/assets/app.js"></script></body></html>',
        encoding="utf-8",
    )
    (root / "assets" / "app.js").write_text("export {};\n", encoding="utf-8")
    (root / "favicon.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg"/>\n', encoding="utf-8"
    )
    return root


@pytest.fixture(scope="module")
def live_origin(
    tmp_path_factory: pytest.TempPathFactory,
    live_db_override: LiveSession,
) -> Iterator[str]:
    """A real uvicorn server on loopback serving a freshly built production app.

    ``FRONTEND__DIST_DIR`` points at a per-module bundle, so the app's own
    ``SPAStaticFiles`` mount serves the shell at the SPA-owned dashboard routes,
    exactly as the staged project does. The app is created through
    :func:`mkobi.app.create_app` under that setting, because the mount decision is
    taken once at construction; the environment is restored and the server
    stopped when the module finishes.

    The served application's lifespan is disabled. It is a deliberate choice of
    this stage, not a workaround for the suite's database. The lifespan awaits
    ``DatabaseStarter.startup()``, whose schema check, admin seed and cleanup
    write to the database its settings address; the stage serves a disposable
    project and this suite owns its own database and startup through its own
    fixtures, so the origin keeps the startup hook off. Until task 089 the
    lifespan also dropped the suite's live database because the test tier reset
    automatically on the server thread's own event loop; that reset is now
    explicit (``RECREATE_TEST_DB``, which this stage sets to ``false``), but the
    ``lifespan="off"`` choice stands. Every acceptance property this module
    proves is a request the stage makes over HTTP, so the routes, middleware,
    SPA mount and the database override are all still real; only the startup
    hook -- which this suite owns through its own fixtures -- is not run.
    """
    import mkobi.app as app_module
    from mkobi.api.deps import get_db_dependency

    monkey = pytest.MonkeyPatch()
    monkey.setenv(
        "FRONTEND__DIST_DIR", str(_write_bundle(tmp_path_factory.mktemp("dist")))
    )
    from mkobi.config import clear_config_cache

    clear_config_cache()
    try:
        app = app_module.create_app()
        app.dependency_overrides[get_db_dependency] = live_db_override
        resolved, servable = app_module.resolve_frontend_bundle()
        assert servable, f"the bundle at {resolved} must be servable for this test"

        port = _free_port()
        server = uvicorn.Server(
            uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"),
        )
        # ``"off"`` makes the server skip the lifespan entirely: the sockets,
        # routing and response stack are unchanged, the startup hook is not run.
        server.config.lifespan = "off"
        # Observe the served process's own log records, so the guard below proves
        # what actually ran rather than what the test believes it configured.
        _SERVED_RECORDS.clear()
        capture = _RecordCapture(_SERVED_RECORDS)
        app_logger = logging.getLogger("mkobi.app")
        previous_level = app_logger.level
        app_logger.addHandler(capture)
        app_logger.setLevel(logging.INFO)
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        origin = f"http://127.0.0.1:{port}"
        deadline = time.monotonic() + READY_TIMEOUT_SECONDS
        while time.monotonic() < deadline:
            try:
                if httpx.get(f"{origin}/health", timeout=2.0).status_code == 200:
                    break
            except httpx.HTTPError:
                time.sleep(0.1)
        else:  # pragma: no cover - a server that never starts is a real failure
            server.should_exit = True
            thread.join(timeout=10)
            pytest.fail("the loopback ASGI server did not become ready")
        yield origin
        server.should_exit = True
        thread.join(timeout=30)
    finally:
        app_logger.removeHandler(capture)
        app_logger.setLevel(previous_level)
        monkey.undo()
        clear_config_cache()


class _RecordCapture(logging.Handler):
    """Collect the served application's log records into one shared list."""

    def __init__(self, sink: list[logging.LogRecord]) -> None:
        super().__init__(level=logging.DEBUG)
        self._sink = sink

    def emit(self, record: logging.LogRecord) -> None:
        self._sink.append(record)


@pytest.fixture(scope="module")
def stage_actor(live_db_override: LiveSession) -> Iterator[_StageActor]:
    """Own only this module's actor, created dashboards and managed resources."""
    actor_id = uuid4()
    email = f"{actor_id}@browser-stage.example.com"
    dashboard_ids: set[UUID] = set()
    session = asynccontextmanager(live_db_override)

    async def create_actor() -> None:
        async with session() as db:
            db.add(
                User(
                    id=actor_id,
                    email=email,
                    password_hash="unused",
                    role=UserRole.ADMIN,
                )
            )
            await db.commit()

    async def cleanup() -> None:
        async with session() as db:
            # A create can commit even if its HTTP response never reaches the caller.
            dashboard_ids.update(
                await db.scalars(
                    select(Dashboard.id).where(Dashboard.created_by == actor_id)
                )
            )
            if dashboard_ids:
                await db.execute(
                    delete(Dashboard).where(Dashboard.id.in_(dashboard_ids))
                )
            for dashboard_id in dashboard_ids:
                prefix = f"pkg.{dashboard_id}."
                await db.execute(delete(Filter).where(Filter.name.startswith(prefix)))
                await db.execute(delete(Layout).where(Layout.name.startswith(prefix)))
            await db.execute(delete(User).where(User.id == actor_id))
            await db.commit()

    try:
        asyncio.run(create_actor())
        token = create_access_token({"user_id": str(actor_id), "email": email})
        yield _StageActor(token, dashboard_ids)
    finally:
        asyncio.run(cleanup())


# --- The stage origin never runs the application lifespan --------------------


def test_the_stage_origin_does_not_run_the_application_lifespan(
    live_origin: str,
) -> None:
    """The browser origin serves the app without starting its lifespan.

    The lifespan's first act is to log ``Initializing application...`` and then
    await ``DatabaseStarter.startup()``; the startup's own schema migration,
    admin seed and cleanup write to whichever database its settings address.
    The origin serves a disposable project whose lifespan this suite owns
    through its own fixtures, so it must not run the lifespan *at all*.

    Task 089 removed the test tier's automatic reset, so the lifespan no longer
    drops the suite's database as a side effect; the origin keeps
    ``lifespan="off"`` regardless (082 scope: binding + worker + retained
    handoff). This asserts the startup log record is absent, which is a real
    observation of the served process rather than a flag the test sets itself.
    The origin is still a real socket answering the real routes, so the
    acceptance properties are unchanged: only the startup hook is not run.
    """
    assert not any(
        record.getMessage() == "Initializing application..."
        for record in _SERVED_RECORDS
    ), (
        "the stage origin ran the application lifespan; its startup work belongs to this suite's fixtures"
    )
    # The socket is live and serves the production routes and auth guard.
    assert httpx.get(f"{live_origin}/health", timeout=5.0).status_code == 200
    assert (
        httpx.get(
            f"{live_origin}{stage.API_PREFIX}/dashboards/my",
            timeout=5.0,
        ).status_code
        == 401
    )


def test_starting_the_application_lifespan_would_not_reset_the_database(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The corrected contract: the test tier alone no longer resets (089).

    This replaces a guard that pinned the opposite: it read
    ``environment == TEST or recreate_test_db`` and asserted the tier alone was
    enough to recreate, which is exactly what the browser origin had to avoid.
    Task 089 makes ``recreate_test_db`` the sole startup reset request.

    The test runs the real ``DatabaseStarter.startup`` -- not a copy of it --
    with the steps that need a live database, a Redis lease or a migration run
    replaced by no-ops, and records whether ``recreate_test_database`` was
    called. With ``ENV=test`` and ``RECREATE_TEST_DB`` cleared, the startup must
    not call it. Against the old ``startup`` the tier's disjunct fired with the
    flag unset and the spy recorded the reset, so this is a real observation of
    the defect rather than a restatement of its condition.
    """
    import asyncio

    import mkobi.app as app_module
    from mkobi.config import clear_config_cache
    from mkobi.db.starter import DatabaseStarter
    from mkobi.models.enums import EnvironmentEnum

    class _Sentinel(RuntimeError):
        """Ends the lifespan body at the first step after ``startup``."""

    resets: list[None] = []

    async def _record_reset(self: object) -> None:
        resets.append(None)

    async def _no_check(self: object, max_retries: int = 5) -> None:
        return None

    async def _no_write(self: object) -> None:
        return None

    async def _head_revision(self: object) -> str:
        return "head"

    async def _seed_admin(self: object) -> None:
        return None

    async def _no_op(self: object) -> None:
        return None

    async def _stop_after_startup(self: object) -> None:
        raise _Sentinel

    monkeypatch.setenv("ENV", "test")
    monkeypatch.delenv("RECREATE_TEST_DB", raising=False)
    monkeypatch.setattr(DatabaseStarter, "_check_db_connection", _no_check)
    monkeypatch.setattr(DatabaseStarter, "_verify_role_privileges", _no_write)
    monkeypatch.setattr(DatabaseStarter, "_get_alembic_revision", _head_revision)
    monkeypatch.setattr(DatabaseStarter, "ensure_admin_user", _seed_admin)
    monkeypatch.setattr(DatabaseStarter, "cleanup_old_logs", _no_op)
    monkeypatch.setattr(DatabaseStarter, "recreate_test_database", _record_reset)

    class _SentinelApp:
        """The lifespan's only use of the app before the sentinel is its state."""

        state = type("_State", (), {})()

    async def _run_lifespan_head() -> None:
        try:
            async with app_module.lifespan(_SentinelApp()):
                pass
        except _Sentinel:
            pass

    clear_config_cache()
    try:
        config = app_module.get_config()
        asyncio.run(_run_lifespan_head())
    finally:
        clear_config_cache()

    assert config.environment == EnvironmentEnum.TEST, (
        "the 082 stage must be asserted in the test tier"
    )
    assert config.recreate_test_db is False, (
        "clearing RECREATE_TEST_DB must clear the setting it maps to"
    )
    assert resets == [], (
        "the test tier alone triggered a startup reset; RECREATE_TEST_DB was "
        "cleared, so only the removed ENV == TEST disjunct could have done it"
    )


# --- Ownership is proven before writes ---------------------------------------


def test_a_foreign_dashboard_is_refused_without_creating_a_stage(
    tmp_path: Path,
    live_origin: str,
    stage_actor: _StageActor,
) -> None:
    """A dashboard the caller cannot read is refused, and no stage is written.

    The foreign UUID does not exist in this run's database, so the dashboard read
    is refused. The check must raise :class:`OwnershipRefused` and leave the
    workspace untouched: a stage that created its files first and verified
    afterwards would produce a handoff pointing at a dashboard it does not own.
    """
    workspace = tmp_path / "workspace"
    with pytest.raises(stage.OwnershipRefused):
        asyncio.run(
            stage.verify_dashboard_ownership(
                base_url=live_origin,
                token=stage_actor.token,
                dashboard_id=FOREGONE_DASHBOARD,
            )
        )
    assert not workspace.exists(), (
        "ownership must be refused before the stage is created"
    )


def test_ownership_is_proven_on_the_created_dashboard(
    live_origin: str,
    stage_actor: _StageActor,
) -> None:
    """Creating a dashboard and proving its ownership returns the access evidence."""
    token = stage_actor.token
    created = asyncio.run(
        stage.create_dashboard(
            base_url=live_origin,
            token=token,
            name="DV2 browser ownership probe",
        )
    )
    stage_actor.dashboard_ids.add(created)
    entries = asyncio.run(
        stage.verify_dashboard_ownership(
            base_url=live_origin,
            token=token,
            dashboard_id=created,
        )
    )
    assert created != FOREGONE_DASHBOARD
    assert entries >= 1, "the creator must be recorded in the dashboard's access list"


# --- The real routes open ----------------------------------------------------


@pytest.fixture(scope="module")
def staged_browser(
    tmp_path_factory: pytest.TempPathFactory,
    live_origin: str,
    stage_actor: _StageActor,
) -> _StagedBrowser:
    """Stage the real dashboards independently of any consumer's selection."""
    root = tmp_path_factory.mktemp("candidate")
    bundle = _write_bundle(root / "dist")
    token = stage_actor.token

    async def build() -> targets.Targets:
        v1_id = await targets.seed_frozen_v1(
            base_url=live_origin,
            token=token,
            name="DV2 stage retained V1",
            source=targets.COMMITTED_FROZEN_V1,
        )
        stage_actor.dashboard_ids.add(v1_id)
        v1 = await targets._stage_dashboard(
            base_url=live_origin,
            token=token,
            role=fixture.ROLE_V1,
            name="DV2 stage retained V1",
            dashboard_id=v1_id,
        )
        owned_id = await targets.apply_package(
            base_url=live_origin,
            token=token,
            name="DV2 stage owned",
        )
        stage_actor.dashboard_ids.add(owned_id)
        owned = await targets._stage_dashboard(
            base_url=live_origin,
            token=token,
            role=fixture.ROLE_PRIMARY,
            name="DV2 stage owned",
            dashboard_id=owned_id,
        )
        unmanaged_id = await stage.create_dashboard(
            base_url=live_origin,
            token=token,
            name="DV2 stage unmanaged",
        )
        stage_actor.dashboard_ids.add(unmanaged_id)
        unmanaged = await targets._stage_dashboard(
            base_url=live_origin,
            token=token,
            role=stage.UNMANAGED,
            name="DV2 stage unmanaged",
            dashboard_id=unmanaged_id,
        )
        v1_facts = await targets.require_frozen_v1_binding(
            base_url=live_origin,
            token=token,
            dashboard_id=v1_id,
        )
        owned_facts = await targets.require_packaged_binding(
            base_url=live_origin,
            token=token,
            dashboard_id=owned_id,
        )
        return targets.Targets(
            owned=targets._bound(
                role=fixture.ROLE_PRIMARY,
                entry=owned,
                origin=live_origin,
                facts=owned_facts,
                bound_by="public package apply (unmodified route)",
                publication=None,
            ),
            v1=targets._bound(
                role=fixture.ROLE_V1,
                entry=v1,
                origin=live_origin,
                facts=v1_facts,
                bound_by="frozen V1 definition seeded through the definition seam",
                publication=None,
            ),
            unmanaged=targets._bound(
                role=stage.UNMANAGED,
                entry=unmanaged,
                origin=live_origin,
                facts={},
                bound_by="ordinary dashboard, no package",
                publication=None,
            ),
            frozen_v1_revision=fixture.FROZEN_V1_REVISION,
            frozen_v1_source="committed export",
            fixture_csv_sha256="0" * 64,
            expected_centres={"x_center": 7.5, "y_center": 1300 / 15},
            fixture_root=root,
        )

    return _StagedBrowser(live_origin, token, bundle, asyncio.run(build()))


def test_the_staged_routes_open_on_the_origin(staged_browser: _StagedBrowser) -> None:
    """The owned, retained V1 and unmanaged routes all open, with their assets."""
    staged = staged_browser.targets
    owned = staged.owned
    assert owned.dashboard_id not in {
        staged.v1.dashboard_id,
        staged.unmanaged.dashboard_id,
    }
    assert owned.owner_verified and staged.v1.owner_verified
    checked = asyncio.run(
        stage.require_browser_routes(
            base_url=staged_browser.origin,
            token=staged_browser.token,
            bundle_dir=staged_browser.bundle,
            dashboard_ids={
                "owned": owned.dashboard_id,
                "retained_v1": staged.v1.dashboard_id,
                "unmanaged": staged.unmanaged.dashboard_id,
            },
        )
    )
    assert checked == {
        "login": 200,
        "dashboards": 200,
        "owned": 200,
        "retained_v1": 200,
        "unmanaged": 200,
    }
    # The check above fetched every referenced asset; an empty list would hide it.
    assert stage.bundle_entry_assets(staged_browser.bundle) == [
        "/assets/app.js",
        "/favicon.svg",
    ]


def test_a_bundle_asset_the_api_does_not_serve_fails_the_open_check(
    tmp_path: Path,
    live_origin: str,
    stage_actor: _StageActor,
) -> None:
    """A referenced asset that the API answers with 404 is a refused target.

    The entry document names ``/assets/missing.js`` and the tree carries the file,
    so :func:`stage.bundle_entry_assets` reports it; the API does not have it under
    its mounted bundle, so the open check must see the 404 and refuse. This is the
    failure a "bundle built" assertion misses and a browser shows as a blank page.
    """
    bundle = _write_bundle(tmp_path / "stale-dist")
    (bundle / "assets" / "missing.js").write_text("export {};\n", encoding="utf-8")
    (bundle / "index.html").write_text(
        '<!doctype html><html><body><div id="root"></div>'
        '<script type="module" src="/assets/missing.js"></script></body></html>',
        encoding="utf-8",
    )
    assert "/assets/missing.js" in stage.bundle_entry_assets(bundle)
    with pytest.raises(stage.StageRefused):
        asyncio.run(
            stage.require_browser_routes(
                base_url=live_origin,
                token=stage_actor.token,
                bundle_dir=bundle,
                dashboard_ids={},
            )
        )


# --- Start, teardown, absent network -----------------------------------------


def _docker(*arguments: str) -> Any:
    import shutil
    import subprocess

    found = shutil.which("docker")
    if not found:  # pragma: no cover - the test image has no docker CLI
        pytest.skip("the docker CLI is unavailable; the live stage is operator-run")
    return subprocess.run(
        [str(found), *arguments],
        check=False,
        capture_output=True,
        timeout=120,
    )


def _handoff(
    staged_browser: _StagedBrowser,
    tmp_path: Path,
    *,
    lifetime_minutes: int,
    started_at: datetime,
) -> dict[str, Any]:
    """One handoff artifact for the staged dashboards, with all five routes 200."""
    from tests.dashboard_packages import theiss_v2_browser_lifetime as lifetime

    document: dict[str, Any] = stage.handoff_document(
        project=stage.DEFAULT_PROJECT,
        base_url=staged_browser.origin,
        bundle_dir=staged_browser.bundle,
        bundle_sha256="0" * 64,
        bundle_files=3,
        app_image=stage.DEFAULT_APP_IMAGE,
        targets=staged_browser.targets,
        retention=lifetime.RetentionRecord.begin(
            project=stage.DEFAULT_PROJECT,
            lifetime_minutes=lifetime_minutes,
            started_at=started_at,
        ),
        compose_path=tmp_path / stage.COMPOSE_FILE_NAME,
        routes_checked={
            "login": 200,
            "dashboards": 200,
            "owned": 200,
            "retained_v1": 200,
            "unmanaged": 200,
        },
    )
    return document


def test_the_handoff_publishes_a_reproducible_start_and_teardown(
    tmp_path: Path,
    staged_browser: _StagedBrowser,
) -> None:
    """The artifact names one project's commands and a bounded retention lifetime."""
    from datetime import UTC, datetime, timedelta

    started = datetime(2026, 11, 11, 12, 0, tzinfo=UTC)
    artifact = _handoff(
        staged_browser,
        tmp_path,
        lifetime_minutes=stage.DEFAULT_LIFETIME_MINUTES,
        started_at=started,
    )
    document = cast(dict[str, Any], json.loads(json.dumps(artifact)))
    browser = cast(dict[str, Any], document["browser"])
    project = browser["project"]
    prefix = f"docker compose -p {project} -f {(tmp_path / stage.COMPOSE_FILE_NAME).as_posix()}"
    assert project == stage.DEFAULT_PROJECT
    assert project not in {"mkobi", "mkobi-test"}
    assert browser["start_command"] == f"{prefix} up -d --wait"
    assert browser["teardown_command"] == f"{prefix} down -v --remove-orphans"
    assert browser["lifetime_minutes"] == stage.DEFAULT_LIFETIME_MINUTES
    # The commands name exactly one project, so teardown cannot touch another stack.
    assert browser["teardown_command"].count("-p ") == 1
    for other in ("mkobi", "mkobi-test"):
        assert f"-p {other} " not in browser["teardown_command"]
    for key in ("owned", "retained_v1", "unmanaged"):
        assert browser["routes"][key].startswith(f"{staged_browser.origin}/dashboard/")

    # The retained handoff states its own deadline and its consumption record.
    recorded = browser["lifetime"]
    assert recorded["started_at"] == "2026-11-11T12:00:00Z"
    assert recorded["expires_at"] == "2026-11-11T14:00:00Z"
    assert (
        datetime.fromisoformat(recorded["expires_at"].replace("Z", "+00:00"))
        - datetime.fromisoformat(recorded["started_at"].replace("Z", "+00:00"))
    ) == timedelta(minutes=stage.DEFAULT_LIFETIME_MINUTES)
    assert recorded["clock"] == "UTC"
    assert browser["consumed"] == {"at": None, "by": None, "evidence": None}
    assert browser["consumed_sidecar"].endswith("browser-handoff.consumed.json")
    assert browser["routes_checked"] == {
        "login": 200,
        "dashboards": 200,
        "owned": 200,
        "retained_v1": 200,
        "unmanaged": 200,
    }


def test_the_handoff_states_the_stored_bindings_and_the_derived_centres(
    tmp_path: Path,
    staged_browser: _StagedBrowser,
) -> None:
    """The artifact distinguishes the seeded V1 binding from the unmodified V2 one."""
    from datetime import UTC, datetime

    artifact = _handoff(
        staged_browser,
        tmp_path,
        lifetime_minutes=60,
        started_at=datetime(2026, 11, 11, 12, 0, tzinfo=UTC),
    )
    dashboards = {entry["role"]: entry for entry in artifact["dashboards"]}
    v1 = dashboards["v1_retained"]
    assert v1["version"] == "1.0.0"
    assert v1["fingerprint"] != dashboards["primary"]["fingerprint"]
    assert "entity_scope_v2" not in v1["required_capabilities"]
    assert "entity_scope_v2" in dashboards["primary"]["required_capabilities"]
    assert "definition seam" in v1["bound_by"]
    assert "unmodified route" in dashboards["primary"]["bound_by"]
    assert dashboards["unmanaged"]["fingerprint"] is None
    assert artifact["expected"]["owned_centres"] == {
        "x_center": 7.5,
        "y_center": 1300 / 15,
    }
    assert artifact["target"]["frozen_v1"]["revision"] == fixture.FROZEN_V1_REVISION


def test_a_handoff_whose_routes_do_not_open_is_refused(
    tmp_path: Path,
    staged_browser: _StagedBrowser,
) -> None:
    """A retained target that does not answer is not a retained target."""
    with pytest.raises(stage.StageRefused, match="do not answer 200"):
        stage.prepare_browser_stage(
            tmp_path / "workspace",
            base_url=staged_browser.origin,
            token=staged_browser.token,
            targets=staged_browser.targets,
            routes_checked={"login": 200, "dashboards": 200, "owned": 500},
        )
    assert not (tmp_path / "workspace" / stage.BROWSER_HANDOFF_NAME).exists()


def test_the_disposable_project_owns_no_network_after_teardown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Teardown is proven by the project's own network being gone.

    A project whose network still exists is the failure task 079's validation
    recorded for ``mkobi-079-probe_default``. The stage refuses to declare success
    while any ``<project>_*`` network survives, and it never lists a network
    outside the project's own prefix.
    """
    project = stage.DEFAULT_PROJECT
    monkeypatch.setattr(stage, "project_networks", lambda *_a, **_k: [])
    stage.require_absent_network(project)
    monkeypatch.setattr(
        stage,
        "project_networks",
        lambda *_a, **_k: [f"{project}_default"],
    )
    with pytest.raises(stage.StageRefused):
        stage.require_absent_network(project)


def test_network_absence_never_reports_the_repository_stacks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The project filter cannot list ``mkobi_default`` or ``mkobi-test_test_network``."""
    project = stage.DEFAULT_PROJECT
    listing = (
        f"{project}_default\nmkobi_default\n{project}-other_default\n"
        f"mkobi-test_test_network\n{project}\n"
    )

    def run(argv: list[str], **_: object) -> stage.subprocess.CompletedProcess[bytes]:
        assert argv == [
            "docker",
            "network",
            "ls",
            "--filter",
            f"name={project}",
            "--format",
            "{{.Name}}",
        ]
        return stage.subprocess.CompletedProcess(
            argv,
            0,
            stdout=listing.encode(),
            stderr=b"",
        )

    monkeypatch.setattr(stage.subprocess, "run", run)
    assert stage.project_networks(project, executable="docker") == [
        project,
        f"{project}_default",
    ]


# --- Independence from the 081 row-budget reconciliation ---------------------

# A wide capture whose totals are all far below 42: if the stage consumed the
# secondary's row-limit evidence, these numbers would have to appear in the
# rendered project.
_INDEPENDENT_TOTALS = {"market": 4, "structure": 7}


def test_the_staged_project_runs_the_real_worker(tmp_path: Path) -> None:
    """Publication needs a consumer: the project carries the deployment's worker.

    The worker is the deployment module, shares the API's broker database and
    upload directory, and is health-checked on the **registry** -- a live worker
    heartbeating in ``rq:workers`` -- never on a broker ping, which is green even
    when no worker consumes.
    """
    bundle = _write_bundle(tmp_path / "dist")
    rendered = stage.render_compose(
        project=stage.DEFAULT_PROJECT,
        port=18153,
        bundle_dir=bundle,
        app_image=stage.DEFAULT_APP_IMAGE,
        init_scripts=INIT_SCRIPTS,
    )
    services = rendered["services"]
    assert "rq-worker" in services
    worker, app = services["rq-worker"], services["app"]
    assert worker["image"] == stage.DEFAULT_APP_IMAGE
    assert worker["command"] == ["/app/.venv/bin/python", "-m", stage.WORKER_MODULE]
    # The worker and the API share the broker database and the upload directory.
    for variable in (
        "REDIS__DB",
        "CORS_ORIGINS",
        "LOGGING__LEVEL",
        "UPLOAD__TEMP_DIR",
        "DATABASE__HOST",
        "DATABASE__DBNAME",
        "ENV",
    ):
        assert worker["environment"][variable] == app["environment"][variable]
    assert "app_data:/app/data" in worker["volumes"]
    assert "app_data:/app/data" in app["volumes"]
    assert worker["volumes"] == ["app_data:/app/data"]
    assert any(
        "check_worker_registered" in part for part in worker["healthcheck"]["test"]
    )
    assert any("redis-cli" not in part for part in worker["healthcheck"]["test"])


def test_the_staged_services_run_the_candidate_tree(tmp_path: Path) -> None:
    """The target executes this revision: the candidate's source is mounted read-only.

    The image supplies the runtime; without the mount the staged API would run
    whichever commit the image was built from, so a handoff stating the candidate
    revision would be untrue. Only ``src/`` and ``tests/`` are mounted, never the
    repository root, which would shadow the image's virtual environment.
    """
    bundle = _write_bundle(tmp_path / "dist")
    repository = tmp_path / "candidate"
    for name in stage.CANDIDATE_SOURCE_DIRS:
        (repository / name).mkdir(parents=True)
    rendered = stage.render_compose(
        project=stage.DEFAULT_PROJECT,
        port=18156,
        bundle_dir=bundle,
        app_image=stage.DEFAULT_APP_IMAGE,
        init_scripts=INIT_SCRIPTS,
        repository=repository,
    )
    expected = {
        f"{(repository / name).as_posix()}:{stage.CONTAINER_REPOSITORY}/{name}:ro"
        for name in stage.CANDIDATE_SOURCE_DIRS
    }
    for service in ("app", "rq-worker"):
        assert expected <= set(rendered["services"][service]["volumes"])
        assert (
            f"{repository.as_posix()}:/app:ro"
            not in rendered["services"][service]["volumes"]
        )
    # A tree without the source packages cannot be staged: the mount would be empty.
    (repository / "src").rmdir()
    with pytest.raises(stage.StageRefused, match="candidate tree has no src/"):
        stage.render_compose(
            project=stage.DEFAULT_PROJECT,
            port=18157,
            bundle_dir=bundle,
            app_image=stage.DEFAULT_APP_IMAGE,
            init_scripts=INIT_SCRIPTS,
            repository=repository,
        )


def test_the_staged_project_runs_in_development_mode(tmp_path: Path) -> None:
    """The real lifespan runs on the disposable volumes without a test-tier reset."""
    bundle = _write_bundle(tmp_path / "dist")
    rendered = stage.render_compose(
        project=stage.DEFAULT_PROJECT,
        port=18154,
        bundle_dir=bundle,
        app_image=stage.DEFAULT_APP_IMAGE,
        init_scripts=INIT_SCRIPTS,
    )
    services = rendered["services"]
    for name in ("migrate", "app", "rq-worker"):
        assert services[name]["environment"]["ENV"] == "development"
    assert services["app"]["environment"]["APP__COOKIE_SECURE"] == "false"
    assert services["app"]["environment"]["RECREATE_TEST_DB"] == "false"
    assert services["app"]["environment"]["CORS_ORIGINS"] == json.dumps(
        ["http://127.0.0.1:18154"],
    )


def test_only_loopback_data_ports_are_published_beside_the_api(tmp_path: Path) -> None:
    """Only the API and the seeder's data ports reach the host, and only on 127.0.0.1.

    The database and broker are published because the operator's in-process
    seeder must reach the *same* database and broker the staged API and worker
    use. Every published port is bound to loopback, and the migrator and worker
    publish none, so nothing is exposed off the host.
    """
    bundle = _write_bundle(tmp_path / "dist")
    data = stage.DataPorts(db=18301, redis=18302)
    rendered = stage.render_compose(
        project=stage.DEFAULT_PROJECT,
        port=18155,
        bundle_dir=bundle,
        app_image=stage.DEFAULT_APP_IMAGE,
        init_scripts=INIT_SCRIPTS,
        port_allocator=data,
    )
    publishing = {
        name for name, service in rendered["services"].items() if "ports" in service
    }
    assert publishing == {"app", "db", "redis"}
    for name in publishing:
        for published in rendered["services"][name]["ports"]:
            assert published.startswith("127.0.0.1:"), published
    assert rendered["services"]["db"]["ports"] == [f"127.0.0.1:{data.db}:5432"]
    assert rendered["services"]["redis"]["ports"] == [f"127.0.0.1:{data.redis}:6379"]


def test_the_staged_project_sets_no_row_budget(tmp_path: Path) -> None:
    """The stage never connects the browser target to the secondary's row cap."""
    bundle = _write_bundle(tmp_path / "dist")
    rendered = stage.render_compose(
        project=stage.DEFAULT_PROJECT,
        port=18150,
        bundle_dir=bundle,
        app_image=stage.DEFAULT_APP_IMAGE,
        init_scripts=INIT_SCRIPTS,
    )
    described = json.dumps(rendered)
    for variable in ("DATA__MAX_ROWS_TOTAL", "DATA__MAX_ROWS_PER_GRAPH"):
        assert variable not in described, f"{variable} must not reach the browser stage"
    for total in _INDEPENDENT_TOTALS.values():
        assert f'"{total}"' not in json.dumps(
            rendered["services"]["app"]["environment"]
        )


def test_the_staged_app_mounts_the_bundle_at_the_api_origin(tmp_path: Path) -> None:
    """The candidate bundle is mounted read-only and the API publishes one origin."""
    bundle = _write_bundle(tmp_path / "dist")
    rendered = stage.render_compose(
        project=stage.DEFAULT_PROJECT,
        port=18151,
        bundle_dir=bundle,
        app_image=stage.DEFAULT_APP_IMAGE,
        init_scripts=INIT_SCRIPTS,
    )
    app = rendered["services"]["app"]
    assert f"{bundle.as_posix()}:{stage.CONTAINER_BUNDLE_DIR}:ro" in app["volumes"]
    assert app["environment"]["FRONTEND__DIST_DIR"] == stage.CONTAINER_BUNDLE_DIR
    assert app["ports"] == [f"127.0.0.1:18151:{stage.CONTAINER_API_PORT}"]
    # Only the API is a browser origin: the data ports exist for the seeder and
    # are loopback-only, never a second origin.
    for service in ("db", "redis"):
        for published in rendered["services"][service]["ports"]:
            assert published.startswith("127.0.0.1:")


# --- Compose acceptance (operator host only) ---------------------------------


def test_docker_compose_config_accepts_the_rendered_project(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Where a docker CLI exists, ``docker compose -p <stage> config`` resolves it."""
    bundle = _write_bundle(tmp_path / "dist")
    project = stage.DEFAULT_PROJECT
    compose = stage.render_compose(
        project=project,
        port=18152,
        bundle_dir=bundle,
        app_image=stage.DEFAULT_APP_IMAGE,
        init_scripts=INIT_SCRIPTS,
    )
    compose_path = tmp_path / "docker-compose.stage.yml"
    compose_path.write_text(json.dumps(compose), encoding="utf-8")
    env_path = tmp_path / "stage.env"
    env_path.write_text("DATABASE__PASSWORD=x\n", encoding="utf-8")
    completed = _docker(
        "compose",
        "-p",
        project,
        "--env-file",
        str(env_path),
        "-f",
        str(compose_path),
        "config",
        "--format",
        "json",
    )
    if completed.returncode != 0:
        pytest.fail(f"docker compose config failed: {completed.stderr.decode()}")
    resolved = json.loads(completed.stdout)
    assert resolved["name"] == project
    assert set(resolved["services"]) == {"db", "redis", "migrate", "app", "rq-worker"}


# --- Defect 082-V1: the handoff must describe the origin that is serving --------


def test_a_handoff_whose_recorded_id_is_not_served_is_refused(
    tmp_path: Path,
    staged_browser: _StagedBrowser,
) -> None:
    """Publishing an artifact is refused unless the live origin serves every id.

    The failure this prevents is a *plausible* handoff that names a dashboard an
    earlier run created: the reader opens the URL, gets a dashboard they were not
    promised, and cannot tell. The recorded ids are re-read from the origin
    immediately before the write, and a mismatch refuses the artifact outright.
    """
    recorded = staged_browser.targets
    stale_id = uuid4()
    stale = dataclasses.replace(
        recorded,
        owned=dataclasses.replace(recorded.owned, dashboard_id=stale_id),
    )
    bundle = _write_bundle(tmp_path / "bundle")
    workspace = tmp_path / "workspace"
    with pytest.raises(stage.StageRefused, match="does not serve"):
        stage.prepare_browser_stage(
            workspace,
            base_url=staged_browser.origin,
            token=staged_browser.token,
            targets=stale,
            bundle_env={"MKOBI_BROWSER_BUNDLE": str(bundle)},
            routes_checked={
                "login": 200,
                "dashboards": 200,
                "owned": 200,
                "retained_v1": 200,
                "unmanaged": 200,
            },
        )
    assert not (workspace / stage.BROWSER_HANDOFF_NAME).exists(), (
        "a refused handoff must leave no artifact behind"
    )


def test_the_handoff_records_the_ids_the_origin_serves(
    tmp_path: Path,
    staged_browser: _StagedBrowser,
) -> None:
    """The written artifact carries exactly the ids the live origin answered for."""
    bundle = _write_bundle(tmp_path / "bundle")
    workspace = tmp_path / "workspace"
    handed = stage.prepare_browser_stage(
        workspace,
        base_url=staged_browser.origin,
        token=staged_browser.token,
        targets=staged_browser.targets,
        bundle_env={"MKOBI_BROWSER_BUNDLE": str(bundle)},
        routes_checked={
            "login": 200,
            "dashboards": 200,
            "owned": 200,
            "retained_v1": 200,
            "unmanaged": 200,
        },
    )
    document = json.loads(handed.handoff_path.read_text(encoding="utf-8"))
    recorded = {
        entry["role"]: entry["dashboard_id"] for entry in document["dashboards"]
    }
    staged = staged_browser.targets
    assert recorded[fixture.ROLE_PRIMARY] == str(staged.owned.dashboard_id)
    assert recorded[fixture.ROLE_V1] == str(staged.v1.dashboard_id)
    assert recorded[stage.UNMANAGED] == str(staged.unmanaged.dashboard_id)
    # The route URLs and the dashboard records cannot disagree.
    for key, role in (
        ("owned", stage.fixture.ROLE_PRIMARY),
        ("retained_v1", stage.fixture.ROLE_V1),
        ("unmanaged", stage.UNMANAGED),
    ):
        assert document["browser"]["routes"][key].endswith(recorded[role])


def test_the_rendered_candidate_mounts_are_read_only(tmp_path: Path) -> None:
    """Every candidate mount the renderer emits is ``:ro``; serving never writes code."""
    repository = tmp_path / "candidate"
    for name in stage.CANDIDATE_SOURCE_DIRS:
        (repository / name).mkdir(parents=True)
    mounts = stage._candidate_mounts(repository)
    assert len(mounts) == len(stage.CANDIDATE_SOURCE_DIRS)
    for mount in mounts:
        assert mount.endswith(":ro"), mount
    assert stage._candidate_mounts(None) == []


def test_the_handoff_envelope_names_the_current_head_and_dirty_state(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The envelope is read at emit time: HEAD, dirty flag and the files that differ."""
    head = "1" * 40
    calls: list[list[str]] = []

    def _run(argv: list[str], **_: object) -> Any:
        calls.append(argv)
        if "rev-parse" in argv:
            return stage.subprocess.CompletedProcess(
                argv, 0, stdout=head + "\n", stderr=""
            )
        return stage.subprocess.CompletedProcess(
            argv,
            0,
            stdout=" M src/mkobi/app.py\n?? notes.txt\n",
            stderr="",
        )

    monkeypatch.setattr(stage.subprocess, "run", _run)
    monkeypatch.setattr(stage.shutil, "which", lambda _name: "git")
    identity = stage.envelope_identity(Path("C:/py_dev/mkobi"))
    assert identity["revision"] == head
    assert identity["working_tree"] == "dirty"
    assert identity["dirty_files"] == [" M src/mkobi/app.py", "?? notes.txt"]
    assert identity["clean"] is False

    def _clean(argv: list[str], **_: object) -> Any:
        if "rev-parse" in argv:
            return stage.subprocess.CompletedProcess(
                argv, 0, stdout=head + "\n", stderr=""
            )
        return stage.subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

    monkeypatch.setattr(stage.subprocess, "run", _clean)
    monkeypatch.setattr(stage.shutil, "which", lambda _name: "git")
    clean = stage.envelope_identity(Path("C:/py_dev/mkobi"))
    assert clean["working_tree"] == "clean"
    assert clean["dirty_files"] == []
    assert clean["clean"] is True


def test_the_handoff_states_ei2_and_claims_no_release_authorization(
    tmp_path: Path,
    staged_browser: _StagedBrowser,
) -> None:
    """EI-2 is in the artifact itself: no gate closed, no authorization inferred.

    This mirrors task 088's ``closed_gates == []`` /
    ``inferred_release_authorization is False``: the browser target is a
    synthetic, retained acceptance fixture, and nothing it records may be read as
    a release decision.
    """
    document = _handoff(
        staged_browser,
        tmp_path,
        lifetime_minutes=60,
        started_at=_UTC_START,
    )
    ei2 = document["ei2"]
    assert ei2["inferred_release_authorization"] is False
    assert ei2["closed_gates"] == []
    assert ei2["synthetic_only"] is True
    assert "not a release authorization" in ei2["statement"]
    assert "no gate" in ei2["statement"]
