"""Injectable live scenario CLI for the approved first-stage qualification cells.

Task 510 owns the five approved cells only: ``baseline_1x``, ``read_3x``,
``fresh``, ``append`` and ``concurrent_load``. The scenario is invoked by the
canonical runner (``--cell <name>``) with a disposable origin checkout, a
run-scoped Compose project/env/secret namespace and synthetic credentials. It:

* validates the runner context, the pinned manifest and the durable reference
  (structural input problems produce a well-formed ``blocked`` cell result);
* enforces the runner-supplied disk allowance on the scratch and Docker
  data-root filesystems and on owned scratch bytes;
* starts only ``db redis migrate app rq-worker`` from the production Compose
  file plus the qualification override and a scratch-only port override that
  publishes ``app`` on an ephemeral loopback port (never ``nginx`` or
  ``queue-metrics``);
* checks production parity (digests, cgroup CPU/memory limits, PostgreSQL 18,
  stock ``bidb`` / RQ ``default`` names inside the isolated project);
* logs in with the synthetic admin credentials read from the runner env file
  (never logged, stored or emitted), applies the Theiss package, publishes the
  deterministic fixture members over the live Managed batch routes (consumed by
  the real ``rq-worker``), and verifies every response against the independent
  exact oracles;
* measures 3 warmups + 30 samples per read shape, one bounded 4-client
  concurrency scenario, host duty-cycle and A/A noise evidence, PostgreSQL
  counter deltas and typed unavailable values (never invented SQL statement
  counts);
* tears down its owned stack, proves absence by project labels, removes owned
  scratch, and writes one sanitized ``mkobi.qualification-cell/v1`` result
  atomically. It exits 0 for every well-formed passed/failed/blocked result and
  nonzero only when the result cannot be written.

No capacity claim is made. 10x/30 s, cardinality/period growth, confirmation
overlap, repeated APPEND, soak and export/render/Apply remain unmeasured.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import UUID

try:  # PyYAML is a project dependency; keep the import failure structural.
    import yaml
except ImportError:  # pragma: no cover - guarded by pyproject dependency
    yaml = None  # type: ignore[assignment]

# Resolve the repository/origin root so ``tests.dashboard_packages`` imports work
# both as a pytest module and as a script run with cwd=origin.
_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from tests.dashboard_packages import (  # noqa: E402
    qualification_first_stage_fixture as qf,
)
from tests.dashboard_packages.theiss_v2_managed_batch_rehearsal import (  # noqa: E402
    API_PREFIX,
    QUERY_PATH,
    BatchApi,
    RehearsalRefused,
)

# --- Approved scope and production parity pins ------------------------------

CELL_KINDS: dict[str, str] = {
    "baseline_1x": "read",
    "read_3x": "read",
    "fresh": "publication",
    "append": "publication",
    "concurrent_load": "concurrency",
}
CONTEXT_SCHEMA_VERSION = "mkobi.qualification-cell-context/v1"
MANIFEST_SCHEMA_VERSION = "mkobi.qualification-manifest/v1"
REFERENCE_SCHEMA_VERSION = "mkobi.qualification-reference/v1"
REFERENCE_PATH = (
    "tests/dashboard_packages/fixtures/qualification-first-stage.reference.json"
)

PRODUCTION_DB_IMAGE = (
    "postgres:18-bookworm@sha256:"
    "3725f4e2499eef5134592b3b4ab79a543ed7f8e533b05b5b637af926630f6650"
)
PRODUCTION_REDIS_IMAGE = (
    "redis:7.4-alpine@sha256:"
    "858f009f9709ce576febc734aa78b8f6d624b82571f9ddb6bda4377c833b3499"
)
PRODUCTION_LIMITS: dict[str, dict[str, Any]] = {
    "db": {"cpus": 1.0, "memory_bytes": 1_073_741_824},
    "app": {"cpus": 1.0, "memory_bytes": 1_073_741_824},
    "rq-worker": {"cpus": 0.5, "memory_bytes": 536_870_912},
    "redis": {"cpus": 0.5, "memory_bytes": 268_435_456},
}
EXPECTED_CAPABILITIES: dict[str, Any] = {
    "max_members": 64,
    "max_member_compressed_bytes": 104_857_600,
    "max_total_compressed_bytes": 536_870_912,
    "admission_timeout_seconds": 120,
    "accepted_extensions": ["csv", "csv.gz"],
}
STARTED_SERVICES: tuple[str, ...] = ("db", "redis", "migrate", "app", "rq-worker")
PERSISTENT_SERVICES: tuple[str, ...] = ("db", "redis", "app", "rq-worker")
STOCK_DATABASE_NAME = "bidb"
STOCK_QUEUE_NAME = "default"
SCRATCH_OVERRIDE_NAME = "docker-compose.qualification-port.yml"

BUILD_TIMEOUT_SECONDS = 1200.0
PULL_TIMEOUT_SECONDS = 300.0
UP_TIMEOUT_SECONDS = 420.0
MIGRATE_TIMEOUT_SECONDS = 300.0
DOWN_TIMEOUT_SECONDS = 180.0
POLL_INTERVAL_SECONDS = 0.5
POLL_TIMEOUT_SECONDS = 300.0
HEALTH_TIMEOUT_SECONDS = 90.0
CONCURRENCY_GRACE_SECONDS = 2.0
HOST_DUTY_INTERVAL_SECONDS = 0.25
DUTY_PROBE_WINDOWS = 2
RESOURCE_SAMPLE_INTERVAL_SECONDS = 5.0
RESOURCE_MAX_SAMPLES_PER_PHASE = 12

MAX_STRUCTURED_READ_BYTES = 1024 * 1024
MAX_MANIFEST_BYTES = 512 * 1024

# Bounded sanitized diagnostics captured only when stack:up_app fails
# (PERF-R20, Tech Lead design decision under the Product Owner
# regression-detection requirement, 2026-12-22). Failure-only: no diagnostic
# command runs on the success path.
STACK_UP_FAILURE_BASE_DETAIL = "app/rq-worker failed to become healthy"
STACK_UP_DIAGNOSTIC_TIMEOUT_SECONDS = 15.0
STACK_UP_DIAGNOSTIC_LOG_TAIL_LINES = 40
STACK_UP_DIAGNOSTIC_LOG_MAX_LINES = 6
STACK_UP_DIAGNOSTIC_LOG_MAX_CHARS = 240
STACK_UP_DIAGNOSTIC_PS_MAX_ENTRIES = 6
STACK_UP_DIAGNOSTIC_PS_MAX_CHARS = 160
STACK_UP_DIAGNOSTIC_DETAIL_MAX_CHARS = 960
STACK_UP_DIAGNOSTIC_SERVICES: tuple[str, ...] = ("app", "rq-worker")
_STACK_DIAGNOSTIC_REDACTED = "[redacted]"
_STACK_DIAGNOSTIC_PATH = "<path>"
_STACK_DIAGNOSTIC_SECRET_ASSIGNMENT_RE = re.compile(
    r"""(?ix)
    ["']?[\w.-]*(?:password|passwd|secret|token|api[_-]?key|authorization|credential)[\w.-]*["']?
    \s*[:=]\s*
    (?:"[^"]*"|'[^']*'|\S+)
    """
)
_STACK_DIAGNOSTIC_BEARER_RE = re.compile(r"(?i)\bbearer\s+\S+")
_STACK_DIAGNOSTIC_TOKEN_RE = re.compile(
    r"(?i)\b(?:gh[pousr]_[A-Za-z0-9]{16,}|github_pat_[A-Za-z0-9_]{16,}|"
    r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}|"
    r"sk-[A-Za-z0-9_-]{16,})\b"
)
_STACK_DIAGNOSTIC_WINDOWS_PATH_RE = re.compile(r"(?i)(?<![\w])[a-z]:[\\/][^\s'\"<>|]*")
_STACK_DIAGNOSTIC_POSIX_PATH_RE = re.compile(r"(?<![\w.])/(?:[^\s'\"`<>|,;)\]}]+)")


class ScenarioFailure(RuntimeError):
    """A sanitized runtime failure; the message is static and safe to record."""

    def __init__(self, code: str, detail: str = "") -> None:
        self.code = code
        self.detail = detail or code
        super().__init__(self.code)


class StructuralBlock(ScenarioFailure):
    """A missing or mismatched structural input produces a blocked cell."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(code, detail)
        self.blocker_owner = "510"


# --- Injectable seams -------------------------------------------------------

ProcessRunner = Callable[
    [Sequence[str], Path | None, Mapping[str, str] | None, float | None],
    tuple[int, str, str],
]


def _default_process_runner(
    argv: Sequence[str],
    cwd: Path | None,
    env: Mapping[str, str] | None,
    timeout: float | None,
) -> tuple[int, str, str]:
    completed = subprocess.run(
        list(argv),
        cwd=str(cwd) if cwd is not None else None,
        env=dict(env) if env is not None else None,
        capture_output=True,
        timeout=timeout,
        check=False,
    )
    stdout = (completed.stdout or b"").decode("utf-8", errors="replace")
    stderr = (completed.stderr or b"").decode("utf-8", errors="replace")
    return completed.returncode, stdout, stderr


def _default_http_client(base_url: str) -> Any:
    import httpx

    return httpx.AsyncClient(
        base_url=base_url,
        timeout=30.0,
        trust_env=False,
        follow_redirects=False,
    )


async def _default_background_call(
    func: Callable[..., Any], /, *args: Any, **kwargs: Any
) -> Any:
    """Run a blocking process probe off the event loop thread."""
    return await asyncio.to_thread(func, *args, **kwargs)


@dataclass
class ScenarioDeps:
    """Deterministic seams; production defaults call real processes and probes."""

    process_runner: ProcessRunner = field(
        default_factory=lambda: _default_process_runner
    )
    disk_usage: Callable[[Path], Any] = field(default_factory=lambda: shutil.disk_usage)
    http_client_factory: Callable[[str], Any] = field(
        default_factory=lambda: _default_http_client
    )
    monotonic: Callable[[], float] = field(default_factory=lambda: time.monotonic)
    perf_counter: Callable[[], float] = field(default_factory=lambda: time.perf_counter)
    sleep: Callable[[float], None] = field(default_factory=lambda: time.sleep)
    proc_stat_reader: Callable[[], tuple[int, int, int] | None] = field(
        default_factory=lambda: _read_proc_stat_cpu
    )
    async_sleep: Callable[[float], Awaitable[None]] = field(
        default_factory=lambda: asyncio.sleep
    )
    background_call: Callable[..., Awaitable[Any]] = field(
        default_factory=lambda: _default_background_call
    )
    resource_sample_interval: float = RESOURCE_SAMPLE_INTERVAL_SECONDS
    env: Mapping[str, str] = field(default_factory=lambda: os.environ)


@dataclass(frozen=True)
class CommandOutcome:
    returncode: int | None
    stdout: str = ""
    stderr: str = ""
    unavailable: str | None = None

    @property
    def ok(self) -> bool:
        return self.unavailable is None and self.returncode == 0


def run_command(
    deps: ScenarioDeps,
    argv: Sequence[str],
    *,
    cwd: Path | None = None,
    env: Mapping[str, str] | None = None,
    timeout: float = 60.0,
) -> CommandOutcome:
    try:
        returncode, stdout, stderr = deps.process_runner(list(argv), cwd, env, timeout)
    except subprocess.TimeoutExpired:
        return CommandOutcome(None, unavailable="timeout")
    except FileNotFoundError:
        return CommandOutcome(None, unavailable="FileNotFoundError")
    except OSError as error:
        return CommandOutcome(None, unavailable=type(error).__name__)
    return CommandOutcome(returncode=returncode, stdout=stdout, stderr=stderr)


# --- Static helpers ---------------------------------------------------------


def _read_proc_stat_cpu(path: Path = Path("/proc/stat")) -> tuple[int, int, int] | None:
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.startswith("cpu "):
                continue
            values: list[int] = []
            for part in line.split()[1:9]:
                if not part.isdigit():
                    return None
                values.append(int(part))
            while len(values) < 8:
                values.append(0)
            user, nice, system, idle, iowait, irq, softirq, steal = values[:8]
            total = user + nice + system + idle + iowait + irq + softirq + steal
            return total, idle + iowait, steal
    except OSError:
        return None
    return None


def load_env_file(path: Path) -> dict[str, str]:
    """Parse a runner-written KEY=VALUE env file without logging values."""
    values: dict[str, str] = {}
    raw = path.read_text(encoding="utf-8")
    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        values[key.strip()] = value.strip()
    return values


def directory_bytes(paths: Sequence[Path]) -> tuple[int | None, str | None]:
    total = 0
    try:
        for root in paths:
            if not root.exists():
                continue
            if root.is_file():
                total += root.stat().st_size
                continue
            stack = [root]
            while stack:
                current = stack.pop()
                for entry in os.scandir(current):
                    stat = entry.stat(follow_symlinks=False)
                    if entry.is_dir(follow_symlinks=False):
                        stack.append(Path(entry.path))
                    elif entry.is_file(follow_symlinks=False):
                        total += stat.st_size
    except OSError:
        return None, "owned_scratch_metadata_unavailable"
    return total, None


def _parse_port_output(stdout: str) -> str:
    lines = [line.strip() for line in stdout.splitlines() if line.strip()]
    if not lines:
        raise ScenarioFailure("app_port_unavailable", "compose port returned no line")
    endpoint = lines[0]
    match = re.fullmatch(r"(?:127\.0\.0\.1|localhost|\[::1\]):([0-9]{1,5})", endpoint)
    if not match:
        raise ScenarioFailure(
            "app_port_unavailable", "compose port is not an ephemeral loopback port"
        )
    port = int(match.group(1))
    if not (1 <= port <= 65535):
        raise ScenarioFailure("app_port_unavailable", "compose port out of range")
    return str(port)


def _parse_memory_mib(raw: str) -> float | None:
    usage = raw.strip().split("/", 1)[0].strip()
    for suffix, factor in (
        ("GiB", 1024.0),
        ("MiB", 1.0),
        ("KiB", 1.0 / 1024.0),
        ("B", 1.0 / (1024.0 * 1024.0)),
    ):
        if usage.endswith(suffix):
            text = usage[: -len(suffix)].strip()
            try:
                number = float(text)
            except (ValueError, OverflowError):
                return None
            if not math.isfinite(number) or number < 0:
                return None
            return number * factor
    return None


def _parse_cpu_percent(raw: str) -> float | None:
    text = raw.strip().rstrip("%")
    try:
        value = float(text)
    except (ValueError, OverflowError):
        return None
    if not math.isfinite(value) or value < 0:
        return None
    return value


def _parse_inspect_limits(stdout: str) -> dict[str, Any] | None:
    try:
        payload = json.loads(stdout.strip())
    except (ValueError, TypeError):
        return None
    if not isinstance(payload, dict):
        return None
    try:
        nano_cpus = int(payload.get("nano_cpus") or 0)
        cpu_quota = int(payload.get("cpu_quota") or 0)
        cpu_period = int(payload.get("cpu_period") or 0)
        memory = int(payload.get("memory") or 0)
    except (TypeError, ValueError):
        return None
    if nano_cpus < 0 or memory < 0:
        return None
    if nano_cpus > 0:
        cpus = nano_cpus / 1_000_000_000
    elif cpu_quota > 0 and cpu_period > 0:
        cpus = cpu_quota / cpu_period
    else:
        cpus = 0.0
    if not math.isfinite(cpus) or cpus < 0:
        return None
    return {
        "image": str(payload.get("image") or ""),
        "cpus": round(cpus, 6),
        "memory_bytes": memory,
        "status": str(payload.get("status") or ""),
        "health": str(payload.get("health") or ""),
    }


def _parse_int_line(stdout: str) -> int | None:
    lines = [line.strip() for line in stdout.splitlines() if line.strip()]
    if not lines:
        return None
    text = lines[0]
    if not text.isdigit() or len(text) > 20:
        return None
    return int(text)


def _sanitize_stack_diagnostic_text(
    value: Any,
    *,
    secrets: Sequence[str] = (),
    max_lines: int,
    max_chars: int,
) -> str:
    """Return bounded, sanitized diagnostic text (no secrets, paths or tokens)."""
    if not isinstance(value, str):
        return ""
    text = value.replace("\r\n", "\n").replace("\r", "\n")
    for secret in sorted(
        (item for item in secrets if isinstance(item, str) and item),
        key=len,
        reverse=True,
    ):
        text = text.replace(secret, _STACK_DIAGNOSTIC_REDACTED)
    text = _STACK_DIAGNOSTIC_BEARER_RE.sub(_STACK_DIAGNOSTIC_REDACTED, text)
    text = _STACK_DIAGNOSTIC_SECRET_ASSIGNMENT_RE.sub(_STACK_DIAGNOSTIC_REDACTED, text)
    text = _STACK_DIAGNOSTIC_TOKEN_RE.sub(_STACK_DIAGNOSTIC_REDACTED, text)
    text = _STACK_DIAGNOSTIC_WINDOWS_PATH_RE.sub(_STACK_DIAGNOSTIC_PATH, text)
    text = _STACK_DIAGNOSTIC_POSIX_PATH_RE.sub(_STACK_DIAGNOSTIC_PATH, text)
    text = "".join(ch if ch.isprintable() or ch in "\n\t" else " " for ch in text)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    lines = [line for line in lines if line]
    if max_lines > 0:
        lines = lines[-max_lines:]
    else:
        lines = []
    joined = " / ".join(lines)
    if len(joined) > max_chars:
        joined = joined[: max(0, max_chars - 3)].rstrip() + "..."
    return joined


def _compose_ps_summary(stdout: str, *, secrets: Sequence[str]) -> str:
    """Return a bounded service/state/health/exit summary from compose ps JSON."""
    text = (stdout or "").strip()
    if not text:
        return "unavailable"
    entries: list[Any] = []
    try:
        loaded = json.loads(text)
    except ValueError:
        loaded = None
    if isinstance(loaded, list):
        entries = loaded
    elif isinstance(loaded, dict):
        entries = [loaded]
    else:
        for line in text.splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            try:
                parsed = json.loads(stripped)
            except ValueError:
                continue
            if isinstance(parsed, dict):
                entries.append(parsed)
    parts: list[str] = []
    for entry in entries[:STACK_UP_DIAGNOSTIC_PS_MAX_ENTRIES]:
        if not isinstance(entry, Mapping):
            continue
        service = entry.get("Service") or entry.get("Name") or "unknown"
        state = entry.get("State") or entry.get("Status") or "unknown"
        health = entry.get("Health")
        exit_code = entry.get("ExitCode")
        part = f"{service}={state}"
        if isinstance(health, str) and health:
            part += f"/{health}"
        if isinstance(exit_code, int) and not isinstance(exit_code, bool):
            part += f"/exit={exit_code}"
        parts.append(part)
    if not parts:
        return (
            _sanitize_stack_diagnostic_text(
                text,
                secrets=secrets,
                max_lines=2,
                max_chars=STACK_UP_DIAGNOSTIC_PS_MAX_CHARS,
            )
            or "unavailable"
        )
    return (
        _sanitize_stack_diagnostic_text(
            ", ".join(parts),
            secrets=secrets,
            max_lines=2,
            max_chars=STACK_UP_DIAGNOSTIC_PS_MAX_CHARS,
        )
        or "unavailable"
    )


def _stack_service_log_excerpt(
    deps: ScenarioDeps,
    compose_base: Sequence[str],
    service: str,
    *,
    secrets: Sequence[str],
) -> str:
    """Return one bounded, sanitized compose logs excerpt for one service."""
    outcome = run_command(
        deps,
        [
            *compose_base,
            "logs",
            "--no-color",
            "--tail",
            str(STACK_UP_DIAGNOSTIC_LOG_TAIL_LINES),
            service,
        ],
        timeout=STACK_UP_DIAGNOSTIC_TIMEOUT_SECONDS,
    )
    if not outcome.ok:
        return f"unavailable:{outcome.unavailable or outcome.returncode}"
    combined = outcome.stdout
    if outcome.stderr:
        combined = f"{combined}\n{outcome.stderr}" if combined else outcome.stderr
    excerpt = _sanitize_stack_diagnostic_text(
        combined,
        secrets=secrets,
        max_lines=STACK_UP_DIAGNOSTIC_LOG_MAX_LINES,
        max_chars=STACK_UP_DIAGNOSTIC_LOG_MAX_CHARS,
    )
    return excerpt or "empty"


def _stack_up_failure_detail(
    deps: ScenarioDeps,
    compose_base: Sequence[str],
    *,
    base_detail: str,
    secrets: Sequence[str],
) -> str:
    """Capture bounded sanitized stack diagnostics for a stack:up_app failure.

    Diagnostics are failure-only, bounded (three short-timeout commands, line
    and character caps, front-loaded summary) and sanitized. Any diagnostic
    command failure is swallowed so the original stack:up_app failure is never
    masked.
    """
    try:
        ps_outcome = run_command(
            deps,
            [*compose_base, "ps", "--all", "--format", "json"],
            timeout=STACK_UP_DIAGNOSTIC_TIMEOUT_SECONDS,
        )
        if ps_outcome.ok:
            ps_summary = _compose_ps_summary(ps_outcome.stdout, secrets=secrets)
        else:
            ps_summary = (
                f"unavailable:{ps_outcome.unavailable or ps_outcome.returncode}"
            )
    except Exception:  # noqa: BLE001 - diagnostics never mask the failure
        ps_summary = "unavailable"
    sections = [f"ps[{ps_summary}]"]
    for service in STACK_UP_DIAGNOSTIC_SERVICES:
        try:
            excerpt = _stack_service_log_excerpt(
                deps, compose_base, service, secrets=secrets
            )
        except Exception:  # noqa: BLE001 - diagnostics never mask the failure
            excerpt = "unavailable"
        sections.append(f"logs:{service}[{excerpt}]")
    detail = f"{base_detail} | " + " | ".join(sections)
    if len(detail) > STACK_UP_DIAGNOSTIC_DETAIL_MAX_CHARS:
        detail = detail[: STACK_UP_DIAGNOSTIC_DETAIL_MAX_CHARS - 3].rstrip() + "..."
    return detail


def render_scratch_override() -> str:
    """Scratch-only port override: publishes app on an ephemeral loopback port."""
    return (
        "# Task 510 scratch override: publishes only the app port on loopback.\n"
        "services:\n"
        "  app:\n"
        "    ports:\n"
        '      - "127.0.0.1::8000"\n'
    )


def build_compose_argv(
    *,
    project: str,
    env_file: Path,
    origin: Path,
    project_directory: Path | None = None,
    scratch_override: Path | None = None,
    extra: Sequence[str] = (),
) -> list[str]:
    argv = [
        "docker",
        "compose",
        "-p",
        project,
        "--env-file",
        str(env_file),
    ]
    if project_directory is not None:
        # The origin compose files stay the measured configuration; the
        # runner-owned secret bind mounts live under the workflow checkout, so
        # relative mounts resolve against its docker directory.
        argv.extend(["--project-directory", str(project_directory)])
    argv.extend([
        "-f",
        str(origin / "docker" / "docker-compose.yml"),
        "-f",
        str(origin / "docker" / "docker-compose.qualification.yml"),
    ])
    if scratch_override is not None:
        argv.extend(["-f", str(scratch_override)])
    argv.extend(extra)
    return argv


def compose_argv(
    *,
    project: str,
    env_file: Path,
    origin: Path,
    project_directory: Path | None = None,
    extra: Sequence[str] = (),
) -> list[str]:
    """Public helper mirroring ``build_compose_argv`` without the scratch file."""
    return build_compose_argv(
        project=project,
        env_file=env_file,
        origin=origin,
        project_directory=project_directory,
        extra=extra,
    )


# --- Input validation --------------------------------------------------------


@dataclass(frozen=True)
class ScenarioInputs:
    cell: str
    cell_kind: str
    manifest_path: str
    manifest_sha256: str
    revision_sha: str
    run_key: str
    budget_seconds: int
    project: str
    origin: Path
    staging_dir: Path
    env_file: Path
    secret_dir: Path
    output_path: Path
    context_path: Path
    repo_root: Path
    reserve_bytes: int
    scratch_budget_bytes: int
    disk_free_floor_bytes: int
    reference: dict[str, Any]
    context: dict[str, Any]


def _env(env: Mapping[str, str], name: str) -> str:
    return str(env.get(name, "") or "").strip()


def _sha256_file(path: Path) -> str | None:
    try:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1 << 20), b""):
                digest.update(chunk)
        return digest.hexdigest()
    except OSError:
        return None


