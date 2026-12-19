"""Stage the owned, disposable browser target for DV2 presentation acceptance.

Task 079 proved the two-origin synthetic handoff headlessly. This module turns the
same handoff into a *browser* target Codex can open: one explicitly named
disposable Compose project with its own PostgreSQL, Redis and migrate services,
the pinned candidate API (``mkobi/app:local``) and the candidate's built frontend
bundle served by that same API at the same origin.

The module owns four things and nothing else:

* the **handoff artifact**, ``browser-handoff.json``, whose schema stays
  :data:`~tests.dashboard_packages.theiss_v2_live_fixture.HANDOFF_SCHEMA`
  (``mkobi.theiss.v2.presentation-handoff/v1``) and which adds the staged
  ``browser`` block (project, origins, bundle, routes, lifetime) the 079 handoff
  document did not carry;
* the **staged Compose project** and its ``.env`` (synthetic credentials only, in
  the run environment, never in the artifact);
* the **retained V1 and unmanaged route dashboards**, each created only after the
  API proves the caller owns it (:func:`prepare_browser_stage`);
* the **start** and **teardown** command surfaces; teardown verifies the project's
  own network is absent afterwards.

The bundle is git-ignored, so it is never assumed: it is resolved from
``MKOBI_BROWSER_BUNDLE`` or built deliberately with ``npm --prefix frontend run
build``, and the handoff records its digest and file count.

Nothing here touches the candidate's row budgets: the staged target runs on the
packaged :class:`mkobi.config.DataSettings` defaults, so browser usability never
depends on the secondary's row-limit evidence from task 081.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import shutil
import socket
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

import httpx

from tests.dashboard_packages import (
    theiss_v2_browser_lifetime as lifetime,
    theiss_v2_browser_targets as targets,
    theiss_v2_live_fixture as fixture,
)

logger = logging.getLogger(__name__)

API_PREFIX = "/api/v1"

# --- Artifact names ----------------------------------------------------------

BROWSER_HANDOFF_NAME = "browser-handoff.json"
COMPOSE_FILE_NAME = "docker-compose.stage.yml"

BUNDLE_NAME = "dist"

# --- Compose contract --------------------------------------------------------

# The task-scoped project name. It is never ``mkobi`` or ``mkobi-test``: a
# disposable project must not share a container, volume or network with either
# long-lived stack (plan 38 §2).
PROJECT_PREFIX = "mkobi-082-"
DEFAULT_PROJECT = "mkobi-082-stage"

# The pinned candidate images. The app image is the locally-built tag the
# repository is the image store for; the database and broker are pinned by the
# same digests ``docker/docker-compose.yml`` resolves.
APP_IMAGE_ENV = "MKOBI_BROWSER_APP_IMAGE"
DEFAULT_APP_IMAGE = "mkobi/app:local"
DB_IMAGE = (
    "postgres:19-bookworm@sha256:"
    "f8b826440669ad283328d2ac8326682539eddd91867904ad5abf4ec19269d241"
)
REDIS_IMAGE = (
    "redis:8.2-alpine@sha256:"
    "7bf99e749e708a74bdd2834487531700d2a5d60c0898bcafcdee48a5e7ad5571"
)

# The container port the API listens on; the host side is a free loopback port.
CONTAINER_API_PORT = 8000
# Where the staged bundle is mounted inside the API container. The default
# ``FRONTEND__DIST_DIR`` is ``frontend/dist`` relative to the process working
# directory (``/app``), so the stage sets the absolute path explicitly rather
# than relying on where the process happens to start.
CONTAINER_BUNDLE_DIR = "/app/frontend/dist"

# Container-side ports; the host side is allocated by the caller.
CONTAINER_DB_PORT = 5432
CONTAINER_REDIS_PORT = 6379

# The worker module the deployed ``rq-worker`` service runs. The project's own
# worker is what turns a finalized batch into published rows, so the staged
# target runs it rather than publishing in-process.
WORKER_MODULE = "mkobi.rq_worker_wrapper"

# Where the candidate overlay is mounted, read-only. ``src/`` is mounted too even
# when the image already carries it: the stage must run *this* tree, not whichever
# commit the image was built from.
CONTAINER_REPOSITORY = "/app"
CANDIDATE_SOURCE_DIRS: tuple[str, ...] = ("src", "tests")

# The loopback-band start for the host port (clear of 8010/5173/15434/6381 and of
# the 18081/18082 the offline Compose test already renders).
DEFAULT_PORT_BAND = 18100
PORT_ATTEMPTS = 40

# A staged target is disposable, never permanent: the artifact states a lifetime.
DEFAULT_LIFETIME_MINUTES = 120

# --- Browser vocabulary ------------------------------------------------------

# The SPA shell is served by the API itself when the bundle is mounted
# (``app.py`` mounts ``SPAStaticFiles`` only when the bundle is servable), so the
# browser target is one origin, never a second Vite origin.
DASHBOARD_ROUTE_PREFIX = "/dashboard"
SPA_SHELL_ROUTE = DASHBOARD_ROUTE_PREFIX + "/{dashboard_id}"
DASHBOARDS_ROUTE = "/dashboards"
LOGIN_ROUTE = "/login"

# --- Staged identities -------------------------------------------------------

# The unmanaged-route dashboard has no package applied, so it exercises the SPA
# route entry point that no managed dashboard provides.
UNMANAGED = "unmanaged"

OWNED_DASHBOARD_NAME = "DV2 browser acceptance owned"
V1_DASHBOARD_NAME = "DV2 browser acceptance retained V1"
UNMANAGED_DASHBOARD_NAME = "DV2 browser acceptance unmanaged"

# The five routes Codex opens on the staged origin.
BROWSER_ROUTE_KEYS: tuple[str, ...] = (
    "login",
    "dashboards",
    "owned",
    "retained_v1",
    "unmanaged",
)

DASHBOARD_PATH = "/dashboards/{dashboard_id}"
DASHBOARD_ACCESS_PATH = "/dashboards/{dashboard_id}/access"

# --- Credentials (run environment only) --------------------------------------

SYNTHETIC_JWT_SECRET = "browser-stage-synthetic-jwt-secret-32-chars"
SYNTHETIC_ADMIN_USERNAME = "stage-admin@example.com"
SYNTHETIC_ADMIN_PASSWORD = "stage-admin-synthetic-password"
SYNTHETIC_DB_PASSWORD = "stage-db-synthetic-password"
SYNTHETIC_APP_PASSWORD = "stage-app-synthetic-password"


class OwnershipRefused(ValueError):
    """The caller cannot prove it owns the dashboard, so nothing is written there."""


class StageRefused(ValueError):
    """The staging inputs cannot produce a usable browser target."""


class BrowserRoute(StrEnum):
    """The route families the handoff publishes for Codex."""

    SHELL = SPA_SHELL_ROUTE
    LOGIN = LOGIN_ROUTE
    DASHBOARDS = DASHBOARDS_ROUTE
    DASHBOARD = DASHBOARD_ROUTE_PREFIX
    API = API_PREFIX


# --- Staged state ------------------------------------------------------------

#: One staged dashboard, its role and the API evidence ownership was proven on.
#: The target module creates and records them; the stage reads them back.
type StagedDashboard = targets.StagedDashboard


@dataclass(frozen=True)
class BrowserStage:
    """One prepared browser target: files on disk and the resolved host origin."""

    root: Path
    project: str
    host_port: int
    base_url: str
    compose_path: Path
    bundle_dir: Path
    handoff_path: Path
    owned: StagedDashboard
    v1: StagedDashboard
    unmanaged: StagedDashboard
    bundle_sha256: str
    bundle_files: int
    app_image: str
    lifetime_minutes: int
    retention: lifetime.RetentionRecord

    @property
    def owned_route(self) -> str:
        """The full URL of the owned dashboard's browser route."""
        return f"{self.base_url}/dashboard/{self.owned.dashboard_id}"

    @property
    def v1_route(self) -> str:
        """The full URL of the retained V1 dashboard's browser route."""
        return f"{self.base_url}/dashboard/{self.v1.dashboard_id}"

    @property
    def unmanaged_route(self) -> str:
        """The full URL of the unmanaged dashboard's browser route."""
        return f"{self.base_url}/dashboard/{self.unmanaged.dashboard_id}"


