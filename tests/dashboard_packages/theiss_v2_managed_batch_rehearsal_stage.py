"""The disposable B06 rehearsal project and its handoff (task 083).

This module is pure data in, data out: a rendered Compose document, the start and
teardown commands, the absent-network proof, and the handoff document B06
receives. It never touches a database, a broker or a Docker daemon, so it is
asserted offline like the 082 stage.

Why a Compose project at all, given the acceptance rehearsal already runs the
whole sequence in-process? One property only the container has: a **real**
``rq-worker`` consuming the API's queue through ``mkobi.rq_worker_wrapper``. The
in-process rehearsal drives the shipped worker callable deterministically and so
proves the lifecycle; the disposable project proves the deployment wiring -- the
worker registers, consumes and completes against a real broker. The project is
pinned to ``mkobi-083-batch`` and can never be ``mkobi`` or ``mkobi-test``.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

from tests.dashboard_packages import theiss_v2_browser_stage as staged
from tests.dashboard_packages.theiss_v2_managed_batch_rehearsal import (
    API_PREFIX,
    BATCH_PATH,
    BATCHES_PATH,
    CANCEL_PATH,
    CLEAR_PATH,
    FINALIZE_PATH,
    LOAD_PATH,
    MEMBER_ONE,
    MEMBER_PATH,
    MEMBER_TWO,
    OWNED_DASHBOARD_NAME,
    PACKAGES_PATH,
    QUERY_PATH,
    Rehearsal,
    RehearsalRefused,
)

# The task-scoped project name. It is never ``mkobi`` or ``mkobi-test``: the
# project owns its containers, volumes and network and can never reach either
# long-lived stack.
PROJECT_PREFIX = "mkobi-083-"
DEFAULT_PROJECT = "mkobi-083-batch"

# The images the disposable project uses: the same coordinates the repository's
# own stacks resolve, so the rehearsal proves the shipped code.
DEFAULT_APP_IMAGE = staged.DEFAULT_APP_IMAGE

# The worker command: the module the deployed ``rq-worker`` service runs.
WORKER_MODULE = "mkobi.rq_worker_wrapper"

# The admin the project defines inline. It is a staged identity, not a secret:
# the project owns its database and broker and is torn down after the run.
SYNTHETIC_ADMIN_USERNAME = staged.SYNTHETIC_ADMIN_USERNAME
SYNTHETIC_ADMIN_PASSWORD = staged.SYNTHETIC_ADMIN_PASSWORD

HANDOFF_SCHEMA = "mkobi.theiss.b06.managed-batch-rehearsal/v1"
HANDOFF_NAME = "managed-batch-rehearsal.json"
COMPOSE_FILE_NAME = "docker-compose.batch.yml"


def _require_project(project: str) -> str:
    """Refuse a project name the repository's own stacks hold."""
    if project in {"mkobi", "mkobi-test"}:
        raise RehearsalRefused(
            f"{project!r} is a long-lived repository stack; a rehearsal needs its own "
            "task-scoped project name"
        )
    suffix = (
        project[len(PROJECT_PREFIX) :] if project.startswith(PROJECT_PREFIX) else ""
    )
    if not suffix:
        raise RehearsalRefused(
            f"the disposable project must be named {PROJECT_PREFIX}<suffix>, got {project!r}"
        )
    if not project.replace("-", "").replace("_", "").isalnum():
        raise RehearsalRefused(
            f"the project name {project!r} is not a compose-safe identifier"
        )
    return project