def _read_json_file(path: Path, *, max_bytes: int) -> Any:
    try:
        with path.open("rb") as handle:
            raw = handle.read(max_bytes + 1)
    except OSError as error:
        raise StructuralBlock(
            "input_unreadable", "required input is unreadable"
        ) from error
    if len(raw) > max_bytes:
        raise StructuralBlock("input_too_large", "required input exceeds its bound")
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as error:
        raise StructuralBlock(
            "input_invalid_json", "required input is not valid JSON"
        ) from error


def _require_origin_file(origin: Path, relative: str) -> Path:
    if (
        not relative
        or relative.startswith("/")
        or "\\" in relative
        or ":" in relative
        or any(part in ("", ".", "..") for part in relative.split("/"))
    ):
        raise StructuralBlock(
            "path_invalid", "manifest path is not a safe relative path"
        )
    target = (origin / relative).resolve()
    if origin not in target.parents:
        raise StructuralBlock("path_escapes_origin", "input path escapes the origin")
    if not target.is_file():
        raise StructuralBlock("input_missing", "required origin input is missing")
    return target


def _validate_context(env: Mapping[str, str], cell: str) -> dict[str, Any]:
    context_path_raw = _env(env, "MKOBI_QUALIFICATION_CONTEXT")
    if not context_path_raw:
        raise StructuralBlock("context_missing", "runner cell context is not provided")
    context_path = Path(context_path_raw)
    context = _read_json_file(context_path, max_bytes=MAX_STRUCTURED_READ_BYTES)
    if not isinstance(context, dict):
        raise StructuralBlock("context_invalid", "runner cell context is not a mapping")
    if context.get("schema_version") != CONTEXT_SCHEMA_VERSION:
        raise StructuralBlock(
            "context_schema_mismatch", "cell context schema is not supported"
        )
    if context.get("cell") != cell:
        raise StructuralBlock(
            "cell_context_mismatch", "cell context does not match --cell"
        )
    if context.get("cell_kind") != CELL_KINDS[cell]:
        raise StructuralBlock("cell_kind_mismatch", "cell context kind is not approved")
    if context.get("capacity_claim") != "none":
        raise StructuralBlock(
            "capacity_claim_mismatch", "cell context must claim no capacity"
        )
    manifest_path = context.get("manifest_path")
    manifest_sha = context.get("manifest_sha256")
    if (
        not isinstance(manifest_path, str)
        or not manifest_path
        or not isinstance(manifest_sha, str)
        or not re.fullmatch(r"[0-9a-f]{64}", manifest_sha)
    ):
        raise StructuralBlock(
            "context_manifest_binding_missing", "context manifest binding is incomplete"
        )
    revision = context.get("revision_sha")
    if not isinstance(revision, str) or not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise StructuralBlock(
            "context_revision_invalid", "context revision is not an exact SHA"
        )
    budget = context.get("budget_seconds")
    if (
        isinstance(budget, bool)
        or not isinstance(budget, int)
        or not 3600 <= budget <= 5400
    ):
        raise StructuralBlock(
            "context_budget_invalid", "context budget is not approved"
        )
    if not isinstance(context.get("disk_allowance"), dict):
        raise StructuralBlock(
            "context_disk_allowance_missing", "context disk allowance is missing"
        )
    if not isinstance(context.get("resources"), dict):
        raise StructuralBlock(
            "context_resources_missing", "context resources are missing"
        )
    return context


def _validate_manifest(
    origin: Path,
    manifest_path: str,
    expected_sha: str,
    cell: str,
    budget_seconds: int,
    recipe_name: str,
    recipe_sha: str,
) -> dict[str, Any]:
    target = _require_origin_file(origin, manifest_path)
    try:
        raw = target.read_bytes()
    except OSError as error:
        raise StructuralBlock(
            "manifest_unreadable", "manifest is unreadable"
        ) from error
    if len(raw) > MAX_MANIFEST_BYTES:
        raise StructuralBlock(
            "manifest_too_large", "manifest exceeds the 512 KiB bound"
        )
    actual_sha = hashlib.sha256(raw).hexdigest()
    if actual_sha != expected_sha:
        raise StructuralBlock(
            "manifest_digest_mismatch", "manifest digest does not match context"
        )
    if yaml is None:
        raise StructuralBlock("yaml_unavailable", "manifest parser is unavailable")
    try:
        document = yaml.safe_load(raw.decode("utf-8"))
    except (UnicodeDecodeError, yaml.YAMLError) as error:
        raise StructuralBlock(
            "manifest_invalid", "manifest is not valid YAML"
        ) from error
    if not isinstance(document, dict):
        raise StructuralBlock("manifest_invalid", "manifest is not a mapping")
    if document.get("schema_version") != MANIFEST_SCHEMA_VERSION:
        raise StructuralBlock(
            "manifest_schema_mismatch", "manifest schema is not supported"
        )
    if document.get("mode") != "first-stage":
        raise StructuralBlock(
            "manifest_mode_mismatch", "manifest mode is not first-stage"
        )
    if "revision_sha" in document:
        raise StructuralBlock(
            "manifest_revision_embedded", "manifest must not embed revision_sha"
        )
    if document.get("budget_seconds") != budget_seconds:
        raise StructuralBlock(
            "manifest_budget_mismatch", "manifest budget differs from context"
        )
    recipe = document.get("recipe")
    if not isinstance(recipe, dict):
        raise StructuralBlock("manifest_recipe_missing", "manifest recipe is missing")
    if recipe.get("name") != recipe_name or recipe.get("sha256") != recipe_sha:
        raise StructuralBlock(
            "manifest_recipe_mismatch", "manifest recipe binding mismatch"
        )
    cells = document.get("cells")
    if not isinstance(cells, list):
        raise StructuralBlock("manifest_cells_missing", "manifest cells are missing")
    names = []
    for entry in cells:
        if isinstance(entry, dict):
            name = entry.get("name")
            names.append(name)
            if name == cell:
                scenario = entry.get("scenario")
                if not isinstance(scenario, dict) or not isinstance(
                    scenario.get("command"), list
                ):
                    raise StructuralBlock(
                        "manifest_scenario_missing", "cell scenario command is missing"
                    )
                if entry.get("kind") != CELL_KINDS[cell]:
                    raise StructuralBlock(
                        "manifest_cell_kind_mismatch", "cell kind is not approved"
                    )
    if cell not in names:
        raise StructuralBlock("manifest_cell_missing", "requested cell is not declared")
    return document


def _validate_reference(origin: Path) -> dict[str, Any]:
    target = _require_origin_file(origin, REFERENCE_PATH)
    reference = _read_json_file(target, max_bytes=MAX_STRUCTURED_READ_BYTES)
    if not isinstance(reference, dict):
        raise StructuralBlock("reference_invalid", "reference is not a mapping")
    if reference.get("schema_version") != REFERENCE_SCHEMA_VERSION:
        raise StructuralBlock(
            "reference_schema_mismatch", "reference schema is not supported"
        )
    if reference.get("capacity_claim") != "none":
        raise StructuralBlock(
            "reference_capacity_mismatch", "reference must claim no capacity"
        )
    recipe = reference.get("recipe")
    if not isinstance(recipe, dict):
        raise StructuralBlock("reference_recipe_missing", "reference recipe is missing")
    if (
        recipe.get("name") != qf.RECIPE_NAME
        or recipe.get("sha256") != qf.recipe_sha256()
    ):
        raise StructuralBlock(
            "recipe_digest_mismatch", "reference recipe digest differs from fixture"
        )
    oracles = reference.get("oracles")
    if not isinstance(oracles, dict):
        raise StructuralBlock(
            "reference_oracles_missing", "reference oracles are missing"
        )
    measured = reference.get("measured_reference")
    if measured is not None and not isinstance(measured, dict):
        raise StructuralBlock(
            "reference_measured_invalid", "measured_reference is not null or a mapping"
        )
    for state_name, state, revision in (
        ("fresh_1x", qf.OracleState.FRESH_1X, 1),
        ("read_3x", qf.OracleState.READ_3X, 1),
        ("post_append", qf.OracleState.POST_APPEND, 2),
    ):
        full = qf.expected_full_dashboard_response(
            state,
            dashboard_id=qf.CANONICAL_DASHBOARD_ID,
            published_revision=revision,
        )
        options = qf.expected_options_response(
            state,
            dashboard_id=qf.CANONICAL_DASHBOARD_ID,
            published_revision=revision,
        )
        full_hashes = oracles.get("full_dashboard_sha256") or {}
        option_hashes = oracles.get("options_sha256") or {}
        if full_hashes.get(state_name) != qf.query_response_sha256(
            full
        ) or option_hashes.get(state_name) != qf.query_response_sha256(options):
            raise StructuralBlock(
                "reference_oracle_mismatch",
                "reference oracle digest differs from the fixture oracle",
            )
    return reference


