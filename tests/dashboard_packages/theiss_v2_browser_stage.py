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

import hashlib
import json
import logging
import re
import os
import shutil
import socket
import subprocess
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

import httpx

from tests.dashboard_packages import theiss_v2_live_fixture as fixture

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
    "postgres:18-bookworm@sha256:"
    "3725f4e2499eef5134592b3b4ab79a543ed7f8e533b05b5b637af926630f6650"
)
REDIS_IMAGE = (
    "redis:7.4-alpine@sha256:"
    "858f009f9709ce576febc734aa78b8f6d624b82571f9ddb6bda4377c833b3499"
)

# The container port the API listens on; the host side is a free loopback port.
CONTAINER_API_PORT = 8000
# Where the staged bundle is mounted inside the API container. The default
# ``FRONTEND__DIST_DIR`` is ``frontend/dist`` relative to the process working
# directory (``/app``), so the stage sets the absolute path explicitly rather
# than relying on where the process happens to start.
CONTAINER_BUNDLE_DIR = "/app/frontend/dist"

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


@dataclass(frozen=True)
class StagedDashboard:
    """One staged dashboard, its role and the API evidence ownership was proven on."""

    role: str
    dashboard_id: UUID
    name: str
    owner_verified: bool
    access_entries: int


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
        cwd=frontend, check=False, capture_output=True, timeout=1800,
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


def render_compose(
    *, project: str, port: int, bundle_dir: Path, app_image: str,
    init_scripts: Path,
) -> dict[str, Any]:
    """The staged Compose project: one origin, its own database, broker and migrator.

    The API is the pinned candidate image and mounts the staged bundle read-only
    at ``CONTAINER_BUNDLE_DIR``, so the browser is served by the same origin it
    calls for ``/api``. The database and broker carry no host port: only the API
    is published, on a free loopback port.
    """
    _require_project(project)
    database = {
        "POSTGRES_DB": "bidb",
        "POSTGRES_USER": "postgres",
        "POSTGRES_PASSWORD": SYNTHETIC_DB_PASSWORD,
        "MKOBI_APP_PASSWORD": SYNTHETIC_APP_PASSWORD,
        "POSTGRES_INITDB_ARGS": "--locale-provider=builtin --locale=C.UTF-8",
    }
    shared = {
        "ENV": "test",
        "DATABASE__HOST": "db",
        "DATABASE__PORT": "5432",
        "DATABASE__DBNAME": "bidb",
        # The API never creates the test database: the staged project is a
        # throwaway one, and the suite's per-run database belongs to mkobi-test.
        "RECREATE_TEST_DB": "false",
        "REDIS__HOST": "redis",
        "REDIS__PORT": "6379",
        "JWT__SECRET_KEY": SYNTHETIC_JWT_SECRET,
        "JWT__ALGORITHM": "HS256",
        "ADMIN_USERNAME": SYNTHETIC_ADMIN_USERNAME,
        "ADMIN_PASSWORD": SYNTHETIC_ADMIN_PASSWORD,
        "UPLOAD__TEMP_DIR": "/app/data/tmp_uploads",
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
                "healthcheck": {
                    "test": ["CMD", "redis-cli", "ping"],
                    "interval": "5s",
                    "timeout": "3s",
                    "retries": "10",
                },
            },
            "migrate": {
                "image": app_image,
                "command": ["alembic", "upgrade", "head"],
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
                    "uvicorn", "src.mkobi.main:app",
                    "--host", "0.0.0.0", "--port", str(CONTAINER_API_PORT),
                ],
                "environment": {
                    **shared,
                    "DATABASE__USER": "mkobi_app",
                    "DATABASE__PASSWORD": SYNTHETIC_APP_PASSWORD,
                    "DATABASE__ADMIN_USER": "postgres",
                    "DATABASE__ADMIN_PASSWORD": SYNTHETIC_DB_PASSWORD,
                    "FRONTEND__DIST_DIR": CONTAINER_BUNDLE_DIR,
                },
                "volumes": [
                    f"{Path(bundle_dir).as_posix()}:{CONTAINER_BUNDLE_DIR}:ro",
                    "app_data:/app/data",
                ],
                "ports": [f"127.0.0.1:{port}:{CONTAINER_API_PORT}"],
                "depends_on": {
                    "migrate": {"condition": "service_completed_successfully"},
                    "db": {"condition": "service_healthy"},
                    "redis": {"condition": "service_healthy"},
                },
                "healthcheck": {
                    "test": ["CMD", "curl", "-f", f"http://localhost:{CONTAINER_API_PORT}/health"],
                    "interval": "5s",
                    "timeout": "5s",
                    "retries": "20",
                    "start_period": "20s",
                },
            },
        },
        "volumes": {"postgres_data": None, "app_data": None},
        "networks": {"default": {"driver": "bridge"}},
    }