# --- Bundle resolution -------------------------------------------------------


def bundle_digest(bundle_dir: Path) -> tuple[str, int]:
    """The digest and file count of one built bundle.

    The digest is over the sorted ``relative path + bytes`` pairs, so two builds
    of the same source agree and a rebuilt-but-different bundle does not.
    An empty or missing bundle is refused: a staged target that serves nothing is
    not a browser target.
    """
    root = Path(bundle_dir)
    if not (root / "index.html").is_file():
        raise StageRefused(
            f"{root} carries no index.html; build the candidate frontend first "
            "(npm --prefix frontend run build) or point MKOBI_BROWSER_BUNDLE at it"
        )
    digest = hashlib.sha256()
    files = sorted(path for path in root.rglob("*") if path.is_file())
    for path in files:
        digest.update(path.relative_to(root).as_posix().encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest(), len(files)


def resolve_bundle(workspace: Path, environment: Mapping[str, str]) -> Path:
    """Copy the candidate bundle into the owned workspace and return the copy.

    ``MKOBI_BROWSER_BUNDLE`` names an existing build; otherwise the bundle is
    built deliberately from ``frontend/`` with the repository's own npm script.
    Either way the bytes are copied into the owned workspace, so a later rebuild
    of the working tree cannot silently change what the browser target serves.
    """
    target = Path(workspace) / BUNDLE_NAME
    if target.exists():
        shutil.rmtree(target)
    override = environment.get("MKOBI_BROWSER_BUNDLE", "").strip()
    if override:
        source = Path(override).resolve()
        bundle_digest(source)
        shutil.copytree(source, target)
        logger.info("Staged the supplied frontend bundle from %s", source)
        return target
    frontend = Path(__file__).resolve().parents[2] / "frontend"
    executable = shutil.which("npm")
    if executable is None:
        raise StageRefused(
            "no npm on PATH and no MKOBI_BROWSER_BUNDLE; the candidate bundle cannot "
            "be built or supplied"
        )
    completed = subprocess.run(
        [executable, "run", "build"],
        cwd=frontend,
        check=False,
        capture_output=True,
        timeout=1800,
    )
    if completed.returncode != 0:
        raise StageRefused(
            "npm --prefix frontend run build failed: "
            + completed.stderr.decode(errors="replace")[-800:]
        )
    shutil.copytree(frontend / "dist", target)
    return target


# --- Free loopback port ------------------------------------------------------


def _port_is_free(port: int) -> bool:
    """Whether ``127.0.0.1:<port>`` can still be bound on this host."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def choose_port(start: int = DEFAULT_PORT_BAND) -> int:
    """The first free loopback port at or above ``start``; bounded to ``PORT_ATTEMPTS``."""
    for offset in range(PORT_ATTEMPTS):
        port = start + offset
        if _port_is_free(port):
            return port
    raise StageRefused(
        f"no free loopback port in {start}..{start + PORT_ATTEMPTS - 1}; "
        "set MKOBI_BROWSER_PORT_BAND to a free band"
    )


# --- Compose rendering -------------------------------------------------------


def _require_project(project: str) -> str:
    """Refuse a project name the repository's own stacks hold."""
    if project in {"mkobi", "mkobi-test"}:
        raise StageRefused(
            f"{project!r} is a long-lived repository stack; a disposable stage needs "
            "its own task-scoped project name"
        )
    if not project.startswith(PROJECT_PREFIX):
        raise StageRefused(
            f"the disposable project must be named {PROJECT_PREFIX}<suffix>, got {project!r}"
        )
    return project


def _candidate_mounts(repository: Path | None) -> list[str]:
    """The candidate tree mounted read-only, so the target runs *this* revision.

    The image is the runtime (interpreter, installed dependencies, system
    libraries); the source and test packages come from the candidate tree. That
    is what makes the handoff's recorded revision true: the staged API and worker
    execute the code at that revision, not whichever commit the image carries.
    Only the source directories are mounted -- never the repository root, which
    would shadow the image's virtual environment.
    """
    if repository is None:
        return []
    root = Path(repository)
    mounts: list[str] = []
    for name in CANDIDATE_SOURCE_DIRS:
        source = root / name
        if not source.is_dir():
            raise StageRefused(f"the candidate tree has no {name}/ to mount")
        mounts.append(f"{source.as_posix()}:{CONTAINER_REPOSITORY}/{name}:ro")
    return mounts


@dataclass(frozen=True)
class DataPorts:
    """The loopback ports the staged database and broker are published on.

    They exist for exactly one reason: the operator's in-process seeder must reach
    the *same* database and broker the staged API and ``rq-worker`` use. Both are
    bound to ``127.0.0.1``, so nothing is exposed off the host.
    """

    db: int
    redis: int


def render_compose(
    *,
    project: str,
    port: int,
    bundle_dir: Path,
    app_image: str,
    init_scripts: Path,
    port_allocator: DataPorts | None = None,
    repository: Path | None = None,
) -> dict[str, Any]:
    """The staged Compose project: one origin, its own database, broker, migrator and worker.

    The API is the pinned candidate image and mounts the staged bundle read-only
    at ``CONTAINER_BUNDLE_DIR``, so the browser is served by the same origin it
    calls for ``/api``. The database and broker carry no host port: only the API
    is published, on a free loopback port.

    The project runs in **development** mode on its own disposable volumes, so the
    real application lifespan runs (schema check, admin seed) without any test-tier
    database reset. ``APP__COOKIE_SECURE`` is off because the origin is plain HTTP
    and the SPA holds a secure-flagged cookie otherwise.

    The ``rq-worker`` is the deployment's own worker module, and its healthcheck
    observes the worker **registry**, never the broker: a Redis ping is green even
    when no worker consumes the queue, while publication needs a live consumer.
    """
    _require_project(project)
    if port_allocator is None:
        # The offline render proves the file's shape only; the operator always
        # supplies the ports its in-process seeder will connect to.
        port_allocator = DataPorts(db=port + 1, redis=port + 2)
    database = {
        "POSTGRES_DB": "bidb",
        "POSTGRES_USER": "postgres",
        "POSTGRES_PASSWORD": SYNTHETIC_DB_PASSWORD,
        "MKOBI_APP_PASSWORD": SYNTHETIC_APP_PASSWORD,
        "POSTGRES_INITDB_ARGS": "--locale-provider=builtin --locale=C.UTF-8",
    }
    shared = {
        "ENV": "development",
        "DATABASE__HOST": "db",
        "DATABASE__PORT": "5432",
        "DATABASE__DBNAME": "bidb",
        # Belt and braces: development mode never resets, and this flag would
        # only matter in the test tier, which the stage never selects.
        "RECREATE_TEST_DB": "false",
        "REDIS__HOST": "redis",
        "REDIS__PORT": "6379",
        "REDIS__DB": "0",
        "JWT__SECRET_KEY": SYNTHETIC_JWT_SECRET,
        "JWT__ALGORITHM": "HS256",
        "ADMIN_USERNAME": SYNTHETIC_ADMIN_USERNAME,
        "ADMIN_PASSWORD": SYNTHETIC_ADMIN_PASSWORD,
        "UPLOAD__TEMP_DIR": "/app/data/tmp_uploads",
        "CORS_ORIGINS": json.dumps([_http_base(port)]),
        "LOGGING__LEVEL": "INFO",
        "APP__COOKIE_SECURE": "false",
    }
    service_credentials = {
        "DATABASE__USER": "mkobi_app",
        "DATABASE__PASSWORD": SYNTHETIC_APP_PASSWORD,
        "DATABASE__ADMIN_USER": "postgres",
        "DATABASE__ADMIN_PASSWORD": SYNTHETIC_DB_PASSWORD,
    }
    return {
        "name": project,
        "services": {
            "db": {
                "image": DB_IMAGE,
                "environment": database,
                "volumes": [
                    f"{Path(init_scripts).as_posix()}:/docker-entrypoint-initdb.d:ro",
                    "postgres_data:/var/lib/postgresql",
                ],
                # Published on loopback only, so the operator's in-process seeder
                # reaches the *same* database the staged API and worker use. It is
                # never reachable off the host.
                "ports": [f"127.0.0.1:{port_allocator.db}:{CONTAINER_DB_PORT}"],
                "healthcheck": {
                    "test": ["CMD-SHELL", "pg_isready -U postgres -d bidb"],
                    "interval": "5s",
                    "timeout": "5s",
                    "retries": "10",
                    "start_period": "10s",
                },
            },
            "redis": {
                "image": REDIS_IMAGE,
                # Same reason as the database: the in-process seeder queues into
                # the *same* broker the staged worker consumes from.
                "ports": [f"127.0.0.1:{port_allocator.redis}:{CONTAINER_REDIS_PORT}"],
                "healthcheck": {
                    "test": ["CMD", "redis-cli", "ping"],
                    "interval": "5s",
                    "timeout": "3s",
                    "retries": "10",
                },
            },
            "migrate": {
                "image": app_image,
                "command": [
                    "sh",
                    "-c",
                    "alembic upgrade head && python -m mkobi.db.starter --reconcile-release-grants mkobi_app",
                ],
                "environment": {
                    **shared,
                    "DATABASE__USER": "postgres",
                    "DATABASE__PASSWORD": SYNTHETIC_DB_PASSWORD,
                    "DATABASE__ADMIN_USER": "postgres",
                    "DATABASE__ADMIN_PASSWORD": SYNTHETIC_DB_PASSWORD,
                },
                "depends_on": {"db": {"condition": "service_healthy"}},
                "restart": "no",
            },
            "app": {
                "image": app_image,
                "command": [
                    "uvicorn",
                    "src.mkobi.main:app",
                    "--host",
                    "0.0.0.0",
                    "--port",
                    str(CONTAINER_API_PORT),
                ],
                "environment": {
                    **shared,
                    **service_credentials,
                    "FRONTEND__DIST_DIR": CONTAINER_BUNDLE_DIR,
                },
                "volumes": [
                    f"{Path(bundle_dir).as_posix()}:{CONTAINER_BUNDLE_DIR}:ro",
                    *_candidate_mounts(repository),
                    "app_data:/app/data",
                ],
                "ports": [f"127.0.0.1:{port}:{CONTAINER_API_PORT}"],
                "depends_on": {
                    "migrate": {"condition": "service_completed_successfully"},
                    "db": {"condition": "service_healthy"},
                    "redis": {"condition": "service_healthy"},
                },
                "healthcheck": {
                    "test": [
                        "CMD",
                        "curl",
                        "-f",
                        f"http://localhost:{CONTAINER_API_PORT}/health",
                    ],
                    "interval": "5s",
                    "timeout": "5s",
                    "retries": "20",
                    "start_period": "20s",
                },
            },
            "rq-worker": {
                "image": app_image,
                "command": ["/app/.venv/bin/python", "-m", WORKER_MODULE],
                "environment": {**shared, **service_credentials},
                "volumes": [*_candidate_mounts(repository), "app_data:/app/data"],
                "depends_on": {
                    "migrate": {"condition": "service_completed_successfully"},
                    "db": {"condition": "service_healthy"},
                    "redis": {"condition": "service_healthy"},
                },
                "healthcheck": {
                    "test": [
                        "CMD",
                        "/app/.venv/bin/python",
                        "-c",
                        f"from {WORKER_MODULE} import check_worker_registered as ok; "
                        "raise SystemExit(0 if ok() else 1)",
                    ],
                    "interval": "10s",
                    "timeout": "10s",
                    "retries": "3",
                    "start_period": "60s",
                },
            },
        },
        "volumes": {"postgres_data": None, "app_data": None},
        "networks": {"default": {"driver": "bridge"}},
    }


def _compose_arguments(project: str, compose_path: Path) -> str:
    """The staggered ``docker compose`` prefix bound to exactly one project."""
    return f"docker compose -p {_require_project(project)} -f {compose_path.as_posix()}"


def start_command(project: str, compose_path: Path) -> str:
    """The reproducible start command for one staged project.

    The project carries its own synthetic credentials inline (``render_compose``),
    so the command needs no ``--env-file``: there is no external file whose absence
    would silently start a half-configured stack.
    """
    return f"{_compose_arguments(project, compose_path)} up -d --wait"


def teardown_command(project: str, compose_path: Path) -> str:
    """The reproducible teardown command: this project's resources only.

    ``down -v`` removes exactly the containers, the named volumes and the network
    of ``<project>``; ``--remove-orphans`` additionally removes containers labelled
    for this project but no longer declared. Neither can reach ``mkobi`` or
    ``mkobi-test``.
    """
    return f"{_compose_arguments(project, compose_path)} down -v --remove-orphans"


def project_networks(project: str, *, executable: str | None = None) -> list[str]:
    """The network names this project still owns (empty once teardown is complete).

    Compose names a project's default network ``<project>_default``; the query is
    filtered on the project's own prefix so it can never list ``mkobi_default`` or
    ``mkobi-test_test_network``.
    """
    executable = executable or shutil.which("docker")
    if executable is None:
        raise StageRefused(
            "no docker CLI on PATH; the network absence cannot be proven"
        )
    completed = subprocess.run(
        [
            executable,
            "network",
            "ls",
            "--filter",
            f"name={project}",
            "--format",
            "{{.Name}}",
        ],
        check=False,
        capture_output=True,
        timeout=60,
    )
    if completed.returncode != 0:
        raise StageRefused(
            "docker network ls failed: "
            + completed.stderr.decode(errors="replace")[:400]
        )
    names = completed.stdout.decode(errors="replace").split()
    return sorted(
        name for name in names if name == project or name.startswith(f"{project}_")
    )


def require_absent_network(project: str, *, executable: str | None = None) -> None:
    """Prove the disposable project owns no network any more, or refuse."""
    remaining = project_networks(project, executable=executable)
    if remaining:
        raise StageRefused(
            f"project {project} still owns networks: {', '.join(remaining)}; "
            "teardown is incomplete"
        )


# --- Ownership before writes -------------------------------------------------
#
# Ownership is proven with ``httpx.AsyncClient``, the transport the probe and the
# rest of the suite already use, so the live run and the tests drive the same
# code path: a real ASGI server in the test, the staged project's origin live.


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", "Accept": "application/json"}


def _client(base_url: str, timeout: float) -> httpx.AsyncClient:
    """One bounded client for one origin; the caller owns its lifetime."""
    return httpx.AsyncClient(
        base_url=f"{base_url.rstrip('/')}{API_PREFIX}", timeout=timeout
    )


def _json_or_none(response: httpx.Response) -> Any:
    """The decoded body, or ``None`` when it is not JSON."""
    try:
        return response.json()
    except ValueError:
        return None


async def verify_dashboard_ownership(
    *,
    base_url: str,
    token: str,
    dashboard_id: UUID,
    timeout: float = 30.0,
) -> int:
    """Prove the caller owns ``dashboard_id`` before anything is written to it.

    Ownership is proven on two public read surfaces: the dashboard read must
    answer for exactly this UUID, and the access list (which only that
    dashboard's administrator may list) must answer ``200``. A refusal, another
    dashboard's answer, or an unreadable body is :class:`OwnershipRefused`; the
    caller then stages nothing on that target.
    """
    async with _client(base_url, timeout) as client:
        detail = await client.get(
            DASHBOARD_PATH.format(dashboard_id=dashboard_id),
            headers=_bearer(token),
        )
        if detail.status_code != 200:
            raise OwnershipRefused(
                f"the caller cannot read dashboard {dashboard_id} "
                f"(status {detail.status_code}); refusing to stage into a foreign dashboard"
            )
        body = _json_or_none(detail)
        answered = body.get("id") if isinstance(body, dict) else None
        if str(answered) != str(dashboard_id):
            raise OwnershipRefused(
                f"the dashboard read answered for {answered!r}, "
                f"expected the owned {dashboard_id}"
            )
        access = await client.get(
            DASHBOARD_ACCESS_PATH.format(dashboard_id=dashboard_id),
            headers=_bearer(token),
        )
        if access.status_code != 200:
            raise OwnershipRefused(
                f"the caller cannot administer dashboard {dashboard_id} "
                f"(access list status {access.status_code})"
            )
        entries = _json_or_none(access)
    if not isinstance(entries, list):
        raise OwnershipRefused("the access list is not a list; ownership is unproven")
    return len(entries)


async def login(
    *,
    base_url: str,
    username: str,
    password: str,
    timeout: float = 30.0,
) -> str:
    """Acquire the bearer token the staged API issues for the run's admin."""
    async with _client(base_url, timeout) as client:
        response = await client.post(
            "/auth/login",
            json={"email": username, "password": password},
        )
    if response.status_code != 200:
        raise StageRefused(f"staged API login answered {response.status_code}")
    body = _json_or_none(response)
    token = body.get("access_token") if isinstance(body, dict) else None
    if not token:
        raise StageRefused("staged API login returned no access token")
    return str(token)


async def create_dashboard(
    *,
    base_url: str,
    token: str,
    name: str,
    timeout: float = 30.0,
) -> UUID:
    """Create one release-backed, unmanaged dashboard the stage then owns.

    The Generic blank-create HTTP route refuses after task 491, so the test
    stage seeds the row directly in the target database through the
    authoritative release reference and grants its caller ownership.
    """
    from mkobi.core.security import decode_token
    from mkobi.db.session import get_async_sessionlocal
    from tests.template_release_support import create_dashboard_row

    payload = decode_token(token) or {}
    actor_value = payload.get("user_id")
    if not actor_value:
        raise StageRefused("the staged token carries no user identity")
    actor_id = UUID(str(actor_value))
    maker = await get_async_sessionlocal()
    async with maker() as db:
        dashboard = await create_dashboard_row(
            db,
            name=name,
            config={"graph_types": ["bar"]},
            created_by=actor_id,
            grant_user_id=actor_id,
        )
        await db.commit()
        return dashboard.id


async def rename_owned_dashboard(
    *,
    base_url: str,
    token: str,
    dashboard_id: UUID,
    name: str,
    timeout: float = 30.0,
) -> None:
    """Rename a dashboard **only after** its ownership is proven on the same origin.

    The write boundary expects a full config, so the rename sends the creation
    defaults plus the new name; the stage renames, it never reconfigures.
    """
    await verify_dashboard_ownership(
        base_url=base_url,
        token=token,
        dashboard_id=dashboard_id,
    )
    async with _client(base_url, timeout) as client:
        response = await client.put(
            DASHBOARD_PATH.format(dashboard_id=dashboard_id),
            json={"name": name, "config": {"graph_types": ["bar"]}},
            headers=_bearer(token),
        )
    if response.status_code != 200:
        raise StageRefused(
            f"the owned dashboard update answered {response.status_code}"
        )


# --- Routes the browser must open --------------------------------------------
#
# ``/`` is the API's own JSON index (declared before the SPA mount), so the
# browser's *shell* is a SPA-owned route: ``/dashboard/<id>``. The bundle's own
# entry document and its root assets are read from the staged tree and fetched by
# name, so a bundle whose ``index.html`` references a file the API does not serve
# (a missing ``/favicon.svg`` or a hashed ``/assets/*`` chunk) is caught here.


async def route_status(
    *,
    base_url: str,
    path: str,
    token: str | None = None,
    timeout: float = 30.0,
) -> tuple[int, str]:
    """The status and content type one browser path answers with (a real HTTP read)."""
    headers = _bearer(token) if token else {"Accept": "text/html"}
    async with httpx.AsyncClient(
        base_url=base_url.rstrip("/"),
        timeout=timeout,
        follow_redirects=False,
    ) as client:
        response = await client.get(path, headers=headers)
    return response.status_code, response.headers.get("content-type", "")


def bundle_entry_assets(bundle_dir: Path) -> list[str]:
    """Every root-relative asset the bundle's entry document references.

    Only paths that exist as files in the staged tree are returned, so the check
    asserts what the candidate actually ships; an absolute URL is ignored because
    the stage serves one origin.
    """
    entry = (Path(bundle_dir) / "index.html").read_text(encoding="utf-8")
    references = {match for match in re.findall(r'(?:src|href)="(/[^"]+)"', entry)}
    return sorted(
        reference
        for reference in references
        if (Path(bundle_dir) / reference.lstrip("/")).is_file()
    )


async def require_browser_routes(
    *,
    base_url: str,
    token: str,
    dashboard_ids: Mapping[str, UUID],
    bundle_dir: Path,
) -> dict[str, int]:
    """Every route Codex opens, and every asset its shell references, must answer.

    ``owned`` and ``retained_v1`` are the managed dashboard routes; ``unmanaged``
    is the dashboard created without a package, whose route proves the SPA router
    opens a dashboard no package manages. Each must answer ``200`` ``text/html``;
    each referenced asset must answer ``200``. A 404 on either is a target that
    builds but does not open.
    """
    checked: dict[str, int] = {}
    for name, path in (("login", LOGIN_ROUTE), ("dashboards", DASHBOARDS_ROUTE)):
        status, kind = await route_status(base_url=base_url, path=path)
        if status != 200 or "text/html" not in kind:
            raise StageRefused(
                f"the SPA route {path} answered {status} {kind!r}; the bundle is not served"
            )
        checked[name] = status
    for role, dashboard_id in dashboard_ids.items():
        path = f"{DASHBOARD_ROUTE_PREFIX}/{dashboard_id}"
        status, kind = await route_status(base_url=base_url, path=path)
        if status != 200 or "text/html" not in kind:
            raise StageRefused(f"the {role} dashboard route answered {status} {kind!r}")
        checked[role] = status
    for asset in bundle_entry_assets(bundle_dir):
        status, _kind = await route_status(base_url=base_url, path=asset)
        if status != 200:
            raise StageRefused(
                f"the staged bundle references {asset}, which answered {status}"
            )
    return checked


# --- Preparation -------------------------------------------------------------

# ``prepare_browser_stage`` renders the project and writes the handoff for
# dashboards that are already proven. The operator entry point lives in
# ``theiss_v2_browser_stage_driver`` (host only): it builds the bundle, starts the
# project, populates the dashboards through the public API and then calls this.


def _serialize(document: dict[str, Any]) -> bytes:
    """Stable JSON bytes: sorted keys, fixed indentation, UTF-8, trailing newline."""
    text = json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True)
    return (text + "\n").encode("utf-8")


