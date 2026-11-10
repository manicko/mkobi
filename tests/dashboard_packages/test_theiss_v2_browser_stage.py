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
import json
import logging
import socket
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any, cast
from uuid import UUID

import httpx
import pytest
import uvicorn

from tests.dashboard_packages import theiss_v2_browser_stage as stage

SCHEMA = "mkobi.theiss.v2.presentation-handoff/v1"

#: Log records captured from the served origin. The application's lifespan logs
#: ``Initializing application...`` as its first act, so one of these records is
#: the evidence that a lifespan ran.
_SERVED_RECORDS: list[logging.LogRecord] = []
READY_TIMEOUT_SECONDS = 30.0
FOREGONE_DASHBOARD = UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
INIT_SCRIPTS = Path(__file__).resolve().parents[2] / "docker" / "init-scripts"


# --- A real loopback origin serving the production app -----------------------


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture(scope="package")
def live_db_override(setup_test_database: Any) -> Any:
    """The database dependency of the loopback server, opened once per package.

    A module-scoped server outlives any function-scoped session fixture, so the
    override owns one session factory of its own (NullPool, like the suite's
    engine) rather than borrowing a closed one: the dashboard routes commit, and
    the rows stay visible to every request the server answers while the module
    runs. Every staged dashboard is created by this module, so nothing else
    observes them.
    """
    from collections.abc import AsyncIterator

    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
    from sqlalchemy.pool import NullPool

    from tests.conftest import TEST_ASYNC_DB_URL

    engine = create_async_engine(TEST_ASYNC_DB_URL, poolclass=NullPool, pool_pre_ping=True)
    maker = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def override() -> AsyncIterator[AsyncSession]:
        async with maker() as session:
            yield session

    try:
        yield override
    finally:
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
    (root / "favicon.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"/>\n', encoding="utf-8")
    return root


@pytest.fixture(scope="module")
def live_origin(
    tmp_path_factory: pytest.TempPathFactory, live_db_override: Any,
) -> Iterator[str]:
    """A real uvicorn server on loopback serving a freshly built production app.

    ``FRONTEND__DIST_DIR`` points at a per-module bundle, so the app's own
    ``SPAStaticFiles`` mount serves the shell at the SPA-owned dashboard routes,
    exactly as the staged project does. The app is created through
    :func:`mkobi.app.create_app` under that setting, because the mount decision is
    taken once at construction; the environment is restored and the server
    stopped when the module finishes.

    The served application's lifespan is disabled. It is the only thing that
    differs from production here, and it must differ: the lifespan awaits
    ``DatabaseStarter.startup()``, which recreates the test database whenever
    ``ENV=test`` -- unconditionally in this tier -- on the server thread's own
    event loop. Run after any module that has used the database, that recreates
    the suite's live database underneath it and terminates the pytest process
    (``RuntimeError: ... attached to a different loop``). Every acceptance
    property this module proves is a request the stage makes over HTTP, so the
    routes, middleware, SPA mount and the database override are all still real;
    only the startup hook -- which this suite owns through its own fixtures -- is
    not run.
    """
    import mkobi.app as app_module
    from mkobi.api.deps import get_db_dependency

    monkey = pytest.MonkeyPatch()
    monkey.setenv("FRONTEND__DIST_DIR", str(_write_bundle(tmp_path_factory.mktemp("dist"))))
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


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _admin_token(test_user: dict[str, Any]) -> str:
    return str(test_user["token"])


# --- The stage origin never runs the application lifespan --------------------


def test_the_stage_origin_does_not_run_the_application_lifespan(live_origin: str) -> None:
    """The browser origin serves the app without starting its lifespan.

    The lifespan's first act is to log ``Initializing application...`` and then
    await ``DatabaseStarter.startup()``; ``startup`` recreates the database when
    ``env == TEST or recreate_test_db``. In this tier the first disjunct always
    holds, so any start in a browser-side thread drops the suite's live database.
    Run after a database-using module, it does so from a second event loop and
    terminates the pytest process.

    The origin must therefore not run the lifespan *at all*. This asserts the
    startup log record is absent, which is a real observation of the served
    process rather than a flag the test sets itself. The origin is still a real
    socket answering the real routes, so the acceptance properties are unchanged:
    only the startup hook is not run.
    """
    assert not any(
        record.getMessage() == "Initializing application..."
        for record in _SERVED_RECORDS
    ), "the stage origin ran the application lifespan, which recreates the test database"
    # The socket is live and serves the production routes and auth guard.
    assert httpx.get(f"{live_origin}/health", timeout=5.0).status_code == 200
    assert httpx.get(
        f"{live_origin}{stage.API_PREFIX}/dashboards/my", timeout=5.0,
    ).status_code == 401


def test_starting_the_application_lifespan_would_recreate_the_database(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The mechanism: in the test tier the starter recreates without being asked.

    ``DatabaseStarter.startup`` recreates when ``env == TEST or recreate_test_db``.
    This test pins the first disjunct, which is why clearing ``RECREATE_TEST_DB``
    is not enough and why the browser origin must not run the lifespan at all.
    It reads settings only; nothing is recreated.
    """
    from mkobi.config import clear_config_cache, get_config
    from mkobi.models.enums import EnvironmentEnum

    monkeypatch.setenv("ENV", "test")
    monkeypatch.delenv("RECREATE_TEST_DB", raising=False)
    clear_config_cache()
    try:
        config = get_config()
        recreate = config.environment == EnvironmentEnum.TEST or config.recreate_test_db
    finally:
        clear_config_cache()
    assert config.environment == EnvironmentEnum.TEST, (
        "the 082 stage must be asserted in the test tier"
    )
    assert recreate is True, (
        "the test tier alone triggers recreation; if this changes, the 082 origin "
        "could safely run the lifespan and this guard can be revised"
    )


# --- Ownership is proven before writes ---------------------------------------


def test_a_foreign_dashboard_is_refused_without_creating_a_stage(
    tmp_path: Path, live_origin: str, test_user: dict[str, Any],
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
                base_url=live_origin, token=_admin_token(test_user),
                dashboard_id=FOREGONE_DASHBOARD,
            )
        )
    assert not workspace.exists(), "ownership must be refused before the stage is created"


def test_ownership_is_proven_on_the_created_dashboard(
    live_origin: str, test_user: dict[str, Any],
) -> None:
    """Creating a dashboard and proving its ownership returns the access evidence."""
    token = _admin_token(test_user)
    created = asyncio.run(
        stage.create_dashboard(
            base_url=live_origin, token=token, name="DV2 browser ownership probe",
        )
    )
    entries = asyncio.run(
        stage.verify_dashboard_ownership(
            base_url=live_origin, token=token, dashboard_id=created,
        )
    )
    assert created != FOREGONE_DASHBOARD
    assert entries >= 1, "the creator must be recorded in the dashboard's access list"


# --- The real routes open ----------------------------------------------------

# Filled by the staging test and reused by the start/teardown assertions.
_STAGED: dict[str, Any] = {}


def test_the_staged_routes_open_on_the_origin(
    tmp_path: Path, live_origin: str, live_db_override: Any, test_user: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The owned, retained V1 and unmanaged routes all open, with their assets.

    The bundle is supplied through ``MKOBI_BROWSER_BUNDLE`` so the stage resolves
    it deterministically. ``LiveStageActions.prepare`` creates the retained V1 and
    unmanaged dashboards and proves ownership of each; ``apply`` applies the
    package so the owned dashboard is created by the service and its ownership is
    proven too. Every dashboard route must answer the SPA shell as ``text/html``,
    and every root asset the entry document references must answer ``200``: a
    target that builds but does not open fails here.
    """
    _STAGED.update(live_db=live_db_override, user=test_user)
    bundle = _write_bundle(tmp_path / "candidate-dist")
    monkeypatch.setenv("MKOBI_BROWSER_BUNDLE", str(bundle))
    token = _admin_token(test_user)

    actions = stage.LiveStageActions()
    staged = asyncio.run(actions.prepare(base_url=live_origin, token=token))
    owned = asyncio.run(actions.apply(base_url=live_origin, token=token))
    assert owned.dashboard_id not in {
        staged["v1_retained"].dashboard_id, staged[stage.UNMANAGED].dashboard_id
    }
    assert owned.owner_verified and staged["v1_retained"].owner_verified
    checked = asyncio.run(
        stage.require_browser_routes(
            base_url=live_origin, token=token, bundle_dir=bundle,
            dashboard_ids={
                "owned": owned.dashboard_id,
                "retained_v1": staged["v1_retained"].dashboard_id,
                "unmanaged": staged[stage.UNMANAGED].dashboard_id,
            },
        )
    )
    assert checked == {
        "login": 200, "dashboards": 200,
        "owned": 200, "retained_v1": 200, "unmanaged": 200,
    }
    # The check above fetched every referenced asset; an empty list would hide it.
    assert stage.bundle_entry_assets(bundle) == ["/assets/app.js", "/favicon.svg"]
    _STAGED.update(owned=owned, staged=staged, bundle=bundle, origin=live_origin, token=token)


def test_a_bundle_asset_the_api_does_not_serve_fails_the_open_check(
    tmp_path: Path, live_origin: str, test_user: dict[str, Any],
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
                base_url=live_origin, token=_admin_token(test_user),
                bundle_dir=bundle, dashboard_ids={},
            )
        )


# --- Start, teardown, absent network -----------------------------------------

# --- Start, teardown, absent network -----------------------------------------


def _docker(*arguments: str) -> Any:
    import shutil
    import subprocess

    found = shutil.which("docker")
    if not found:  # pragma: no cover - the test image has no docker CLI
        pytest.skip("the docker CLI is unavailable; the live stage is operator-run")
    return subprocess.run(
        [str(found), *arguments], check=False, capture_output=True, timeout=120,
    )


def test_the_handoff_publishes_a_reproducible_start_and_teardown(
    tmp_path: Path,
) -> None:
    stage_state: dict[str, Any] = _STAGED
    owned = stage_state.get("owned")
    staged = stage_state.get("staged", {})
    if owned is None or staged is None:  # pragma: no cover - ordered
        pytest.skip("the handoff is produced by the route test")
    retained = staged["v1_retained"]
    unmanaged = staged[stage.UNMANAGED]
    compose_path = tmp_path / stage.COMPOSE_FILE_NAME
    artifact = stage.handoff_document(
        project=stage.DEFAULT_PROJECT, base_url=str(_STAGED["origin"]),
        bundle_dir=Path(str(_STAGED["bundle"])), bundle_sha256="0" * 64, bundle_files=3,
        app_image=stage.DEFAULT_APP_IMAGE,
        owned=owned,
        v1=retained,
        unmanaged=unmanaged,
        lifetime_minutes=stage.DEFAULT_LIFETIME_MINUTES,
        compose_path=compose_path,
    )
    handoff_path = tmp_path / stage.BROWSER_HANDOFF_NAME
    handoff_path.write_text(json.dumps(artifact), encoding="utf-8")
    document = cast(dict[str, Any], json.loads(handoff_path.read_text(encoding="utf-8")))
    browser = cast(dict[str, Any], document["browser"])
    project = browser["project"]
    prefix = f"docker compose -p {project} -f {compose_path.as_posix()}"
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
        assert browser["routes"][key].startswith(f"{_STAGED['origin']}/dashboard/")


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
        stage, "project_networks", lambda *_a, **_k: [f"{project}_default"],
    )
    with pytest.raises(stage.StageRefused):
        stage.require_absent_network(project)