def _compose_arguments(project: str, compose_path: Path) -> str:
    """The staggered ``docker compose`` prefix bound to exactly one project."""
    return (
        f"docker compose -p {_require_project(project)} "
        f"-f {compose_path.as_posix()}"
    )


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
        raise StageRefused("no docker CLI on PATH; the network absence cannot be proven")
    completed = subprocess.run(
        [executable, "network", "ls", "--filter", f"name={project}", "--format", "{{.Name}}"],
        check=False, capture_output=True, timeout=60,
    )
    if completed.returncode != 0:
        raise StageRefused(
            "docker network ls failed: " + completed.stderr.decode(errors="replace")[:400]
        )
    names = completed.stdout.decode(errors="replace").split()
    return sorted(name for name in names if name == project or name.startswith(f"{project}_"))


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
    return httpx.AsyncClient(base_url=f"{base_url.rstrip('/')}{API_PREFIX}", timeout=timeout)


def _json_or_none(response: httpx.Response) -> Any:
    """The decoded body, or ``None`` when it is not JSON."""
    try:
        return response.json()
    except ValueError:
        return None


async def verify_dashboard_ownership(
    *, base_url: str, token: str, dashboard_id: UUID, timeout: float = 30.0,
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
            DASHBOARD_PATH.format(dashboard_id=dashboard_id), headers=_bearer(token),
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
    *, base_url: str, username: str, password: str, timeout: float = 30.0,
) -> str:
    """Acquire the bearer token the staged API issues for the run's admin."""
    async with _client(base_url, timeout) as client:
        response = await client.post(
            "/auth/login", json={"email": username, "password": password},
        )
    if response.status_code != 200:
        raise StageRefused(f"staged API login answered {response.status_code}")
    body = _json_or_none(response)
    token = body.get("access_token") if isinstance(body, dict) else None
    if not token:
        raise StageRefused("staged API login returned no access token")
    return str(token)


async def create_dashboard(
    *, base_url: str, token: str, name: str, timeout: float = 30.0,
) -> UUID:
    """Create one empty dashboard the stage then owns, returning its UUID."""
    async with _client(base_url, timeout) as client:
        response = await client.post(
            "/dashboards/", json={"name": name}, headers=_bearer(token),
        )
    if response.status_code not in {200, 201}:
        raise StageRefused(f"dashboard creation answered {response.status_code}")
    body = _json_or_none(response)
    if not isinstance(body, dict) or not body.get("id"):
        raise StageRefused("dashboard creation returned no identifier")
    return UUID(str(body["id"]))


async def rename_owned_dashboard(
    *, base_url: str, token: str, dashboard_id: UUID, name: str, timeout: float = 30.0,
) -> None:
    """Rename a dashboard **only after** its ownership is proven on the same origin.

    The write boundary expects a full config, so the rename sends the creation
    defaults plus the new name; the stage renames, it never reconfigures.
    """
    await verify_dashboard_ownership(
        base_url=base_url, token=token, dashboard_id=dashboard_id,
    )
    async with _client(base_url, timeout) as client:
        response = await client.put(
            DASHBOARD_PATH.format(dashboard_id=dashboard_id),
            json={"name": name, "config": {"graph_types": ["bar"]}},
            headers=_bearer(token),
        )
    if response.status_code != 200:
        raise StageRefused(f"the owned dashboard update answered {response.status_code}")


async def _stage_dashboard(
    *, base_url: str, token: str, role: str, name: str, dashboard_id: UUID,
) -> StagedDashboard:
    """Verify ownership, then record the staged dashboard; never the other way round."""
    entries = await verify_dashboard_ownership(
        base_url=base_url, token=token, dashboard_id=dashboard_id,
    )
    return StagedDashboard(
        role=role, dashboard_id=dashboard_id, name=name,
        owner_verified=True, access_entries=entries,
    )