def _write_atomically(path: Path, payload: bytes) -> None:
    """Replace ``path`` in one step, so a reader never sees a half-written artifact.

    A consumer may open the handoff while the stage is still finishing; writing to
    a sibling and renaming over the target means the file is either the complete
    previous artifact or the complete new one, never a truncated mixture.
    """
    staged = path.with_name(f".{path.name}.partial")
    try:
        staged.write_bytes(payload)
        os.replace(staged, path)
    finally:
        staged.unlink(missing_ok=True)


async def _unserved(
    *,
    base_url: str,
    token: str,
    targets: targets.Targets,
) -> list[str]:
    """The recorded dashboards the live origin does not answer with their own id."""
    origin = base_url.rstrip("/")
    problems: list[str] = []
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    async with httpx.AsyncClient(
        base_url=f"{origin}{API_PREFIX}",
        timeout=30.0,
    ) as client:
        for entry in (targets.owned, targets.v1, targets.unmanaged):
            path = f"/dashboards/{entry.dashboard_id}"
            response = await client.get(path, headers=headers)
            if response.status_code != 200:
                problems.append(
                    f"{entry.role}={entry.dashboard_id} ({response.status_code})"
                )
                continue
            body = _json_or_none(response)
            answered = body.get("id") if isinstance(body, dict) else None
            if str(answered) != str(entry.dashboard_id):
                problems.append(
                    f"{entry.role}={entry.dashboard_id} (origin answered {answered!r})"
                )
    return problems


