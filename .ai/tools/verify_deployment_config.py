"""Read-only verification of configuration across four deployment layers.

The configuration chain (tasks 217-229) has four distinguishable layers, and
they fail differently: the *selected local inputs* can be invalid, the *rendered
Compose document* can disagree between the API and the worker, a *guarded tier*
can refuse at settings resolution or application construction, and a *running
deployment* can drift from the values that were rendered. This single command
answers one question per layer and never writes to a deployment:

===== ======================================================================
Mode  Inspects
===== ======================================================================
local `Settings`-owned groups resolved from the process environment and the
      repository `.env`, the pinned migration head, the migration/ORM CHECK
      targets, and the broker delivery-grace relation
rendered
      `docker compose config --format json` for base, base+dev and
      base+production with synthetic interpolation values and an *empty*
      `--env-file`; the sanitized API/worker policy, the derived member
      envelope, container resource bindings, the declared PostgreSQL connection
      ceiling and the shipped connection budget, and the same source-level
      schema targets
guarded
      the real ``Settings`` projection and the application factory for the
      production and staging tiers: each sanitized environment is resolved in
      its own subprocess with a temporary upload directory, positive cases must
      be accepted and intentional negative cases must be refused
runtime
      the actual containers of one **owned disposable** Compose project on the
      host: resource limits, projected policy, and the full PostgreSQL
      connection budget (steady pools plus overflow, work horses, startup and
      migration connections, operator headroom) against the store's declared
      ``max_connections`` and ``superuser_reserved_connections``
===== ======================================================================

A render is a static projection of the tracked files plus synthetic inputs. It
is *never* evidence of what a deployment is running, and the rendered report says
so in its own words. Only ``runtime`` inspects a real deployment, and it inspects
it read-only: nothing is started, stopped, created or changed. ``guarded`` does
not touch a deployment either: it constructs the real settings object and the
application factory against synthetic, sanitized environments inside subprocesses
whose filesystem effects are confined to per-case temporary directories.

Exit contract (the same one ``.ai/tools/run_dependency_scan.py`` exposes, L-13):

===== ===========================================================
Code  Meaning
===== ===========================================================
0     every requested check completed and passed
1     every requested check completed and at least one finding
2     unavailable: a required check could not be performed, so
      the result is never clean
3     usage error (bad, empty or missing arguments)
===== ===========================================================

Precedence is ``2 -> 1 -> 0``. No path returns ``0`` without evidence: a mode
that produced no completed check at all is ``2``, and a skipped check is never
counted as passed.

Redaction: the command compares and reports *operator-visible policy* only
(``MANAGED_BATCH__*``, ``DATA__*`` and the six ``DATABASE__`` connection
controls). No secret, no digest of a secret, no rendered document body and no
RAM-derived capacity figure is ever recorded. A Compose render contains
interpolated credentials, so it is parsed and discarded, never printed.

Runtime mode is host-only by construction (R-13): the credential-free ``tools``
container has ``network_mode: none`` and no Docker socket, so inside it every
runtime check is ``2``. The command never addresses the shared ``mkobi`` or
``mkobi-test`` projects and never touches the checkout that runs them.
"""

from __future__ import annotations

import argparse
import ast
import json
import logging
import os
import shlex
import subprocess
import sys
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, get_origin

logger = logging.getLogger(__name__)

# Exit codes are part of the public contract.
EXIT_CLEAN = 0
EXIT_FINDINGS = 1
EXIT_UNAVAILABLE = 2
EXIT_USAGE = 3

MODE_LOCAL = "local"
MODE_RENDERED = "rendered"
MODE_GUARDED = "guarded"
MODE_RUNTIME = "runtime"
MODES = (MODE_LOCAL, MODE_RENDERED, MODE_GUARDED, MODE_RUNTIME)

STATUS_PASS = "pass"
STATUS_FAIL = "fail"
STATUS_UNAVAILABLE = "unavailable"

# ``(argv, env=..., cwd=...) -> (returncode, stdout, stderr)``.
ProcessRunner = Callable[..., tuple[int, str, str]]

# --- Tracked inputs the verifier reads --------------------------------------

BASE_COMPOSE = Path("docker/docker-compose.yml")
DEV_OVERRIDE = Path("docker/docker-compose.override.yml")
PRODUCTION_PROFILE = "production"
ALEMBIC_VERSIONS = Path("alembic/versions")
RELEASE_CHECK = Path("tests/dashboard_packages/theiss_installed_release_check.py")
INGESTION_BATCH_MODEL = Path("src/mkobi/db/models/ingestion_batch.py")
INGESTION_BATCH_MIGRATION_GLOB = "000000000006_*.py"

# The render runs under its own Compose project name so it can never collide
# with a running ``mkobi`` or ``mkobi-test`` project. ``config`` starts nothing.
RENDER_PROJECT = "mkobi-config-verify"

# A render is never deployed proof; this sentence is repeated in the report.
_RENDER_SCOPE_NOTE = (
    "A rendered Compose document is a static projection of the tracked files and "
    "synthetic interpolation values. It is not evidence of what a deployment is "
    "running; use runtime mode on an owned project for that."
)

_REDACTION_NOTE = (
    "Only MANAGED_BATCH__*, DATA__* and the six DATABASE__ connection controls are "
    "compared and reported. No secret value, no digest of a secret, no rendered "
    "document body and no capacity inferred from a RAM ratio is recorded."
)

_GUARDED_REDACTION_NOTE = (
    "Guarded mode records only each case's decision, the stage that made it and "
    "the tier. Synthetic credentials, resolved values, raw service environments "
    "and rejected input values are never recorded."
)

# The two shared stacks that must never be inspected or addressed (R-13).
RESERVED_PROJECTS = frozenset({"mkobi", "mkobi-test"})

# Compose forms rendered by rendered mode.
FORM_BASE = "base"
FORM_DEV = "base+dev"
FORM_PRODUCTION = "base+production"
FORMS = (FORM_BASE, FORM_DEV, FORM_PRODUCTION)

APP_SERVICE = "app"
WORKER_SERVICE = "rq-worker"
DATABASE_SERVICE = "db"

# --- PostgreSQL connection budget -------------------------------------------
#
# The budget is a pure arithmetic over declared counts. Every input below is a
# *declared* count, never a figure inferred from RAM or observed load, so the
# same function is used by rendered mode (shipped topology) and runtime mode
# (the operator's actual replica counts).

# The production process contract (plan 01, block 1.1): the image ``CMD`` starts
# one Uvicorn process and the base Compose ``app`` service sets
# ``restart: "no"``. One app container is therefore one API process. The verifier
# deliberately does not accept a process multiplier: a stale operator flag or a
# reintroduced ``--workers`` fan-out would otherwise make the budget understate
# the reachable connection count.
APP_PROCESSES_PER_REPLICA = 1

# ``rq.Worker([queue])`` is constructed without a ``concurrency`` argument
# (``rq_worker_wrapper.py``), so a worker replica forks one work horse and
# processes one job at a time. Operators may override it with ``-WorkerHorses``
# when a deployment changes the construction.
WORKER_HORSES_PER_REPLICA = 1

# ``DatabaseStarter.startup`` opens the starter GRANT engine once per app process
# and calls it on five sequential sites, so its reachable high-water is one
# connection per app process even though its pool may grow to ``5 + 10``.
STARTER_CONNECTIONS_PER_APP_PROCESS = 1

# ``alembic upgrade head`` runs on a ``NullPool`` engine: one connection per
# migration run. A rolling redeploy can overlap the migrator with live pools, so
# the budget keeps one connection for it.
MIGRATION_CONNECTIONS = 1

# Explicit operator and recovery reserve: one interactive ``psql`` repair
# session, one ``pg_dump``/backup client, one restore-rehearsal connection, and
# slack so a saturated pool does not lock the operator out of the store.
DEFAULT_OPERATOR_HEADROOM = 10


# The keys both consumers must receive with identical text: the seventeen
# managed-batch controls and the six connection controls (task 228's matrix).
MANAGED_BATCH_KEYS: tuple[str, ...] = (
    "MANAGED_BATCH__MAX_MEMBERS",
    "MANAGED_BATCH__MAX_MEMBER_COMPRESSED_BYTES",
    "MANAGED_BATCH__MAX_TOTAL_COMPRESSED_BYTES",
    "MANAGED_BATCH__MAX_MEMBER_EXPANDED_BYTES",
    "MANAGED_BATCH__MAX_TOTAL_EXPANDED_BYTES",
    "MANAGED_BATCH__MAX_INTERMEDIATE_BYTES",
    "MANAGED_BATCH__MAX_AGGREGATE_ROWS",
    "MANAGED_BATCH__CHUNK_ROWS",
    "MANAGED_BATCH__JOB_TIMEOUT_SECONDS",
    "MANAGED_BATCH__ADMISSION_TIMEOUT_SECONDS",
    "MANAGED_BATCH__EXECUTION_LEASE_SECONDS",
    "MANAGED_BATCH__HEARTBEAT_SECONDS",
    "MANAGED_BATCH__LIFETIME_SECONDS",
    "MANAGED_BATCH__MAX_ATTEMPTS",
    "MANAGED_BATCH__DB_STATEMENT_TIMEOUT_SECONDS",
    "MANAGED_BATCH__DB_LOCK_TIMEOUT_SECONDS",
    "MANAGED_BATCH__LEASE_SAFETY_MARGIN_SECONDS",
)

DATABASE_CONNECTION_KEYS: tuple[str, ...] = (
    "DATABASE__LOCK_TIMEOUT_MS",
    "DATABASE__POOL_SIZE",
    "DATABASE__MAX_OVERFLOW",
    "DATABASE__POOL_TIMEOUT",
    "DATABASE__POOL_RECYCLE",
    "DATABASE__APPLICATION_NAME",
)

SHARED_POLICY_KEYS: tuple[str, ...] = MANAGED_BATCH_KEYS + DATABASE_CONNECTION_KEYS

# Read-side families that are safe to compare and report when observed.
READ_SIDE_PREFIXES: tuple[str, ...] = ("DATA__",)

# Configuration families whose ambient values are removed before a render, so a
# developer shell cannot change what a render resolves.
SCRUBBED_PREFIXES: tuple[str, ...] = (
    "MANAGED_BATCH__",
    "DATABASE__",
    "DATA__",
    "UPLOAD__",
    "REDIS__",
)

_SECRET_MARKERS: tuple[str, ...] = (
    "PASSWORD",
    "SECRET",
    "TOKEN",
    "CREDENTIAL",
    "PRIVATE_KEY",
)

# Settings groups resolved by local mode, keyed by ENV prefix. Only the model
# validators run here; local mode never constructs ``Settings`` (which would
# create the upload directory and resolve secrets). Guarded mode is the only
# mode that constructs the real object, and it does so in an isolated subprocess.
SETTINGS_GROUPS: Mapping[str, tuple[str, str]] = {
    "MANAGED_BATCH__": ("managed_batch", "ManagedBatchSettings"),
    "DATABASE__": ("database", "DatabaseSettings"),
    "DATA__": ("data", "DataSettings"),
    "UPLOAD__": ("upload", "UploadSettings"),
}

# Synthetic, non-secret interpolation inputs. The base file requires five values
# through ``${VAR:?}`` and the development override also requires
# ``DATABASE__ADMIN_PASSWORD``; ``--env-file`` is given an empty file so no real
# ``.env`` can contribute a secret to a render.
SYNTHETIC_INTERPOLATION: Mapping[str, str] = {
    "DATABASE__PASSWORD": "config-verify-placeholder",
    "DATABASE__ADMIN_PASSWORD": "config-verify-placeholder",
    "MKOBI_APP_PASSWORD": "config-verify-placeholder",
    "JWT__SECRET_KEY": "config-verify-placeholder-jwt-secret",
    "ADMIN_USERNAME": "config-verify@example.invalid",
    "ADMIN_PASSWORD": "config-verify-placeholder",
}