# --- Routes the browser must open --------------------------------------------
#
# ``/`` is the API's own JSON index (declared before the SPA mount), so the
# browser's *shell* is a SPA-owned route: ``/dashboard/<id>``. The bundle's own
# entry document and its root assets are read from the staged tree and fetched by
# name, so a bundle whose ``index.html`` references a file the API does not serve
# (a missing ``/favicon.svg`` or a hashed ``/assets/*`` chunk) is caught here.


async def route_status(
    *, base_url: str, path: str, token: str | None = None, timeout: float = 30.0,
) -> tuple[int, str]:
    """The status and content type one browser path answers with (a real HTTP read)."""
    headers = _bearer(token) if token else {"Accept": "text/html"}
    async with httpx.AsyncClient(
        base_url=base_url.rstrip("/"), timeout=timeout, follow_redirects=False,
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
    references = {
        match for match in re.findall(r'(?:src|href)="(/[^"]+)"', entry)
    }
    return sorted(
        reference for reference in references
        if (Path(bundle_dir) / reference.lstrip("/")).is_file()
    )


async def require_browser_routes(
    *, base_url: str, token: str, dashboard_ids: Mapping[str, UUID],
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




def _serialize(document: dict[str, Any]) -> bytes:
    """Stable JSON bytes: sorted keys, fixed indentation, UTF-8, trailing newline."""
    text = json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True)
    return (text + "\n").encode("utf-8")


def _host_port(base_url: str) -> int:
    return int(urlsplit(base_url).port or CONTAINER_API_PORT)


async def prepare_browser_stage(
    workspace: Path,
    *,
    base_url: str,
    token: str,
    owned: StagedDashboard,
    v1: StagedDashboard,
    unmanaged: StagedDashboard,
    bundle_env: Mapping[str, str] | None = None,
    app_image: str | None = None,
    port: int | None = None,
    lifetime_minutes: int = DEFAULT_LIFETIME_MINUTES,
    project: str = DEFAULT_PROJECT,
) -> BrowserStage:
    """Write the staged Compose project and the handoff for already-proven dashboards.

    Every dashboard passed in has already had :func:`verify_dashboard_ownership`
    proven on ``base_url`` (``LiveStageActions.prepare`` and ``.apply`` do that),
    so this function never records a dashboard the run does not own. Nothing else
    is written before the artifact: the compose file and the handoff are the only
    outputs, and the credentials live inside the compose file's own services.

    ``bundle_env`` is read for ``MKOBI_BROWSER_BUNDLE`` only; the bundle is copied
    into the workspace, so later edits to the working tree cannot change what the
    browser target serves.
    """
    _require_project(project)
    for entry in (owned, v1, unmanaged):
        if not entry.owner_verified:
            raise OwnershipRefused(
                f"the {entry.role} dashboard was never ownership-verified; refusing to stage it"
            )
    environment = dict(bundle_env or {})
    owned_root = fixture._validate_destination(Path(workspace))
    owned_root.mkdir(parents=True, exist_ok=True)
    repository = Path(__file__).resolve().parents[2]

    bundle_dir = resolve_bundle(owned_root, environment)
    digest, files = bundle_digest(bundle_dir)

    resolved_port = _host_port(base_url) if port is None else port
    image = app_image or environment.get(APP_IMAGE_ENV, DEFAULT_APP_IMAGE)
    compose_path = owned_root / COMPOSE_FILE_NAME
    compose_path.write_text(
        json.dumps(
            render_compose(
                project=project, port=resolved_port, bundle_dir=bundle_dir,
                app_image=image,
                init_scripts=repository / "docker" / "init-scripts",
            ),
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    handoff_path = owned_root / BROWSER_HANDOFF_NAME
    handoff_path.write_bytes(
        _serialize(
            handoff_document(
                project=project, base_url=base_url, bundle_dir=bundle_dir,
                bundle_sha256=digest, bundle_files=files, app_image=image,
                owned=owned, v1=v1, unmanaged=unmanaged,
                lifetime_minutes=lifetime_minutes, compose_path=compose_path,
            )
        )
    )
    logger.info(
        "Staged the DV2 browser target for project %s at %s (bundle %s, %d files)",
        project, base_url, digest[:12], files,
    )
    return BrowserStage(
        root=owned_root, project=project, host_port=resolved_port, base_url=base_url,
        compose_path=compose_path, bundle_dir=bundle_dir,
        handoff_path=handoff_path, owned=owned, v1=v1, unmanaged=unmanaged,
        bundle_sha256=digest, bundle_files=files, app_image=image,
        lifetime_minutes=lifetime_minutes,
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
    owned: StagedDashboard,
    v1: StagedDashboard,
    unmanaged: StagedDashboard,
    lifetime_minutes: int,
    compose_path: Path,
) -> dict[str, Any]:
    """The ``mkobi.theiss.v2.presentation-handoff/v1`` artifact for the stage.

    The 079 handoff described what to stage; this one describes what *is* staged
    and names the browser target's own identity (project, origin, bundle,
    routes, lifetime). Credentials stay in ``stage.env`` and are named, never
    valued.
    """
    origin = base_url.rstrip("/")
    return {
        "schema": fixture.HANDOFF_SCHEMA,
        "workspace": str(Path(bundle_dir).parent),
        "browser": {
            "project": project,
            "start_command": start_command(project, compose_path),
            "teardown_command": teardown_command(project, compose_path),
            "compose_file": str(compose_path),
            "credentials_inline": True,
            "lifetime_minutes": lifetime_minutes,
            "app_image": app_image,
            "bundle": {
                "directory": str(bundle_dir),
                "sha256": bundle_sha256,
                "files": bundle_files,
                "source": "npm --prefix frontend run build, or MKOBI_BROWSER_BUNDLE",
                "origin": origin,
                "spa_mount": CONTAINER_BUNDLE_DIR,
            },
            "routes": {
                "shell": f"{origin}/dashboard/{owned.dashboard_id}",
                "login": f"{origin}{LOGIN_ROUTE}",
                "dashboards": f"{origin}{DASHBOARDS_ROUTE}",
                "owned": f"{origin}/dashboard/{owned.dashboard_id}",
                "retained_v1": f"{origin}/dashboard/{v1.dashboard_id}",
                "unmanaged": f"{origin}/dashboard/{unmanaged.dashboard_id}",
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
            _dashboard_document(entry, origin) for entry in (owned, v1, unmanaged)
        ],
        "expected": {
            "owned_centres": {"x_center": 7.5, "y_center": 1300 / 15},
            "viewport_checks": [
                "1280x720 desktop: the owned dashboard's eleven charts render without "
                "horizontal scroll",
                "390x844 mobile: the same dashboard stacks its charts in one column",
            ],
            "auth": "log in at /login with the browser.credentials admin",
        },
    }


def _dashboard_document(entry: StagedDashboard, origin: str) -> dict[str, Any]:
    return {
        "role": entry.role,
        "dashboard_id": str(entry.dashboard_id),
        "name": entry.name,
        "owner_verified": entry.owner_verified,
        "access_entries": entry.access_entries,
        "route": f"{origin}/dashboard/{entry.dashboard_id}",
    }


# --- Package application (owned dashboard only) ------------------------------


async def apply_package(
    *, base_url: str, token: str, name: str, package_key: str = "theiss",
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
            json={}, headers=_bearer(token),
        )
        preview_body = _json_or_none(preview)
        if preview.status_code != 200 or not isinstance(preview_body, dict):
            raise StageRefused(
                f"the package preview answered {preview.status_code}: {preview.text[:300]}"
            )
        if preview_body.get("requires_acknowledgement"):
            raise StageRefused("the package would invalidate retained data on the target")
        applied = await client.post(
            f"{DASHBOARDS_ROUTE}/packages/{package_key}/apply",
            json={"name": name}, headers=_bearer(token),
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



# --- Live entry point --------------------------------------------------------


class LiveStageActions:
    """The stage actions :func:`main` drives against one already started origin.

    ``prepare`` creates the retained V1 and unmanaged dashboards and proves
    ownership of each. ``apply`` applies the packaged definition, which creates the
    **owned** dashboard (the package contract refuses to synchronize a dashboard
    that does not carry the package), and proves ownership of the one it created.
    The retained V1 and unmanaged dashboards are deliberately left unapplied and
    unpublished, so the browser opens one managed route and two entries no package
    manages.
    """

    def __init__(self) -> None:
        self.staged: dict[str, StagedDashboard] = {}

    async def prepare(self, *, base_url: str, token: str) -> dict[str, StagedDashboard]:
        """Create the retained V1 and unmanaged dashboards; prove both are owned."""
        for role, name in (
            (fixture.ROLE_V1, V1_DASHBOARD_NAME),
            (UNMANAGED, UNMANAGED_DASHBOARD_NAME),
        ):
            created = await create_dashboard(base_url=base_url, token=token, name=name)
            self.staged[role] = await _stage_dashboard(
                base_url=base_url, token=token, role=role, name=name, dashboard_id=created,
            )
        return dict(self.staged)

    async def apply(self, *, base_url: str, token: str) -> StagedDashboard:
        """Apply the package (creating the owned dashboard) and prove its ownership."""
        created = await apply_package(
            base_url=base_url, token=token, name=OWNED_DASHBOARD_NAME,
        )
        staged = await _stage_dashboard(
            base_url=base_url, token=token, role=fixture.ROLE_PRIMARY,
            name=OWNED_DASHBOARD_NAME, dashboard_id=created,
        )
        self.staged[fixture.ROLE_PRIMARY] = staged
        return staged


def _parser() -> Any:
    import argparse

    parser = argparse.ArgumentParser(
        description="Stage the owned, disposable DV2 browser acceptance target.",
    )
    parser.add_argument("--workspace", required=True, type=Path,
                        help="absolute operator-owned workspace for the stage files")
    parser.add_argument("--base-url", default=None,
                        help="the already started staged origin, e.g. http://127.0.0.1:18100")
    parser.add_argument("--project", default=DEFAULT_PROJECT,
                        help=f"the disposable Compose project name ({PROJECT_PREFIX}<suffix>)")
    parser.add_argument("--lifetime-minutes", type=int, default=DEFAULT_LIFETIME_MINUTES)
    return parser


def _resolved_origin(arguments: Any) -> str:
    """The started origin, or the free loopback port the start command will bind."""
    if arguments.base_url:
        return str(arguments.base_url).rstrip("/")
    return _http_base(choose_port())


async def _stage(arguments: Any) -> BrowserStage:
    """Run the whole stage against a started origin and print the handoff.

    Order matters and is the contract: log in, create the unmanaged and retained
    V1 dashboards (proving ownership of each), apply the package so the owned
    dashboard exists (proving ownership of the one it created), then check that
    every route and every asset the bundle references opens. Only after all of
    that passes are the Compose project and the handoff artifact written.
    """
    origin = _resolved_origin(arguments)
    bundle_dir = resolve_bundle(Path(arguments.workspace), dict(os.environ))
    actions = LiveStageActions()
    token = await login(
        base_url=origin, username=SYNTHETIC_ADMIN_USERNAME,
        password=SYNTHETIC_ADMIN_PASSWORD,
    )
    staged = await actions.prepare(base_url=origin, token=token)
    owned = await actions.apply(base_url=origin, token=token)
    await require_browser_routes(
        base_url=origin, token=token, bundle_dir=bundle_dir,
        dashboard_ids={
            "owned": owned.dashboard_id,
            "retained_v1": staged[fixture.ROLE_V1].dashboard_id,
            "unmanaged": staged[UNMANAGED].dashboard_id,
        },
    )
    stage = await prepare_browser_stage(
        Path(arguments.workspace), base_url=origin, token=token,
        owned=owned, v1=staged[fixture.ROLE_V1], unmanaged=staged[UNMANAGED],
        project=str(arguments.project), bundle_env=dict(os.environ),
        lifetime_minutes=int(arguments.lifetime_minutes),
    )
    sys.stdout.write(
        f"handoff: {stage.handoff_path}\n"
        f"project: {stage.project}\n"
        f"origin: {stage.base_url}\n"
        f"owned: {stage.owned_route}\n"
        f"retained V1: {stage.v1_route}\n"
        f"unmanaged: {stage.unmanaged_route}\n"
        f"bundle: {stage.bundle_sha256} ({stage.bundle_files} files)\n"
    )
    return stage


def main(argv: list[str] | None = None) -> int:
    """Stage the browser target from the command line (operator or agent entry)."""
    import asyncio

    arguments = _parser().parse_args(argv)
    asyncio.run(_stage(arguments))
    return 0


if __name__ == "__main__":  # pragma: no cover - operator entry point
    raise SystemExit(main())