def _refuse_unserved(
    *,
    base_url: str,
    token: str,
    targets: targets.Targets,
) -> None:
    """Refuse to publish a handoff whose recorded ids the live origin does not serve.

    This is the guard against a *plausible* artifact: another run's dashboard, or
    one replaced after seeding, would otherwise be published as if it were the
    target. The refusal happens before the write, so a refused handoff leaves no
    artifact behind at all.
    """
    problems = asyncio.run(_unserved(base_url=base_url, token=token, targets=targets))
    if problems:
        raise StageRefused(
            "the live origin at "
            f"{base_url.rstrip('/')} does not serve the recorded dashboards: "
            + "; ".join(problems)
        )


def _host_port(base_url: str) -> int:
    return int(urlsplit(base_url).port or CONTAINER_API_PORT)


def write_compose(
    root: Path,
    *,
    project: str,
    port: int,
    bundle_dir: Path,
    app_image: str,
    port_allocator: DataPorts,
    repository: Path | None = None,
) -> tuple[Path, dict[str, Any]]:
    """Write the rendered Compose project into ``root`` and return it with its path."""
    compose_path = Path(root) / COMPOSE_FILE_NAME
    document = render_compose(
        project=project,
        port=port,
        bundle_dir=bundle_dir,
        app_image=app_image,
        init_scripts=Path(__file__).resolve().parents[2] / "docker" / "init-scripts",
        port_allocator=port_allocator,
        repository=repository,
    )
    compose_path.write_text(
        json.dumps(document, indent=2) + "\n",
        encoding="utf-8",
    )
    return compose_path, document