_CONTAINER_ORIGINS = (list, tuple, set, frozenset, dict)

# --- Guarded mode vocabulary ------------------------------------------------

GUARDED_ACCEPTED = "accepted"
GUARDED_REFUSED = "refused"
GUARDED_OUTCOMES = (GUARDED_ACCEPTED, GUARDED_REFUSED)
GUARDED_TIERS = ("production", "staging")

_GUARDED_RESULT_PREFIX = "MKOBI_GUARDED_PROBE="

# Settings families whose ambient values are removed before a guarded probe, so
# neither a developer shell nor the test image environment can change what the
# real ``Settings`` object resolves. The list names the top-level groups, not a
# regex, so an unrelated variable such as ``__PYVENV_LAUNCHER__`` survives.
_GUARDED_NESTED_PREFIXES = (
    "APP",
    "EMAIL",
    "DATABASE",
    "JWT",
    "UPLOAD",
    "MANAGED_BATCH",
    "DATA",
    "FRONTEND",
    "REDIS",
    "LOGGING",
    "CHARTS",
)

_GUARDED_TOP_LEVEL_NAMES = frozenset({
    "ENV",
    "DEBUG",
    "CORS_ORIGINS",
    "ADMIN_USERNAME",
    "ADMIN_PASSWORD",
    "LOGS_RETENTION_DAYS",
    "STALE_FILE_THRESHOLD_HOURS",
    "STALE_PROCESSING_TIMEOUT_MINUTES",
    "STALE_PROCESSING_CLEANUP_INTERVAL_SECONDS",
    "RATE_LIMITER_FAIL_CLOSED",
    "TEMP_PASSWORD_TTL_SECONDS",
    "AUTO_MIGRATE",
    "ALEMBIC_INI_PATH",
    "RECREATE_TEST_DB",
})

# Synthetic, strong-looking credentials. They are not secrets and are never
# recorded in the report; every per-case environment receives them so the
# guarded validators are exercised rather than bypassed.
_GUARDED_SYNTHETIC_CREDENTIALS: Mapping[str, str] = {
    "DATABASE__PASSWORD": "G7nQ4wR2tY9uI5oP1aS8dF",
    "DATABASE__ADMIN_PASSWORD": "H3jK6lZ9xC2vB5nM8qW1",
    "JWT__SECRET_KEY": "guarded-verify-jwt-secret-0123456789abcdefABCDEF",
    # ``EmailStr`` rejects the ``.invalid`` special-use domain, so the synthetic
    # administrator address uses ``.example``: the guarded validators require a
    # real-looking address, not merely a parseable string.
    "ADMIN_USERNAME": "guarded-verify@mkobi.example",
    "ADMIN_PASSWORD": "T5yU8iO2pA6sD9fG3hJ7",
}

_GUARDED_BASE_ENVIRONMENT: Mapping[str, str] = {
    "CORS_ORIGINS": '["https://app.mkobi.invalid", "https://admin.mkobi.invalid"]',
    "DEBUG": "false",
    "LOGGING__LEVEL": "WARNING",
    "LOGGING__JSON_LOGGING": "false",
    # A positive reserve is the deployed default: a guarded tier refuses zero,
    # so every accept case must supply one and the refusal cases overlay 0.
    "UPLOAD__DATA_VOLUME_RESERVE_BYTES": "4294967296",
    **_GUARDED_SYNTHETIC_CREDENTIALS,
}

# Values that must never appear in a report even if a diagnostic echoed one.
_GUARDED_REDACTED_VALUES: tuple[str, ...] = tuple(
    _GUARDED_SYNTHETIC_CREDENTIALS.values()
)

# The probe runs in a fresh interpreter. It resolves the real settings object
# first, then imports the application module and calls the factory. A dependency
# that cannot be imported is ``unavailable``; only a settings/validator or
# factory refusal is ``refused``. The only output is one prefixed JSON line with
# no value from the resolved configuration.
_GUARDED_PROBE_SCRIPT = '''
import json
import sys

_PREFIX = "MKOBI_GUARDED_PROBE="


def _emit(payload):
    sys.stdout.write(_PREFIX + json.dumps(payload) + "\\n")
    sys.stdout.flush()


def _describe(exc):
    return {"error_type": type(exc).__name__, "detail": str(exc)[:400]}


def _run(tier):
    payload = {"tier": tier}
    try:
        from mkobi.config import Settings

        settings = Settings()
    except ImportError as exc:
        return {"outcome": "unavailable", "stage": "import", **_describe(exc)}
    except Exception as exc:
        return {"outcome": "refused", "stage": "settings", **_describe(exc)}

    payload["environment"] = settings.environment.value
    payload["requires_production_guards"] = bool(settings.requires_production_guards)
    payload["cors_origins"] = len(settings.cors_origins)

    try:
        from mkobi.app import create_app
    except ImportError as exc:
        return {"outcome": "unavailable", "stage": "import", **_describe(exc)}
    except Exception as exc:
        return {"outcome": "unavailable", "stage": "import", **_describe(exc)}

    try:
        application = create_app()
    except ImportError as exc:
        return {"outcome": "unavailable", "stage": "factory", **payload, **_describe(exc)}
    except Exception as exc:
        return {"outcome": "refused", "stage": "factory", **payload, **_describe(exc)}

    return {
        "outcome": "accepted",
        "stage": "factory",
        "route_count": len(getattr(application, "routes", [])),
        **payload,
    }


try:
    _emit(_run(sys.argv[1] if len(sys.argv) > 1 else ""))
except BaseException as exc:  # noqa: BLE001 - the probe must always answer
    _emit({
        "outcome": "unavailable",
        "stage": "probe",
        "error_type": type(exc).__name__,
        "detail": str(exc)[:400],
    })
'''


class UsageError(Exception):
    """Raised when the caller supplied unusable arguments."""


class _UsageParser(argparse.ArgumentParser):
    """Argument parser that reports problems as :class:`UsageError`."""

    def error(self, message: str) -> None:  # noqa: D401 - argparse contract
        raise UsageError(message)


@dataclass(frozen=True)
class Check:
    """One completed verification step and its verdict."""

    id: str
    status: str
    detail: str


@dataclass(frozen=True)
class ConnectionBudget:
    """Deployable PostgreSQL connection budget for one deployment topology.

    The formula is explicit and additive::

        required = app_processes * (pool_size + max_overflow)
                 + worker_horses  * (pool_size + max_overflow)
                 + app_processes  * STARTER_CONNECTIONS_PER_APP_PROCESS
                 + MIGRATION_CONNECTIONS
                 + operator_headroom
        available = max_connections - superuser_reserved_connections

    ``max_connections`` is the store's ceiling and
    ``superuser_reserved_connections`` is reserved *inside* it, so the
    application budget must fit ``available``. The budget counts a process's
    full pool plus its overflow simultaneously, because a saturated pool is
    exactly the moment the ceiling matters, and it keeps one connection per app
    process for the sequential starter engine plus one for the migration run.
    """

    app_replicas: int
    worker_replicas: int
    worker_horses_per_replica: int
    pool_size: int
    max_overflow: int
    max_connections: int
    reserved_connections: int
    operator_headroom: int = DEFAULT_OPERATOR_HEADROOM

    @property
    def app_processes(self) -> int:
        """Return the API process count, fixed by the single-process contract."""
        return self.app_replicas * APP_PROCESSES_PER_REPLICA

    @property
    def worker_horses(self) -> int:
        """Return the total RQ work-horse count for the worker replicas."""
        return self.worker_replicas * self.worker_horses_per_replica

    @property
    def per_process_pool(self) -> int:
        """Return the steady pool plus overflow one process may hold."""
        return self.pool_size + self.max_overflow

    @property
    def steady_connections(self) -> int:
        """Return the pools and overflow of the API processes and work horses."""
        return (self.app_processes + self.worker_horses) * self.per_process_pool

    @property
    def startup_connections(self) -> int:
        """Return the starter and migration connections held outside the pools."""
        return (
            self.app_processes * STARTER_CONNECTIONS_PER_APP_PROCESS
            + MIGRATION_CONNECTIONS
        )

    @property
    def required(self) -> int:
        """Return every connection the topology may hold at once."""
        return (
            self.steady_connections
            + self.startup_connections
            + self.operator_headroom
        )

    @property
    def available(self) -> int:
        """Return the connections left for application roles."""
        return self.max_connections - self.reserved_connections

    @property
    def spare(self) -> int:
        """Return the connections left after the full budget."""
        return self.available - self.required

    @property
    def fits(self) -> bool:
        """Whether the topology fits inside the store's application capacity."""
        return self.required <= self.available

    def describe(self) -> str:
        """Return the explicit arithmetic and, when over, an actionable fix."""
        arithmetic = (
            f"{self.app_processes} app process(es) x {self.per_process_pool} "
            f"({self.pool_size} pool + {self.max_overflow} overflow) + "
            f"{self.worker_horses} work horse(s) x {self.per_process_pool} = "
            f"{self.steady_connections} steady; + {self.startup_connections} "
            f"startup/migration; + {self.operator_headroom} operator headroom = "
            f"{self.required} required; {self.available} available "
            f"(max_connections {self.max_connections} - "
            f"{self.reserved_connections} superuser_reserved); "
            f"{self.spare} spare"
        )
        if self.fits:
            return arithmetic
        return (
            arithmetic
            + ". The topology exceeds the store ceiling: raise max_connections "
            "and superuser_reserved_connections in docker/docker-compose.yml, "
            "lower DATABASE__POOL_SIZE/DATABASE__MAX_OVERFLOW, or reduce the "
            "replica count"
        )


@dataclass(frozen=True)
class RuntimeExpectations:
    """The approved values a running owned project is compared against."""

    project: str
    service: str | None
    memory_bytes: int | None
    memory_swap_bytes: int | None
    cpus: float | None
    environment: Mapping[str, str]
    app_replicas: int | None
    worker_replicas: int | None
    worker_horses_per_replica: int
    pool_size: int | None
    max_overflow: int | None
    reserved_connections: int | None
    operator_headroom: int
    postgres_user: str
    postgres_database: str

    @property
    def has_resource_expectation(self) -> bool:
        """Whether any container resource expectation was supplied."""
        return (
            self.memory_bytes is not None
            or self.memory_swap_bytes is not None
            or self.cpus is not None
        )

    @property
    def has_capacity_expectation(self) -> bool:
        """Whether the PostgreSQL connection-capacity check was requested."""
        return self.app_replicas is not None and self.worker_replicas is not None


@dataclass(frozen=True)
class GuardedCase:
    """One sanitized guarded-tier environment and the decision it must produce."""

    id: str
    tier: str
    expectation: str
    overlay: Mapping[str, str]

    @property
    def directory_name(self) -> str:
        """Return a filesystem-safe per-case directory name."""
        return self.id.replace(".", "-")