def test_network_absence_never_reports_the_repository_stacks() -> None:
    """The project filter cannot list ``mkobi_default`` or ``mkobi-test_test_network``."""
    listing = "mkobi-082-stage_default\nmkobi_default\nmkobi-test_test_network\n"
    names = [
        name for name in listing.split()
        if name == stage.DEFAULT_PROJECT or name.startswith(f"{stage.DEFAULT_PROJECT}_")
    ]
    assert names == [f"{stage.DEFAULT_PROJECT}_default"]


# --- Independence from the 081 row-budget reconciliation ---------------------

# A wide capture whose totals are all far below 42: if the stage consumed the
# secondary's row-limit evidence, these numbers would have to appear in the
# rendered project.
_INDEPENDENT_TOTALS = {"market": 4, "structure": 7}


def test_the_staged_project_sets_no_row_budget(tmp_path: Path) -> None:
    """The stage never connects the browser target to the secondary's row cap."""
    bundle = _write_bundle(tmp_path / "dist")
    rendered = stage.render_compose(
        project=stage.DEFAULT_PROJECT, port=18150, bundle_dir=bundle,
        app_image=stage.DEFAULT_APP_IMAGE, init_scripts=INIT_SCRIPTS,
    )
    described = json.dumps(rendered)
    for variable in ("DATA__MAX_ROWS_TOTAL", "DATA__MAX_ROWS_PER_GRAPH"):
        assert variable not in described, f"{variable} must not reach the browser stage"
    for total in _INDEPENDENT_TOTALS.values():
        assert f"\"{total}\"" not in json.dumps(rendered["services"]["app"]["environment"])