def render_compose(
    *,
    project: str,
    port: int,
    repository: Path,
    app_image: str,
    init_scripts: Path,
) -> dict[str, Any]:
    """The disposable project: database, broker, migrator, API and RQ worker.

    Every credential is inline. Compose only interpolates ``--env-file`` variables,
    so a referenced secret without an env file would start a half-configured stack
    -- inline literals cannot.

    Only the API publishes a host port: the browser handoff opens the API's own
    origin, and the database and broker stay unreachable from the host.

    ``repository`` and ``init_scripts`` must be **host** paths. The Docker daemon
    resolves every bind source on the host, so a path that is only valid inside a
    container (``/app``) resolves to nothing, and the database then starts without
    the init scripts that create the application role -- which shows up much later
    as ``password authentication failed for user "mkobi_app"``.
    """
    _require_project(project)
    database = {
        "POSTGRES_DB": "bidb",
        "POSTGRES_USER": "postgres",
        "POSTGRES_PASSWORD": staged.SYNTHETIC_DB_PASSWORD,
        "MKOBI_APP_PASSWORD": staged.SYNTHETIC_APP_PASSWORD,
        "POSTGRES_INITDB_ARGS": "--locale-provider=builtin --locale=C.UTF-8",
    }
    shared = {
        "ENV": "test",
        "DATABASE__HOST": "db",
        "DATABASE__PORT": "5432",
        "DATABASE__DBNAME": "bidb",
        "RECREATE_TEST_DB": "false",
        "REDIS__HOST": "redis",
        "REDIS__PORT": "6379",
        "REDIS__DB": "0",
        "JWT__SECRET_KEY": staged.SYNTHETIC_JWT_SECRET,
        "JWT__ALGORITHM": "HS256",
        "ADMIN_USERNAME": SYNTHETIC_ADMIN_USERNAME,
        "ADMIN_PASSWORD": SYNTHETIC_ADMIN_PASSWORD,
        "UPLOAD__TEMP_DIR": "/app/data/tmp_uploads",
        "CORS_ORIGINS": json.dumps([f"http://127.0.0.1:{port}"]),
        "LOGGING__LEVEL": "INFO",
    }
    # Recovery is rehearsed, not assumed: one bounded sweep every ten seconds.
    worker_env = {**shared, "STALE_PROCESSING_CLEANUP_INTERVAL_SECONDS": "10"}
    app_env = {
        **shared,
        "DATABASE__USER": "mkobi_app",
        "DATABASE__PASSWORD": staged.SYNTHETIC_APP_PASSWORD,
        "DATABASE__ADMIN_USER": "postgres",
        "DATABASE__ADMIN_PASSWORD": staged.SYNTHETIC_DB_PASSWORD,
    }
    worker_env.update({
        "DATABASE__USER": "mkobi_app",
        "DATABASE__PASSWORD": staged.SYNTHETIC_APP_PASSWORD,
        "DATABASE__ADMIN_USER": "postgres",
        "DATABASE__ADMIN_PASSWORD": staged.SYNTHETIC_DB_PASSWORD,
    })
    source_mount = f"{repository.as_posix()}/src:/opt/mkobi-src:ro"
    return {
        "name": project,
        "services": {
            "db": {
                "image": staged.DB_IMAGE,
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
                "image": staged.REDIS_IMAGE,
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
                    **app_env,
                    "DATABASE__USER": "postgres",
                    "DATABASE__PASSWORD": staged.SYNTHETIC_DB_PASSWORD,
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
                    str(staged.CONTAINER_API_PORT),
                ],
                "environment": app_env,
                "volumes": [source_mount, "app_data:/app/data"],
                "ports": [f"127.0.0.1:{port}:{staged.CONTAINER_API_PORT}"],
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
                        f"http://localhost:{staged.CONTAINER_API_PORT}/health",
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
                "environment": worker_env,
                "volumes": [source_mount, "app_data:/app/data"],
                "depends_on": {
                    "migrate": {"condition": "service_completed_successfully"},
                    "redis": {"condition": "service_healthy"},
                    "db": {"condition": "service_healthy"},
                },
                # Observe the worker registry, never the broker: a Redis ping is
                # green even when the worker is dead.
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
        "volumes": {"postgres_data": {}, "app_data": {}},
        "networks": {"default": {"driver": "bridge"}},
    }


def _compose_arguments(project: str, compose_path: Path) -> str:
    return f"docker compose -p {_require_project(project)} -f {compose_path.as_posix()}"


def start_command(project: str, compose_path: Path) -> str:
    """The reproducible start command; credentials are inline, so no ``--env-file``."""
    return f"{_compose_arguments(project, compose_path)} up -d --wait"


def teardown_command(project: str, compose_path: Path) -> str:
    """The reproducible teardown: this project's containers, volumes and network only."""
    return f"{_compose_arguments(project, compose_path)} down -v --remove-orphans"


def project_networks(project: str, *, executable: str | None = None) -> list[str]:
    """The network names this project still owns (empty once teardown is complete)."""
    executable = executable or shutil.which("docker")
    if executable is None:
        raise RehearsalRefused(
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
        raise RehearsalRefused(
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
        raise RehearsalRefused(
            f"project {project} still owns networks: {', '.join(remaining)}; "
            "teardown is incomplete"
        )


def handoff_document(
    rehearsal: Rehearsal,
    *,
    project: str,
    compose_path: Path,
    base_url: str,
) -> dict[str, Any]:
    """The B06 handoff: evidence a reader reconciles against, and the exact commands.

    Credentials are named, never valued except for the staged login identity the
    project itself defines; infrastructure secrets never appear here.
    """
    origin = base_url.rstrip("/")
    dashboard = rehearsal.dashboard_id
    return {
        "schema": HANDOFF_SCHEMA,
        "project": project,
        "start_command": start_command(project, compose_path),
        "teardown_command": teardown_command(project, compose_path),
        "compose_file": str(compose_path),
        "credentials_inline": True,
        "credentials": {
            "admin_username": SYNTHETIC_ADMIN_USERNAME,
            "admin_password": SYNTHETIC_ADMIN_PASSWORD,
            "note": "synthetic and disposable; the project owns its database and broker",
        },
        "commands": public_commands(origin, dashboard),
        "rehearsal": rehearsal.as_dict(),
        "browser": {
            "owned_dashboard_route": f"{origin}/dashboard/{dashboard}",
            "api": f"{origin}{API_PREFIX}",
            "note": (
                "browser upload and cache acceptance remain Codex's gate; this "
                "artifact is the API rehearsal that precedes it"
            ),
        },
    }


def public_commands(origin: str, dashboard_id: Any) -> dict[str, str]:
    """The exact public calls the rehearsal makes, as copy-pasteable commands.

    ``$TOKEN`` is the access token ``POST /auth/login`` returns; ``$BATCH`` and
    ``$MEMBER`` are identifiers read from the previous response; ``$GENERATION``
    and ``$WARNING_REVISION`` come from the batch's own ``awaiting_confirmation``
    status.
    """
    api = f"{origin}{API_PREFIX}"
    return {
        "login": (
            f"curl -sS -X POST {api}/auth/login -H 'Content-Type: application/json' "
            f'-d \'{{"email":"{SYNTHETIC_ADMIN_USERNAME}","password":"{SYNTHETIC_ADMIN_PASSWORD}"}}\''
        ),
        "apply_package": (
            f"curl -sS -X POST {api}{PACKAGES_PATH}/theiss/apply "
            f"-H \"Authorization: Bearer $TOKEN\" -H 'Content-Type: application/json' "
            f'-d \'{{"name":"{OWNED_DASHBOARD_NAME}"}}\''
        ),
        "create_batch": (
            f"curl -sS -X POST {api}{BATCHES_PATH.format(dashboard_id=dashboard_id)} "
            f"-H \"Authorization: Bearer $TOKEN\" -H 'Content-Type: application/json' "
            f'-d \'{{"members":[{{"filename":"{MEMBER_ONE[0]}","extension":"csv"}},'
            f'{{"filename":"{MEMBER_TWO[0]}","extension":"csv"}}]}}\''
        ),
        "upload_member": (
            f"curl -sS -X PUT {api}"
            f"{MEMBER_PATH.format(dashboard_id=dashboard_id, batch_id='$BATCH', member_id='$MEMBER')} "
            f"-H \"Authorization: Bearer $TOKEN\" -F 'file=@rehearsal-a.csv;type=text/csv'"
        ),
        "finalize": (
            f"curl -sS -X POST {api}"
            f"{FINALIZE_PATH.format(dashboard_id=dashboard_id, batch_id='$BATCH')} "
            f'-H "Authorization: Bearer $TOKEN"'
        ),
        "status": (
            f"curl -sS {api}{BATCH_PATH.format(dashboard_id=dashboard_id, batch_id='$BATCH')} "
            f'-H "Authorization: Bearer $TOKEN"'
        ),
        "load": (
            f"curl -sS -X POST {api}"
            f"{LOAD_PATH.format(dashboard_id=dashboard_id, batch_id='$BATCH')} "
            f"-H \"Authorization: Bearer $TOKEN\" -H 'Content-Type: application/json' "
            f'-d \'{{"generation":$GENERATION,"warning_revision":$WARNING_REVISION,"report_digest":"$REPORT_DIGEST"}}\''
        ),
        "cancel": (
            f"curl -sS -X POST {api}"
            f"{CANCEL_PATH.format(dashboard_id=dashboard_id, batch_id='$BATCH')} "
            f'-H "Authorization: Bearer $TOKEN"'
        ),
        "query": (
            f"curl -sS -X POST {api}{QUERY_PATH.format(dashboard_id=dashboard_id)} "
            f"-H \"Authorization: Bearer $TOKEN\" -H 'Content-Type: application/json' -d '{{}}'"
        ),
        "clear": (
            f"curl -sS -X DELETE {api}{CLEAR_PATH.format(dashboard_id=dashboard_id)} "
            f'-H "Authorization: Bearer $TOKEN"'
        ),
    }