# The matrix CI must prove for both guarded tiers. A positive case must be
# accepted; each negative case must be refused. The empty-origin cases reach the
# application factory (``Settings`` still accepts an empty list by design), so
# they exercise the factory gate rather than only the model validators. The
# zero-reserve cases exist for task 294: ``Settings`` refuses a zero upload
# reserve in a guarded tier, and the base environment supplies a positive one.
_GUARDED_CASES: tuple[GuardedCase, ...] = (
    GuardedCase(
        "production.accept-explicit-origins", "production", GUARDED_ACCEPTED, {}
    ),
    GuardedCase(
        "staging.accept-explicit-origins", "staging", GUARDED_ACCEPTED, {}
    ),
    GuardedCase(
        "production.refuse-zero-reserve",
        "production",
        GUARDED_REFUSED,
        {"UPLOAD__DATA_VOLUME_RESERVE_BYTES": "0"},
    ),
    GuardedCase(
        "staging.refuse-zero-reserve",
        "staging",
        GUARDED_REFUSED,
        {"UPLOAD__DATA_VOLUME_RESERVE_BYTES": "0"},
    ),
    GuardedCase(
        "production.refuse-empty-origins",
        "production",
        GUARDED_REFUSED,
        {"CORS_ORIGINS": "[]"},
    ),
    GuardedCase(
        "staging.refuse-empty-origins",
        "staging",
        GUARDED_REFUSED,
        {"CORS_ORIGINS": "[]"},
    ),
    GuardedCase(
        "production.refuse-weak-database-password",
        "production",
        GUARDED_REFUSED,
        {"DATABASE__PASSWORD": "postgres"},
    ),
    GuardedCase(
        "staging.refuse-placeholder-jwt-secret",
        "staging",
        GUARDED_REFUSED,
        {"JWT__SECRET_KEY": "change_me_use_openssl_rand_hex_32"},
    ),
    GuardedCase(
        "production.refuse-placeholder-admin-password",
        "production",
        GUARDED_REFUSED,
        {"ADMIN_PASSWORD": "CHANGE_ME_ADMIN_PASSWORD"},
    ),
)

_GUARDED_CASE_IDS = tuple(case.id for case in _GUARDED_CASES)


# ---------------------------------------------------------------------------
# Process seam
# ---------------------------------------------------------------------------


def _default_process_runner(
    argv: Sequence[str],
    *,
    env: Mapping[str, str] | None = None,
    cwd: Path | None = None,
) -> tuple[int, str, str]:
    """Run one process without a shell and return ``(code, stdout, stderr)``."""
    try:
        completed = subprocess.run(  # noqa: S603 - argv is built by this module
            list(argv),
            capture_output=True,
            text=True,
            check=False,
            env=dict(env) if env is not None else None,
            cwd=str(cwd) if cwd is not None else None,
            timeout=240,
        )
    except FileNotFoundError as exc:
        return 127, "", str(exc)
    except subprocess.TimeoutExpired as exc:
        return 124, "", str(exc)
    except OSError as exc:
        return 126, "", str(exc)
    return completed.returncode, completed.stdout, completed.stderr


def _repo_root() -> Path:
    """Return the repository root that holds this script under ``.ai/tools``."""
    return Path(__file__).resolve().parents[2]


def _utc_stamp(moment: datetime) -> str:
    """Return ``moment`` in second-precision ``...Z`` form."""
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _git_revision(runner: ProcessRunner, repo_root: Path) -> str:
    """Return the short HEAD revision of ``repo_root``, or ``"unknown"``."""
    try:
        code, stdout, _ = runner(
            ["git", "-C", str(repo_root), "rev-parse", "--short", "HEAD"]
        )
    except OSError:
        return "unknown"
    revision = stdout.strip()
    return revision if code == 0 and revision else "unknown"


# ---------------------------------------------------------------------------
# Policy vocabulary and redaction
# ---------------------------------------------------------------------------


def _is_secret_name(name: str) -> bool:
    """Whether an environment variable name marks a secret."""
    upper = name.upper()
    return any(marker in upper for marker in _SECRET_MARKERS)


def _is_policy_key(name: str) -> bool:
    """Whether ``name`` is an operator-visible policy key this tool may report."""
    upper = name.upper()
    if upper in DATABASE_CONNECTION_KEYS:
        return True
    if upper.startswith("MANAGED_BATCH__"):
        return True
    return any(upper.startswith(prefix) for prefix in READ_SIDE_PREFIXES)


def _sanitize_environment(environment: Mapping[str, Any]) -> dict[str, str]:
    """Return only the reportable policy entries of one environment mapping."""
    sanitized: dict[str, str] = {}
    for name, value in environment.items():
        key = str(name).upper()
        if not _is_policy_key(key) or _is_secret_name(key):
            continue
        sanitized[key] = str(value)
    return dict(sorted(sanitized.items()))


def _environment_mapping(raw: Any) -> dict[str, str]:
    """Return a service/container environment as a ``name -> value`` mapping."""
    if isinstance(raw, Mapping):
        return {str(name): str(value) for name, value in raw.items()}
    if isinstance(raw, list):
        pairs: dict[str, str] = {}
        for entry in raw:
            text = str(entry)
            name, separator, value = text.partition("=")
            if separator:
                pairs[name] = value
        return pairs
    return {}


# ---------------------------------------------------------------------------
# Source-level schema targets (migration head and CHECK integrity)
# ---------------------------------------------------------------------------


def _parse_module(path: Path) -> ast.Module | None:
    """Return the parsed module for ``path``, or ``None`` when unreadable."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return None
    try:
        return ast.parse(text, filename=str(path))
    except SyntaxError:
        return None


def _assigned_value(tree: ast.Module, name: str) -> Any:
    """Return the literal value assigned to module-level ``name``, or ``None``."""
    for node in tree.body:
        targets: list[ast.expr]
        value: ast.expr | None
        if isinstance(node, ast.Assign):
            targets, value = node.targets, node.value
        elif isinstance(node, ast.AnnAssign):
            targets, value = [node.target], node.value
        else:
            continue
        if value is None:
            continue
        if not any(isinstance(target, ast.Name) and target.id == name for target in targets):
            continue
        try:
            return ast.literal_eval(value)
        except ValueError:
            return None
    return None


def _assigned_string(tree: ast.Module, name: str) -> str | None:
    """Return the string assigned to module-level ``name``, or ``None``."""
    value = _assigned_value(tree, name)
    return value if isinstance(value, str) else None


def _as_revisions(value: Any) -> list[str]:
    """Normalise an Alembic ``down_revision`` value into a list of revisions."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, (tuple, list)):
        return [item for item in value if isinstance(item, str)]
    return []


def _alembic_heads(repo_root: Path) -> tuple[list[str], str | None]:
    """Return the migration heads declared under ``alembic/versions``."""
    versions = repo_root / ALEMBIC_VERSIONS
    if not versions.is_dir():
        return [], f"{ALEMBIC_VERSIONS.as_posix()} is missing"
    revisions: set[str] = set()
    parents: set[str] = set()
    for path in sorted(versions.glob("*.py")):
        tree = _parse_module(path)
        if tree is None:
            return [], f"{path.name} could not be parsed"
        revision = _assigned_string(tree, "revision")
        if revision is None:
            continue
        revisions.add(revision)
        parents.update(_as_revisions(_assigned_value(tree, "down_revision")))
    if not revisions:
        return [], f"{ALEMBIC_VERSIONS.as_posix()} declares no revision"
    return sorted(revision for revision in revisions if revision not in parents), None


def _migration_head_check(check_id: str, repo_root: Path) -> Check:
    """Compare the derived Alembic head with the pinned release target."""
    heads, error = _alembic_heads(repo_root)
    if error is not None:
        return Check(check_id, STATUS_UNAVAILABLE, error)
    if len(heads) != 1:
        return Check(
            check_id,
            STATUS_FAIL,
            f"{ALEMBIC_VERSIONS.as_posix()} declares {len(heads)} heads: "
            + ", ".join(heads),
        )
    tree = _parse_module(repo_root / RELEASE_CHECK)
    pinned = _assigned_string(tree, "PINNED_MIGRATION_HEAD") if tree else None
    if pinned is None:
        return Check(
            check_id,
            STATUS_UNAVAILABLE,
            f"{RELEASE_CHECK.as_posix()} does not declare PINNED_MIGRATION_HEAD",
        )
    if heads[0] != pinned:
        return Check(
            check_id,
            STATUS_FAIL,
            f"stale schema target: the Alembic head is {heads[0]} but the pinned "
            f"release target is {pinned}",
        )
    return Check(
        check_id,
        STATUS_PASS,
        f"the single Alembic head {heads[0]} equals the pinned target",
    )


def _check_constraints(tree: ast.Module) -> dict[str, str]:
    """Return ``name -> expression`` for every ``CheckConstraint`` in ``tree``."""
    declared: dict[str, str] = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        function = node.func
        if not isinstance(function, ast.Name) or function.id != "CheckConstraint":
            continue
        name: str | None = None
        for keyword in node.keywords:
            if keyword.arg == "name" and isinstance(keyword.value, ast.Constant):
                if isinstance(keyword.value.value, str):
                    name = keyword.value.value
        expression: str | None = None
        if node.args and isinstance(node.args[0], ast.Constant):
            if isinstance(node.args[0].value, str):
                expression = node.args[0].value
        if name is not None and expression is not None:
            declared[name] = expression
    return declared


def _check_integrity_check(check_id: str, repo_root: Path) -> Check:
    """Compare the migration's target CHECK text with the ORM declaration.

    This is a source-level integrity check between the revision that will be
    applied and the model the application expects. Live ``pg_get_constraintdef``
    parity is the migration lane's assertion (task 217), not this tool's.
    """
    migrations = sorted((repo_root / ALEMBIC_VERSIONS).glob(INGESTION_BATCH_MIGRATION_GLOB))
    if not migrations:
        return Check(
            check_id,
            STATUS_UNAVAILABLE,
            f"{ALEMBIC_VERSIONS.as_posix()}/{INGESTION_BATCH_MIGRATION_GLOB} is missing",
        )
    migration_tree = _parse_module(migrations[0])
    model_tree = _parse_module(repo_root / INGESTION_BATCH_MODEL)
    if migration_tree is None or model_tree is None:
        return Check(
            check_id,
            STATUS_UNAVAILABLE,
            "the migration or the ingestion-batch model could not be parsed",
        )

    pairs = (
        ("BATCH_COUNT_CONSTRAINT", "BATCH_COUNT_EXPRESSION"),
        ("MEMBER_ORDINAL_CONSTRAINT", "MEMBER_ORDINAL_EXPRESSION"),
    )
    expected: dict[str, str] = {}
    for name_constant, expression_constant in pairs:
        name = _assigned_string(migration_tree, name_constant)
        expression = _assigned_string(migration_tree, expression_constant)
        if name is None or expression is None:
            return Check(
                check_id,
                STATUS_UNAVAILABLE,
                f"{migrations[0].name} does not declare {name_constant}"
                f"/{expression_constant}",
            )
        expected[name] = expression

    declared = _check_constraints(model_tree)
    problems: list[str] = []
    for name, expression in expected.items():
        actual = declared.get(name)
        if actual is None:
            problems.append(f"the ORM does not declare {name}")
        elif actual != expression:
            problems.append(
                f"{name} is {actual!r} in the ORM but {expression!r} in the migration"
            )
    if problems:
        return Check(check_id, STATUS_FAIL, "; ".join(problems))
    return Check(
        check_id,
        STATUS_PASS,
        f"{len(expected)} target CHECK declaration(s) match "
        f"{migrations[0].name} and {INGESTION_BATCH_MODEL.name}",
    )


# ---------------------------------------------------------------------------
# Local mode: resolved selected inputs
# ---------------------------------------------------------------------------


def _read_dotenv(path: Path) -> dict[str, str]:
    """Return the ``KEY=VALUE`` pairs of a dotenv file without a dependency."""
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return values
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].lstrip()
        name, separator, value = line.partition("=")
        if not separator:
            continue
        cleaned = value.strip()
        if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in "\"'":
            cleaned = cleaned[1:-1]
        values[name.strip()] = cleaned
    return values


def _selected_group_values(repo_root: Path) -> dict[str, dict[str, str]]:
    """Return the selected values per settings group, highest source first."""
    selected = {group: {} for group, _model in SETTINGS_GROUPS.values()}
    merged: dict[str, str] = dict(_read_dotenv(repo_root / ".env"))
    merged.update({str(name): str(value) for name, value in os.environ.items()})
    for name, value in merged.items():
        upper = name.upper()
        for prefix, (group, _model) in SETTINGS_GROUPS.items():
            if not upper.startswith(prefix):
                continue
            field = upper[len(prefix) :].lower()
            if field:
                selected[group][field] = value
            break
    return selected