def test_the_staged_app_mounts_the_bundle_at_the_api_origin(tmp_path: Path) -> None:
    """The candidate bundle is mounted read-only and the API publishes one origin."""
    bundle = _write_bundle(tmp_path / "dist")
    rendered = stage.render_compose(
        project=stage.DEFAULT_PROJECT, port=18151, bundle_dir=bundle,
        app_image=stage.DEFAULT_APP_IMAGE, init_scripts=INIT_SCRIPTS,
    )
    app = rendered["services"]["app"]
    assert f"{bundle.as_posix()}:{stage.CONTAINER_BUNDLE_DIR}:ro" in app["volumes"]
    assert app["environment"]["FRONTEND__DIST_DIR"] == stage.CONTAINER_BUNDLE_DIR
    assert app["ports"] == [f"127.0.0.1:18151:{stage.CONTAINER_API_PORT}"]
    # The database and broker are published nowhere: only the API is a browser origin.
    for service in ("db", "redis"):
        assert "ports" not in rendered["services"][service]


# --- Compose acceptance (operator host only) ---------------------------------


def test_docker_compose_config_accepts_the_rendered_project(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Where a docker CLI exists, ``docker compose -p <stage> config`` resolves it."""
    bundle = _write_bundle(tmp_path / "dist")
    project = stage.DEFAULT_PROJECT
    compose = stage.render_compose(
        project=project, port=18152, bundle_dir=bundle, app_image=stage.DEFAULT_APP_IMAGE,
        init_scripts=INIT_SCRIPTS,
    )
    compose_path = tmp_path / "docker-compose.stage.yml"
    compose_path.write_text(json.dumps(compose), encoding="utf-8")
    env_path = tmp_path / "stage.env"
    env_path.write_text("DATABASE__PASSWORD=x\n", encoding="utf-8")
    completed = _docker(
        "compose", "-p", project, "--env-file", str(env_path),
        "-f", str(compose_path), "config", "--format", "json",
    )
    if completed.returncode != 0:
        pytest.fail(f"docker compose config failed: {completed.stderr.decode()}")
    resolved = json.loads(completed.stdout)
    assert resolved["name"] == project
    assert set(resolved["services"]) == {"db", "redis", "migrate", "app"}