def prepare_browser_stage(
    workspace: Path,
    *,
    base_url: str,
    token: str,
    targets: targets.Targets,
    bundle_env: Mapping[str, str] | None = None,
    app_image: str | None = None,
    port: int | None = None,
    port_allocator: DataPorts | None = None,
    repository: Path | None = None,
    lifetime_minutes: int = DEFAULT_LIFETIME_MINUTES,
    project: str = DEFAULT_PROJECT,
    started_at: datetime | None = None,
    routes_checked: Mapping[str, int] | None = None,
    liveness: lifetime.Liveness | None = None,
    consumed: lifetime.Consumption | None = None,
    bundle_source: Mapping[str, str] | None = None,
) -> BrowserStage:
    """Write the staged Compose project and the handoff for already-proven dashboards.

    Every dashboard in ``targets`` has already had ownership proven on ``base_url``
    by :func:`targets.populate` (and its binding read back), so this function never
    records a dashboard the run does not own. ``routes_checked`` and ``liveness``
    are the observations the driver made immediately before handing off; a route
    that is not ``200`` refuses the handoff, because a retained target that does
    not open is not a retained target.

    ``bundle_env`` is read for ``MKOBI_BROWSER_BUNDLE`` only; the bundle is copied
    into the workspace, so later edits to the working tree cannot change what the
    browser target serves. ``bundle_source`` records where the bytes came from
    (candidate ``HEAD``, build command or supplied directory).
    """
    _require_project(project)
    for entry in (targets.owned, targets.v1, targets.unmanaged):
        if not entry.owner_verified:
            raise OwnershipRefused(
                f"the {entry.role} dashboard was never ownership-verified; refusing to stage it"
            )
    answered = dict(routes_checked or {})
    missing = [key for key in BROWSER_ROUTE_KEYS if answered.get(key) != 200]
    if missing:
        raise StageRefused(
            f"the browser routes {', '.join(missing)} do not answer 200; "
            "refusing to hand off a target that does not open"
        )
    if liveness is not None and not liveness.live:
        raise StageRefused(
            "the staged project is not live; refusing to retain a dead target"
        )

    environment = dict(bundle_env or {})
    owned_root = fixture._validate_destination(Path(workspace))
    owned_root.mkdir(parents=True, exist_ok=True)

    bundle_dir = targets.fixture_root.parent / BUNDLE_NAME
    if not bundle_dir.is_dir():
        bundle_dir = resolve_bundle(owned_root, environment)
    digest, files = bundle_digest(bundle_dir)

    resolved_port = _host_port(base_url) if port is None else port
    if port_allocator is None:
        port_allocator = DataPorts(db=resolved_port + 1, redis=resolved_port + 2)
    image = app_image or environment.get(APP_IMAGE_ENV, DEFAULT_APP_IMAGE)
    # The handoff's own compose file publishes the same data ports the run seeded
    # through, so re-rendering it cannot silently point a later reader elsewhere.
    compose_path, _document = write_compose(
        owned_root,
        project=project,
        port=resolved_port,
        bundle_dir=bundle_dir,
        app_image=image,
        port_allocator=port_allocator,
        repository=repository,
    )

    record = lifetime.RetentionRecord.begin(
        project=project,
        lifetime_minutes=lifetime_minutes,
        started_at=started_at or lifetime.utc_now(),
    )
    if liveness is not None:
        record = record.with_liveness(liveness)
    if consumed is not None:
        record = record.with_consumption(consumed)

    handoff_path = owned_root / BROWSER_HANDOFF_NAME
    artifact = _serialize(
        handoff_document(
            project=project,
            base_url=base_url,
            bundle_dir=bundle_dir,
            bundle_sha256=digest,
            bundle_files=files,
            app_image=image,
            targets=targets,
            retention=record,
            compose_path=compose_path,
            routes_checked=answered,
            bundle_source=bundle_source,
            envelope={} if repository is None else envelope_identity(repository),
        )
    )
    # The ids are re-read from the live origin *before* the artifact exists, so a
    # stale or foreign dashboard can never be published as if it were served.
    _refuse_unserved(base_url=base_url, token=token, targets=targets)
    _write_atomically(handoff_path, artifact)
    logger.info(
        "Staged the DV2 browser target for project %s at %s (bundle %s, %d files, "
        "retained until %s)",
        project,
        base_url,
        digest[:12],
        files,
        record.as_payload()["expires_at"],
    )
    return BrowserStage(
        root=owned_root,
        project=project,
        host_port=resolved_port,
        base_url=base_url,
        compose_path=compose_path,
        bundle_dir=bundle_dir,
        handoff_path=handoff_path,
        owned=targets.staged(fixture.ROLE_PRIMARY),
        v1=targets.staged(fixture.ROLE_V1),
        unmanaged=targets.staged(UNMANAGED),
        bundle_sha256=digest,
        bundle_files=files,
        app_image=image,
        lifetime_minutes=lifetime_minutes,
        retention=record,
    )