def _coerce_selected(model: Any, values: Mapping[str, str]) -> dict[str, Any]:
    """Decode JSON-shaped values for container-typed fields before validation."""
    coerced: dict[str, Any] = {}
    fields = getattr(model, "model_fields", {})
    for name, raw in values.items():
        field = fields.get(name)
        annotation = getattr(field, "annotation", None)
        if get_origin(annotation) in _CONTAINER_ORIGINS and raw[:1] in "[{":
            try:
                coerced[name] = json.loads(raw)
                continue
            except json.JSONDecodeError:
                pass
        coerced[name] = raw
    return coerced


def _describe_validation(exc: Exception) -> str:
    """Summarise a validation failure without echoing the offending value."""
    errors = getattr(exc, "errors", None)
    if not callable(errors):
        return f"{exc.__class__.__name__}: the selected value could not be validated"
    problems: list[str] = []
    for error in errors():
        location = ".".join(str(part) for part in (error.get("loc") or ()))
        problems.append(
            f"{location or '<model>'}: {error.get('msg') or 'invalid value'}"
        )
    return "; ".join(problems) or (
        f"{exc.__class__.__name__}: the selected value could not be validated"
    )


def _settings_group_checks(
    values: Mapping[str, Mapping[str, str]],
) -> tuple[list[Check], dict[str, Any]]:
    """Validate each selected settings group with its own owner model."""
    try:
        from mkobi import config as settings_module
    except Exception as exc:  # noqa: BLE001 - unavailability must not crash the CLI
        return (
            [
                Check(
                    "local.settings",
                    STATUS_UNAVAILABLE,
                    f"mkobi.config is not importable here: {exc.__class__.__name__}",
                )
            ],
            {},
        )

    checks: list[Check] = []
    models: dict[str, Any] = {}
    for group, model_name in SETTINGS_GROUPS.values():
        model = getattr(settings_module, model_name, None)
        if model is None:
            checks.append(
                Check(
                    f"local.settings.{group}",
                    STATUS_UNAVAILABLE,
                    f"mkobi.config does not declare {model_name}",
                )
            )
            continue
        selected = _coerce_selected(model, values.get(group, {}))
        try:
            models[group] = model(**selected)
        except Exception as exc:  # noqa: BLE001 - validation failures are findings
            checks.append(
                Check(f"local.settings.{group}", STATUS_FAIL, _describe_validation(exc))
            )
            continue
        checks.append(
            Check(
                f"local.settings.{group}",
                STATUS_PASS,
                f"{len(selected)} selected value(s) validated against {model_name}",
            )
        )
    return checks, models


def _delivery_grace_check(check_id: str, statement_timeout: Any) -> Check:
    """Relate the broker delivery grace to the managed statement timeout (226)."""
    if not isinstance(statement_timeout, int) or isinstance(statement_timeout, bool):
        return Check(
            check_id,
            STATUS_FAIL,
            "not evaluated: the managed-batch settings did not validate",
        )
    try:
        from mkobi.core.task_queue import (
            MANAGED_DELIVERY_GRACE_SECONDS,
            delivery_grace_covers,
        )
    except Exception as exc:  # noqa: BLE001 - unavailability must not crash the CLI
        return Check(
            check_id,
            STATUS_UNAVAILABLE,
            f"mkobi.core.task_queue is not importable here: {exc.__class__.__name__}",
        )
    covers = delivery_grace_covers(statement_timeout)
    if covers:
        return Check(
            check_id,
            STATUS_PASS,
            f"the {MANAGED_DELIVERY_GRACE_SECONDS}s grace covers 2 x "
            f"{statement_timeout}s bounded failure-path sessions",
        )
    return Check(
        check_id,
        STATUS_FAIL,
        f"the {MANAGED_DELIVERY_GRACE_SECONDS}s grace does not cover 2 x "
        f"{statement_timeout}s bounded failure-path sessions; raise the grace or "
        "lower the managed statement timeout",
    )


def _unqualified_observations(models: Mapping[str, Any]) -> list[str]:
    """Report envelopes and relations that were deliberately not qualified."""
    observations = [
        "PostgreSQL connection capacity is not inferred here: replica and pool "
        "inputs are only knowable from a running deployment (runtime mode).",
        "No capacity is inferred from a RAM ratio; the managed byte and row "
        "budgets are reported as declared envelopes, not as a sizing formula.",
    ]
    database = models.get("database")
    if database is not None and not database.has_finite_lock_wait:
        observations.append(
            "DATABASE__LOCK_TIMEOUT_MS resolves to 0 (PostgreSQL's unbounded "
            "sentinel); the aggregate-rebuild path refuses that at runtime, so it "
            "is reported here rather than failed."
        )
    managed = models.get("managed_batch")
    if managed is not None:
        observations.append(
            "Unqualified workload envelope: MAX_TOTAL_EXPANDED_BYTES="
            f"{managed.max_total_expanded_bytes}, MAX_TOTAL_COMPRESSED_BYTES="
            f"{managed.max_total_compressed_bytes}, MAX_AGGREGATE_ROWS="
            f"{managed.max_aggregate_rows}. These are declared budgets with no "
            "container-limit relation."
        )
    return observations


def _local_checks(repo_root: Path) -> tuple[list[Check], list[str], dict[str, Any]]:
    """Validate the selected local inputs and the source-level schema targets."""
    values = _selected_group_values(repo_root)
    checks, models = _settings_group_checks(values)
    managed = models.get("managed_batch")
    statement_timeout = getattr(managed, "db_statement_timeout_seconds", None)
    checks.append(_delivery_grace_check("local.delivery_grace", statement_timeout))
    checks.append(_migration_head_check("local.migration_head", repo_root))
    checks.append(_check_integrity_check("local.check_integrity", repo_root))

    observations = _unqualified_observations(models)
    unknown: list[str] = []
    for group, model_name in SETTINGS_GROUPS.values():
        model = models.get(group)
        fields = getattr(type(model), "model_fields", None) if model is not None else {}
        for field in values.get(group, {}):
            if fields and field not in fields:
                unknown.append(f"{model_name}.{field}")
    if unknown:
        observations.append(
            "Selected key(s) the owning model ignores: "
            + ", ".join(sorted(unknown))
            + ". They are not applied by the application."
        )
    evidence = {
        "sources": ["process environment", ".env"],
        "selected_groups": sorted(group for group, selected in values.items() if selected),
    }
    return checks, observations, evidence


# ---------------------------------------------------------------------------
# Rendered mode
# ---------------------------------------------------------------------------


def _render_environment() -> dict[str, str]:
    """Return the child environment for a render: scrubbed, then synthetic.

    Every configuration family is removed rather than only the compared keys, so
    a developer shell cannot change what a render resolves for a key the report
    does not look at.
    """
    environment = {
        name: value
        for name, value in os.environ.items()
        if not name.upper().startswith("COMPOSE_")
        and not name.upper().startswith(SCRUBBED_PREFIXES)
        and not _is_secret_name(name)
    }
    environment.update(SYNTHETIC_INTERPOLATION)
    return environment


def _render_argv(repo_root: Path, form: str, env_file: Path) -> list[str]:
    """Return the ``docker compose config`` arguments for one form."""
    argv = [
        "docker",
        "compose",
        "-p",
        RENDER_PROJECT,
        "--env-file",
        str(env_file),
        "-f",
        str(repo_root / BASE_COMPOSE),
    ]
    if form == FORM_DEV:
        argv.extend(["-f", str(repo_root / DEV_OVERRIDE)])
    if form == FORM_PRODUCTION:
        argv.extend(["--profile", PRODUCTION_PROFILE])
    argv.extend(["config", "--format", "json"])
    return argv


def _render_form(
    repo_root: Path,
    form: str,
    *,
    runner: ProcessRunner,
    workdir: Path,
    env_file: Path,
) -> tuple[Check, dict[str, Any] | None]:
    """Render one Compose form and parse it; the body is never recorded."""
    check_id = f"rendered.form.{form}"
    if not (repo_root / BASE_COMPOSE).is_file():
        return (
            Check(check_id, STATUS_UNAVAILABLE, f"{BASE_COMPOSE.as_posix()} is missing"),
            None,
        )
    if form == FORM_DEV and not (repo_root / DEV_OVERRIDE).is_file():
        return (
            Check(
                check_id,
                STATUS_UNAVAILABLE,
                f"{DEV_OVERRIDE.as_posix()} is missing",
            ),
            None,
        )
    argv = _render_argv(repo_root, form, env_file)
    try:
        code, stdout, _stderr = runner(
            argv, env=_render_environment(), cwd=workdir
        )
    except OSError as exc:
        return (
            Check(
                check_id,
                STATUS_UNAVAILABLE,
                f"the Docker CLI is unavailable: {exc.__class__.__name__}",
            ),
            None,
        )
    if code != 0:
        return (
            Check(
                check_id,
                STATUS_UNAVAILABLE,
                f"docker compose config exited {code}; no rendered document was produced",
            ),
            None,
        )
    try:
        document = json.loads(stdout)
    except json.JSONDecodeError:
        return (
            Check(
                check_id,
                STATUS_UNAVAILABLE,
                "docker compose config returned unparsable JSON",
            ),
            None,
        )
    if not isinstance(document, dict) or not isinstance(document.get("services"), dict):
        return (
            Check(
                check_id,
                STATUS_UNAVAILABLE,
                "the rendered document has no services block",
            ),
            None,
        )
    return (
        Check(
            check_id,
            STATUS_PASS,
            f"rendered {len(document['services'])} service(s); parsed and discarded",
        ),
        document,
    )


def _service_environment(document: Mapping[str, Any], service: str) -> dict[str, str]:
    """Return one rendered service's environment as ``name -> value``."""
    services = document.get("services") or {}
    record = services.get(service) if isinstance(services, Mapping) else None
    if not isinstance(record, Mapping):
        return {}
    return _environment_mapping(record.get("environment"))


def _role_agreement_check(
    form: str, document: Mapping[str, Any]
) -> Check:
    """Compare the shared policy between the API and the worker."""
    check_id = f"rendered.policy.roles.{form}"
    app = _service_environment(document, APP_SERVICE)
    worker = _service_environment(document, WORKER_SERVICE)
    if not app or not worker:
        return Check(
            check_id,
            STATUS_FAIL,
            f"the rendered {form} form does not declare both {APP_SERVICE} and "
            f"{WORKER_SERVICE}",
        )
    problems: list[str] = []
    for service, environment in ((APP_SERVICE, app), (WORKER_SERVICE, worker)):
        missing = [key for key in SHARED_POLICY_KEYS if key not in environment]
        if missing:
            problems.append(f"{service} is missing {', '.join(missing)}")
    mismatched = [
        (key, app[key], worker[key])
        for key in SHARED_POLICY_KEYS
        if key in app and key in worker and app[key] != worker[key]
    ]
    for key, app_value, worker_value in mismatched[:5]:
        problems.append(
            f"{key} is {app_value!r} on {APP_SERVICE} but {worker_value!r} on "
            f"{WORKER_SERVICE}"
        )
    if problems:
        return Check(
            check_id,
            STATUS_FAIL,
            "deliberate or accidental role mismatch: " + "; ".join(problems),
        )
    return Check(
        check_id,
        STATUS_PASS,
        f"{len(SHARED_POLICY_KEYS)} shared policy key(s) agree between "
        f"{APP_SERVICE} and {WORKER_SERVICE}",
    )