def validate_inputs(cell: str, *, env: Mapping[str, str]) -> ScenarioInputs:
    """Validate every structural input; raises ``StructuralBlock`` when blocked."""
    if cell not in CELL_KINDS:
        raise StructuralBlock(
            "cell_unapproved", "cell is not one of the five approved cells"
        )
    env_cell = _env(env, "MKOBI_QUALIFICATION_CELL")
    if env_cell and env_cell != cell:
        raise StructuralBlock(
            "cell_context_mismatch", "environment cell differs from --cell"
        )
    output_raw = _env(env, "MKOBI_QUALIFICATION_OUTPUT")
    if not output_raw:
        raise StructuralBlock(
            "output_path_missing", "result output path is not provided"
        )
    context = _validate_context(env, cell)
    revision = str(context["revision_sha"])
    for env_name, expected in (
        ("MKOBI_QUALIFICATION_REVISION_SHA", revision),
        ("MKOBI_QUALIFICATION_MANIFEST_PATH", str(context["manifest_path"])),
        ("MKOBI_QUALIFICATION_MANIFEST_SHA256", str(context["manifest_sha256"])),
        ("MKOBI_QUALIFICATION_PROJECT", str(context["resources"].get("project", ""))),
        ("MKOBI_QUALIFICATION_CELL", cell),
    ):
        value = _env(env, env_name)
        if value and value != expected:
            raise StructuralBlock(
                "environment_binding_mismatch",
                "environment binding differs from context",
            )
    origin_raw = _env(env, "MKOBI_QUALIFICATION_ORIGIN")
    if not origin_raw:
        raise StructuralBlock("origin_missing", "origin checkout path is not provided")
    origin = Path(origin_raw).resolve()
    if not origin.is_dir():
        raise StructuralBlock("origin_missing", "origin checkout directory is missing")
    repo_root_raw = _env(env, "MKOBI_QUALIFICATION_REPO_ROOT")
    repo_root = Path(repo_root_raw).resolve() if repo_root_raw else origin
    staging_raw = _env(env, "MKOBI_QUALIFICATION_STAGING_DIR")
    env_file_raw = _env(env, "MKOBI_QUALIFICATION_ENV_FILE")
    secret_dir_raw = _env(env, "MKOBI_QUALIFICATION_SECRET_DIR")
    context_raw = _env(env, "MKOBI_QUALIFICATION_CONTEXT") or str(context)
    context_path = Path(context_raw)
    if not staging_raw or not env_file_raw or not secret_dir_raw:
        raise StructuralBlock(
            "environment_paths_missing",
            "runner scratch/env/secret paths are incomplete",
        )
    budget = int(context["budget_seconds"])
    _validate_manifest(
        origin,
        str(context["manifest_path"]),
        str(context["manifest_sha256"]),
        cell,
        budget,
        qf.RECIPE_NAME,
        qf.recipe_sha256(),
    )
    reference = _validate_reference(origin)
    allowance = context["disk_allowance"]
    reserve = allowance.get("reserve_bytes")
    scratch_budget = allowance.get("scratch_budget_bytes")
    free_floor = allowance.get("measured_free_floor_bytes")
    if any(
        isinstance(value, bool) or not isinstance(value, int) or value < 0
        for value in (reserve, scratch_budget, free_floor)
    ):
        raise StructuralBlock(
            "context_disk_allowance_invalid",
            "context disk allowance values are invalid",
        )
    env_reserve = _env(env, "MKOBI_QUALIFICATION_DISK_RESERVE_BYTES")
    env_budget = _env(env, "MKOBI_QUALIFICATION_SCRATCH_BUDGET_BYTES")
    if env_reserve and env_reserve != str(reserve):
        raise StructuralBlock(
            "disk_allowance_env_mismatch", "env reserve differs from context"
        )
    if env_budget and env_budget != str(scratch_budget):
        raise StructuralBlock(
            "disk_allowance_env_mismatch", "env scratch budget differs from context"
        )
    resources = context["resources"]
    return ScenarioInputs(
        cell=cell,
        cell_kind=CELL_KINDS[cell],
        manifest_path=str(context["manifest_path"]),
        manifest_sha256=str(context["manifest_sha256"]),
        revision_sha=revision,
        run_key=_env(env, "MKOBI_QUALIFICATION_RUN_KEY"),
        budget_seconds=budget,
        project=str(
            resources.get("project") or _env(env, "MKOBI_QUALIFICATION_PROJECT")
        ),
        origin=origin,
        staging_dir=Path(staging_raw),
        env_file=Path(env_file_raw),
        secret_dir=Path(secret_dir_raw),
        output_path=Path(output_raw),
        context_path=context_path,
        repo_root=repo_root,
        reserve_bytes=int(reserve),
        scratch_budget_bytes=int(scratch_budget),
        disk_free_floor_bytes=int(free_floor),
        reference=reference,
        context=context,
    )


# --- Execution helpers ------------------------------------------------------


class Conduct:
    """Collects bounded correctness checks and sanitized failure evidence."""

    def __init__(self) -> None:
        self.checks: list[dict[str, Any]] = []
        self.notes: list[str] = []

    def record(self, name: str, passed: bool, detail: str = "") -> bool:
        entry: dict[str, Any] = {"name": name, "passed": bool(passed)}
        if detail:
            entry["detail"] = detail[:1000]
        self.checks.append(entry)
        return bool(passed)

    def require(
        self,
        name: str,
        passed: bool,
        detail: str = "",
        *,
        code: str | None = None,
    ) -> None:
        self.record(name, passed, detail)
        if not passed:
            raise ScenarioFailure(code or name, detail or name)

    def failed(self) -> bool:
        return any(not check["passed"] for check in self.checks)


class _DiskGuard:
    """Enforces the runner-supplied disk reserve and scratch budget."""

    def __init__(
        self,
        deps: ScenarioDeps,
        *,
        staging_dir: Path,
        cell_dir: Path,
        docker_root: Path,
        reserve_bytes: int,
        scratch_budget_bytes: int,
    ) -> None:
        self.deps = deps
        self.staging_dir = staging_dir
        self.cell_dir = cell_dir
        self.docker_root = docker_root
        self.reserve_bytes = int(reserve_bytes)
        self.scratch_budget_bytes = int(scratch_budget_bytes)
        self.samples: list[dict[str, Any]] = []
        self.peak_owned_scratch_bytes = 0
        self.minimum_free_bytes: dict[str, int | None] = {
            "scratch": None,
            "docker_data": None,
        }

    def _probe(self, label: str, path: Path, stage: str) -> None:
        try:
            usage = self.deps.disk_usage(path)
        except Exception:  # noqa: BLE001 - unreadable filesystem is typed
            raise ScenarioFailure(
                "disk_probe_unavailable", f"{label} probe failed at {stage}"
            ) from None
        try:
            free = int(usage.free)
            total = int(usage.total)
            used = int(usage.used)
        except (AttributeError, TypeError, ValueError):
            raise ScenarioFailure(
                "disk_probe_unavailable", f"{label} probe malformed at {stage}"
            ) from None
        if free < 0 or total <= 0 or used < 0 or free + used > total:
            raise ScenarioFailure(
                "disk_probe_unavailable", f"{label} probe inconsistent at {stage}"
            )
        previous = self.minimum_free_bytes[label]
        self.minimum_free_bytes[label] = (
            free if previous is None else min(previous, free)
        )
        self.samples.append({
            "stage": stage,
            "filesystem": label,
            "free_bytes": free,
            "total_bytes": total,
            "used_bytes": used,
        })
        if free < self.reserve_bytes:
            raise ScenarioFailure(
                "disk_reserve_breached",
                f"{label} free bytes below the reserve at {stage}",
            )

    def enforce(self, stage: str) -> None:
        self._probe("scratch", self.staging_dir, stage)
        self._probe("docker_data", self.docker_root, stage)
        owned, error = directory_bytes([self.cell_dir, self.staging_dir])
        if error is not None or owned is None:
            raise ScenarioFailure(
                "scratch_accounting_unavailable", f"owned scratch unreadable at {stage}"
            )
        self.peak_owned_scratch_bytes = max(self.peak_owned_scratch_bytes, owned)
        self.samples.append({
            "stage": stage,
            "owned_scratch_bytes": owned,
        })
        if owned > self.scratch_budget_bytes:
            raise ScenarioFailure(
                "scratch_budget_breached",
                f"owned scratch exceeds the scratch budget at {stage}",
            )

    def summary(self) -> dict[str, Any]:
        return {
            "samples": list(self.samples),
            "reserve_bytes": self.reserve_bytes,
            "scratch_budget_bytes": self.scratch_budget_bytes,
            "peak_owned_scratch_bytes": self.peak_owned_scratch_bytes,
            "minimum_free_bytes": dict(self.minimum_free_bytes),
        }


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", "Accept": "application/json"}


def _response_summary(payload: Mapping[str, Any]) -> dict[str, Any]:
    charts = payload.get("charts")
    chart_list = charts if isinstance(charts, list) else []
    statuses: dict[str, int] = {}
    for chart in chart_list:
        if isinstance(chart, Mapping):
            status = str(chart.get("status") or "unknown")
            statuses[status] = statuses.get(status, 0) + 1
    generation = payload.get("generation")
    generation_summary: dict[str, Any] = {}
    if isinstance(generation, Mapping):
        for key in (
            "package_key",
            "version",
            "definition_revision",
            "published_revision",
            "reset_epoch",
            "fingerprint",
            "data_contract_fingerprint",
        ):
            if key in generation:
                generation_summary[key] = generation[key]
    coverage = payload.get("coverage")
    return {
        "total_returned_rows": payload.get("total_returned_rows"),
        "output_limit_reached": payload.get("output_limit_reached"),
        "charts": len(chart_list),
        "chart_statuses": statuses,
        "charts_complete": statuses.get("complete", 0),
        "options_pages": len(payload.get("options") or []),
        "coverage": dict(coverage) if isinstance(coverage, Mapping) else coverage,
        "generation": generation_summary,
    }


@dataclass(frozen=True)
class TimedResponse:
    elapsed_ms: float
    status_code: int
    payload: Mapping[str, Any] | None
    body_bytes: int
    failure: str | None = None


async def _timed_query(
    client: Any,
    token: str,
    dashboard_id: UUID,
    body: Mapping[str, Any],
    deps: ScenarioDeps,
) -> TimedResponse:
    started = deps.perf_counter()
    try:
        response = await client.post(
            QUERY_PATH.format(dashboard_id=dashboard_id),
            json=dict(body),
            headers=_bearer(token),
        )
    except Exception as error:  # noqa: BLE001 - transport failures are typed
        elapsed = (deps.perf_counter() - started) * 1000.0
        return TimedResponse(elapsed, 0, None, 0, f"transport:{type(error).__name__}")
    elapsed = (deps.perf_counter() - started) * 1000.0
    status_code = int(getattr(response, "status_code", 0) or 0)
    raw_content = getattr(response, "content", None)
    if isinstance(raw_content, (bytes, bytearray)):
        body_bytes = len(raw_content)
    else:
        body_bytes = len(str(getattr(response, "text", "")).encode("utf-8"))
    try:
        payload = response.json()
    except Exception:  # noqa: BLE001 - malformed JSON is a typed failure
        return TimedResponse(
            elapsed, status_code, None, body_bytes, "response_not_json"
        )
    if not isinstance(payload, Mapping):
        return TimedResponse(
            elapsed, status_code, None, body_bytes, "response_not_object"
        )
    return TimedResponse(elapsed, status_code, payload, body_bytes)