# --- Handoff artifact --------------------------------------------------------


def handoff_document(
    *,
    project: str,
    base_url: str,
    bundle_dir: Path,
    bundle_sha256: str,
    bundle_files: int,
    app_image: str,
    targets: targets.Targets,
    retention: lifetime.RetentionRecord,
    compose_path: Path,
    routes_checked: Mapping[str, int] | None = None,
    bundle_source: Mapping[str, str] | None = None,
    envelope: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """The ``mkobi.theiss.v2.presentation-handoff/v1`` artifact for the stage.

    The 079 handoff described what to stage; this one describes what *is* staged
    and names the browser target's own identity: project, origin, bundle, routes,
    the populated dashboards with their stored bindings and query proofs, the
    derived G11 centres, and the bounded lifetime the target is retained for.
    Credentials are the stage's synthetic inline admin and are named here.
    """
    origin = base_url.rstrip("/")
    answered = dict(routes_checked or {})
    return {
        "schema": fixture.HANDOFF_SCHEMA,
        "workspace": str(Path(bundle_dir).parent),
        "envelope": dict(envelope or {}),
        "browser": {
            "project": project,
            "start_command": start_command(project, compose_path),
            "teardown_command": teardown_command(project, compose_path),
            "compose_file": str(compose_path),
            "credentials_inline": True,
            "lifetime_minutes": retention.lifetime_minutes,
            lifetime.LIFETIME_BLOCK: retention.as_payload(),
            "consumed_sidecar": str(
                Path(bundle_dir).parent / lifetime.CONSUMED_SIDECAR_NAME
            ),
            "consumed": retention.consumed.as_payload(),
            "liveness": None
            if retention.liveness is None
            else retention.liveness.as_payload(),
            "routes_checked": answered,
            "app_image": app_image,
            "envelope": dict(envelope or {}),
            "bundle": {
                "directory": str(bundle_dir),
                "sha256": bundle_sha256,
                "files": bundle_files,
                "source": dict(bundle_source or {}),
                "origin": origin,
                "spa_mount": CONTAINER_BUNDLE_DIR,
            },
            "routes": {
                "shell": f"{origin}/dashboard/{targets.owned.dashboard_id}",
                "login": f"{origin}{LOGIN_ROUTE}",
                "dashboards": f"{origin}{DASHBOARDS_ROUTE}",
                "owned": f"{origin}/dashboard/{targets.owned.dashboard_id}",
                "retained_v1": f"{origin}/dashboard/{targets.v1.dashboard_id}",
                "unmanaged": f"{origin}/dashboard/{targets.unmanaged.dashboard_id}",
                "api": f"{origin}{API_PREFIX}",
            },
            "credentials": {
                "admin_username": SYNTHETIC_ADMIN_USERNAME,
                "admin_password": SYNTHETIC_ADMIN_PASSWORD,
                "note": (
                    "synthetic and disposable: this project defines its own throwaway "
                    "database, broker and admin, and is removed at teardown"
                ),
            },
        },
        "dashboards": [
            entry.as_payload()
            for entry in (targets.owned, targets.v1, targets.unmanaged)
        ],
        "target": targets.as_payload(),
        "ei2": ei2_block(),
        "expected": {
            "owned_centres": dict(targets.expected_centres),
            "viewport_checks": [
                "1280x720 desktop: the owned dashboard's eleven charts render without "
                "horizontal scroll",
                "390x844 mobile: the same dashboard stacks its charts in one column",
            ],
            "auth": "log in at /login with the browser.credentials admin",
            "retained_v1_charts": (
                "the frozen V1 contract scopes the retained dashboard to the market "
                "charts G01-G04; it has no display scope, so G11 scatter is not read there"
            ),
        },
    }


# --- Package application (owned dashboard only) ------------------------------


async def apply_package(
    *,
    base_url: str,
    token: str,
    name: str,
    package_key: str = "theiss",
    timeout: float = 60.0,
) -> UUID:
    """Apply the packaged definition, creating the **owned** dashboard it lands on.

    The package contract refuses to *synchronize* a dashboard that does not yet
    carry the package, so the first apply of a fresh target names no dashboard and
    the service creates one whose owner is the authenticated caller. The preview
    must not demand a data-invalidation acknowledgement (nothing is retained yet),
    and the apply must answer the created dashboard's UUID. The caller proves
    ownership of that UUID before anything else is written to it.
    """
    async with _client(base_url, timeout) as client:
        preview = await client.post(
            f"{DASHBOARDS_ROUTE}/packages/{package_key}/preview",
            json={},
            headers=_bearer(token),
        )
        preview_body = _json_or_none(preview)
        if preview.status_code != 200 or not isinstance(preview_body, dict):
            raise StageRefused(
                f"the package preview answered {preview.status_code}: {preview.text[:300]}"
            )
        if preview_body.get("requires_acknowledgement"):
            raise StageRefused(
                "the package would invalidate retained data on the target"
            )
        applied = await client.post(
            f"{DASHBOARDS_ROUTE}/packages/{package_key}/apply",
            json={"name": name},
            headers=_bearer(token),
        )
    body = _json_or_none(applied)
    if applied.status_code != 200 or not isinstance(body, dict):
        raise StageRefused(
            f"the package apply answered {applied.status_code}: {applied.text[:300]}"
        )
    if not body.get("dashboard_id"):
        raise StageRefused("the package apply returned no dashboard identifier")
    return UUID(str(body["dashboard_id"]))


def _http_base(port: int) -> str:
    """The loopback origin of one staged host port."""
    return f"http://127.0.0.1:{port}"


# --- Container observations --------------------------------------------------


def project_services(project: str, *, executable: str | None = None) -> dict[str, str]:
    """Every running service of this project and its state (empty once torn down)."""
    executable = executable or shutil.which("docker")
    if executable is None:
        raise StageRefused(
            "no docker CLI on PATH; the project liveness cannot be observed"
        )
    completed = subprocess.run(
        [
            executable,
            "ps",
            "--filter",
            f"label=com.docker.compose.project={project}",
            "--format",
            '{{.Label "com.docker.compose.service"}}={{.State}}',
        ],
        check=False,
        capture_output=True,
        timeout=60,
    )
    if completed.returncode != 0:
        raise StageRefused(
            "docker ps failed: " + completed.stderr.decode(errors="replace")[:400]
        )
    states: dict[str, str] = {}
    for line in completed.stdout.decode(errors="replace").split():
        name, _, state = line.partition("=")
        if name:
            states[name] = state
    return states


def project_volumes(project: str, *, executable: str | None = None) -> list[str]:
    """The named volumes this project still owns (empty once teardown is complete)."""
    executable = executable or shutil.which("docker")
    if executable is None:
        raise StageRefused("no docker CLI on PATH; the volume absence cannot be proven")
    completed = subprocess.run(
        [
            executable,
            "volume",
            "ls",
            "--filter",
            f"label=com.docker.compose.project={project}",
            "--format",
            "{{.Name}}",
        ],
        check=False,
        capture_output=True,
        timeout=60,
    )
    if completed.returncode != 0:
        raise StageRefused(
            "docker volume ls failed: "
            + completed.stderr.decode(errors="replace")[:400]
        )
    return sorted(completed.stdout.decode(errors="replace").split())


async def observe_liveness(
    *,
    project: str,
    base_url: str,
    dashboard_ids: Mapping[str, UUID],
) -> lifetime.Liveness:
    """Probe the retained target immediately before handing it off."""
    origin = base_url.rstrip("/")
    async with httpx.AsyncClient(base_url=origin, timeout=30.0) as client:
        health = await client.get("/health")
    routes: dict[str, int] = {}
    for key in BROWSER_ROUTE_KEYS:
        path = LOGIN_ROUTE if key == "login" else DASHBOARDS_ROUTE
        if key in dashboard_ids:
            path = f"{DASHBOARD_ROUTE_PREFIX}/{dashboard_ids[key]}"
        status, _kind = await route_status(base_url=origin, path=path)
        routes[key] = status
    services = project_services(project)
    return lifetime.Liveness(
        origin=origin,
        health_status=health.status_code,
        routes=routes,
        services={name: _running(state) for name, state in services.items()},
    )


def _running(state: str) -> str:
    """Normalise ``docker ps`` states: a running service is ``running``."""
    return "running" if state.lower().startswith("running") else state.lower()


def build_identity(repository: Path) -> dict[str, str]:
    """The candidate revision the bundle was built from, when it is knowable."""
    executable = shutil.which("git")
    if executable is None:
        return {"revision": "unknown", "note": "no git CLI on PATH"}
    completed = subprocess.run(
        [executable, "-C", repository.as_posix(), "rev-parse", "HEAD"],
        check=False,
        capture_output=True,
        text=True,
        timeout=60,
    )
    head = completed.stdout.strip() if completed.returncode == 0 else "unknown"
    return {"revision": head}


def envelope_identity(repository: Path) -> dict[str, Any]:
    """The tree the target runs, read at **emit** time rather than at build time.

    A consumer must be able to tell a clean snapshot from a working tree: the
    envelope records ``HEAD``, whether the tree is dirty, and (when it is) exactly
    which paths differ. Reading it when the artifact is written stops the handoff
    from describing a revision and a tree that have since moved on.
    """
    executable = shutil.which("git")
    if executable is None:
        return {
            "revision": "unknown",
            "working_tree": "unknown",
            "dirty_files": [],
            "clean": False,
            "note": "no git CLI on PATH",
        }
    head = subprocess.run(
        [executable, "-C", repository.as_posix(), "rev-parse", "HEAD"],
        check=False,
        capture_output=True,
        text=True,
        timeout=60,
    )
    status = subprocess.run(
        [executable, "-C", repository.as_posix(), "status", "--porcelain"],
        check=False,
        capture_output=True,
        text=True,
        timeout=60,
    )
    if head.returncode != 0 or status.returncode != 0:
        return {
            "revision": "unknown",
            "working_tree": "unknown",
            "dirty_files": [],
            "clean": False,
            "note": "git could not report this tree",
        }
    dirty = [line for line in status.stdout.splitlines() if line.strip()]
    return {
        "revision": head.stdout.strip(),
        "working_tree": "dirty" if dirty else "clean",
        "dirty_files": dirty,
        "clean": not dirty,
    }


# The EI-2 statement the artifact carries verbatim. Kept beside the emitter so
# the artifact and the code state the same thing in the same words.
EI2_STATEMENT = (
    "EI-2: this retained browser target is a synthetic acceptance fixture on owned "
    "disposable data. It is not a release authorization, it closes no gate, and no "
    "release authorization may be inferred from it."
)


def ei2_block() -> dict[str, Any]:
    """EI-2 as data, mirroring task 088's rehearsal artifact.

    ``closed_gates == []`` and ``inferred_release_authorization is False`` are the
    two machine-readable claims; the statement restates them in words for a human
    reader of the artifact.
    """
    return {
        "statement": EI2_STATEMENT,
        "closed_gates": [],
        "inferred_release_authorization": False,
        "synthetic_only": True,
    }


def bundle_source_identity(
    bundle_dir: Path,
    environment: Mapping[str, str],
    *,
    repository: Path,
    app_image: str | None = None,
    mounts: Sequence[str] = (),
) -> dict[str, str]:
    """Where the served bytes and executed code came from, so the artifact self-checks.

    ``revision`` is the candidate ``HEAD``; ``working_tree`` says whether the
    served ``src/`` and ``tests/`` differ from it; ``image`` and ``mounts`` state
    what the staged containers actually run, so a reader can tell an image-only
    target from a candidate-overlay one.
    """
    supplied = environment.get("MKOBI_BROWSER_BUNDLE", "").strip()
    identity = build_identity(repository)
    delta = subprocess.run(
        [
            shutil.which("git") or "git",
            "-C",
            repository.as_posix(),
            "status",
            "--porcelain",
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=60,
    )
    identity["working_tree"] = (
        ("dirty" if delta.stdout.strip() else "clean")
        if delta.returncode == 0
        else "unknown"
    )
    identity["built_from"] = (
        f"MKOBI_BROWSER_BUNDLE={supplied}"
        if supplied
        else "npm --prefix frontend run build"
    )
    if app_image is not None:
        identity["image"] = app_image
    identity["candidate_mounts"] = ",".join(mounts) if mounts else "none (image only)"
    return identity


__all__ = [
    "BrowserStage",
    "BrowserRoute",
    "OWNED_DASHBOARD_NAME",
    "OwnershipRefused",
    "StagedDashboard",
    "StageRefused",
    "UNMANAGED",
    "UNMANAGED_DASHBOARD_NAME",
    "V1_DASHBOARD_NAME",
    "apply_package",
    "bundle_digest",
    "bundle_entry_assets",
    "bundle_source_identity",
    "build_identity",
    "choose_port",
    "create_dashboard",
    "handoff_document",
    "login",
    "observe_liveness",
    "prepare_browser_stage",
    "project_networks",
    "project_services",
    "project_volumes",
    "rename_owned_dashboard",
    "render_compose",
    "require_absent_network",
    "require_browser_routes",
    "resolve_bundle",
    "route_status",
    "start_command",
    "teardown_command",
    "verify_dashboard_ownership",
    "write_compose",
]