def _form_agreement_check(rendered: Mapping[str, Mapping[str, Any]]) -> Check:
    """Compare every shared policy key across the three rendered forms."""
    check_id = "rendered.policy.forms"
    if len(rendered) != len(FORMS):
        return Check(
            check_id,
            STATUS_UNAVAILABLE,
            "not evaluated: not every Compose form rendered",
        )
    problems: list[str] = []
    for service in (APP_SERVICE, WORKER_SERVICE):
        per_form = {
            form: _service_environment(document, service)
            for form, document in rendered.items()
        }
        for key in SHARED_POLICY_KEYS:
            values = {
                form: environment[key]
                for form, environment in per_form.items()
                if key in environment
            }
            if len(set(values.values())) > 1:
                rendered_values = ", ".join(
                    f"{form}={value!r}" for form, value in values.items()
                )
                problems.append(f"{service}: {key} differs across forms ({rendered_values})")
    if problems:
        return Check(check_id, STATUS_FAIL, "; ".join(problems[:5]))
    return Check(
        check_id,
        STATUS_PASS,
        f"{len(SHARED_POLICY_KEYS)} shared key(s) agree across "
        + ", ".join(FORMS),
    )


def _member_envelope_check(rendered: Mapping[str, Mapping[str, Any]]) -> Check:
    """Relate the rendered member count to the derived request envelope."""
    check_id = "rendered.member_envelope"
    try:
        from mkobi.models.ingestion_admission_limits import (
            ADMISSION_JSON_CEILING_BYTES,
            DERIVED_MAX_DESCRIPTOR_COUNT,
            admission_json_budget,
        )
    except Exception as exc:  # noqa: BLE001 - unavailability must not crash the CLI
        return Check(
            check_id,
            STATUS_UNAVAILABLE,
            "mkobi.models.ingestion_admission_limits is not importable here: "
            f"{exc.__class__.__name__}",
        )
    if not rendered:
        return Check(
            check_id, STATUS_UNAVAILABLE, "not evaluated: no form rendered"
        )
    problems: list[str] = []
    for form in FORMS:
        document = rendered.get(form)
        if document is None:
            continue
        environment = _service_environment(document, APP_SERVICE)
        raw = environment.get("MANAGED_BATCH__MAX_MEMBERS")
        if raw is None:
            problems.append(f"{form}: MANAGED_BATCH__MAX_MEMBERS is not projected")
            continue
        try:
            members = int(raw)
        except ValueError:
            problems.append(f"{form}: MANAGED_BATCH__MAX_MEMBERS={raw!r} is not an integer")
            continue
        if members > DERIVED_MAX_DESCRIPTOR_COUNT:
            problems.append(
                f"{form}: {members} members exceeds the derived ceiling "
                f"{DERIVED_MAX_DESCRIPTOR_COUNT}"
            )
        if admission_json_budget(members) > ADMISSION_JSON_CEILING_BYTES:
            problems.append(
                f"{form}: {members} members does not fit the "
                f"{ADMISSION_JSON_CEILING_BYTES}-byte admission envelope"
            )
    if problems:
        return Check(check_id, STATUS_FAIL, "; ".join(problems))
    return Check(
        check_id,
        STATUS_PASS,
        f"every form's member count fits the {ADMISSION_JSON_CEILING_BYTES}-byte "
        f"envelope (derived ceiling {DERIVED_MAX_DESCRIPTOR_COUNT})",
    )


def _rendered_resources_check(
    form: str, document: Mapping[str, Any]
) -> Check:
    """Verify the rendered container resource bindings are self-consistent."""
    check_id = f"rendered.resources.{form}"
    services = document.get("services") or {}
    problems: list[str] = []
    described: list[str] = []
    for service in (WORKER_SERVICE, DATABASE_SERVICE):
        record = services.get(service) if isinstance(services, Mapping) else None
        if not isinstance(record, Mapping):
            problems.append(f"{service} is absent")
            continue
        memory = record.get("mem_limit")
        swap = record.get("memswap_limit")
        limits = (
            (record.get("deploy") or {}).get("resources") or {}
        ).get("limits") or {}
        if memory is None:
            problems.append(f"{service} declares no mem_limit")
            continue
        try:
            memory_bytes = int(memory)
        except (TypeError, ValueError):
            problems.append(f"{service} mem_limit is not a byte count")
            continue
        if limits.get("memory") is not None and str(limits["memory"]) != str(memory):
            problems.append(
                f"{service} deploy.resources.limits.memory does not equal mem_limit"
            )
        if swap is not None:
            try:
                swap_bytes = int(swap)
            except (TypeError, ValueError):
                swap_bytes = 0
            if swap_bytes not in (0, -1) and swap_bytes < memory_bytes:
                problems.append(f"{service} memswap_limit is below mem_limit")
        cpus = limits.get("cpus")
        try:
            cpu_count = float(cpus)
        except (TypeError, ValueError):
            cpu_count = 0.0
        if cpu_count <= 0:
            problems.append(f"{service} declares no positive CPU limit")
        described.append(f"{service} {memory_bytes} B / CPU {cpus}")
    if problems:
        return Check(check_id, STATUS_FAIL, "; ".join(problems))
    return Check(check_id, STATUS_PASS, "; ".join(described))


def _command_tokens(command: Any) -> list[str]:
    """Return a rendered service command as a plain token list."""
    if isinstance(command, str):
        try:
            return shlex.split(command)
        except ValueError:
            return []
    if isinstance(command, (list, tuple)):
        return [str(part) for part in command]
    return []


def _postgres_command_settings(command: Any) -> dict[str, str]:
    """Return the ``name=value`` settings passed to postgres with ``-c``."""
    tokens = _command_tokens(command)
    settings: dict[str, str] = {}
    for index, token in enumerate(tokens):
        value_token: str | None = None
        if token == "-c" and index + 1 < len(tokens):
            value_token = tokens[index + 1]
        elif token.startswith("-c") and len(token) > 2:
            value_token = token[2:]
        if value_token is None:
            continue
        name, separator, value = value_token.partition("=")
        if separator and name:
            settings[name.strip()] = value.strip()
    return settings


def _rendered_db_budget_check(
    form: str, document: Mapping[str, Any]
) -> Check:
    """Verify the declared store ceiling and that the shipped topology fits.

    The rendered form is the tracked deployment definition, so this is where the
    *declaration* is checked: the ``db`` service must pass ``max_connections``
    and ``superuser_reserved_connections`` explicitly (an undeclared ceiling is
    the defect the budget cannot then bound), and the shipped one-app/one-worker
    topology must fit the resulting application capacity. Replica counts of a
    real deployment are the runtime check's input, not this one's.
    """
    check_id = f"rendered.db_budget.{form}"
    services = document.get("services") or {}
    record = services.get(DATABASE_SERVICE) if isinstance(services, Mapping) else None
    if not isinstance(record, Mapping):
        return Check(
            check_id,
            STATUS_FAIL,
            f"the rendered {form} form declares no {DATABASE_SERVICE} service",
        )

    settings = _postgres_command_settings(record.get("command"))
    problems: list[str] = []
    ceiling: int | None = None
    reserved: int | None = None
    for name in ("max_connections", "superuser_reserved_connections"):
        raw = settings.get(name)
        if raw is None:
            problems.append(
                f"{DATABASE_SERVICE} declares no explicit -c {name}=... "
                "(the ceiling would silently follow the image default)"
            )
            continue
        try:
            parsed = int(raw)
        except ValueError:
            problems.append(f"-c {name}={raw!r} is not an integer")
            continue
        if name == "max_connections":
            ceiling = parsed
        else:
            reserved = parsed

    environment = _service_environment(document, APP_SERVICE)
    pool_controls: dict[str, int] = {}
    for key in ("DATABASE__POOL_SIZE", "DATABASE__MAX_OVERFLOW"):
        raw = environment.get(key)
        try:
            parsed = int(raw) if raw is not None else None
        except ValueError:
            parsed = None
        if parsed is None:
            problems.append(f"{APP_SERVICE} does not project an integer {key}")
        else:
            pool_controls[key] = parsed

    budget: ConnectionBudget | None = None
    if ceiling is not None and reserved is not None and len(pool_controls) == 2:
        budget = ConnectionBudget(
            app_replicas=1,
            worker_replicas=1,
            worker_horses_per_replica=WORKER_HORSES_PER_REPLICA,
            pool_size=pool_controls["DATABASE__POOL_SIZE"],
            max_overflow=pool_controls["DATABASE__MAX_OVERFLOW"],
            max_connections=ceiling,
            reserved_connections=reserved,
        )
        if not budget.fits:
            problems.append(budget.describe())

    if problems:
        return Check(check_id, STATUS_FAIL, "; ".join(problems))
    assert budget is not None
    return Check(
        check_id,
        STATUS_PASS,
        f"{DATABASE_SERVICE} declares max_connections {ceiling} with {reserved} "
        f"superuser-reserved; shipped 1 app + 1 worker topology fits: "
        f"{budget.describe()}",
    )


def _rendered_checks(
    repo_root: Path, *, runner: ProcessRunner
) -> tuple[list[Check], list[str], dict[str, Any]]:
    """Render the three Compose forms and verify the sanitized projection."""
    checks: list[Check] = []
    rendered: dict[str, dict[str, Any]] = {}
    with tempfile.TemporaryDirectory(prefix="mkobi-config-verify-") as directory:
        workdir = Path(directory)
        env_file = workdir / "empty.env"
        env_file.write_text("", encoding="utf-8")
        for form in FORMS:
            check, document = _render_form(
                repo_root,
                form,
                runner=runner,
                workdir=workdir,
                env_file=env_file,
            )
            checks.append(check)
            if document is not None:
                rendered[form] = document
                checks.append(_role_agreement_check(form, document))
                checks.append(_rendered_resources_check(form, document))
                checks.append(_rendered_db_budget_check(form, document))

    checks.append(_form_agreement_check(rendered))
    checks.append(_member_envelope_check(rendered))
    statement_timeout = None
    for document in rendered.values():
        raw = _service_environment(document, APP_SERVICE).get(
            "MANAGED_BATCH__DB_STATEMENT_TIMEOUT_SECONDS"
        )
        if raw is not None:
            try:
                statement_timeout = int(raw)
            except ValueError:
                statement_timeout = None
            break
    checks.append(_delivery_grace_check("rendered.delivery_grace", statement_timeout))
    checks.append(_migration_head_check("rendered.migration_head", repo_root))
    checks.append(_check_integrity_check("rendered.check_integrity", repo_root))

    observations = [
        _RENDER_SCOPE_NOTE,
        "No capacity is inferred from a RAM ratio; the managed byte and row "
        "budgets are compared as declared envelopes.",
    ]
    evidence: dict[str, Any] = {"forms": sorted(rendered)}
    if rendered:
        base = rendered.get(FORM_BASE) or next(iter(rendered.values()))
        evidence["shared_policy"] = {
            service: _sanitize_environment(_service_environment(base, service))
            for service in (APP_SERVICE, WORKER_SERVICE)
        }
        observed = evidence["shared_policy"][APP_SERVICE]
        observations.append(
            "Unqualified workload envelope: MAX_TOTAL_EXPANDED_BYTES="
            f"{observed.get('MANAGED_BATCH__MAX_TOTAL_EXPANDED_BYTES')}, "
            "MAX_TOTAL_COMPRESSED_BYTES="
            f"{observed.get('MANAGED_BATCH__MAX_TOTAL_COMPRESSED_BYTES')}, "
            "MAX_AGGREGATE_ROWS="
            f"{observed.get('MANAGED_BATCH__MAX_AGGREGATE_ROWS')}. These are "
            "declared budgets with no container-limit relation."
        )
    return checks, observations, evidence


# ---------------------------------------------------------------------------
# Guarded mode: real settings resolution and application construction
# ---------------------------------------------------------------------------


def _is_application_environment_name(name: str) -> bool:
    """Whether an ambient variable belongs to the application's configuration."""
    upper = name.upper()
    if upper in _GUARDED_TOP_LEVEL_NAMES or upper.endswith("_FILE"):
        return True
    if upper.startswith("COMPOSE_"):
        return True
    prefix, separator, _ = upper.partition("__")
    return bool(separator) and prefix in _GUARDED_NESTED_PREFIXES