async def _measure_shape(
    client: Any,
    token: str,
    dashboard_id: UUID,
    *,
    shape: str,
    body: Mapping[str, Any],
    expected: Mapping[str, Any],
    deps: ScenarioDeps,
    conduct: Conduct,
    resource_sampler: _ResourceSampler,
    warmups: int,
    samples: int,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Run warmups + measured samples, verifying every response exactly."""
    measured_ms: list[float] = []
    last_summary: dict[str, Any] = {}
    total_bytes = 0
    async with _BackgroundResourceMonitor(
        resource_sampler, deps, stage=f"read:{shape}"
    ):
        for index in range(warmups + samples):
            result = await _timed_query(client, token, dashboard_id, body, deps)
            if result.failure is not None:
                conduct.record(f"oracle:{shape}", False, f"{shape}: {result.failure}")
                raise ScenarioFailure("response_failure", f"{shape}: {result.failure}")
            if result.status_code != 200:
                detail = f"{shape}: unexpected HTTP status {result.status_code}"
                conduct.record(f"oracle:{shape}", False, detail)
                raise ScenarioFailure("unexpected_http_status", detail)
            assert result.payload is not None
            mismatches = qf.compare_query_response(expected, result.payload, limit=3)
            if mismatches:
                detail = f"{shape}: {mismatches[0]}"
                conduct.record(f"oracle:{shape}", False, detail)
                raise ScenarioFailure("oracle_mismatch", detail)
            if index >= warmups:
                measured_ms.append(result.elapsed_ms)
                total_bytes += result.body_bytes
                last_summary = _response_summary(result.payload)
    conduct.record(f"oracle:{shape}", True)
    stats = qf.run_stats(measured_ms)
    timing: dict[str, Any] = {
        "n": len(measured_ms),
        "warmups": warmups,
        "raw_ms": [round(value, 3) for value in measured_ms],
        **stats,
        "p95_method": stats.get(
            "p95_method",
            qf.P95_METHOD
            if len(measured_ms) >= qf.MIN_P95_SAMPLES
            else "not_computed_below_15_samples",
        ),
        "total_bytes": total_bytes,
    }
    summary = {
        **last_summary,
        "bytes_last_response": total_bytes // max(1, len(measured_ms)),
    }
    return timing, summary


# --- PostgreSQL / Redis / resource probes ------------------------------------


def _psql(
    deps: ScenarioDeps,
    compose_base: Sequence[str],
    database: str,
    sql: str,
    *,
    timeout: float = 30.0,
) -> CommandOutcome:
    return run_command(
        deps,
        [
            *compose_base,
            "exec",
            "-T",
            "db",
            "psql",
            "-U",
            "postgres",
            "-d",
            database,
            "-v",
            "ON_ERROR_STOP=1",
            "-tA",
            "-F",
            "|",
            "-c",
            sql,
        ],
        timeout=timeout,
    )


def _parse_pipe_ints(stdout: str, expected_fields: int) -> list[int] | None:
    lines = [line.strip() for line in stdout.splitlines() if line.strip()]
    if not lines:
        return None
    parts = [part.strip() for part in lines[0].split("|")]
    if len(parts) != expected_fields:
        return None
    values: list[int] = []
    for part in parts:
        if not part.isdigit() or len(part) > 20:
            return None
        values.append(int(part))
    return values


def _read_pg_counters(
    deps: ScenarioDeps, compose_base: Sequence[str]
) -> dict[str, Any]:
    sql = (
        "SELECT xact_commit, blks_hit, blks_read, tup_returned, tup_fetched, "
        "tup_inserted, tup_updated, tup_deleted FROM pg_stat_database "
        f"WHERE datname = '{STOCK_DATABASE_NAME}'"
    )
    outcome = _psql(deps, compose_base, "postgres", sql)
    if not outcome.ok:
        return {"unavailable": outcome.unavailable or f"exit {outcome.returncode}"}
    values = _parse_pipe_ints(outcome.stdout, 8)
    if values is None:
        return {"unavailable": "pg_counters_unparseable"}
    names = (
        "xact_commit",
        "blks_hit",
        "blks_read",
        "tup_returned",
        "tup_fetched",
        "tup_inserted",
        "tup_updated",
        "tup_deleted",
    )
    return dict(zip(names, values, strict=True))


def _counter_delta(
    before: Mapping[str, Any], after: Mapping[str, Any]
) -> dict[str, Any]:
    if "unavailable" in before or "unavailable" in after:
        return {"unavailable": "pg_counter_delta_unavailable"}
    delta: dict[str, Any] = {}
    for key in before:
        try:
            delta[key] = int(after[key]) - int(before[key])
        except (KeyError, TypeError, ValueError):
            return {"unavailable": "pg_counter_delta_unavailable"}
    return delta


def _read_db_size(deps: ScenarioDeps, compose_base: Sequence[str]) -> Any:
    outcome = _psql(
        deps,
        compose_base,
        STOCK_DATABASE_NAME,
        "SELECT pg_database_size(current_database())",
    )
    if not outcome.ok:
        return {"unavailable": outcome.unavailable or f"exit {outcome.returncode}"}
    value = _parse_int_line(outcome.stdout)
    return value if value is not None else {"unavailable": "database_size_unparseable"}


_UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


def _read_stored_counts(
    deps: ScenarioDeps, compose_base: Sequence[str], dashboard_id: UUID
) -> dict[str, Any]:
    dashboard_text = str(dashboard_id)
    if not _UUID_RE.fullmatch(dashboard_text):
        return {"unavailable": "dashboard_identity_invalid"}
    sql = (
        "SELECT graph_id, count(*) FROM aggregated_data "
        f"WHERE dashboard_id = '{dashboard_text}' "
        "GROUP BY graph_id ORDER BY graph_id"
    )
    outcome = _psql(deps, compose_base, STOCK_DATABASE_NAME, sql)
    if not outcome.ok:
        return {"unavailable": outcome.unavailable or f"exit {outcome.returncode}"}
    counts: list[int] = []
    for line in outcome.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split("|")
        if len(parts) != 2 or not parts[1].strip().isdigit():
            return {"unavailable": "stored_counts_unparseable"}
        counts.append(int(parts[1].strip()))
    return {
        "available": True,
        "graph_count": len(counts),
        "per_graph_counts": sorted(counts),
        "total_rows": sum(counts),
    }


def _read_queue_depth(deps: ScenarioDeps, compose_base: Sequence[str]) -> Any:
    outcome = run_command(
        deps,
        [
            *compose_base,
            "exec",
            "-T",
            "redis",
            "sh",
            "-c",
            'REDISCLI_AUTH="$(cat /run/secrets/redis_password)" '
            f'redis-cli LLEN "rq:queue:{STOCK_QUEUE_NAME}"',
        ],
        timeout=30.0,
    )
    if not outcome.ok:
        return {"unavailable": outcome.unavailable or f"exit {outcome.returncode}"}
    value = _parse_int_line(outcome.stdout)
    return value if value is not None else {"unavailable": "queue_depth_unparseable"}


def _discover_docker_root(deps: ScenarioDeps) -> tuple[Path | None, str | None]:
    outcome = run_command(
        deps, ["docker", "info", "--format", "{{.DockerRootDir}}"], timeout=20.0
    )
    if not outcome.ok:
        return None, outcome.unavailable or f"exit {outcome.returncode}"
    lines = [line.strip() for line in outcome.stdout.splitlines() if line.strip()]
    if not lines:
        return None, "docker_root_missing"
    candidate = Path(lines[0])
    if not (lines[0].startswith("/") or candidate.is_absolute()):
        return None, "docker_root_not_absolute"
    return candidate, None


def _duty_window(deps: ScenarioDeps) -> dict[str, float] | None:
    readings: list[tuple[int, int, int]] = []
    for index in range(DUTY_PROBE_WINDOWS + 1):
        reading = deps.proc_stat_reader()
        if reading is None:
            return None
        readings.append(reading)
        if index < DUTY_PROBE_WINDOWS:
            deps.sleep(HOST_DUTY_INTERVAL_SECONDS)
    busy: list[float] = []
    steal: list[float] = []
    for (total_a, idle_a, steal_a), (total_b, idle_b, steal_b) in zip(
        readings, readings[1:], strict=False
    ):
        delta_total = total_b - total_a
        if delta_total <= 0:
            return None
        delta_idle = max(idle_b - idle_a, 0)
        busy.append(max(0.0, min(1.0, 1.0 - delta_idle / delta_total)))
        steal.append(max(0.0, min(1.0, (steal_b - steal_a) / delta_total)))
    if len(busy) < 2:
        drift = 0.0
    else:
        drift = abs(busy[-1] - busy[0])
    return {
        "busy_fraction": sum(busy) / len(busy),
        "max_busy_fraction": max(busy),
        "steal_fraction": sum(steal) / len(steal),
        "max_steal_fraction": max(steal),
        "window_drift_fraction": drift,
    }


def _combine_duty(
    before: Mapping[str, Any] | None, after: Mapping[str, Any] | None
) -> dict[str, Any]:
    if before is None and after is None:
        return {
            "available": False,
            "reason": "host CPU duty-cycle probe unavailable",
        }
    busy = []
    steal = []
    for window in (before, after):
        if window is None:
            continue
        busy.append(float(window["busy_fraction"]))
        steal.append(float(window["steal_fraction"]))
    drift = abs(busy[-1] - busy[0]) if len(busy) >= 2 else None
    return {
        "available": True,
        "busy_fractions": [round(value, 6) for value in busy],
        "steal_fractions": [round(value, 6) for value in steal],
        "drift_fraction": round(drift, 6) if drift is not None else None,
        "max_busy_fraction": round(max(busy), 6),
        "max_steal_fraction": round(max(steal), 6),
        "before_available": before is not None,
        "after_available": after is not None,
    }


class _ResourceSampler:
    """Samples work-time `docker stats` peaks for the four persistent services."""

    def __init__(
        self,
        deps: ScenarioDeps,
        container_ids: Mapping[str, str],
    ) -> None:
        self.deps = deps
        self.container_ids = dict(container_ids)
        self.services: dict[str, dict[str, Any]] = {
            service: {
                "peak_cpu_percent": None,
                "peak_memory_mib": None,
                "peak_cpu_stage": None,
                "peak_memory_stage": None,
                "limits": dict(PRODUCTION_LIMITS[service]),
                "samples": 0,
                "samples_by_stage": {},
                "unavailable": None,
                "unavailable_samples": 0,
            }
            for service in PERSISTENT_SERVICES
        }
        self.total_calls = 0
        self.stage_call_counts: dict[str, int] = {}

    def record_unavailable(self, reason: str) -> None:
        for entry in self.services.values():
            entry["unavailable"] = reason
            entry["unavailable_samples"] = int(entry["unavailable_samples"]) + 1

    def _service_for_short_id(self, short_id: str) -> str | None:
        for service, identifier in self.container_ids.items():
            if identifier == short_id or identifier.startswith(short_id):
                return service
        return None

    def _update(
        self,
        service: str,
        *,
        stage: str,
        cpu: float,
        memory_mib: float,
    ) -> None:
        entry = self.services[service]
        entry["samples"] = int(entry["samples"]) + 1
        entry["unavailable"] = None
        stage_counts = entry["samples_by_stage"]
        stage_counts[stage] = int(stage_counts.get(stage, 0)) + 1
        previous_cpu = entry["peak_cpu_percent"]
        if previous_cpu is None or cpu > float(previous_cpu):
            entry["peak_cpu_percent"] = cpu
            entry["peak_cpu_stage"] = stage
        rounded_memory = round(memory_mib, 1)
        previous_memory = entry["peak_memory_mib"]
        if previous_memory is None or rounded_memory > float(previous_memory):
            entry["peak_memory_mib"] = rounded_memory
            entry["peak_memory_stage"] = stage

    def sample(self, stage: str) -> None:
        self.total_calls += 1
        self.stage_call_counts[stage] = int(self.stage_call_counts.get(stage, 0)) + 1
        ordered_services = [
            service
            for service in PERSISTENT_SERVICES
            if self.container_ids.get(service)
        ]
        if not ordered_services:
            self.record_unavailable("container_id_unavailable")
            return
        identifiers = [str(self.container_ids[service]) for service in ordered_services]
        outcome = run_command(
            self.deps,
            [
                "docker",
                "stats",
                "--no-stream",
                "--format",
                "{{.ID}}|{{.CPUPerc}}|{{.MemUsage}}",
                *identifiers,
            ],
            timeout=30.0,
        )
        if not outcome.ok:
            self.record_unavailable(outcome.unavailable or f"exit {outcome.returncode}")
            return
        seen: set[str] = set()
        for line in outcome.stdout.splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            parts = stripped.split("|", 2)
            if len(parts) != 3:
                self.record_unavailable("docker_stats_unparseable")
                continue
            short_id, cpu_raw, memory_raw = parts
            service = self._service_for_short_id(short_id.strip())
            if service is None or service in seen:
                continue
            cpu = _parse_cpu_percent(cpu_raw)
            memory = _parse_memory_mib(memory_raw)
            if cpu is None or memory is None:
                entry = self.services[service]
                entry["unavailable"] = "docker_stats_unparseable"
                entry["unavailable_samples"] = int(entry["unavailable_samples"]) + 1
                continue
            seen.add(service)
            self._update(service, stage=stage, cpu=cpu, memory_mib=memory)
        for service in ordered_services:
            if service not in seen:
                entry = self.services[service]
                entry["unavailable"] = "service_missing_from_stats_sample"
                entry["unavailable_samples"] = int(entry["unavailable_samples"]) + 1

    def summary(self) -> dict[str, Any]:
        return {
            "services": {
                key: {
                    **value,
                    "samples_by_stage": dict(value["samples_by_stage"]),
                }
                for key, value in self.services.items()
            },
            "sampling": {
                "method": "docker_stats_no_stream_periodic_background_thread",
                "total_calls": self.total_calls,
                "stage_call_counts": dict(self.stage_call_counts),
                "stages_recorded": sorted(self.stage_call_counts),
            },
        }


class _BackgroundResourceMonitor:
    """Periodic work-time sampler running outside the event loop thread."""

    def __init__(
        self,
        sampler: _ResourceSampler,
        deps: ScenarioDeps,
        *,
        stage: str,
        interval: float | None = None,
        max_samples: int = RESOURCE_MAX_SAMPLES_PER_PHASE,
    ) -> None:
        self.sampler = sampler
        self.deps = deps
        self.stage = stage
        self.interval = (
            deps.resource_sample_interval if interval is None else float(interval)
        )
        self.max_samples = max(2, int(max_samples))
        self._stop: asyncio.Event | None = None
        self._task: asyncio.Task[None] | None = None
        self._samples = 0

    async def _sample_once(self) -> None:
        try:
            await self.deps.background_call(self.sampler.sample, self.stage)
        except Exception as error:  # noqa: BLE001 - sampler failure is typed
            self.sampler.record_unavailable(f"sampler_error:{type(error).__name__}")
        self._samples += 1

    async def _loop(self) -> None:
        while (
            self._stop is not None
            and not self._stop.is_set()
            and self._samples < self.max_samples
        ):
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=self.interval)
            except TimeoutError:
                if self._stop.is_set() or self._samples >= self.max_samples:
                    break
                await self._sample_once()
            else:
                break

    async def __aenter__(self) -> _BackgroundResourceMonitor:
        await self._sample_once()
        self._stop = asyncio.Event()
        self._task = asyncio.create_task(self._loop())
        return self

    async def __aexit__(self, *_exc: Any) -> None:
        if self._stop is not None:
            self._stop.set()
        if self._task is not None:
            try:
                await self._task
            except Exception:  # noqa: BLE001 - best-effort monitor stop
                pass
        await self._sample_once()


# --- Batch publication and polling -------------------------------------------


_PENDING_BATCH_STATUSES = frozenset({"admitting", "queued", "preparing", "publishing"})
_TERMINAL_BATCH_STATUSES = frozenset({"completed", "failed", "cancelled", "expired"})


def _collapse_statuses(statuses: Sequence[str]) -> list[str]:
    collapsed: list[str] = []
    for status in statuses:
        if not collapsed or collapsed[-1] != status:
            collapsed.append(status)
    return collapsed


def _verify_batch_status(
    conduct: Conduct,
    status: Mapping[str, Any],
    *,
    variant: qf.FixtureVariant,
    published_revision: int,
    name: str,
) -> dict[str, Any]:
    expected_counts = qf.expected_batch_counts(variant)
    count_ok = status.get("status") == "completed" and status.get("progress") == 100
    conduct.require(
        f"batch:{name}:terminal",
        bool(count_ok),
        f"batch {name} did not complete with progress 100",
    )
    conduct.require(
        f"batch:{name}:members_declared",
        status.get("uploaded_members") == 2 and status.get("prepared_members") == 2,
        f"batch {name} member counts differ from the two declared members",
    )
    members = status.get("members")
    member_summary: list[dict[str, Any]] = []
    if isinstance(members, list):
        for member in members:
            if isinstance(member, Mapping):
                member_summary.append({
                    "ordinal": member.get("ordinal"),
                    "filename": member.get("filename"),
                    "status": member.get("status"),
                })
    member_statuses = [item["status"] for item in member_summary]
    conduct.require(
        f"batch:{name}:members_completed",
        len(member_summary) == 2
        and all(status_value == "completed" for status_value in member_statuses),
        f"batch {name} members are not both completed",
    )
    result = status.get("result")
    counts: dict[str, Any] = {}
    revision = None
    if isinstance(result, Mapping):
        raw_counts = result.get("counts")
        if isinstance(raw_counts, Mapping):
            counts = {
                key: raw_counts.get(key)
                for key in (
                    "source_rows",
                    "eligible_rows",
                    "excluded_rows",
                    "aggregate_rows",
                )
            }
        revision = result.get("published_revision")
    conduct.require(
        f"batch:{name}:counts",
        counts == expected_counts,
        f"batch {name} counts differ from the deterministic fixture counts",
    )
    conduct.require(
        f"batch:{name}:revision",
        revision == published_revision,
        f"batch {name} published_revision differs from expected {published_revision}",
    )
    overlap = status.get("overlap")
    overlap_level = None
    confirmation_required = None
    overlapping_dates: list[Any] = []
    if isinstance(overlap, Mapping):
        overlap_level = overlap.get("level")
        confirmation_required = overlap.get("confirmation_required")
        raw_dates = overlap.get("overlapping_dates")
        if isinstance(raw_dates, list):
            overlapping_dates = list(raw_dates)
    conduct.require(
        f"batch:{name}:overlap_none",
        overlap_level == "none"
        and confirmation_required is False
        and not overlapping_dates,
        f"batch {name} expected a silent none overlap report",
    )
    return {
        "status": status.get("status"),
        "progress": status.get("progress"),
        "uploaded_members": status.get("uploaded_members"),
        "prepared_members": status.get("prepared_members"),
        "published_revision": revision,
        "counts": counts,
        "members": member_summary,
        "overlap_level": overlap_level,
        "confirmation_required": confirmation_required,
        "overlapping_dates": overlapping_dates,
    }


async def _poll_batch(
    api: BatchApi,
    token: str,
    dashboard_id: UUID,
    batch_id: str,
    deps: ScenarioDeps,
    *,
    timeout: float = POLL_TIMEOUT_SECONDS,
    queue_sampler: Callable[[], Any] | None = None,
    on_status: Callable[[str], None] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    started = deps.monotonic()
    statuses: list[str] = []
    first_active_ms: float | None = None
    queue_samples: list[dict[str, Any]] = []
    while True:
        if deps.monotonic() - started > timeout:
            raise ScenarioFailure(
                "batch_poll_timeout", "batch did not settle within the poll bound"
            )
        try:
            status = await api.status(token, dashboard_id, batch_id)
        except RehearsalRefused as error:
            raise ScenarioFailure(
                "batch_status_refused", "batch status request was refused"
            ) from error
        if not isinstance(status, dict):
            raise ScenarioFailure(
                "batch_status_invalid", "batch status response is not a mapping"
            )
        current = str(status.get("status") or "")
        statuses.append(current)
        if on_status is not None:
            on_status(current)
        if first_active_ms is None and current not in _PENDING_BATCH_STATUSES:
            first_active_ms = (deps.monotonic() - started) * 1000.0
        if queue_sampler is not None and current in _PENDING_BATCH_STATUSES:
            depth = await deps.background_call(queue_sampler)
            queue_samples.append({"status": current, "depth": depth})
            if len(queue_samples) >= 64:
                queue_samples = queue_samples[:64]
        if current == "completed":
            publish_ms = (deps.monotonic() - started) * 1000.0
            timing = {
                "queue_wait_ms": round(first_active_ms or 0.0, 3),
                "publish_ms": round(publish_ms, 3),
                "queue_wait_method": "client_observed_poll_approximation",
                "statuses": _collapse_statuses(statuses),
                "queue_depth_samples": queue_samples,
            }
            return status, timing
        if current in _PENDING_BATCH_STATUSES:
            await deps.async_sleep(POLL_INTERVAL_SECONDS)
            continue
        if current in _TERMINAL_BATCH_STATUSES:
            raise ScenarioFailure(
                "batch_terminal_unexpected",
                "batch reached an unexpected terminal state",
            )
        raise ScenarioFailure(
            "batch_status_unknown", "batch reported an unknown status"
        )


def _stage_spans(status: Mapping[str, Any]) -> list[dict[str, Any]]:
    spans = status.get("stages")
    if not isinstance(spans, list):
        return []
    collected: list[dict[str, Any]] = []
    for span in spans[:8]:
        if isinstance(span, Mapping):
            collected.append({
                "stage": span.get("stage"),
                "started_at": span.get("started_at"),
                "ended_at": span.get("ended_at"),
            })
    return collected


async def _publish_variant(
    api: BatchApi,
    token: str,
    dashboard_id: UUID,
    *,
    variant: qf.FixtureVariant,
    published_revision: int,
    name: str,
    inputs: ScenarioInputs,
    deps: ScenarioDeps,
    conduct: Conduct,
    disk_guard: _DiskGuard,
    resource_sampler: _ResourceSampler,
    compose_base: Sequence[str],
    scratch_paths: list[Path],
    queue_depth_samples: list[dict[str, Any]],
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Publish one deterministic variant through the live managed batch routes."""
    members = qf.generate_members(variant)
    filenames = [filename for filename, _payload in members]
    member_payloads: dict[str, bytes] = {}
    for filename, payload in members:
        scratch = (
            inputs.staging_dir / f"{inputs.cell}-{inputs.run_key}-{variant}-{filename}"
        )
        scratch.parent.mkdir(parents=True, exist_ok=True)
        scratch.write_bytes(payload)
        scratch_paths.append(scratch)
        member_payloads[filename] = payload
    disk_guard.enforce(f"before_publish_{name}")

    async with _BackgroundResourceMonitor(
        resource_sampler, deps, stage=f"publication:{name}:upload_finalize"
    ):
        create_started = deps.perf_counter()
        try:
            created = await api.create_batch(token, dashboard_id, filenames)
        except RehearsalRefused as error:
            raise ScenarioFailure(
                "batch_create_refused", "batch creation was refused"
            ) from error
        create_ms = (deps.perf_counter() - create_started) * 1000.0
        batch_id = str(created.get("id") or "")
        created_members = created.get("members")
        if (
            not batch_id
            or not isinstance(created_members, list)
            or len(created_members) != len(members)
        ):
            raise ScenarioFailure(
                "batch_create_invalid", "batch creation returned an unexpected shape"
            )

        upload_ms_total = 0.0
        uploads: list[dict[str, Any]] = []
        for member, (filename, _payload) in zip(created_members, members, strict=True):
            member_id = str(member.get("id") or "")
            upload_started = deps.perf_counter()
            try:
                await api.upload_member(
                    token,
                    dashboard_id,
                    batch_id,
                    member_id,
                    filename,
                    member_payloads[filename],
                )
            except RehearsalRefused as error:
                raise ScenarioFailure(
                    "member_upload_refused", "member upload was refused"
                ) from error
            elapsed = (deps.perf_counter() - upload_started) * 1000.0
            upload_ms_total += elapsed
            uploads.append({
                "ordinal": member.get("ordinal"),
                "upload_ms": round(elapsed, 3),
            })

        finalize_started = deps.perf_counter()
        try:
            finalized = await api.finalize(token, dashboard_id, batch_id)
        except RehearsalRefused as error:
            raise ScenarioFailure(
                "batch_finalize_refused", "batch finalize was refused"
            ) from error
        finalize_ms = (deps.perf_counter() - finalize_started) * 1000.0
    queue_depth_samples.append({
        "stage": f"{name}:after_finalize",
        "depth": await deps.background_call(_read_queue_depth, deps, compose_base),
    })
    disk_guard.enforce(f"after_finalize_{name}")

    def sample_queue() -> Any:
        depth = _read_queue_depth(deps, compose_base)
        queue_depth_samples.append({"stage": f"{name}:polling", "depth": depth})
        return depth

    async with _BackgroundResourceMonitor(
        resource_sampler, deps, stage=f"publication:{name}:worker_poll"
    ):
        status, poll_timing = await _poll_batch(
            api,
            token,
            dashboard_id,
            batch_id,
            deps,
            timeout=POLL_TIMEOUT_SECONDS,
            queue_sampler=sample_queue,
        )
    queue_depth_samples.append({
        "stage": f"{name}:after_completed",
        "depth": await deps.background_call(_read_queue_depth, deps, compose_base),
    })
    summary = _verify_batch_status(
        conduct,
        status,
        variant=variant,
        published_revision=published_revision,
        name=name,
    )
    timing = {
        "create_ms": round(create_ms, 3),
        "upload_ms": round(upload_ms_total, 3),
        "finalize_ms": round(finalize_ms, 3),
        "queue_wait_ms": poll_timing["queue_wait_ms"],
        "publish_ms": poll_timing["publish_ms"],
        "queue_wait_method": poll_timing["queue_wait_method"],
        "statuses": poll_timing["statuses"],
        "stage_spans": _stage_spans(status),
        "uploads": uploads,
    }
    return summary, timing, {"finalized": finalized}


# --- First-stage execution --------------------------------------------------


def _build_expected_responses(
    dashboard_id: UUID,
    state: qf.OracleState,
    published_revision: int,
) -> tuple[dict[str, Any], dict[str, Any]]:
    full = qf.expected_full_dashboard_response(
        state, dashboard_id=dashboard_id, published_revision=published_revision
    )
    options = qf.expected_options_response(
        state, dashboard_id=dashboard_id, published_revision=published_revision
    )
    return full, options


def _storage_counts_check(
    conduct: Conduct,
    *,
    name: str,
    observed: Mapping[str, Any],
    expected_rows_per_graph: int,
    expected_graph_count: int = qf.STORED_GRAPH_COUNT,
) -> None:
    per_graph = observed.get("per_graph_counts")
    expected_total = expected_rows_per_graph * expected_graph_count
    ok = (
        observed.get("available") is True
        and isinstance(per_graph, list)
        and len(per_graph) == expected_graph_count
        and all(int(count) == expected_rows_per_graph for count in per_graph)
        and observed.get("total_rows") == expected_total
    )
    conduct.require(
        f"sql:stored_rows:{name}",
        ok,
        f"stored rows differ from the expected {expected_rows_per_graph}/graph",
    )


async def _noise_and_targets(
    conduct: Conduct,
    deps: ScenarioDeps,
    *,
    shapes: Mapping[str, Mapping[str, Any]],
    duty_before: Mapping[str, Any] | None,
    duty_after: Mapping[str, Any] | None,
    include_dia_target: bool,
) -> tuple[dict[str, Any], dict[str, Any]]:
    shape_drifts: dict[str, Any] = {}
    chronological_drifts: dict[str, Any] = {}
    pair_drifts: dict[str, Any] = {}
    drifts: list[float] = []
    for shape_name, timing in shapes.items():
        drift = timing.get("aa_median_drift_fraction")
        shape_drifts[shape_name] = drift
        chronological_drifts[shape_name] = timing.get(
            "chronological_half_median_drift_fraction"
        )
        pair_drifts[shape_name] = timing.get("pair_interleaved_aa_drift_fraction")
        if isinstance(drift, (int, float)) and math.isfinite(float(drift)):
            drifts.append(float(drift))
    if drifts:
        max_drift = max(drifts)
        aa_passed = max_drift <= qf.NOISE_MAX_DRIFT_FRACTION
        aa_probe: dict[str, Any] = {
            "available": True,
            "method": qf.AA_METHOD,
            "shapes": shape_drifts,
            "chronological_half_median_drift_by_shape": chronological_drifts,
            "pair_interleaved_aa_drift_by_shape": pair_drifts,
            "max_drift_fraction": round(max_drift, 6),
            "threshold": qf.NOISE_MAX_DRIFT_FRACTION,
            "passed": aa_passed,
        }
    else:
        aa_passed = True
        aa_probe = {
            "available": False,
            "method": qf.AA_METHOD,
            "reason": "no measured chronological/duplicate-pair A/A sample pair",
            "shapes": shape_drifts,
            "chronological_half_median_drift_by_shape": chronological_drifts,
            "pair_interleaved_aa_drift_by_shape": pair_drifts,
        }
    duty = _combine_duty(duty_before, duty_after)
    duty_drift = duty.get("drift_fraction") if duty.get("available") else None
    duty_passed = True
    if isinstance(duty_drift, (int, float)):
        duty_passed = float(duty_drift) <= qf.NOISE_MAX_DRIFT_FRACTION
    rejected = (not aa_passed) or (not duty_passed)
    status = (
        "rejected"
        if rejected
        else (
            "stable"
            if aa_probe["available"] or duty.get("available")
            else "unavailable"
        )
    )
    noise = {
        "rule": {
            "source": "519",
            "max_drift_fraction": qf.NOISE_MAX_DRIFT_FRACTION,
            "text": (
                "reject comparisons when an A/A median or host probe drifts by "
                "more than 5%; an initial reference records rejection as "
                "uncertainty with comparison_permitted false"
            ),
            "applies_to": "comparison_permission_not_cell_correctness",
        },
        "aa_probe": aa_probe,
        "host_duty_cycle": duty,
        "status": status,
        "stable": status == "stable",
        "rejected": rejected,
        "comparison_permitted": False,
        "cell_status_affected": False,
        "capacity_claim": "none",
    }
    dia_status = "not_applicable"
    dia_note = "not measured as a 30-sample options-only read in this cell"
    dia_observed: float | None = None
    if include_dia_target and "options_only" in shapes:
        options_timing = shapes["options_only"]
        p95 = options_timing.get("p95_ms")
        if (
            isinstance(p95, (int, float))
            and int(options_timing.get("n", 0)) >= qf.MIN_P95_SAMPLES
        ):
            dia_observed = float(p95)
            dia_status = "met" if dia_observed <= qf.DIA_OPTIONS_TARGET_MS else "miss"
            dia_note = (
                "bounded first-stage fixture only; not comparable to the "
                "269,892-row documented shape and never a capacity claim"
            )
    targets = {
        "dia_200ms_p95": {
            "status": dia_status,
            "target_ms": qf.DIA_OPTIONS_TARGET_MS,
            "observed_p95_ms": dia_observed,
            "provenance": qf.DIA_TARGET_PROVENANCE,
            "note": dia_note,
        },
        "obj_011_10x_30s": {
            "status": "unmeasured",
            "requirement": "10x full-dashboard read within 30 s",
            "note": "10x is not authorized or measured in the first stage",
        },
        "obj_011_c2_refusal": {
            "status": "unmeasured",
            "reason": "fixture below unchanged production output limits; caps not relaxed",
        },
        "task_362": "blocked",
    }
    conduct.record(
        "noise:evaluated",
        True,
        f"noise status {status}; comparison_permitted false; initial reference",
    )
    return noise, targets


def _single_observation_timing(elapsed_ms: float) -> dict[str, Any]:
    stats = qf.run_stats([elapsed_ms])
    return {
        "n": 1,
        "warmups": 0,
        "raw_ms": [round(elapsed_ms, 3)],
        **stats,
        "p95_method": "not_computed_below_15_samples",
        "note": "single observation; no percentile reported",
    }


async def run_cell_async(
    cell: str,
    *,
    env: Mapping[str, str] | None = None,
    deps: ScenarioDeps | None = None,
) -> tuple[int, dict[str, Any] | None]:
    """Execute one cell and write its result; returns ``(exit_code, result)``."""
    deps = deps or ScenarioDeps()
    active_env = env if env is not None else deps.env
    output_raw = _env(active_env, "MKOBI_QUALIFICATION_OUTPUT")
    if not output_raw:
        return 2, None
    output_path = Path(output_raw)
    if cell not in CELL_KINDS:
        # Cannot form a valid cell result for an unapproved cell.
        return 2, None
    try:
        inputs = validate_inputs(cell, env=active_env)
    except StructuralBlock as error:
        document = qf.build_cell_result(
            cell=cell,
            status="blocked",
            metrics={"capacity_claim": "none"},
            oracles={
                "correctness": {"passed": False, "checks": []},
                "refusal": {
                    "status": "unmeasured",
                    "reason": "fixture below unchanged production output limits; caps not relaxed",
                },
            },
            blockers=[
                {
                    "code": error.code,
                    "detail": error.detail,
                    "owner": getattr(error, "blocker_owner", "510"),
                }
            ],
            notes=[f"blocked on structural input: {error.code}"],
            noise={
                "status": "unavailable",
                "comparison_permitted": False,
                "capacity_claim": "none",
            },
        )
        try:
            qf.write_cell_result(output_path, document)
        except qf.CellResultError:
            return 1, None
        return 0, document

    conduct = Conduct()
    shadow_secrets: list[str] = []
    credentials: dict[str, str] = {}
    try:
        credentials = load_env_file(inputs.env_file)
    except OSError:
        credentials = {}
    for secret_key in (
        "ADMIN_PASSWORD",
        "DATABASE__PASSWORD",
        "MKOBI_APP_PASSWORD",
        "JWT__SECRET_KEY",
    ):
        value = credentials.get(secret_key, "")
        if value:
            shadow_secrets.append(value)

    disk_guard: _DiskGuard | None = None
    client: Any = None
    compose_base: list[str] = []
    scratch_paths: list[Path] = []
    scratch_override: Path | None = None
    stack_invoked = False
    stack_handle: dict[str, Any] = {}
    cleanup: dict[str, Any] = {
        "passed": True,
        "containers_absent": True,
        "volumes_absent": True,
        "networks_absent": True,
        "scratch_removed": False,
        "note": "not_required",
    }
    metrics: dict[str, Any] = {
        "capacity_claim": "none",
        "revision_sha": inputs.revision_sha,
        "manifest_path": inputs.manifest_path,
        "manifest_sha256": inputs.manifest_sha256,
        "recipe_sha256": qf.recipe_sha256(),
    }
    timings: dict[str, Any] = {
        "setup": {"image_build_ms": None, "stack_ready_ms": 0},
        "publication": {},
        "shapes": {},
        "uncertainty": {
            "method": "observed_spread_and_half_to_half_drift",
            "note": "initial reference only; no capacity extrapolation",
        },
    }
    noise: dict[str, Any] = {
        "status": "unavailable",
        "comparison_permitted": False,
        "capacity_claim": "none",
    }
    resource: dict[str, Any] = {
        "services": {
            service: {"limits": dict(PRODUCTION_LIMITS[service])}
            for service in PERSISTENT_SERVICES
        },
        "database_bytes": None,
        "queue": {},
        "host_duty_cycle": {"available": False},
        "cleanup": cleanup,
    }
    oracles: dict[str, Any] = {
        "correctness": {"passed": False, "checks": conduct.checks},
        "refusal": {
            "status": "unmeasured",
            "reason": "fixture below unchanged production output limits; caps not relaxed",
        },
        "cleanup": cleanup,
    }
    duty_before: dict[str, Any] | None = None
    duty_after: dict[str, Any] | None = None
    resource_sampler: _ResourceSampler | None = None
    failure: ScenarioFailure | None = None
    pg_before: dict[str, Any] | None = None
    pg_after: dict[str, Any] | None = None
    dashboard_id: UUID | None = None
    status = "passed"

    try:
        docker_root, docker_reason = _discover_docker_root(deps)
        if docker_root is None:
            raise ScenarioFailure(
                "docker_data_root_unavailable",
                f"Docker data root probe unavailable: {docker_reason}",
            )
        cell_dir = inputs.output_path.parent
        cell_dir.mkdir(parents=True, exist_ok=True)
        inputs.staging_dir.mkdir(parents=True, exist_ok=True)
        disk_guard = _DiskGuard(
            deps,
            staging_dir=inputs.staging_dir,
            cell_dir=cell_dir,
            docker_root=docker_root,
            reserve_bytes=inputs.reserve_bytes,
            scratch_budget_bytes=inputs.scratch_budget_bytes,
        )
        disk_guard.enforce("preflight")
        metrics["storage"] = disk_guard.summary()

        scratch_override = cell_dir / SCRATCH_OVERRIDE_NAME
        scratch_override.write_text(render_scratch_override(), encoding="utf-8")
        scratch_paths.append(scratch_override)
        disk_guard.enforce("after_override")
        project_directory = inputs.repo_root / "docker"
        base = build_compose_argv(
            project=inputs.project,
            env_file=inputs.env_file,
            origin=inputs.origin,
            project_directory=project_directory,
            scratch_override=scratch_override,
        )
        compose_base = base
        compose_work = build_compose_argv(
            project=inputs.project,
            env_file=inputs.env_file,
            origin=inputs.origin,
            project_directory=project_directory,
            scratch_override=scratch_override,
        )
        stack_invoked = True

        config = run_command(deps, [*compose_work, "config", "--quiet"], timeout=60.0)
        conduct.require(
            "stack:compose_config",
            config.ok,
            "compose configuration refused the production + override files",
        )
        build_started = deps.perf_counter()
        build = run_command(
            deps,
            [*compose_work, "build", "migrate", "app", "rq-worker"],
            timeout=BUILD_TIMEOUT_SECONDS,
        )
        build_ms = (deps.perf_counter() - build_started) * 1000.0
        timings["setup"]["image_build_ms"] = round(build_ms, 3)
        conduct.require("stack:image_build", build.ok, "production image build failed")
        disk_guard.enforce("after_build")
        pull = run_command(
            deps,
            [*compose_work, "pull", "db", "redis"],
            timeout=PULL_TIMEOUT_SECONDS,
        )
        conduct.require("stack:pull", pull.ok, "pinned database/Redis pull failed")
        disk_guard.enforce("after_pull")
        stack_ready_started = deps.perf_counter()
        up_infra = run_command(
            deps,
            [
                *compose_work,
                "up",
                "-d",
                "--wait",
                "--wait-timeout",
                "300",
                "db",
                "redis",
            ],
            timeout=UP_TIMEOUT_SECONDS,
        )
        conduct.require(
            "stack:up_infra", up_infra.ok, "db/redis failed to become healthy"
        )
        migrate_started = deps.perf_counter()
        migrate = run_command(
            deps,
            [*compose_work, "run", "--rm", "--no-deps", "migrate"],
            timeout=MIGRATE_TIMEOUT_SECONDS,
        )
        migrate_ms = (deps.perf_counter() - migrate_started) * 1000.0
        conduct.require("stack:migrate", migrate.ok, "migrate exited nonzero")
        up_app = run_command(
            deps,
            [
                *compose_work,
                "up",
                "-d",
                "--wait",
                "--wait-timeout",
                "300",
                "--no-deps",
                "app",
                "rq-worker",
            ],
            timeout=UP_TIMEOUT_SECONDS,
        )
        up_app_detail = STACK_UP_FAILURE_BASE_DETAIL
        if not up_app.ok:
            up_app_detail = _stack_up_failure_detail(
                deps,
                compose_work,
                base_detail=STACK_UP_FAILURE_BASE_DETAIL,
                secrets=shadow_secrets,
            )
        conduct.require("stack:up_app", up_app.ok, up_app_detail)
        timings["setup"]["stack_ready_ms"] = round(
            (deps.perf_counter() - stack_ready_started) * 1000.0, 3
        )
        timings["setup"]["migrate_ms"] = round(migrate_ms, 3)

        container_ids: dict[str, str] = {}
        for service in PERSISTENT_SERVICES:
            ps = run_command(deps, [*compose_work, "ps", "-q", service], timeout=30.0)
            lines = [line.strip() for line in ps.stdout.splitlines() if line.strip()]
            conduct.require(
                f"stack:container:{service}",
                ps.ok and bool(lines),
                f"container identity for {service} is missing",
            )
            container_ids[service] = lines[0]

        image_tag = credentials.get("IMAGE_TAG") or f"qualification-{inputs.run_key}"
        expected_images = {
            "db": PRODUCTION_DB_IMAGE,
            "redis": PRODUCTION_REDIS_IMAGE,
            "app": f"mkobi/app:{image_tag}",
            "rq-worker": f"mkobi/rq-worker:{image_tag}",
        }
        observed_limits: dict[str, Any] = {}
        observed_images: dict[str, Any] = {}
        for service in PERSISTENT_SERVICES:
            inspect = run_command(
                deps,
                [
                    "docker",
                    "inspect",
                    "--format",
                    (
                        '{"image":"{{.Config.Image}}",'
                        '"nano_cpus":{{.HostConfig.NanoCpus}},'
                        '"memory":{{.HostConfig.Memory}},'
                        '"cpu_quota":{{.HostConfig.CpuQuota}},'
                        '"cpu_period":{{.HostConfig.CpuPeriod}},'
                        '"status":"{{.State.Status}}",'
                        '"health":"{{if .State.Health}}{{.State.Health.Status}}{{end}}"}'
                    ),
                    container_ids[service],
                ],
                timeout=30.0,
            )
            parsed = _parse_inspect_limits(inspect.stdout) if inspect.ok else None
            conduct.require(
                f"stack:inspect:{service}",
                parsed is not None,
                f"docker inspect for {service} is unavailable or malformed",
            )
            assert parsed is not None
            observed_limits[service] = {
                "cpus": parsed["cpus"],
                "memory_bytes": parsed["memory_bytes"],
            }
            observed_images[service] = parsed["image"]
            expected_limit = PRODUCTION_LIMITS[service]
            limits_match = abs(
                float(parsed["cpus"]) - float(expected_limit["cpus"])
            ) <= 1e-6 and int(parsed["memory_bytes"]) == int(
                expected_limit["memory_bytes"]
            )
            conduct.require(
                f"stack:limits:{service}",
                limits_match,
                f"{service} cgroup limits differ from the production pin",
            )
            conduct.require(
                f"stack:image:{service}",
                parsed["image"] == expected_images[service],
                f"{service} image differs from the production pin/tag",
            )
            conduct.require(
                f"stack:status:{service}",
                parsed["status"] == "running",
                f"{service} is not running",
            )
            if parsed["health"]:
                conduct.require(
                    f"stack:health:{service}",
                    parsed["health"] == "healthy",
                    f"{service} is not healthy",
                )

        settings = _psql(
            deps,
            compose_work,
            "postgres",
            "SELECT current_setting('server_version_num'), "
            "current_setting('max_connections'), "
            "current_setting('superuser_reserved_connections')",
        )
        settings_values = _parse_pipe_ints(settings.stdout, 3) if settings.ok else None
        conduct.require(
            "stack:postgres_settings",
            settings_values is not None,
            "PostgreSQL settings probe is unavailable",
        )
        assert settings_values is not None
        server_version_num, max_connections, reserved_connections = settings_values
        conduct.require(
            "stack:postgres_major",
            180_000 <= server_version_num < 190_000,
            "PostgreSQL major version is not 18",
        )
        conduct.require(
            "stack:postgres_connection_ceiling",
            max_connections == 100 and reserved_connections == 3,
            "PostgreSQL connection ceiling differs from production",
        )

        port_outcome = run_command(
            deps, [*compose_work, "port", "app", "8000"], timeout=30.0
        )
        conduct.require(
            "stack:app_port",
            port_outcome.ok,
            "app ephemeral port could not be resolved",
        )
        port = _parse_port_output(port_outcome.stdout)
        base_origin = f"http://127.0.0.1:{port}"
        api_base = f"{base_origin}{API_PREFIX}"

        client = deps.http_client_factory(api_base)
        health_deadline = deps.monotonic() + HEALTH_TIMEOUT_SECONDS
        healthy = False
        while deps.monotonic() <= health_deadline:
            try:
                response = await client.get(f"{base_origin}/health")
                if int(getattr(response, "status_code", 0) or 0) == 200:
                    healthy = True
                    break
            except Exception:  # noqa: BLE001 - health is polled until bounded
                pass
            await deps.async_sleep(0.5)
        conduct.require("stack:app_health", healthy, "app /health did not answer 200")

        stack_handle = {
            "compose_base": compose_work,
            "container_ids": container_ids,
            "base_origin": base_origin,
            "api_base": api_base,
        }
        resource_sampler = _ResourceSampler(deps, container_ids)
        await deps.background_call(resource_sampler.sample, "stack_ready")
        pg_before = _read_pg_counters(deps, compose_work)
        duty_before = _duty_window(deps)
        disk_guard.enforce("stack_ready")

        # Login using the synthetic admin credentials from the runner env file.
        username = credentials.get("ADMIN_USERNAME", "")
        password = credentials.get("ADMIN_PASSWORD", "")
        if not username or not password:
            raise ScenarioFailure(
                "qualification_credentials_missing",
                "synthetic admin credentials are missing from the runner env file",
            )
        api = BatchApi(client)
        login_attempts = 1
        try:
            token = await api.login(username, password)
        except RehearsalRefused as error:
            raise ScenarioFailure(
                "login_refused", "synthetic admin login was refused"
            ) from error
        metrics["authentication"] = {
            "login_attempts": login_attempts,
            "token_reused_across_phases_within_cell": True,
            "approved_cells": len(CELL_KINDS),
            "identifier_rate_limit": "5 per identifier per 300 s",
            "rate_limit_retry": False,
            "note": (
                "one login attempt per cell and no retry; five approved cells "
                "perform five attempts in total, exactly the identifier bound, "
                "so a 429 fails the cell honestly"
            ),
        }
        try:
            dashboard_id = await api.create_owned_dashboard(
                token, f"Qualification {cell} {inputs.run_key}"[:100]
            )
        except RehearsalRefused as error:
            raise ScenarioFailure(
                "package_apply_refused", "Theiss package apply was refused"
            ) from error

        capabilities_response = await client.get(
            f"/dashboards/{dashboard_id}/ingestion-batches/capabilities",
            headers=_bearer(token),
        )
        capabilities: Any = None
        if int(getattr(capabilities_response, "status_code", 0) or 0) == 200:
            try:
                body = capabilities_response.json()
                if isinstance(body, Mapping):
                    capabilities = {
                        "max_members": body.get("max_members"),
                        "max_member_compressed_bytes": body.get(
                            "max_member_compressed_bytes"
                        ),
                        "max_total_compressed_bytes": body.get(
                            "max_total_compressed_bytes"
                        ),
                        "accepted_extensions": body.get("accepted_extensions"),
                        "admission_timeout_seconds": body.get(
                            "admission_timeout_seconds"
                        ),
                    }
            except Exception:  # noqa: BLE001 - malformed capabilities is recorded
                capabilities = None
        deviations: list[str] = []
        if capabilities is None:
            deviations.append("api_capabilities_unavailable")
        else:
            for key in (
                "max_members",
                "max_member_compressed_bytes",
                "max_total_compressed_bytes",
                "admission_timeout_seconds",
            ):
                if capabilities.get(key) != EXPECTED_CAPABILITIES[key]:
                    deviations.append(f"api_capability_differs:{key}")
            if (
                list(capabilities.get("accepted_extensions") or [])
                != EXPECTED_CAPABILITIES["accepted_extensions"]
            ):
                deviations.append("api_capability_differs:accepted_extensions")
        deviations.extend([
            (
                "production compose uses stock names DATABASE__DBNAME=bidb and "
                "RQ queue default inside the isolated project; runner context "
                "database/queue names are not wired into production compose"
            ),
            "a shared GitHub-hosted runner is not assumed quiet",
        ])
        environment = {
            "parity": {
                "db_image": observed_images["db"],
                "redis_image": observed_images["redis"],
                "app_image": observed_images["app"],
                "rq_worker_image": observed_images["rq-worker"],
                "declared_limits": dict(PRODUCTION_LIMITS),
                "observed_limits": observed_limits,
                "postgres_version_num": server_version_num,
                "max_connections": max_connections,
                "superuser_reserved_connections": reserved_connections,
                "started_services": list(STARTED_SERVICES),
                "not_started_services": ["nginx", "queue-metrics"],
                "stock_names": {
                    "database": STOCK_DATABASE_NAME,
                    "queue": STOCK_QUEUE_NAME,
                    "runner_database": str(
                        inputs.context.get("resources", {}).get("database_name")
                    ),
                    "runner_queue": str(
                        inputs.context.get("resources", {}).get("queue_name")
                    ),
                },
                "capabilities": capabilities,
                "expected_capabilities": dict(EXPECTED_CAPABILITIES),
                "deviations": deviations,
            },
            "deviations": deviations,
        }
        metrics["environment"] = environment
        resource["queue"] = {
            "depth_samples": [],
            "oldest_wait_ms": {"unavailable": "oldest_job_read_unavailable"},
        }

        queue_depth_samples: list[dict[str, Any]] = []

        if cell == "baseline_1x":
            variant = qf.FixtureVariant.BASE
            batch_summary, publication_timing, _extra = await _publish_variant(
                api,
                token,
                dashboard_id,
                variant=variant,
                published_revision=1,
                name="fresh_1x",
                inputs=inputs,
                deps=deps,
                conduct=conduct,
                disk_guard=disk_guard,
                resource_sampler=resource_sampler,
                compose_base=stack_handle["compose_base"],
                scratch_paths=scratch_paths,
                queue_depth_samples=queue_depth_samples,
            )
            timings["publication"] = publication_timing
            metrics["batch"] = batch_summary
            stored = _read_stored_counts(
                deps, stack_handle["compose_base"], dashboard_id
            )
            _storage_counts_check(
                conduct,
                name="fresh_1x",
                observed=stored,
                expected_rows_per_graph=qf.state_stored_counts(qf.OracleState.FRESH_1X)[
                    "rows_per_graph"
                ],
            )
            metrics["fixture"] = _fixture_metrics(qf.FixtureVariant.BASE)
            full_expected, options_expected = _build_expected_responses(
                dashboard_id, qf.OracleState.FRESH_1X, 1
            )
            full_timing, full_summary = await _measure_shape(
                client,
                token,
                dashboard_id,
                shape="full_dashboard",
                body=qf.FULL_DASHBOARD_REQUEST_BODY,
                expected=full_expected,
                deps=deps,
                conduct=conduct,
                resource_sampler=resource_sampler,
                warmups=qf.READ_WARMUPS,
                samples=qf.READ_MEASURED_SAMPLES,
            )
            options_timing, options_summary = await _measure_shape(
                client,
                token,
                dashboard_id,
                shape="options_only",
                body=qf.OPTIONS_REQUEST_BODY,
                expected=options_expected,
                deps=deps,
                conduct=conduct,
                resource_sampler=resource_sampler,
                warmups=qf.READ_WARMUPS,
                samples=qf.READ_MEASURED_SAMPLES,
            )
            timings["shapes"] = {
                "full_dashboard": full_timing,
                "options_only": options_timing,
            }
            _record_throughput(metrics, timings["shapes"])
            metrics["query"] = {
                "full_dashboard": full_summary,
                "options_only": options_summary,
            }
        elif cell == "read_3x":
            variant = qf.FixtureVariant.TRIPLE
            batch_summary, publication_timing, _extra = await _publish_variant(
                api,
                token,
                dashboard_id,
                variant=variant,
                published_revision=1,
                name="read_3x",
                inputs=inputs,
                deps=deps,
                conduct=conduct,
                disk_guard=disk_guard,
                resource_sampler=resource_sampler,
                compose_base=stack_handle["compose_base"],
                scratch_paths=scratch_paths,
                queue_depth_samples=queue_depth_samples,
            )
            timings["publication"] = publication_timing
            metrics["batch"] = batch_summary
            stored = _read_stored_counts(
                deps, stack_handle["compose_base"], dashboard_id
            )
            _storage_counts_check(
                conduct,
                name="read_3x",
                observed=stored,
                expected_rows_per_graph=qf.state_stored_counts(qf.OracleState.READ_3X)[
                    "rows_per_graph"
                ],
            )
            metrics["fixture"] = _fixture_metrics(qf.FixtureVariant.TRIPLE)
            full_expected, options_expected = _build_expected_responses(
                dashboard_id, qf.OracleState.READ_3X, 1
            )
            full_timing, full_summary = await _measure_shape(
                client,
                token,
                dashboard_id,
                shape="full_dashboard",
                body=qf.FULL_DASHBOARD_REQUEST_BODY,
                expected=full_expected,
                deps=deps,
                conduct=conduct,
                resource_sampler=resource_sampler,
                warmups=qf.READ_WARMUPS,
                samples=qf.READ_MEASURED_SAMPLES,
            )
            options_timing, options_summary = await _measure_shape(
                client,
                token,
                dashboard_id,
                shape="options_only",
                body=qf.OPTIONS_REQUEST_BODY,
                expected=options_expected,
                deps=deps,
                conduct=conduct,
                resource_sampler=resource_sampler,
                warmups=qf.READ_WARMUPS,
                samples=qf.READ_MEASURED_SAMPLES,
            )
            timings["shapes"] = {
                "full_dashboard": full_timing,
                "options_only": options_timing,
            }
            _record_throughput(metrics, timings["shapes"])
            metrics["query"] = {
                "full_dashboard": full_summary,
                "options_only": options_summary,
            }
        elif cell == "fresh":
            variant = qf.FixtureVariant.BASE
            batch_summary, publication_timing, _extra = await _publish_variant(
                api,
                token,
                dashboard_id,
                variant=variant,
                published_revision=1,
                name="fresh_1x",
                inputs=inputs,
                deps=deps,
                conduct=conduct,
                disk_guard=disk_guard,
                resource_sampler=resource_sampler,
                compose_base=stack_handle["compose_base"],
                scratch_paths=scratch_paths,
                queue_depth_samples=queue_depth_samples,
            )
            timings["publication"] = publication_timing
            metrics["batch"] = batch_summary
            stored = _read_stored_counts(
                deps, stack_handle["compose_base"], dashboard_id
            )
            _storage_counts_check(
                conduct,
                name="fresh_1x",
                observed=stored,
                expected_rows_per_graph=qf.state_stored_counts(qf.OracleState.FRESH_1X)[
                    "rows_per_graph"
                ],
            )
            metrics["fixture"] = _fixture_metrics(qf.FixtureVariant.BASE)
            full_expected, options_expected = _build_expected_responses(
                dashboard_id, qf.OracleState.FRESH_1X, 1
            )
            full_timing, full_summary = await _measure_shape(
                client,
                token,
                dashboard_id,
                shape="full_dashboard",
                body=qf.FULL_DASHBOARD_REQUEST_BODY,
                expected=full_expected,
                deps=deps,
                conduct=conduct,
                resource_sampler=resource_sampler,
                warmups=0,
                samples=1,
            )
            options_timing, options_summary = await _measure_shape(
                client,
                token,
                dashboard_id,
                shape="options_only",
                body=qf.OPTIONS_REQUEST_BODY,
                expected=options_expected,
                deps=deps,
                conduct=conduct,
                resource_sampler=resource_sampler,
                warmups=0,
                samples=1,
            )
            timings["shapes"] = {
                "full_dashboard": _single_observation_timing(full_timing["raw_ms"][0]),
                "options_only": _single_observation_timing(options_timing["raw_ms"][0]),
            }
            metrics["query"] = {
                "full_dashboard": full_summary,
                "options_only": options_summary,
            }
        elif cell == "append":
            fresh_summary, fresh_timing, _ = await _publish_variant(
                api,
                token,
                dashboard_id,
                variant=qf.FixtureVariant.BASE,
                published_revision=1,
                name="fresh_1x",
                inputs=inputs,
                deps=deps,
                conduct=conduct,
                disk_guard=disk_guard,
                resource_sampler=resource_sampler,
                compose_base=stack_handle["compose_base"],
                scratch_paths=scratch_paths,
                queue_depth_samples=queue_depth_samples,
            )
            stored_fresh = _read_stored_counts(
                deps, stack_handle["compose_base"], dashboard_id
            )
            _storage_counts_check(
                conduct,
                name="fresh_1x",
                observed=stored_fresh,
                expected_rows_per_graph=qf.state_stored_counts(qf.OracleState.FRESH_1X)[
                    "rows_per_graph"
                ],
            )
            fresh_full, fresh_options = _build_expected_responses(
                dashboard_id, qf.OracleState.FRESH_1X, 1
            )
            fresh_full_timing, _ = await _measure_shape(
                client,
                token,
                dashboard_id,
                shape="full_dashboard_revision_1",
                body=qf.FULL_DASHBOARD_REQUEST_BODY,
                expected=fresh_full,
                deps=deps,
                conduct=conduct,
                resource_sampler=resource_sampler,
                warmups=0,
                samples=1,
            )
            del fresh_options, fresh_full_timing
            append_summary, append_timing, _ = await _publish_variant(
                api,
                token,
                dashboard_id,
                variant=qf.FixtureVariant.APPEND,
                published_revision=2,
                name="append",
                inputs=inputs,
                deps=deps,
                conduct=conduct,
                disk_guard=disk_guard,
                resource_sampler=resource_sampler,
                compose_base=stack_handle["compose_base"],
                scratch_paths=scratch_paths,
                queue_depth_samples=queue_depth_samples,
            )
            metrics["fresh_batch"] = fresh_summary
            metrics["batch"] = append_summary
            timings["publication"] = {
                "fresh_1x": fresh_timing,
                "append": append_timing,
            }
            stored_post = _read_stored_counts(
                deps, stack_handle["compose_base"], dashboard_id
            )
            _storage_counts_check(
                conduct,
                name="post_append",
                observed=stored_post,
                expected_rows_per_graph=qf.state_stored_counts(
                    qf.OracleState.POST_APPEND
                )["rows_per_graph"],
            )
            metrics["fixture"] = _fixture_metrics(
                qf.FixtureVariant.BASE, post_append=True
            )
            post_full, post_options = _build_expected_responses(
                dashboard_id, qf.OracleState.POST_APPEND, 2
            )
            full_timing, full_summary = await _measure_shape(
                client,
                token,
                dashboard_id,
                shape="full_dashboard",
                body=qf.FULL_DASHBOARD_REQUEST_BODY,
                expected=post_full,
                deps=deps,
                conduct=conduct,
                resource_sampler=resource_sampler,
                warmups=0,
                samples=1,
            )
            options_timing, options_summary = await _measure_shape(
                client,
                token,
                dashboard_id,
                shape="options_only",
                body=qf.OPTIONS_REQUEST_BODY,
                expected=post_options,
                deps=deps,
                conduct=conduct,
                resource_sampler=resource_sampler,
                warmups=0,
                samples=1,
            )
            timings["shapes"] = {
                "full_dashboard": _single_observation_timing(full_timing["raw_ms"][0]),
                "options_only": _single_observation_timing(options_timing["raw_ms"][0]),
            }
            metrics["query"] = {
                "full_dashboard": full_summary,
                "options_only": options_summary,
            }
        else:  # concurrent_load
            fresh_summary, fresh_timing, _ = await _publish_variant(
                api,
                token,
                dashboard_id,
                variant=qf.FixtureVariant.BASE,
                published_revision=1,
                name="fresh_1x",
                inputs=inputs,
                deps=deps,
                conduct=conduct,
                disk_guard=disk_guard,
                resource_sampler=resource_sampler,
                compose_base=stack_handle["compose_base"],
                scratch_paths=scratch_paths,
                queue_depth_samples=queue_depth_samples,
            )
            metrics["fresh_batch"] = fresh_summary
            stored_fresh = _read_stored_counts(
                deps, stack_handle["compose_base"], dashboard_id
            )
            _storage_counts_check(
                conduct,
                name="fresh_1x",
                observed=stored_fresh,
                expected_rows_per_graph=qf.state_stored_counts(qf.OracleState.FRESH_1X)[
                    "rows_per_graph"
                ],
            )
            rev1_full, rev1_options = _build_expected_responses(
                dashboard_id, qf.OracleState.FRESH_1X, 1
            )
            rev2_full, rev2_options = _build_expected_responses(
                dashboard_id, qf.OracleState.POST_APPEND, 2
            )
            before_full_timing, _ = await _measure_shape(
                client,
                token,
                dashboard_id,
                shape="snapshot_before_full_dashboard",
                body=qf.FULL_DASHBOARD_REQUEST_BODY,
                expected=rev1_full,
                deps=deps,
                conduct=conduct,
                resource_sampler=resource_sampler,
                warmups=0,
                samples=1,
            )
            before_options_timing, _ = await _measure_shape(
                client,
                token,
                dashboard_id,
                shape="snapshot_before_options_only",
                body=qf.OPTIONS_REQUEST_BODY,
                expected=rev1_options,
                deps=deps,
                conduct=conduct,
                resource_sampler=resource_sampler,
                warmups=0,
                samples=1,
            )
            del before_full_timing, before_options_timing
            metrics["fixture"] = _fixture_metrics(
                qf.FixtureVariant.BASE, post_append=True
            )
            (
                concurrency_result,
                append_summary,
                append_timing,
            ) = await _run_concurrent_load(
                api,
                client,
                token,
                dashboard_id,
                inputs=inputs,
                deps=deps,
                conduct=conduct,
                disk_guard=disk_guard,
                resource_sampler=resource_sampler,
                compose_base=stack_handle["compose_base"],
                scratch_paths=scratch_paths,
                queue_depth_samples=queue_depth_samples,
                rev1_full=rev1_full,
                rev1_options=rev1_options,
                rev2_full=rev2_full,
                rev2_options=rev2_options,
            )
            metrics["batch"] = append_summary
            timings["publication"] = {
                "fresh_1x": fresh_timing,
                "append": append_timing,
            }
            timings["concurrency"] = concurrency_result.pop("timing")
            metrics["concurrency"] = concurrency_result
            stored_post = _read_stored_counts(
                deps, stack_handle["compose_base"], dashboard_id
            )
            _storage_counts_check(
                conduct,
                name="post_append",
                observed=stored_post,
                expected_rows_per_graph=qf.state_stored_counts(
                    qf.OracleState.POST_APPEND
                )["rows_per_graph"],
            )
            after_full_timing, after_full_summary = await _measure_shape(
                client,
                token,
                dashboard_id,
                shape="snapshot_after_full_dashboard",
                body=qf.FULL_DASHBOARD_REQUEST_BODY,
                expected=rev2_full,
                deps=deps,
                conduct=conduct,
                resource_sampler=resource_sampler,
                warmups=0,
                samples=1,
            )
            after_options_timing, after_options_summary = await _measure_shape(
                client,
                token,
                dashboard_id,
                shape="snapshot_after_options_only",
                body=qf.OPTIONS_REQUEST_BODY,
                expected=rev2_options,
                deps=deps,
                conduct=conduct,
                resource_sampler=resource_sampler,
                warmups=0,
                samples=1,
            )
            timings["shapes"] = {
                "full_dashboard": _single_observation_timing(
                    after_full_timing["raw_ms"][0]
                ),
                "options_only": _single_observation_timing(
                    after_options_timing["raw_ms"][0]
                ),
            }
            metrics["query"] = {
                "full_dashboard": after_full_summary,
                "options_only": after_options_summary,
            }

        await deps.background_call(resource_sampler.sample, "after_workload")
        sampler_summary = resource_sampler.summary()
        resource["services"] = sampler_summary["services"]
        resource["sampling"] = {
            **sampler_summary["sampling"],
            "interval_seconds": deps.resource_sample_interval,
            "max_samples_per_phase": RESOURCE_MAX_SAMPLES_PER_PHASE,
            "note": (
                "periodic docker stats sampled in a background thread during "
                "publication, read shapes and concurrency; timed request spans "
                "measure only the client perf_counter around HTTP"
            ),
        }
        resource["database_bytes"] = _read_db_size(deps, stack_handle["compose_base"])
        resource["queue"] = {
            "depth_samples": list(queue_depth_samples),
            "oldest_wait_ms": {"unavailable": "oldest_job_read_unavailable"},
        }
        pg_after = _read_pg_counters(deps, stack_handle["compose_base"])
        metrics["sql"] = {
            "statement_counts": {
                "unavailable": "live HTTP path exposes no per-statement counter"
            },
            "statement_counts_note": (
                "no production instrumentation added; PostgreSQL counter deltas "
                "and response structural counts are recorded instead"
            ),
            "pg_delta": _counter_delta(pg_before or {}, pg_after or {}),
            "pg_before": pg_before,
            "pg_after": pg_after,
        }
        duty_after = _duty_window(deps)
        disk_guard.enforce("before_teardown")
        metrics["storage"] = disk_guard.summary()
        metrics["sql"]["stored_rows_per_graph_expected"] = {
            "baseline_1x": qf.state_stored_counts(qf.OracleState.FRESH_1X)[
                "rows_per_graph"
            ],
            "read_3x": qf.state_stored_counts(qf.OracleState.READ_3X)["rows_per_graph"],
            "fresh": qf.state_stored_counts(qf.OracleState.FRESH_1X)["rows_per_graph"],
            "append": qf.state_stored_counts(qf.OracleState.POST_APPEND)[
                "rows_per_graph"
            ],
            "concurrent_load": qf.state_stored_counts(qf.OracleState.POST_APPEND)[
                "rows_per_graph"
            ],
        }[cell]
    except ScenarioFailure as error:
        failure = error
    except Exception as error:  # noqa: BLE001 - fail closed with sanitized evidence
        failure = ScenarioFailure("unexpected_error", type(error).__name__)
    finally:
        # Teardown and cleanup proof always run, even after a failure.
        try:
            if stack_invoked and compose_base:
                down = run_command(
                    deps,
                    [*compose_base, "down", "-v", "--remove-orphans"],
                    timeout=DOWN_TIMEOUT_SECONDS,
                )
                leftovers: dict[str, bool] = {}
                for kind, argv in (
                    (
                        "containers",
                        [
                            "docker",
                            "ps",
                            "-aq",
                            "--filter",
                            f"label=com.docker.compose.project={inputs.project}",
                        ],
                    ),
                    (
                        "volumes",
                        [
                            "docker",
                            "volume",
                            "ls",
                            "-q",
                            "--filter",
                            f"label=com.docker.compose.project={inputs.project}",
                        ],
                    ),
                    (
                        "networks",
                        [
                            "docker",
                            "network",
                            "ls",
                            "-q",
                            "--filter",
                            f"label=com.docker.compose.project={inputs.project}",
                        ],
                    ),
                ):
                    check = run_command(deps, argv, timeout=30.0)
                    leftovers[kind] = bool(check.ok and not check.stdout.strip())
                cleanup = {
                    "passed": bool(down.ok and all(leftovers.values())),
                    "containers_absent": leftovers["containers"],
                    "volumes_absent": leftovers["volumes"],
                    "networks_absent": leftovers["networks"],
                    "down_ok": down.ok,
                    "scratch_removed": False,
                    "note": "compose teardown proved by project labels",
                }
            else:
                cleanup = {
                    "passed": True,
                    "containers_absent": True,
                    "volumes_absent": True,
                    "networks_absent": True,
                    "down_ok": True,
                    "scratch_removed": False,
                    "note": "no stack started",
                }
            remaining: list[Path] = []
            for path in scratch_paths:
                try:
                    if path.exists():
                        path.unlink()
                except OSError:
                    remaining.append(path)
            cleanup["scratch_removed"] = not any(
                path.exists() for path in scratch_paths
            )
            if remaining:
                cleanup["scratch_removed"] = False
            if not cleanup["scratch_removed"]:
                cleanup["passed"] = False
            if not cleanup["passed"]:
                conduct.record(
                    "cleanup:absence",
                    False,
                    "owned compose resources or scratch were not removed",
                )
            else:
                conduct.record("cleanup:absence", True)
            oracles["cleanup"] = cleanup
            resource["cleanup"] = cleanup
        except Exception:  # noqa: BLE001 - cleanup failure is sanitized
            cleanup["passed"] = False
            cleanup["note"] = "cleanup_probe_failed"
            oracles["cleanup"] = cleanup
            resource["cleanup"] = cleanup
            conduct.record("cleanup:absence", False, "cleanup proof failed")
        finally:
            if client is not None:
                try:
                    await client.aclose()
                except Exception:  # noqa: BLE001 - best-effort close
                    pass

    if disk_guard is not None and "storage" not in metrics:
        metrics["storage"] = disk_guard.summary()
    if failure is not None:
        failure_check = f"failure:{failure.code}"
        if not any(check["name"] == failure_check for check in conduct.checks):
            conduct.record(failure_check, False, failure.detail)
        status = "failed"
    elif conduct.failed() or not cleanup.get("passed", False):
        status = "failed"
    else:
        status = "passed"

    # Noise and target status are computed even for failed cells from available evidence.
    try:
        noise, targets = await _noise_and_targets(
            conduct,
            deps,
            shapes=timings.get("shapes", {}),
            duty_before=duty_before,
            duty_after=duty_after,
            include_dia_target=cell in ("baseline_1x", "read_3x"),
        )
        metrics["targets"] = targets
    except ScenarioFailure:
        noise = {**noise, "capacity_claim": "none"}
    oracles["correctness"] = {
        "passed": bool(not conduct.failed()) and failure is None,
        "checks": conduct.checks,
    }
    timings["uncertainty"] = {
        "method": "observed_spread_chronological_and_pair_interleaved_aa",
        "noise_status": noise.get("status"),
        "noise_rejected": bool(noise.get("rejected")),
        "comparison_permitted": False,
        "note": (
            "initial reference only; noise rejection is recorded as uncertainty "
            "and does not change exact-oracle correctness; no capacity extrapolation"
        ),
    }
    metrics.setdefault(
        "throughput", {"requests_per_s": None, "rows_per_s": None, "bytes_per_s": None}
    )
    if cell == "concurrent_load" and "concurrency" in metrics:
        throughput = metrics["concurrency"].get("throughput")
        if isinstance(throughput, Mapping):
            metrics["throughput"] = dict(throughput)
    metrics["capacity_claim"] = "none"
    notes = list(conduct.notes)
    for note in (
        "DIA 200 ms p95 is measured only on the bounded fixture and is not comparable to the 269,892-row documented shape",
        "OBJ-011 10x/30 s and exact cardinality refusal remain unmeasured; production caps are unchanged",
        "cardinality/period growth, overlap confirmation, repeated APPEND, soak and export/render/Apply are unmeasured",
        "live SQL statement counts are unavailable; PostgreSQL counter deltas and response structural counts are recorded",
        "task 362 remains blocked; capacity_claim is none",
    ):
        if note not in notes:
            notes.append(note)
    if noise.get("rejected"):
        rejected_note = (
            "noise status rejected: A/A or host duty-cycle drift exceeded the 5% "
            "comparison threshold; comparison_permitted remains false and exact "
            "initial-reference evidence is unchanged"
        )
        if rejected_note not in notes:
            notes.append(rejected_note)
    resource["host_duty_cycle"] = noise.get("host_duty_cycle", {"available": False})
    resource["storage"] = metrics.get("storage", {})
    try:
        document = qf.build_cell_result(
            cell=cell,
            status=status,
            metrics=metrics,
            oracles=oracles,
            timings=timings,
            resource=resource,
            notes=notes,
            blockers=[],
            noise=noise,
            secrets=shadow_secrets,
        )
    except qf.CellResultError:
        # A result that cannot be built cannot be written; nonzero exit.
        return 2, None
    try:
        qf.write_cell_result(output_path, document)
    except qf.CellResultError:
        return 1, None
    return 0, document


def _fixture_metrics(
    variant: qf.FixtureVariant, *, post_append: bool = False
) -> dict[str, Any]:
    spec = qf.variant_spec(variant)
    stored = qf.expected_stored_counts(variant, post_append=post_append)
    return {
        "variant": variant.value,
        "facts": spec.facts,
        "facts_per_member": spec.facts_per_member,
        "stored_rows_per_graph": stored["rows_per_graph"],
        "stored_rows_total": stored["total_rows"],
        "distinct": qf.expected_distinct_counts(variant),
        "axis_label": spec.labels,
    }


def _record_throughput(
    metrics: dict[str, Any], shapes: Mapping[str, Mapping[str, Any]]
) -> None:
    requests = sum(int(shape.get("n", 0)) for shape in shapes.values())
    total_ms = sum(
        sum(float(value) for value in shape.get("raw_ms", []))
        for shape in shapes.values()
    )
    requests_per_s = (
        round(requests / (total_ms / 1000.0), 3) if total_ms > 0 and requests else None
    )
    metrics["throughput"] = {
        "requests_per_s": requests_per_s,
        "rows_per_s": None,
        "bytes_per_s": None,
        "scope": "measured client-side request wall time only",
    }


async def _run_concurrent_load(
    api: BatchApi,
    client: Any,
    token: str,
    dashboard_id: UUID,
    *,
    inputs: ScenarioInputs,
    deps: ScenarioDeps,
    conduct: Conduct,
    disk_guard: _DiskGuard,
    resource_sampler: _ResourceSampler,
    compose_base: Sequence[str],
    scratch_paths: list[Path],
    queue_depth_samples: list[dict[str, Any]],
    rev1_full: Mapping[str, Any],
    rev1_options: Mapping[str, Any],
    rev2_full: Mapping[str, Any],
    rev2_options: Mapping[str, Any],
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Seed fresh 1x, publish append while four bounded readers run."""
    variant = qf.FixtureVariant.APPEND
    members = qf.generate_members(variant)
    filenames = [filename for filename, _payload in members]
    payloads: dict[str, bytes] = {}
    for filename, payload in members:
        scratch = (
            inputs.staging_dir / f"{inputs.cell}-{inputs.run_key}-{variant}-{filename}"
        )
        scratch.parent.mkdir(parents=True, exist_ok=True)
        scratch.write_bytes(payload)
        scratch_paths.append(scratch)
        payloads[filename] = payload
    disk_guard.enforce("before_concurrent_append")

    async with _BackgroundResourceMonitor(
        resource_sampler, deps, stage="concurrent_load:append_upload_finalize"
    ):
        try:
            created = await api.create_batch(token, dashboard_id, filenames)
        except RehearsalRefused as error:
            raise ScenarioFailure(
                "batch_create_refused", "append batch creation was refused"
            ) from error
        batch_id = str(created.get("id") or "")
        created_members = created.get("members")
        if (
            not batch_id
            or not isinstance(created_members, list)
            or len(created_members) != len(members)
        ):
            raise ScenarioFailure(
                "batch_create_invalid",
                "append batch creation returned an unexpected shape",
            )
        queue_depth_samples.append({
            "stage": "concurrent_load:after_create",
            "depth": await deps.background_call(_read_queue_depth, deps, compose_base),
        })
        upload_ms = 0.0
        for member, (filename, _payload) in zip(created_members, members, strict=True):
            upload_started = deps.perf_counter()
            try:
                await api.upload_member(
                    token,
                    dashboard_id,
                    batch_id,
                    str(member.get("id") or ""),
                    filename,
                    payloads[filename],
                )
            except RehearsalRefused as error:
                raise ScenarioFailure(
                    "member_upload_refused", "append member upload was refused"
                ) from error
            upload_ms += (deps.perf_counter() - upload_started) * 1000.0
        queue_depth_samples.append({
            "stage": "concurrent_load:after_upload",
            "depth": await deps.background_call(_read_queue_depth, deps, compose_base),
        })
        finalize_started = deps.perf_counter()
        try:
            await api.finalize(token, dashboard_id, batch_id)
        except RehearsalRefused as error:
            raise ScenarioFailure(
                "batch_finalize_refused", "append batch finalize was refused"
            ) from error
        finalize_ms = (deps.perf_counter() - finalize_started) * 1000.0
    queue_depth_samples.append({
        "stage": "concurrent_load:after_finalize",
        "depth": await deps.background_call(_read_queue_depth, deps, compose_base),
    })
    disk_guard.enforce("concurrent_append_finalized")

    terminal_state: dict[str, Any] = {"done": False, "at": 0.0}

    def on_status(current: str) -> None:
        if current in _TERMINAL_BATCH_STATUSES and not terminal_state["done"]:
            terminal_state["done"] = True
            terminal_state["at"] = deps.monotonic()

    def poll_queue() -> Any:
        depth = _read_queue_depth(deps, compose_base)
        queue_depth_samples.append({"stage": "concurrent_load:poll", "depth": depth})
        return depth

    client_results: list[dict[str, Any]] = []

    async def reader(index: int) -> None:
        latencies: list[float] = []
        requests = 0
        bytes_total = 0
        rows_total = 0
        errors: list[str] = []
        revision_counts = {"revision_1": 0, "revision_2": 0}
        while requests < qf.CONCURRENCY_MAX_REQUESTS_PER_CLIENT:
            if (
                terminal_state["done"]
                and deps.monotonic() >= terminal_state["at"] + CONCURRENCY_GRACE_SECONDS
            ):
                break
            shape_index = (requests + index) % 2
            if shape_index == 0:
                shape_name = "full_dashboard"
                body = qf.FULL_DASHBOARD_REQUEST_BODY
                expected_rev1, expected_rev2 = rev1_full, rev2_full
            else:
                shape_name = "options_only"
                body = qf.OPTIONS_REQUEST_BODY
                expected_rev1, expected_rev2 = rev1_options, rev2_options
            result = await _timed_query(client, token, dashboard_id, body, deps)
            requests += 1
            if result.failure is not None:
                errors.append(f"{shape_name}:{result.failure}")
                if len(errors) >= 4:
                    break
                continue
            if result.status_code != 200:
                errors.append(f"{shape_name}:status_{result.status_code}")
                if len(errors) >= 4:
                    break
                continue
            assert result.payload is not None
            diffs1 = qf.compare_query_response(expected_rev1, result.payload, limit=2)
            diffs2 = qf.compare_query_response(expected_rev2, result.payload, limit=2)
            if not diffs1:
                revision_counts["revision_1"] += 1
            elif not diffs2:
                revision_counts["revision_2"] += 1
            else:
                errors.append(
                    f"{shape_name}:unmatched_generation:{diffs1[0] if diffs1 else diffs2[0]}"
                )
                if len(errors) >= 4:
                    break
                continue
            latencies.append(result.elapsed_ms)
            bytes_total += result.body_bytes
            rows_value = result.payload.get("total_returned_rows")
            if isinstance(rows_value, int) and not isinstance(rows_value, bool):
                rows_total += rows_value
        client_results.append({
            "client": f"client-{index + 1}",
            "requests": requests,
            "errors": errors,
            "latency_samples_ms": [round(value, 3) for value in latencies],
            "stats": qf.run_stats(latencies),
            "bytes_total": bytes_total,
            "rows_total": rows_total,
            "revision_counts": revision_counts,
        })

    started = deps.monotonic()
    poll_result: dict[str, Any] = {}
    poll_error: ScenarioFailure | None = None

    async def poller() -> None:
        nonlocal poll_result, poll_error
        try:
            status, timing = await _poll_batch(
                api,
                token,
                dashboard_id,
                batch_id,
                deps,
                timeout=POLL_TIMEOUT_SECONDS,
                queue_sampler=poll_queue,
                on_status=on_status,
            )
            poll_result = {"status": status, "timing": timing}
        except ScenarioFailure as error:
            poll_error = error
            terminal_state["done"] = True
            terminal_state["at"] = deps.monotonic()

    async with _BackgroundResourceMonitor(
        resource_sampler, deps, stage="concurrent_load"
    ):
        await asyncio.gather(
            poller(), *(reader(index) for index in range(qf.CONCURRENCY_CLIENT_COUNT))
        )
    wall_seconds = max(0.0, deps.monotonic() - started)
    if poll_error is not None:
        raise poll_error
    if not poll_result:
        raise ScenarioFailure(
            "concurrency_poll_missing", "append poll produced no terminal status"
        )
    append_status = poll_result["status"]
    append_summary = _verify_batch_status(
        conduct,
        append_status,
        variant=variant,
        published_revision=2,
        name="append",
    )
    poll_timing = poll_result["timing"]
    append_timing = {
        "upload_ms": round(upload_ms, 3),
        "finalize_ms": round(finalize_ms, 3),
        "queue_wait_ms": poll_timing["queue_wait_ms"],
        "publish_ms": poll_timing["publish_ms"],
        "queue_wait_method": poll_timing["queue_wait_method"],
        "statuses": poll_timing["statuses"],
        "stage_spans": _stage_spans(append_status),
    }

    total_requests = sum(int(item["requests"]) for item in client_results)
    error_count = sum(len(item["errors"]) for item in client_results)
    all_latencies: list[float] = []
    all_bytes = 0
    all_rows = 0
    revision_totals = {"revision_1": 0, "revision_2": 0}
    for item in client_results:
        all_latencies.extend(float(value) for value in item["latency_samples_ms"])
        all_bytes += int(item["bytes_total"])
        all_rows += int(item["rows_total"])
        for key in revision_totals:
            revision_totals[key] += int(item["revision_counts"][key])
    for item in client_results:
        item["errors"] = item["errors"][:8]
    conduct.record(
        "concurrency:responses_exact",
        error_count == 0,
        "every concurrent response must be 200 and match a pinned revision snapshot",
    )
    conduct.require(
        "concurrency:responses_present",
        total_requests > 0 and len(client_results) == qf.CONCURRENCY_CLIENT_COUNT,
        "concurrent readers produced no bounded request evidence",
    )
    aggregate_stats = qf.run_stats(all_latencies)
    throughput = {
        "requests_per_s": (
            round(total_requests / wall_seconds, 3) if wall_seconds > 0 else None
        ),
        "rows_per_s": (round(all_rows / wall_seconds, 3) if wall_seconds > 0 else None),
        "bytes_per_s": (
            round(all_bytes / wall_seconds, 3) if wall_seconds > 0 else None
        ),
        "scope": "bounded 4-client window; no sustained/soak claim",
    }
    concurrency_result = {
        "clients": [
            {
                "client": item["client"],
                "requests": item["requests"],
                "errors": item["errors"],
                "stats": item["stats"],
                "revision_counts": item["revision_counts"],
            }
            for item in client_results
        ],
        "total_requests": total_requests,
        "error_count": error_count,
        "revision_counts": revision_totals,
        "aggregate_stats": aggregate_stats,
        "throughput": throughput,
        "window_seconds": round(wall_seconds, 3),
        "mixed_generation_detected": error_count > 0,
        "timing": {
            "n": len(all_latencies),
            "raw_ms": [round(value, 3) for value in all_latencies],
            **aggregate_stats,
        },
    }
    return concurrency_result, append_summary, append_timing


def main(
    argv: Sequence[str] | None = None,
    *,
    deps: ScenarioDeps | None = None,
) -> int:
    parser = argparse.ArgumentParser(
        description="Task 510 approved first-stage qualification cell scenario"
    )
    parser.add_argument("--cell", required=True)
    parsed = parser.parse_args(list(argv) if argv is not None else None)
    exit_code, _document = asyncio.run(run_cell_async(parsed.cell, deps=deps))
    if exit_code != 0:
        sys.stderr.write("first-stage scenario: result could not be written\n")
    return exit_code


if __name__ == "__main__":  # pragma: no cover - CLI entry
    raise SystemExit(main())
