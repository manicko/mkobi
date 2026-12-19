"""The disposable package-rollback project and its handoff (task 088).

This module is pure data in, data out: a rendered Compose document, the start and
teardown commands, the absent-network proof and the handoff the candidate reuses.
It never touches a database, a broker or a Docker daemon.

Why a Compose project at all, when the rehearsal already runs in-process? The
in-process run over ``ASGITransport`` exercises the full middleware, route table
and RFC 9457 handlers; a live project adds exactly one property -- the *same*
sequence against a real worker consuming a real broker on a real origin. The
rehearsal is transport-agnostic for that reason: :func:`handoff_document` names
the commands, and the driving code is the same module the in-process test calls.
The project is pinned to ``mkobi-088-candidate`` and can never be ``mkobi`` or
``mkobi-test``.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Any

from tests.dashboard_packages import theiss_v2_browser_stage as staged
from tests.dashboard_packages.theiss_v2_package_rollback import (
    DEFAULT_TIMEOUT,
    RehearsalRefused,
)

# The task-scoped project name: it owns its containers, volumes and network and
# can never reach either long-lived stack.
PROJECT_PREFIX = "mkobi-088-"
DEFAULT_PROJECT = "mkobi-088-candidate"

# The image the disposable project uses: the same coordinates the repository's
# own stacks resolve, so the rehearsal proves the shipped code.
DEFAULT_APP_IMAGE = staged.DEFAULT_APP_IMAGE

# The worker command: the module the deployed ``rq-worker`` service runs.
WORKER_MODULE = "mkobi.rq_worker_wrapper"

# The admin the project defines inline. It is a staged identity, not a secret: the
# project owns its database and broker and is torn down after the run.
SYNTHETIC_ADMIN_USERNAME = staged.SYNTHETIC_ADMIN_USERNAME
SYNTHETIC_ADMIN_PASSWORD = staged.SYNTHETIC_ADMIN_PASSWORD

BROWSER_HANDOFF_SCHEMA = "mkobi.theiss.088.package-rollback-handoff/v1"
COMPOSE_FILE_NAME = "docker-compose.rollback.yml"
HANDOFF_NAME = "package-rollback-handoff.json"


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

    Every credential is inline, and ``repository`` / ``init_scripts`` must be
    **host** paths: the daemon resolves bind sources on the host, so a
    container-only path resolves to nothing and the database starts without the
    scripts that create the application role.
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
        "DATABASE__USER": "mkobi_app",
        "DATABASE__PASSWORD": staged.SYNTHETIC_APP_PASSWORD,
        "DATABASE__ADMIN_USER": "postgres",
        "DATABASE__ADMIN_PASSWORD": staged.SYNTHETIC_DB_PASSWORD,
        "RECREATE_TEST_DB": "false",
        "REDIS__HOST": "redis",
        "REDIS__PORT": "6379",
        "REDIS__DB": "0",
        "JWT__SECRET_KEY": staged.SYNTHETIC_JWT_SECRET,
        "JWT__ALGORITHM": "HS256",
        "ADMIN_USERNAME": SYNTHETIC_ADMIN_USERNAME,
        "ADMIN_PASSWORD": SYNTHETIC_ADMIN_PASSWORD,
        "UPLOAD__TEMP_DIR": "/app/data/tmp_uploads",
        "LOGGING__LEVEL": "INFO",
    }
    source_mount = f"{Path(repository).as_posix()}/src:/opt/mkobi-src:ro"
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
                    **shared,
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
                "environment": {
                    **shared,
                    "CORS_ORIGINS": "[]",
                },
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
                "environment": {
                    **shared,
                    "STALE_PROCESSING_CLEANUP_INTERVAL_SECONDS": "10",
                },
                "volumes": [source_mount, "app_data:/app/data"],
                "depends_on": {
                    "migrate": {"condition": "service_completed_successfully"},
                    "db": {"condition": "service_healthy"},
                    "redis": {"condition": "service_healthy"},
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
    """The network names this project still owns (empty once teardown is complete).

    The project is validated first: asking about ``mkobi`` would otherwise answer
    with the *dev* stack's networks and read as a rehearsal leak.
    """
    _require_project(project)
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
    evidence: dict[str, Any],
    *,
    project: str,
    compose_path: Path,
    base_url: str,
) -> dict[str, Any]:
    """The handoff: the rehearsal evidence plus the exact live-run commands.

    The credential block names the staged login identity the project defines;
    infrastructure secrets never appear here. The three EI-2 statements are copied
    into the handoff rather than left implied by the separate artifact.
    """
    origin = base_url.rstrip("/")
    return {
        "schema": BROWSER_HANDOFF_SCHEMA,
        "project": project,
        "compose_file": str(compose_path),
        "start_command": start_command(project, compose_path),
        "teardown_command": teardown_command(project, compose_path),
        "absent_network_check": (
            f"docker network ls --filter name={project} --format '{{{{.Name}}}}'"
        ),
        "credentials_inline": True,
        "credentials": {
            "admin_username": SYNTHETIC_ADMIN_USERNAME,
            "admin_password_kind": "inline synthetic; the project owns its database",
        },
        "api": f"{origin}/api/v1",
        "timeout_seconds": DEFAULT_TIMEOUT,
        "synthetic_only": evidence.get("synthetic_only") is True,
        "inferred_release_authorization": False,
        "closed_gates": [],
        "note": (
            "The in-process rehearsal at this task's commit is the evidence of record. "
            "This handoff repeats the same call sequence against the disposable project "
            "and is not a production activation."
        ),
        "evidence": evidence,
    }