def _guarded_environment(case: GuardedCase, upload_dir: Path) -> dict[str, str]:
    """Return a clean per-case environment with synthetic settings and paths.

    The ambient copy is filtered down to non-configuration variables (``PATH``,
    the interpreter's own environment, terminal settings) so every case is
    independent of the caller's shell. The upload directory and the working
    directory are per-case temporary paths, which keeps both the settings
    construction and the application factory from writing into the checkout.
    """
    environment = {
        name: value
        for name, value in os.environ.items()
        if not _is_application_environment_name(name)
    }
    environment.update(_GUARDED_BASE_ENVIRONMENT)
    environment["ENV"] = case.tier
    environment["UPLOAD__TEMP_DIR"] = str(upload_dir)
    environment.update(case.overlay)
    return environment


def _redact_guarded_detail(text: str) -> str:
    """Strip synthetic credentials from one diagnostic and bound its length."""
    redacted = " ".join(text.split())
    for value in _GUARDED_REDACTED_VALUES:
        redacted = redacted.replace(value, "[redacted]")
    return redacted[:400]


def _guarded_reason(result: Mapping[str, Any]) -> str:
    """Summarise a probe result without ever echoing a resolved value."""
    pieces: list[str] = []
    if result.get("error_type"):
        pieces.append(str(result["error_type"]))
    if result.get("detail"):
        pieces.append(_redact_guarded_detail(str(result["detail"])))
    if result.get("exit_code") is not None:
        pieces.append(f"exit {result['exit_code']}")
    return "; ".join(pieces)


def _parse_guarded_result(stdout: str) -> dict[str, Any] | None:
    """Return the last prefixed probe payload, or ``None`` when none exists."""
    for line in reversed(stdout.splitlines()):
        if not line.startswith(_GUARDED_RESULT_PREFIX):
            continue
        try:
            payload = json.loads(line[len(_GUARDED_RESULT_PREFIX) :])
        except json.JSONDecodeError:
            return None
        return payload if isinstance(payload, dict) else None
    return None


def _guarded_evidence(
    case: GuardedCase, expectation: str, result: Mapping[str, Any]
) -> dict[str, Any]:
    """Return the sanitized evidence record for one case; no values are copied."""
    return {
        "case": case.id,
        "tier": case.tier,
        "expected": expectation,
        "outcome": str(result.get("outcome") or "unknown"),
        "stage": str(result.get("stage") or "unknown"),
        "requires_production_guards": result.get("requires_production_guards"),
    }


def _evaluate_guarded_case(
    case: GuardedCase, result: Mapping[str, Any], *, expectation: str
) -> Check:
    """Turn one probe payload into a verdict against the required decision."""
    check_id = f"guarded.{case.id}"
    outcome = str(result.get("outcome") or "")
    stage = str(result.get("stage") or "unknown")

    if outcome == "unavailable":
        reason = _guarded_reason(result)
        return Check(
            check_id,
            STATUS_UNAVAILABLE,
            "not evaluated: "
            + (reason or "a required dependency is unavailable"),
        )
    if outcome not in GUARDED_OUTCOMES:
        return Check(
            check_id,
            STATUS_UNAVAILABLE,
            f"not evaluated: the probe returned an unknown outcome at {stage}",
        )

    environment = result.get("environment")
    guards = result.get("requires_production_guards")
    if outcome == GUARDED_ACCEPTED:
        if environment != case.tier:
            return Check(
                check_id,
                STATUS_FAIL,
                f"the factory accepted the {environment!r} tier, expected {case.tier}",
            )
        if guards is not True:
            return Check(
                check_id,
                STATUS_FAIL,
                "the factory accepted a guarded tier with the runtime guards disabled",
            )
    elif stage == "factory":
        # Settings resolved before the factory decided; the posture it selected
        # must still be the guarded one, or the refusal proved the wrong thing.
        if environment != case.tier:
            return Check(
                check_id,
                STATUS_FAIL,
                f"the factory decided for the {environment!r} tier, expected {case.tier}",
            )
        if guards is not True:
            return Check(
                check_id,
                STATUS_FAIL,
                "the factory decided for a guarded tier with the runtime guards disabled",
            )

    if outcome != expectation:
        reason = _guarded_reason(result)
        detail = f"required {expectation} but the {stage} stage was {outcome}"
        return Check(
            check_id, STATUS_FAIL, detail + (f" ({reason})" if reason else "")
        )

    if expectation == GUARDED_REFUSED:
        detail = f"the {stage} stage refused the sanitized {case.tier} environment"
        reason = _guarded_reason(result)
        if reason:
            detail += f" ({reason})"
        return Check(check_id, STATUS_PASS, detail)
    origins = result.get("cors_origins")
    return Check(
        check_id,
        STATUS_PASS,
        f"the factory accepted the sanitized {case.tier} environment"
        + (f" with {origins} origin(s)" if isinstance(origins, int) else ""),
    )


def _run_guarded_case(
    case: GuardedCase,
    *,
    expectation: str,
    runner: ProcessRunner,
    root: Path,
) -> tuple[Check, dict[str, Any]]:
    """Run one case in its own subprocess and evaluate the observed decision."""
    directory = root / case.directory_name
    directory.mkdir(parents=True, exist_ok=True)
    environment = _guarded_environment(case, directory / "uploads")
    try:
        code, stdout, _stderr = runner(
            [sys.executable, "-c", _GUARDED_PROBE_SCRIPT, case.tier],
            env=environment,
            cwd=directory,
        )
    except OSError as exc:
        result: dict[str, Any] = {
            "outcome": "unavailable",
            "stage": "spawn",
            "error_type": exc.__class__.__name__,
        }
    else:
        parsed = _parse_guarded_result(stdout)
        result = (
            parsed
            if parsed is not None
            else {"outcome": "unavailable", "stage": "spawn", "exit_code": code}
        )
    return (
        _evaluate_guarded_case(case, result, expectation=expectation),
        _guarded_evidence(case, expectation, result),
    )


def _selected_guarded_cases(options: argparse.Namespace) -> list[GuardedCase]:
    """Return the cases selected by the optional tier and case filters."""
    return [
        case
        for case in _GUARDED_CASES
        if (options.guarded_tier is None or case.tier == options.guarded_tier)
        and (options.guarded_case is None or case.id == options.guarded_case)
    ]


def _guarded_checks(
    options: argparse.Namespace, *, runner: ProcessRunner
) -> tuple[list[Check], list[str], dict[str, Any]]:
    """Resolve real settings and build the application for every guarded case."""
    checks: list[Check] = []
    cases: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="mkobi-guarded-verify-") as directory:
        root = Path(directory)
        for case in _selected_guarded_cases(options):
            expectation = options.guarded_require or case.expectation
            check, evidence = _run_guarded_case(
                case,
                expectation=expectation,
                runner=runner,
                root=root,
            )
            checks.append(check)
            cases.append(evidence)
    observations = [
        "Each case ran in its own subprocess with a clean environment, a per-case "
        "temporary working directory and a temporary upload directory; no "
        "deployment was inspected and nothing in the checkout was written.",
        "Synthetic credentials, resolved values and raw service environments are "
        "never recorded: only the decision, its stage and the tier are reported.",
        "A missing application dependency (for example libmagic) or a probe that "
        "cannot start is unavailable, never a pass.",
    ]
    return checks, observations, {"cases": cases}


# ---------------------------------------------------------------------------
# Runtime mode
# ---------------------------------------------------------------------------


def _docker_daemon_check(runner: ProcessRunner) -> Check:
    """Return whether a Docker daemon is reachable from this host."""
    try:
        code, stdout, _ = runner(["docker", "version", "--format", "{{.Server.Version}}"])
    except OSError as exc:
        return Check(
            "runtime.daemon",
            STATUS_UNAVAILABLE,
            f"the Docker CLI is unavailable: {exc.__class__.__name__}",
        )
    version = stdout.strip()
    if code != 0 or not version:
        return Check(
            "runtime.daemon",
            STATUS_UNAVAILABLE,
            "no Docker daemon is reachable; runtime mode is host-only",
        )
    return Check("runtime.daemon", STATUS_PASS, f"daemon {version} is reachable")


def _refuses_as_tools_container(
    *, in_container: bool, socket_present: bool, docker_host: str | None
) -> bool:
    """Whether this process is a container with no way to reach a daemon."""
    return in_container and not socket_present and not docker_host


def _host_runtime_guard() -> Check | None:
    """Refuse runtime mode inside a credential-free container (R-13)."""
    if not _refuses_as_tools_container(
        in_container=Path("/.dockerenv").exists(),
        socket_present=Path("/var/run/docker.sock").exists(),
        docker_host=os.environ.get("DOCKER_HOST"),
    ):
        return None
    return Check(
        "runtime.host",
        STATUS_UNAVAILABLE,
        "runtime mode must run on the host: this container has no Docker socket, "
        "which is the credential-free tools container",
    )


def _project_container_ids(
    runner: ProcessRunner, project: str
) -> tuple[list[str], str | None]:
    """Return the container ids labelled with ``project``."""
    argv = [
        "docker",
        "ps",
        "-a",
        "--filter",
        f"label=com.docker.compose.project={project}",
        "--format",
        "json",
    ]
    code, stdout, _ = runner(argv)
    if code != 0:
        return [], f"docker ps exited {code}"
    identifiers: list[str] = []
    for line in stdout.splitlines():
        text = line.strip()
        if not text:
            continue
        try:
            record = json.loads(text)
        except json.JSONDecodeError:
            return [], "docker ps returned unparsable JSON"
        identifier = record.get("ID") or record.get("Id")
        if isinstance(identifier, str) and identifier:
            identifiers.append(identifier)
    return identifiers, None


def _inspect_containers(
    runner: ProcessRunner, identifiers: Sequence[str]
) -> tuple[list[dict[str, Any]] | None, str | None]:
    """Return ``docker inspect`` records for ``identifiers``."""
    code, stdout, _ = runner(["docker", "inspect", *identifiers])
    if code != 0:
        return None, f"docker inspect exited {code}"
    try:
        payload = json.loads(stdout)
    except json.JSONDecodeError:
        return None, "docker inspect returned unparsable JSON"
    if not isinstance(payload, list):
        return None, "docker inspect returned no record list"
    return [record for record in payload if isinstance(record, dict)], None


def _service_index(records: Sequence[Mapping[str, Any]]) -> dict[str, list[Mapping[str, Any]]]:
    """Group inspection records by their Compose service label."""
    index: dict[str, list[Mapping[str, Any]]] = {}
    for record in records:
        config = record.get("Config") or {}
        labels = config.get("Labels") or {}
        service = labels.get("com.docker.compose.service") if isinstance(labels, Mapping) else None
        if not isinstance(service, str) or not service:
            name = str(record.get("Name") or "").lstrip("/")
            service = name or str(record.get("Id") or "")[:12] or "unknown"
        index.setdefault(service, []).append(record)
    return index


def _target_containers(
    expectations: RuntimeExpectations,
    index: Mapping[str, list[Mapping[str, Any]]],
) -> list[tuple[str, list[Mapping[str, Any]]]]:
    """Return the inspected services the expectations apply to."""
    if expectations.service is not None:
        records = index.get(expectations.service)
        return [(expectations.service, list(records))] if records else []
    return [(service, list(records)) for service, records in sorted(index.items())]


def _container_resources(record: Mapping[str, Any]) -> tuple[int, int, float]:
    """Return ``(memory, memory_swap, cpus)`` from one inspection record."""
    host = record.get("HostConfig") or {}
    memory = int(host.get("Memory") or 0)
    swap = int(host.get("MemorySwap") or 0)
    nano = int(host.get("NanoCpus") or 0)
    return memory, swap, nano / 1_000_000_000


def _runtime_resource_check(
    expectations: RuntimeExpectations,
    targets: Sequence[tuple[str, list[Mapping[str, Any]]]],
) -> Check | None:
    """Compare actual container resources with the supplied expectation."""
    if not expectations.has_resource_expectation:
        return None
    check_id = "runtime.resources"
    if not targets:
        return Check(
            check_id,
            STATUS_UNAVAILABLE,
            "no owned container matched the requested service",
        )
    problems: list[str] = []
    described: list[str] = []
    for service, records in targets:
        memory, swap, cpus = _container_resources(records[0])
        described.append(f"{service} {memory} B swap {swap} B CPU {cpus:g}")
        if expectations.memory_bytes is not None and memory != expectations.memory_bytes:
            problems.append(
                f"{service} memory is {memory} B, expected {expectations.memory_bytes} B"
            )
        if (
            expectations.memory_swap_bytes is not None
            and swap != expectations.memory_swap_bytes
        ):
            problems.append(
                f"{service} memory+swap is {swap} B, expected "
                f"{expectations.memory_swap_bytes} B"
            )
        if expectations.cpus is not None and abs(cpus - expectations.cpus) > 1e-9:
            problems.append(
                f"{service} cpus is {cpus:g}, expected {expectations.cpus:g}"
            )
        if swap not in (0, -1) and swap < memory:
            problems.append(f"{service} memory+swap is below its memory limit")
    if problems:
        return Check(check_id, STATUS_FAIL, "; ".join(problems))
    return Check(check_id, STATUS_PASS, "; ".join(described))


def _runtime_env_check(
    expectations: RuntimeExpectations,
    targets: Sequence[tuple[str, list[Mapping[str, Any]]]],
) -> Check | None:
    """Compare the projected policy actually present in the containers."""
    if not expectations.environment:
        return None
    check_id = "runtime.policy"
    if not targets:
        return Check(
            check_id,
            STATUS_UNAVAILABLE,
            "no owned container matched the requested service",
        )
    problems: list[str] = []
    for service, records in targets:
        observed = _sanitize_environment(
            _environment_mapping((records[0].get("Config") or {}).get("Env"))
        )
        for key, expected in expectations.environment.items():
            actual = observed.get(key)
            if actual is None:
                problems.append(f"{service}: {key} is not set")
            elif actual != expected:
                problems.append(f"{service}: {key} is {actual!r}, expected {expected!r}")
    if problems:
        return Check(check_id, STATUS_FAIL, "; ".join(problems))
    return Check(
        check_id,
        STATUS_PASS,
        f"{len(expectations.environment)} policy key(s) match on "
        + ", ".join(service for service, _ in targets),
    )


def _postgres_record(
    index: Mapping[str, list[Mapping[str, Any]]]
) -> Mapping[str, Any] | None:
    """Return the inspected PostgreSQL container of the owned project."""
    for records in index.values():
        for record in records:
            image = str((record.get("Config") or {}).get("Image") or "").lower()
            if "postgres" in image:
                return record
    return None


def _show_postgres_setting(
    runner: ProcessRunner,
    identifier: str,
    *,
    user: str,
    database: str,
    name: str,
) -> tuple[int | None, str | None]:
    """Read one integer PostgreSQL setting through a read-only ``psql`` call."""
    code, stdout, _ = runner(
        [
            "docker",
            "exec",
            identifier,
            "psql",
            "-U",
            user,
            "-d",
            database,
            "-tAc",
            f"SHOW {name}",
        ]
    )
    if code != 0:
        return None, f"reading {name} exited {code}"
    try:
        return int(stdout.strip()), None
    except ValueError:
        return None, f"{name} did not parse as an integer"


def _runtime_postgres_check(
    runner: ProcessRunner,
    expectations: RuntimeExpectations,
    index: Mapping[str, list[Mapping[str, Any]]],
) -> Check | None:
    """Relate the running topology's full connection budget to the store.

    The store's ``max_connections`` and ``superuser_reserved_connections`` are
    read from the running container (an explicit ``-ReservedConnections`` still
    overrides the read), and the budget is the one in
    :class:`ConnectionBudget`: every app process and work horse counted at its
    full pool plus overflow, plus the starter and migration connections, plus
    the operator headroom. A topology over the store's application capacity is a
    finding, not a clamp.
    """
    if not expectations.has_capacity_expectation:
        return None
    check_id = "runtime.postgres_capacity"
    record = _postgres_record(index)
    if record is None:
        return Check(
            check_id,
            STATUS_UNAVAILABLE,
            "the owned project runs no PostgreSQL container, so capacity cannot be read",
        )
    identifier = str(record.get("Id") or "")
    if not identifier:
        return Check(check_id, STATUS_UNAVAILABLE, "the PostgreSQL container has no id")

    pool_size = expectations.pool_size
    max_overflow = expectations.max_overflow
    if pool_size is None or max_overflow is None:
        for service in (APP_SERVICE, WORKER_SERVICE):
            for candidate in index.get(service, []):
                service_policy = _sanitize_environment(
                    _environment_mapping((candidate.get("Config") or {}).get("Env"))
                )
                if pool_size is None and "DATABASE__POOL_SIZE" in service_policy:
                    pool_size = int(service_policy["DATABASE__POOL_SIZE"])
                if max_overflow is None and "DATABASE__MAX_OVERFLOW" in service_policy:
                    max_overflow = int(service_policy["DATABASE__MAX_OVERFLOW"])
        if pool_size is None or max_overflow is None:
            return Check(
                check_id,
                STATUS_UNAVAILABLE,
                "pool size or max overflow is unknown; supply -PoolSize and "
                "-MaxOverflow, or run a project that projects them",
            )

    max_connections, error = _show_postgres_setting(
        runner,
        identifier,
        user=expectations.postgres_user,
        database=expectations.postgres_database,
        name="max_connections",
    )
    if max_connections is None:
        return Check(check_id, STATUS_UNAVAILABLE, error or "max_connections is unknown")

    reserved_connections = expectations.reserved_connections
    if reserved_connections is None:
        reserved_connections, error = _show_postgres_setting(
            runner,
            identifier,
            user=expectations.postgres_user,
            database=expectations.postgres_database,
            name="superuser_reserved_connections",
        )
        if reserved_connections is None:
            return Check(
                check_id,
                STATUS_UNAVAILABLE,
                error
                or "superuser_reserved_connections is unknown; supply "
                "-ReservedConnections",
            )

    assert expectations.app_replicas is not None
    assert expectations.worker_replicas is not None
    budget = ConnectionBudget(
        app_replicas=expectations.app_replicas,
        worker_replicas=expectations.worker_replicas,
        worker_horses_per_replica=expectations.worker_horses_per_replica,
        pool_size=pool_size,
        max_overflow=max_overflow,
        max_connections=max_connections,
        reserved_connections=reserved_connections,
        operator_headroom=expectations.operator_headroom,
    )
    return Check(
        check_id,
        STATUS_PASS if budget.fits else STATUS_FAIL,
        budget.describe(),
    )


def _runtime_checks(
    options: argparse.Namespace, *, runner: ProcessRunner
) -> tuple[list[Check], list[str], dict[str, Any]]:
    """Inspect one owned disposable project and compare it with expectations."""
    guard = _host_runtime_guard()
    if guard is not None:
        return [guard], [_REDACTION_NOTE], {"project": options.project}

    expectations: RuntimeExpectations = options.runtime
    daemon = _docker_daemon_check(runner)
    if daemon.status != STATUS_PASS:
        return [daemon], [_REDACTION_NOTE], {"project": expectations.project}

    identifiers, error = _project_container_ids(runner, expectations.project)
    if error is not None:
        return (
            [daemon, Check("runtime.project", STATUS_UNAVAILABLE, error)],
            [_REDACTION_NOTE],
            {"project": expectations.project},
        )
    if not identifiers:
        return (
            [
                daemon,
                Check(
                    "runtime.project",
                    STATUS_UNAVAILABLE,
                    f"the owned project {expectations.project!r} has no containers; "
                    "a skipped runtime lane is never a pass",
                ),
            ],
            [_REDACTION_NOTE],
            {"project": expectations.project},
        )

    records, inspect_error = _inspect_containers(runner, identifiers)
    if inspect_error is not None or records is None:
        return (
            [
                daemon,
                Check(
                    "runtime.project",
                    STATUS_UNAVAILABLE,
                    inspect_error or "docker inspect returned no records",
                ),
            ],
            [_REDACTION_NOTE],
            {"project": expectations.project},
        )

    index = _service_index(records)
    targets = _target_containers(expectations, index)
    checks: list[Check] = [
        daemon,
        Check(
            "runtime.project",
            STATUS_PASS,
            f"owned project {expectations.project!r} runs "
            f"{len(records)} container(s) across {len(index)} service(s)",
        ),
    ]
    if expectations.service is not None and not targets:
        checks.append(
            Check(
                "runtime.service",
                STATUS_UNAVAILABLE,
                f"the owned project has no service {expectations.service!r}",
            )
        )
    for candidate in (
        _runtime_resource_check(expectations, targets),
        _runtime_env_check(expectations, targets),
        _runtime_postgres_check(runner, expectations, index),
    ):
        if candidate is not None:
            checks.append(candidate)

    evidence: dict[str, Any] = {
        "project": expectations.project,
        "containers": {
            service: {
                "state": str((records_[0].get("State") or {}).get("Status") or "unknown"),
                "image": str((records_[0].get("Config") or {}).get("Image") or "unknown"),
                "memory_bytes": _container_resources(records_[0])[0],
                "memory_swap_bytes": _container_resources(records_[0])[1],
                "cpus": _container_resources(records_[0])[2],
            }
            for service, records_ in sorted(index.items())
        },
    }
    policy = {
        service: _sanitize_environment(
            _environment_mapping((records_[0].get("Config") or {}).get("Env"))
        )
        for service, records_ in sorted(index.items())
    }
    evidence["policy"] = policy
    observations = [
        _REDACTION_NOTE,
        "Only the named owned project was inspected; the shared mkobi and "
        "mkobi-test projects were not addressed.",
    ]
    if not expectations.has_capacity_expectation:
        observations.append(
            "PostgreSQL connection capacity was not checked: replica and pool "
            "inputs were not supplied, so no connection claim is made."
        )
    observations.append(
        "No capacity is inferred from a RAM ratio; resource limits are compared as "
        "declared numbers."
    )
    return checks, observations, evidence


# ---------------------------------------------------------------------------
# Argument parsing
# ---------------------------------------------------------------------------


def _build_parser() -> _UsageParser:
    """Return the CLI parser, accepting both PowerShell and POSIX spellings."""
    parser = _UsageParser(
        prog="verify_deployment_config.py",
        description=(
            "Read-only verification of deployment configuration "
            "(local, rendered, guarded, runtime)."
        ),
        allow_abbrev=False,
    )
    parser.add_argument("mode", choices=MODES, help="Verification layer to inspect.")
    parser.add_argument(
        "-Tier",
        "--tier",
        dest="guarded_tier",
        choices=GUARDED_TIERS,
        default=None,
        help="Restrict guarded mode to one tier.",
    )
    parser.add_argument(
        "-Case",
        "--case",
        dest="guarded_case",
        choices=_GUARDED_CASE_IDS,
        default=None,
        metavar="CASE",
        help="Run one guarded case from the matrix.",
    )
    parser.add_argument(
        "-Require",
        "--require",
        dest="guarded_require",
        choices=GUARDED_OUTCOMES,
        default=None,
        help=(
            "Diagnostic override: require the selected guarded case(s) to be "
            "accepted or refused regardless of their declared expectation."
        ),
    )
    parser.add_argument(
        "-Output",
        "--output",
        dest="output",
        default=None,
        help="Write the sanitized JSON report to this path as well as stdout.",
    )
    parser.add_argument(
        "-Project",
        "--project",
        dest="project",
        default=None,
        help="Owned disposable Compose project name (runtime mode; required).",
    )
    parser.add_argument(
        "-Service",
        "--service",
        dest="service",
        default=None,
        help="Restrict runtime expectations to one Compose service.",
    )
    parser.add_argument(
        "-ExpectedMemoryBytes",
        "--expected-memory-bytes",
        dest="expected_memory_bytes",
        type=int,
        default=None,
    )
    parser.add_argument(
        "-ExpectedMemorySwapBytes",
        "--expected-memory-swap-bytes",
        dest="expected_memory_swap_bytes",
        type=int,
        default=None,
    )
    parser.add_argument(
        "-ExpectedCpus", "--expected-cpus", dest="expected_cpus", type=float, default=None
    )
    parser.add_argument(
        "-ExpectedEnv",
        "--expected-env",
        dest="expected_env",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help="Repeatable policy expectation, e.g. MANAGED_BATCH__MAX_MEMBERS=64.",
    )
    parser.add_argument(
        "-AppReplicas", "--app-replicas", dest="app_replicas", type=int, default=None
    )
    parser.add_argument(
        "-WorkerReplicas",
        "--worker-replicas",
        dest="worker_replicas",
        type=int,
        default=None,
    )
    parser.add_argument(
        "-WorkerHorses",
        "--worker-horses",
        dest="worker_horses",
        type=int,
        default=None,
        help=(
            "RQ work horses per worker replica. Unset reads the construction "
            f"contract ({WORKER_HORSES_PER_REPLICA}); never inferred from CPU."
        ),
    )
    parser.add_argument(
        "-PoolSize", "--pool-size", dest="pool_size", type=int, default=None
    )
    parser.add_argument(
        "-MaxOverflow", "--max-overflow", dest="max_overflow", type=int, default=None
    )
    parser.add_argument(
        "-ReservedConnections",
        "--reserved-connections",
        dest="reserved_connections",
        type=int,
        default=None,
        help=(
            "Override the store's superuser_reserved_connections; unset reads it "
            "from the running PostgreSQL."
        ),
    )
    parser.add_argument(
        "-OperatorHeadroom",
        "--operator-headroom",
        dest="operator_headroom",
        type=int,
        default=None,
        help=(
            "Connections kept free for operator and recovery sessions "
            f"(default {DEFAULT_OPERATOR_HEADROOM})."
        ),
    )
    parser.add_argument(
        "-PostgresUser", "--postgres-user", dest="postgres_user", default="postgres"
    )
    parser.add_argument(
        "-PostgresDatabase",
        "--postgres-database",
        dest="postgres_database",
        default="postgres",
    )
    return parser


def _parse_expected_environment(entries: Sequence[str]) -> dict[str, str]:
    """Parse and validate the repeatable policy expectations."""
    expectations: dict[str, str] = {}
    for entry in entries:
        key, separator, value = entry.partition("=")
        key = key.strip().upper()
        if not separator or not key:
            raise UsageError(f"-ExpectedEnv expects KEY=VALUE, received {entry!r}")
        if not _is_policy_key(key):
            raise UsageError(
                f"{key} is not a reportable policy key; only MANAGED_BATCH__*, "
                "DATA__* and the six DATABASE__ connection controls are compared"
            )
        if _is_secret_name(key):
            raise UsageError(f"{key} is a secret name and is never compared")
        if key in expectations:
            raise UsageError(f"{key} was supplied more than once")
        expectations[key] = value.strip()
    return expectations


def _validate_guarded_selection(options: argparse.Namespace) -> None:
    """Refuse a guarded selection that names no case or crosses tiers."""
    if _selected_guarded_cases(options):
        return
    if options.guarded_case is not None and options.guarded_tier is not None:
        case_tier = {case.id: case.tier for case in _GUARDED_CASES}.get(
            options.guarded_case
        )
        raise UsageError(
            f"-Case {options.guarded_case!r} belongs to the {case_tier!r} tier, "
            f"not {options.guarded_tier!r}"
        )
    raise UsageError("no guarded case matches the requested selection")


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    """Parse ``argv`` and validate mode-specific requirements."""
    options = _build_parser().parse_args(argv)
    runtime_only = {
        "project": options.project,
        "service": options.service,
        "expected_memory_bytes": options.expected_memory_bytes,
        "expected_memory_swap_bytes": options.expected_memory_swap_bytes,
        "expected_cpus": options.expected_cpus,
        "app_replicas": options.app_replicas,
        "worker_replicas": options.worker_replicas,
        "worker_horses": options.worker_horses,
        "pool_size": options.pool_size,
        "max_overflow": options.max_overflow,
        "reserved_connections": options.reserved_connections,
        "operator_headroom": options.operator_headroom,
    }
    guarded_flags = [
        flag
        for flag, value in (
            ("-Tier", options.guarded_tier),
            ("-Case", options.guarded_case),
            ("-Require", options.guarded_require),
        )
        if value is not None
    ]
    if options.mode != MODE_GUARDED:
        if guarded_flags:
            raise UsageError(
                f"{options.mode} mode does not resolve guarded tiers; remove "
                + ", ".join(guarded_flags)
            )
    else:
        _validate_guarded_selection(options)

    if options.mode != MODE_RUNTIME:
        supplied = sorted(name for name, value in runtime_only.items() if value is not None)
        if options.expected_env or supplied:
            raise UsageError(
                f"{options.mode} mode does not inspect a deployment; remove "
                + ", ".join(supplied + (["-ExpectedEnv"] if options.expected_env else []))
            )
        options.runtime = None
        return options

    project = (options.project or "").strip()
    if not project:
        raise UsageError("runtime mode requires -Project with an owned disposable name")
    if project.lower() in RESERVED_PROJECTS:
        raise UsageError(
            f"refusing to inspect the shared project {project!r}: runtime mode only "
            "touches an owned disposable project (never mkobi/mkobi-test)"
        )
    if options.reserved_connections is not None and options.reserved_connections < 0:
        raise UsageError("-ReservedConnections cannot be negative")
    if options.operator_headroom is not None and options.operator_headroom < 0:
        raise UsageError("-OperatorHeadroom cannot be negative")
    if options.worker_horses is not None and options.worker_horses < 1:
        raise UsageError("-WorkerHorses must be at least 1")
    environment = _parse_expected_environment(options.expected_env)
    runtime = RuntimeExpectations(
        project=project,
        service=options.service,
        memory_bytes=options.expected_memory_bytes,
        memory_swap_bytes=options.expected_memory_swap_bytes,
        cpus=options.expected_cpus,
        environment=environment,
        app_replicas=options.app_replicas,
        worker_replicas=options.worker_replicas,
        worker_horses_per_replica=(
            options.worker_horses
            if options.worker_horses is not None
            else WORKER_HORSES_PER_REPLICA
        ),
        pool_size=options.pool_size,
        max_overflow=options.max_overflow,
        reserved_connections=options.reserved_connections,
        operator_headroom=(
            options.operator_headroom
            if options.operator_headroom is not None
            else DEFAULT_OPERATOR_HEADROOM
        ),
        postgres_user=options.postgres_user,
        postgres_database=options.postgres_database,
    )
    if (runtime.app_replicas is None) != (runtime.worker_replicas is None):
        raise UsageError(
            "-AppReplicas and -WorkerReplicas must be supplied together; a partial "
            "replica input is not a known process count"
        )
    if not (
        runtime.has_resource_expectation
        or runtime.environment
        or runtime.has_capacity_expectation
    ):
        raise UsageError(
            "runtime mode needs at least one expectation: resource bytes/CPU, "
            "-ExpectedEnv, or -AppReplicas/-WorkerReplicas"
        )
    options.runtime = runtime
    return options


# ---------------------------------------------------------------------------
# Report assembly and output
# ---------------------------------------------------------------------------


def _verdict(checks: Sequence[Check]) -> tuple[str, int]:
    """Return ``(verdict, exit_code)`` with precedence ``2 -> 1 -> 0``."""
    if any(check.status == STATUS_UNAVAILABLE for check in checks):
        return "unavailable", EXIT_UNAVAILABLE
    if any(check.status == STATUS_FAIL for check in checks):
        return "findings", EXIT_FINDINGS
    if not checks:
        return "unavailable", EXIT_UNAVAILABLE
    return "clean", EXIT_CLEAN


def _scope_note(mode: str) -> str:
    """Return the honest scope statement for one mode."""
    if mode == MODE_RENDERED:
        return _RENDER_SCOPE_NOTE
    if mode == MODE_GUARDED:
        return (
            "Constructs the real Settings projection and exercises the application "
            "factory for the production and staging tiers, each case in its own "
            "clean subprocess with synthetic inputs. No deployment was inspected."
        )
    if mode == MODE_RUNTIME:
        return (
            "The named owned project's actual containers were inspected read-only; "
            "nothing was started, stopped or changed."
        )
    return (
        "Validates the selected local inputs and the source-level schema targets; "
        "no deployment was inspected."
    )


def _build_report(
    options: argparse.Namespace,
    *,
    checks: Sequence[Check],
    observations: Sequence[str],
    evidence: Mapping[str, Any],
    repo_root: Path,
    now: datetime,
    revision: str,
) -> dict[str, Any]:
    """Build the sanitized report document shared by every exit path."""
    verdict, exit_code = _verdict(checks)
    return {
        "schema_version": 1,
        "mode": options.mode,
        "verdict": verdict,
        "exit_code": exit_code,
        "generated_at": _utc_stamp(now),
        "git_revision": revision,
        "scope": _scope_note(options.mode),
        "redaction": (
            _GUARDED_REDACTION_NOTE
            if options.mode == MODE_GUARDED
            else _REDACTION_NOTE
        ),
        "checks": [
            {"id": check.id, "status": check.status, "detail": check.detail}
            for check in checks
        ],
        "observations": list(observations),
        "evidence": dict(evidence),
    }


def _run(
    options: argparse.Namespace, *, runner: ProcessRunner, repo_root: Path
) -> dict[str, Any]:
    """Execute one mode and return its report."""
    if options.mode == MODE_LOCAL:
        checks, observations, evidence = _local_checks(repo_root)
    elif options.mode == MODE_RENDERED:
        checks, observations, evidence = _rendered_checks(repo_root, runner=runner)
    elif options.mode == MODE_GUARDED:
        checks, observations, evidence = _guarded_checks(options, runner=runner)
    else:
        checks, observations, evidence = _runtime_checks(options, runner=runner)

    return _build_report(
        options,
        checks=checks,
        observations=observations,
        evidence=evidence,
        repo_root=repo_root,
        now=datetime.now(UTC),
        revision=_git_revision(runner, repo_root),
    )


def _emit(report: Mapping[str, Any], output: str | None) -> None:
    """Print the sanitized report and optionally write it to a file."""
    text = json.dumps(report, indent=2, ensure_ascii=False) + "\n"
    if output:
        destination = Path(output).expanduser()
        if not destination.parent.is_dir():
            raise UsageError(f"the report directory {destination.parent} does not exist")
        destination.write_text(text, encoding="utf-8", newline="\n")
    sys.stdout.write(text)


def main(
    argv: Sequence[str] | None = None,
    *,
    process_runner: ProcessRunner | None = None,
    repo_root: Path | None = None,
) -> int:
    """Run the verification CLI and return its process exit code."""
    try:
        options = _parse_args(argv)
        repository = Path(repo_root) if repo_root is not None else _repo_root()
        report = _run(
            options,
            runner=process_runner or _default_process_runner,
            repo_root=repository,
        )
        _emit(report, options.output)
        return int(report["exit_code"])
    except UsageError as exc:
        logger.error("usage error: %s", exc)
        return EXIT_USAGE
    except Exception:  # noqa: BLE001 - the CLI must never crash into "clean"
        logger.exception("verification failed unexpectedly")
        return EXIT_UNAVAILABLE


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(levelname)s %(message)s",
        stream=sys.stderr,
    )
    raise SystemExit(main())
