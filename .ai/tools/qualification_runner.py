"""Canonical callable runner for the approved performance qualification lane.

Authority and approved scope
----------------------------
This tool implements the manual GitHub Actions lane admitted by the Product
Owner in `.ai/research/519-po-capacity-decision.md` and corrected by the PO
clarification of 2026-12-20

* standard GitHub-hosted Actions runner only (``ubuntu-24.04``), after a short
  suitability check; no dedicated/self-hosted runner is procured;
* explicit manual ``workflow_dispatch`` by the Product Owner; agents never
  push, dispatch or rerun hosted jobs;
* the **corrected revision alone** is qualified with a pinned manifest and a
  disposable origin. PERF-03 does not check out or compare a previous
  revision; the regression comparison suite belongs to task 515, which can
  call this runner once per revision. Task 515 extends this runner with an
  event-neutral callable entry point: the caller declares the lane and event
  identity explicitly (``manual_dispatch`` keeps every original manual
  ``workflow_dispatch`` check; ``pull_request`` binds head, base and merge ref;
  ``schedule`` binds the scheduled ref; ``release`` binds an approved release
  ref) and may select the bounded ``read_options`` scenario group, or the
  bounded single-cell exceeded-cell confirmation groups
  ``read_options_baseline_1x`` / ``read_options_read_3x`` (PERF-R27), without
  changing the approved manifest contract or widening the approved cell set;
* a bounded synthetic suitability smoke (task 520) and a first-stage mode
  contract for the approved 60-90 minute campaign cells (task 510 owns the
  real harness/fixture implementation);
* production-parity pins from ``docker/docker-compose.yml``: PostgreSQL 18
  image digest, Redis 7.4 image digest and the declared db/app/rq-worker/redis
  container limits. ``docker/docker-compose.qualification.yml`` only redirects
  disposable secret mounts and adds ownership labels;
* disk limits derived from *actually measured* usable space on the runner; the
  runner fails closed when the requested mode cannot fit. The rejected 20 GiB
  free-space floor and 10 GiB temporary-storage proposal are not used;
* a declared noise-rejection rule (drift above 5 % rejects comparison) backed
  by an A/A probe and a host duty-cycle probe. Smoke numbers are never capacity
  evidence.

Exit contract
-------------
``0`` every requested cell passed and cleanup was proved;
``1`` a qualification cell, oracle, cleanup or noise check failed;
``2`` unavailable/unsuitable: prerequisites, disk/CPU/memory envelope, runner
      policy, revision identity or production parity refused the run;
``3`` usage or manifest/input validation error;
``4`` blocked on a specific missing input owned by another task (for example
      a first-stage cell whose 510-owned scenario command is not in the
      manifest, or a missing first-stage manifest).

The result documents contain no credentials, no raw private data and no
absolute host paths. Synthetic disposable credentials are generated per run,
written only to run-scoped files, and removed before the runner exits.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import platform
import re
import secrets
import shutil
import stat
import subprocess
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

SCHEMA_VERSION = "mkobi.qualification-result/v1"
SUITABILITY_SCHEMA_VERSION = "mkobi.qualification-suitability/v1"
MANIFEST_SCHEMA_VERSION = "mkobi.qualification-manifest/v1"
OWNERSHIP_SCHEMA_VERSION = "mkobi.qualification-ownership/v1"
OWNERSHIP_MARKER_NAME = ".qualification-ownership.json"
CELL_RESULT_SCHEMA_VERSION = "mkobi.qualification-cell/v1"
CELL_CONTEXT_SCHEMA_VERSION = "mkobi.qualification-cell-context/v1"

WORKFLOW_NAME = "performance-qualification"
WORKFLOW_FILE = ".github/workflows/performance-qualification.yml"
PRODUCTION_COMPOSE = Path("docker/docker-compose.yml")
QUALIFICATION_OVERRIDE = Path("docker/docker-compose.qualification.yml")

# Production parity pins, byte-for-byte from docker/docker-compose.yml.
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

# Approved first-stage cells from the PO decision (Q2), in canonical order.
APPROVED_FIRST_STAGE_CELLS: tuple[str, ...] = (
    "baseline_1x",
    "read_3x",
    "fresh",
    "append",
    "concurrent_load",
)
FIRST_STAGE_CELL_KINDS: dict[str, str] = {
    "baseline_1x": "read",
    "read_3x": "read",
    "fresh": "publication",
    "append": "publication",
    "concurrent_load": "concurrency",
}
APPROVED_FIRST_STAGE_BUDGET_SECONDS = (3600, 5400)

# Event-neutral callable lanes. The manual dispatch lane keeps every check of
# the original Product-Owner manual qualification contract; the other lanes are
# explicit caller-supplied identities used by the bounded PR lane (516) and the
# scheduled/release lane (522) against this same single-revision executor.
LANE_MANUAL_DISPATCH = "manual_dispatch"
LANE_PULL_REQUEST = "pull_request"
LANE_SCHEDULE = "schedule"
LANE_RELEASE = "release"
CALLABLE_LANES: tuple[str, ...] = (
    LANE_MANUAL_DISPATCH,
    LANE_PULL_REQUEST,
    LANE_SCHEDULE,
    LANE_RELEASE,
)
LANE_EVENTS: dict[str, tuple[str, ...]] = {
    LANE_MANUAL_DISPATCH: ("workflow_dispatch",),
    LANE_PULL_REQUEST: ("pull_request",),
    LANE_SCHEDULE: ("schedule",),
    LANE_RELEASE: ("release", "workflow_dispatch"),
}
_PULL_REQUEST_REF_RE = re.compile(r"^refs/pull/[0-9]+/merge$")
_SCHEDULE_REF_RE = re.compile(r"^refs/heads/[A-Za-z0-9][A-Za-z0-9._/-]*$")
_RELEASE_REF_RE = re.compile(r"^refs/(?:tags|heads)/[A-Za-z0-9][A-Za-z0-9._/-]*$")
RAW_LANE_REF_INPUT_MAX_CHARS = 4096

# Bounded scenario groups select approved first-stage cells without changing
# the approved manifest contract: every approved cell is still declared, and
# cells outside the selected group are reported as `not_selected` with the
# selection recorded rather than executed or counted as blocked.
SCENARIO_GROUP_ALL = "all"
SCENARIO_GROUP_READ_OPTIONS = "read_options"
# Bounded single-cell groups for the PERF-R27 exceeded-cell-only confirmation
# attempt 2: every group stays a subset of the approved first-stage cells and
# of the bounded read/options group; the manifest and mode budgets are
# unchanged.
SCENARIO_GROUP_READ_OPTIONS_BASELINE_1X = "read_options_baseline_1x"
SCENARIO_GROUP_READ_OPTIONS_READ_3X = "read_options_read_3x"
SCENARIO_GROUPS: dict[str, tuple[str, ...]] = {
    SCENARIO_GROUP_ALL: APPROVED_FIRST_STAGE_CELLS,
    SCENARIO_GROUP_READ_OPTIONS: ("baseline_1x", "read_3x"),
    SCENARIO_GROUP_READ_OPTIONS_BASELINE_1X: ("baseline_1x",),
    SCENARIO_GROUP_READ_OPTIONS_READ_3X: ("read_3x",),
}

NOISE_MAX_DRIFT_FRACTION = 0.05

# Report-only host-side throughput probe measured around each cell scenario.
# It is symmetric (the runner executes from the PR checkout), cheap, bounded,
# non-gating and never changes the 5 % noise rule or any qualification verdict.
HOST_PROBE_METHOD = "integer_loop_ops_per_second"
HOST_PROBE_ITERATIONS = 50_000

SMOKE_WARMUP_SAMPLES = 2
SMOKE_MEASURED_SAMPLES = 7
SMOKE_PROBE_ROWS = 2000
SMOKE_PROBE_EXPECTED_SUM = SMOKE_PROBE_ROWS * (SMOKE_PROBE_ROWS + 1) // 2

MIB = 1024 * 1024
GIB = 1024 * MIB

# Host-run-only files (env/context) stay private. The two Redis bind-mount
# sources must be readable by the intended container identity: the Redis 7.4
# Alpine entrypoint drops to the `redis` user and only chowns paths under its
# working directory, and the non-root app/worker user reads the mounted raw
# password. The run-scoped secret directory remains host-private (0700) and
# the synthetic values are never logged or uploaded.
PRIVATE_FILE_MODE = 0o600
CONTAINER_READABLE_SECRET_MODE = 0o644

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_UNAVAILABLE = 2
EXIT_USAGE = 3
EXIT_BLOCKED = 4

_SHA_RE = re.compile(r"^[0-9a-f]{40}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_RUN_KEY_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")
_INVOCATION_TOKEN_RE = re.compile(r"^[0-9a-f]{64}$")
_MANIFEST_SEGMENT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_MANIFEST_SUFFIXES = (".json", ".yaml", ".yml")

# Raw input bounds shared with the workflow dispatch validator. Bounds apply
# to the raw argument before trimming, so padded input cannot bypass them.
RAW_MODE_MAX_CHARS = 64
RAW_SHA_INPUT_MAX_CHARS = 4096
RAW_MANIFEST_INPUT_MAX_CHARS = 4096
RAW_INVOCATION_TOKEN_MAX_CHARS = 1024
STRIPPED_MANIFEST_PATH_MAX_CHARS = 1024
MAX_SUITABILITY_REPORT_BYTES = 2 * 1024 * 1024
MAX_SUITABILITY_REPORT_DEPTH = 64
MAX_MANIFEST_BYTES = 512 * 1024
MAX_MANIFEST_DEPTH = 64
MAX_SCENARIO_RESULT_BYTES = 1024 * 1024
MAX_SCENARIO_RESULT_DEPTH = 64
# Structured integers stay below Python's minimum configurable decimal
# int-to-string limit (640 digits), including sign margin, so accepted
# evidence always serializes even with a reduced active limit.
MAX_STRUCTURED_INT_DIGITS = 512
_STRUCTURED_INT_MAGNITUDE = 10**MAX_STRUCTURED_INT_DIGITS
MAX_SAFE_METRIC_INT = (1 << 63) - 1
# A single synthetic query timing sample beyond this declared bound is
# treated as unavailable evidence rather than accepted into statistics.
MAX_TIMING_SAMPLE_MS = 60 * 60 * 1000
MAX_MANIFEST_EXPANDED_BYTES = MAX_MANIFEST_BYTES
MAX_MANIFEST_EXPANDED_NODES = 100_000
MAX_SUITABILITY_REPORT_EXPANDED_BYTES = 2 * MAX_SUITABILITY_REPORT_BYTES
MAX_SUITABILITY_REPORT_EXPANDED_NODES = 1_000_000
MAX_SCENARIO_RESULT_EXPANDED_BYTES = 2 * MAX_SCENARIO_RESULT_BYTES
MAX_SCENARIO_RESULT_EXPANDED_NODES = 500_000
MAX_MANIFEST_RETAINED_BYTES = 2 * 1024 * 1024
MAX_RESULT_ARTIFACT_BYTES = 16 * 1024 * 1024
_COMPOSE_VAR_RE = re.compile(
    r"^\$\{([A-Za-z_][A-Za-z0-9_]*)"
    r"(?:(:?-)([^}]*)|(:?\?)([^}]*))?\}$"
)


@dataclass(frozen=True)
class ModeSettings:
    """Bounded resource and time envelope for one approved mode.

    The smoke shares the first-stage resource envelope so a smoke pass is a
    suitability statement for the approved 60-90 minute campaign: measured
    disk reserve and scratch budget are derived from actual free space, and
    both modes require a runner that can host the production-parity limits.
    """

    mode: str
    wall_budget_seconds: int
    min_free_disk_bytes: int
    min_scratch_bytes: int
    max_scratch_bytes: int
    min_memory_total_bytes: int
    min_memory_available_bytes: int
    min_cpu_count: int
    warmup_samples: int | None = None
    measured_samples: int | None = None


MODE_SETTINGS: dict[str, ModeSettings] = {
    "smoke": ModeSettings(
        mode="smoke",
        wall_budget_seconds=900,
        min_free_disk_bytes=6 * GIB,
        min_scratch_bytes=1 * GIB,
        max_scratch_bytes=3 * GIB,
        min_memory_total_bytes=6 * GIB,
        min_memory_available_bytes=4 * GIB,
        min_cpu_count=2,
        warmup_samples=SMOKE_WARMUP_SAMPLES,
        measured_samples=SMOKE_MEASURED_SAMPLES,
    ),
    "first-stage": ModeSettings(
        mode="first-stage",
        wall_budget_seconds=5400,
        min_free_disk_bytes=6 * GIB,
        min_scratch_bytes=1 * GIB,
        max_scratch_bytes=3 * GIB,
        min_memory_total_bytes=6 * GIB,
        min_memory_available_bytes=4 * GIB,
        min_cpu_count=2,
    ),
}


class UsageError(ValueError):
    """Invalid CLI shape, mode, SHA or manifest."""


class ManifestError(UsageError):
    """Malformed first-stage manifest."""


class SuitabilityReportError(UsageError):
    """Structured refusal of a malformed, unreadable or unsupported report."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(message)


class _RunAbort(RuntimeError):
    """One qualification step failed; cleanup still runs."""


ProcessRunner = Callable[
    [Sequence[str], Path | None, Mapping[str, str] | None, float | None],
    tuple[int, str, str],
]


@dataclass(frozen=True)
class CommandOutcome:
    """One subprocess outcome without exposing raw output unless needed."""

    returncode: int | None
    stdout: str = ""
    stderr: str = ""
    unavailable: str | None = None
    # True when a child may have started, False only for confirmed pre-spawn
    # launch failures, None when ambiguous.
    launch_started: bool | None = None

    @property
    def ok(self) -> bool:
        return self.unavailable is None and self.returncode == 0


@dataclass(frozen=True)
class MemoryInfo:
    """Total and available host memory in bytes."""

    total_bytes: int
    available_bytes: int | None = None


@dataclass(frozen=True)
class DutyCycleProbe:
    """Two-window host duty-cycle probe used by the noise rule."""

    busy_fractions: tuple[float, ...]
    steal_fractions: tuple[float, ...]
    drift_fraction: float
    max_busy_fraction: float
    max_steal_fraction: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "busy_fractions": list(self.busy_fractions),
            "steal_fractions": list(self.steal_fractions),
            "drift_fraction": round(self.drift_fraction, 6),
            "max_busy_fraction": round(self.max_busy_fraction, 6),
            "max_steal_fraction": round(self.max_steal_fraction, 6),
        }


@dataclass
class RunnerDeps:
    """Injectable seams; production defaults call real processes and probes."""

    process_runner: ProcessRunner = field(
        default_factory=lambda: _default_process_runner
    )
    disk_usage: Callable[[Path], Any] = field(default_factory=lambda: shutil.disk_usage)
    memory_reader: Callable[[], MemoryInfo | None] = field(
        default_factory=lambda: _read_host_memory
    )
    cpu_counter: Callable[[], int | None] = field(default_factory=lambda: os.cpu_count)
    duty_cycle_reader: Callable[[], DutyCycleProbe | None] = field(
        default_factory=lambda: _read_host_duty_cycle
    )
    secret_factory: Callable[[], str] = field(
        default_factory=lambda: lambda: secrets.token_hex(32)
    )
    env: Mapping[str, str] = field(default_factory=lambda: os.environ)
    monotonic: Callable[[], float] = field(default_factory=lambda: time.monotonic)


@dataclass(frozen=True)
class LaneIdentity:
    """Explicit caller-supplied lane and event identity for one invocation.

    ``manual_dispatch`` defaults to the original ``workflow_dispatch`` manual
    lane. ``pull_request`` binds a PR head, base and merge ref; ``schedule``
    binds the scheduled default-branch ref; ``release`` binds an approved
    release ref. The runner never infers a lane from the environment: the
    caller declares it and the live GitHub context is checked against it.
    """

    lane: str = LANE_MANUAL_DISPATCH
    event_name: str = "workflow_dispatch"
    lane_ref: str | None = None
    base_sha: str | None = None
    head_sha: str | None = None
    merge_sha: str | None = None

    def to_dict(self) -> dict[str, Any]:
        document: dict[str, Any] = {
            "lane": self.lane,
            "event_name": self.event_name,
        }
        if self.lane_ref is not None:
            document["ref"] = self.lane_ref
        if self.base_sha is not None:
            document["base_sha"] = self.base_sha
        if self.head_sha is not None:
            document["head_sha"] = self.head_sha
        if self.merge_sha is not None:
            document["merge_sha"] = self.merge_sha
        return document


@dataclass(frozen=True)
class ReferenceBinding:
    """Authorized base-arm binding to the verified protected reference."""

    base_sha: str
    reference_sha256: str
    manifest_path: str
    manifest_sha256: str

    def to_dict(self) -> dict[str, str]:
        return {
            "base_sha": self.base_sha,
            "reference_sha256": self.reference_sha256,
            "manifest_path": self.manifest_path,
            "manifest_sha256": self.manifest_sha256,
        }


@dataclass(frozen=True)
class QualificationRequest:
    """Validated invocation of the approved single-revision lane."""

    mode: str
    revision_sha: str
    workflow_sha: str | None
    origin: Path
    manifest: Path | None
    runner_policy: str
    repo_root: Path
    scratch_root: Path
    run_key: str
    invocation_token: str
    lane: LaneIdentity = field(
        default_factory=lambda: LaneIdentity(
            lane=LANE_MANUAL_DISPATCH, event_name="workflow_dispatch"
        )
    )
    scenario_group: str = SCENARIO_GROUP_ALL
    reference_binding: ReferenceBinding | None = None


@dataclass(frozen=True)
class FirstStageCell:
    """One declared first-stage cell; scenario execution is owned by 510."""

    name: str
    kind: str
    samples: int | None
    scenario: dict[str, Any] | None


@dataclass(frozen=True)
class FirstStageManifest:
    """Validated first-stage manifest plus its repo-relative path and digest."""

    document: dict[str, Any]
    path: str
    sha256: str
    budget_seconds: int
    cells: tuple[FirstStageCell, ...]


@dataclass(frozen=True)
class RevisionPlan:
    """Run-scoped disposable identities for the corrected revision."""

    sha: str
    origin: Path
    project: str
    secret_dir_name: str
    secret_dir: Path
    database_name: str
    queue_name: str
    run_dir: Path
    staging_dir: Path
    env_file: Path


@dataclass(frozen=True)
class DiskTargets:
    """Filesystems whose headroom the qualification envelope depends on."""

    scratch: Path
    docker_data: Path | None
    docker_reason: str | None = None


# --- Process and seam defaults ----------------------------------------------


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
    stdout = (completed.stdout or b"").decode("utf-8")
    stderr = (completed.stderr or b"").decode("utf-8")
    return completed.returncode, stdout, stderr


def _run(
    deps: RunnerDeps,
    argv: Sequence[str],
    *,
    cwd: Path | None = None,
    env: Mapping[str, str] | None = None,
    timeout: float = 60.0,
) -> CommandOutcome:
    """Execute one command through the injected process seam."""
    try:
        returncode, stdout, stderr = deps.process_runner(list(argv), cwd, env, timeout)
    except subprocess.TimeoutExpired:
        return CommandOutcome(None, unavailable="timeout", launch_started=True)
    except UnicodeError:
        return CommandOutcome(
            None, unavailable="process_decode_error", launch_started=True
        )
    except FileNotFoundError as error:
        return CommandOutcome(
            None, unavailable=type(error).__name__, launch_started=False
        )
    except OSError as error:
        return CommandOutcome(
            None, unavailable=type(error).__name__, launch_started=None
        )
    return CommandOutcome(
        returncode=returncode,
        stdout=stdout or "",
        stderr=stderr or "",
        launch_started=True,
    )


def _merged_env(deps: RunnerDeps, overrides: Mapping[str, str]) -> dict[str, str]:
    merged = dict(deps.env)
    merged.update(overrides)
    return merged


def _now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


# --- Hashing and canonical documents ----------------------------------------


def _sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _sha256_file(path: Path) -> str | None:
    try:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1 << 20), b""):
                digest.update(chunk)
        return digest.hexdigest()
    except OSError:
        return None


def _canonical_json_bytes(document: Any) -> bytes:
    return json.dumps(
        document,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    ).encode("utf-8")


def _canonical_sha256(document: Any) -> str:
    return _sha256_bytes(_canonical_json_bytes(document))


# --- Input validation -------------------------------------------------------


def _resolve_run_key(
    explicit: str | None, env: Mapping[str, str], secret_factory: Callable[[], str]
) -> str:
    candidate = explicit or env.get("QUALIFICATION_RUN_KEY") or ""
    if not candidate:
        run_id = env.get("GITHUB_RUN_ID", "")
        run_attempt = env.get("GITHUB_RUN_ATTEMPT", "")
        if run_id and run_attempt:
            candidate = f"{run_id}-{run_attempt}"
        else:
            token = re.sub(r"[^a-z0-9]", "", secret_factory().lower())[:6] or "local"
            candidate = f"local-{os.getpid()}-{token}"
    normalized = candidate.strip().lower()
    if not _RUN_KEY_RE.fullmatch(normalized):
        raise UsageError(
            "run key must match ^[a-z0-9][a-z0-9_-]{0,39}$; "
            "use numeric GitHub run/attempt identifiers or a local-safe token"
        )
    return normalized


def _validate_sha(value: object, label: str) -> str:
    if not isinstance(value, str) or len(value) > RAW_SHA_INPUT_MAX_CHARS:
        raise UsageError(
            f"{label} must be an exact 40-character hexadecimal SHA within the "
            f"{RAW_SHA_INPUT_MAX_CHARS}-character raw input bound"
        )
    normalized = value.strip().lower()
    if not _SHA_RE.fullmatch(normalized):
        raise UsageError(f"{label} must be an exact 40-character hexadecimal SHA")
    return normalized


def _validate_invocation_token(value: object, label: str = "--invocation-token") -> str:
    if not isinstance(value, str) or len(value) > RAW_INVOCATION_TOKEN_MAX_CHARS:
        raise UsageError(
            f"{label} must be a 64-character lowercase hexadecimal token within "
            f"the {RAW_INVOCATION_TOKEN_MAX_CHARS}-character raw input bound"
        )
    normalized = value.strip().lower()
    if not _INVOCATION_TOKEN_RE.fullmatch(normalized):
        raise UsageError(f"{label} must be a 64-character lowercase hexadecimal token")
    return normalized


def _resolve_invocation_token(explicit: object, env: Mapping[str, str]) -> str:
    if explicit is not None:
        # An explicit argument is validated raw before trimming; whitespace-only
        # or oversized explicit values do not silently fall back to the env.
        return _validate_invocation_token(explicit)
    raw = env.get("QUALIFICATION_INVOCATION_TOKEN")
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        raise UsageError(
            "--invocation-token is required; pass the validated workflow "
            "invocation token or set QUALIFICATION_INVOCATION_TOKEN"
        )
    return _validate_invocation_token(raw)


def _validate_lane_ref(value: object, label: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or len(value) > RAW_LANE_REF_INPUT_MAX_CHARS:
        raise UsageError(
            f"{label} must be a bounded Git ref within the "
            f"{RAW_LANE_REF_INPUT_MAX_CHARS}-character raw input bound"
        )
    normalized = value.strip()
    if not normalized:
        raise UsageError(f"{label} must not be empty")
    return normalized


def _validate_optional_lane_sha(value: object, label: str) -> str | None:
    if value is None:
        return None
    return _validate_sha(value, label)


def _validate_reference_sha256(value: object, label: str) -> str:
    if not isinstance(value, str) or len(value) > RAW_SHA_INPUT_MAX_CHARS:
        raise UsageError(
            f"{label} must be an exact 64-character lowercase hexadecimal digest "
            f"within the {RAW_SHA_INPUT_MAX_CHARS}-character raw input bound"
        )
    normalized = value.strip().lower()
    if not _SHA256_RE.fullmatch(normalized):
        raise UsageError(
            f"{label} must be an exact 64-character lowercase hexadecimal digest"
        )
    return normalized


def _verify_reference_binding(
    repo_root: Path,
    *,
    base_sha: str,
    reference_sha256: str,
    manifest_path: Path | None,
) -> ReferenceBinding:
    """Validate the authorized base arm against the protected reference."""
    tools_dir = Path(__file__).resolve().parent
    if str(tools_dir) not in sys.path:
        sys.path.insert(0, str(tools_dir))
    import performance_regression as reference_module

    reference = reference_module.load_protected_reference(repo_root)
    identity = reference.identity if reference.verified else None
    if identity is None:
        raise UsageError(
            "reference-bound comparison requires the verified protected reference "
            "identity"
        )
    if reference_sha256 != identity.content_sha256:
        raise UsageError(
            "--reference-sha256 does not match the verified protected reference digest"
        )
    if base_sha != identity.recorded_revision:
        raise UsageError(
            "--reference-base-sha does not match the protected reference recorded "
            "baseline revision"
        )
    if manifest_path is None or manifest_path.as_posix() != identity.manifest_path:
        raise UsageError(
            "--manifest does not match the protected reference manifest binding"
        )
    return ReferenceBinding(
        base_sha=base_sha,
        reference_sha256=reference_sha256,
        manifest_path=manifest_path.as_posix(),
        manifest_sha256=identity.manifest_sha256,
    )


def _reference_binding_record(
    request: QualificationRequest,
    result: Mapping[str, Any] | None = None,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any] | None:
    binding = request.reference_binding
    if binding is None:
        return None
    document = result if isinstance(result, Mapping) else {}
    github = document.get("github")
    github_map = github if isinstance(github, Mapping) else {}
    active_env = env if isinstance(env, Mapping) else {}
    run_id = active_env.get("GITHUB_RUN_ID") or github_map.get("run_id")
    run_attempt = active_env.get("GITHUB_RUN_ATTEMPT") or github_map.get("run_attempt")
    manifest_path = document.get("manifest_path")
    manifest_sha256 = document.get("manifest_sha256")
    return {
        "schema_version": "mkobi.qualification-reference-binding/v1",
        "base_sha": binding.base_sha,
        "candidate_sha": request.workflow_sha,
        "workflow_sha": request.workflow_sha,
        "reference_sha256": binding.reference_sha256,
        "manifest_path": (
            manifest_path
            if isinstance(manifest_path, str) and manifest_path
            else binding.manifest_path
        ),
        "manifest_sha256": (
            manifest_sha256
            if isinstance(manifest_sha256, str) and manifest_sha256
            else binding.manifest_sha256
        ),
        "lane": request.lane.lane,
        "event_name": request.lane.event_name,
        "lane_ref": request.lane.lane_ref,
        "run_id": str(run_id) if run_id is not None else None,
        "run_attempt": str(run_attempt) if run_attempt is not None else None,
        "capacity_claim": "none",
    }


def _validate_lane_identity(argv: argparse.Namespace) -> LaneIdentity:
    """Validate the explicit caller-supplied lane and event identity."""
    raw_lane = getattr(argv, "lane", None)
    if raw_lane is None or (isinstance(raw_lane, str) and not raw_lane.strip()):
        lane = LANE_MANUAL_DISPATCH
    else:
        if not isinstance(raw_lane, str) or len(raw_lane) > RAW_MODE_MAX_CHARS:
            raise UsageError("--lane must be one of: " + ", ".join(CALLABLE_LANES))
        lane = raw_lane.strip().lower()
        if lane not in CALLABLE_LANES:
            raise UsageError("--lane must be one of: " + ", ".join(CALLABLE_LANES))
    raw_event = getattr(argv, "event_name", None)
    if raw_event is None:
        event_name = LANE_EVENTS[lane][0]
    else:
        if (
            not isinstance(raw_event, str)
            or len(raw_event) > RAW_MODE_MAX_CHARS
            or not raw_event.strip()
        ):
            raise UsageError("--event-name must be a non-empty bounded event name")
        event_name = raw_event.strip()
        if event_name not in LANE_EVENTS[lane]:
            raise UsageError(
                f"--event-name {event_name!r} is not valid for --lane {lane!r}; "
                f"approved events: {', '.join(LANE_EVENTS[lane])}"
            )
    lane_ref = _validate_lane_ref(getattr(argv, "lane_ref", None), "--lane-ref")
    base_sha = _validate_optional_lane_sha(
        getattr(argv, "base_sha", None), "--base-sha"
    )
    head_sha = _validate_optional_lane_sha(
        getattr(argv, "head_sha", None), "--head-sha"
    )
    merge_sha = _validate_optional_lane_sha(
        getattr(argv, "merge_sha", None), "--merge-sha"
    )
    if lane == LANE_MANUAL_DISPATCH:
        if any(
            value is not None for value in (lane_ref, base_sha, head_sha, merge_sha)
        ):
            raise UsageError(
                "--lane manual_dispatch does not accept pull-request, schedule "
                "or release identity fields"
            )
    elif lane == LANE_PULL_REQUEST:
        if base_sha is None or head_sha is None:
            raise UsageError("--lane pull_request requires --base-sha and --head-sha")
        if base_sha == head_sha:
            raise UsageError(
                "--lane pull_request requires distinct --base-sha and --head-sha"
            )
        if lane_ref is None or not _PULL_REQUEST_REF_RE.fullmatch(lane_ref):
            raise UsageError(
                "--lane pull_request requires --lane-ref matching "
                "refs/pull/<number>/merge"
            )
        if merge_sha is not None and merge_sha in (base_sha, head_sha):
            raise UsageError(
                "--merge-sha must be distinct from --base-sha and --head-sha"
            )
    elif lane == LANE_SCHEDULE:
        if any(value is not None for value in (base_sha, head_sha, merge_sha)):
            raise UsageError(
                "--lane schedule does not accept pull-request revision identity fields"
            )
        if lane_ref is None or not _SCHEDULE_REF_RE.fullmatch(lane_ref):
            raise UsageError(
                "--lane schedule requires --lane-ref matching refs/heads/<branch>"
            )
    else:
        if any(value is not None for value in (base_sha, head_sha, merge_sha)):
            raise UsageError(
                "--lane release does not accept pull-request revision identity fields"
            )
        if lane_ref is None or not _RELEASE_REF_RE.fullmatch(lane_ref):
            raise UsageError(
                "--lane release requires --lane-ref matching "
                "refs/tags/<name> or refs/heads/<name>"
            )
    return LaneIdentity(
        lane=lane,
        event_name=event_name,
        lane_ref=lane_ref,
        base_sha=base_sha,
        head_sha=head_sha,
        merge_sha=merge_sha,
    )


def _validate_scenario_group(argv: argparse.Namespace) -> str:
    raw = getattr(argv, "scenario_group", None)
    if raw is None:
        return SCENARIO_GROUP_ALL
    if not isinstance(raw, str) or len(raw) > RAW_MODE_MAX_CHARS or not raw.strip():
        raise UsageError(
            "unsupported --scenario-group; approved groups: "
            + ", ".join(sorted(SCENARIO_GROUPS))
        )
    group = raw.strip().lower()
    if group not in SCENARIO_GROUPS:
        raise UsageError(
            "unsupported --scenario-group; approved groups: "
            + ", ".join(sorted(SCENARIO_GROUPS))
        )
    return group


def _manifest_path_is_safe(raw: str) -> bool:
    """Shared manifest-path rule used by the runner and dispatch validator.

    A manifest path is a bounded, relative POSIX path with ordinary
    (non-empty, non-hidden, non-traversal) segments and a ``.json``/``.yaml``/
    ``.yml`` filename that has a non-empty stem before the suffix.
    """
    if not raw or len(raw) > STRIPPED_MANIFEST_PATH_MAX_CHARS:
        return False
    if raw.startswith("/") or "\\" in raw or ":" in raw:
        return False
    segments = raw.split("/")
    if any(
        not segment
        or segment in (".", "..")
        or not _MANIFEST_SEGMENT_RE.fullmatch(segment)
        for segment in segments
    ):
        return False
    filename = segments[-1]
    lower = filename.lower()
    suffix = next((item for item in _MANIFEST_SUFFIXES if lower.endswith(item)), None)
    return suffix is not None and len(filename) > len(suffix)


def _validate_manifest_path(value: str | None, mode: str) -> Path | None:
    raw_value = value if value is not None else ""
    if not isinstance(raw_value, str) or len(raw_value) > RAW_MANIFEST_INPUT_MAX_CHARS:
        raise UsageError(
            "--manifest raw input exceeds the "
            f"{RAW_MANIFEST_INPUT_MAX_CHARS}-character bound"
        )
    raw = raw_value.strip()
    if len(raw) > STRIPPED_MANIFEST_PATH_MAX_CHARS:
        raise UsageError(
            "--manifest exceeds the "
            f"{STRIPPED_MANIFEST_PATH_MAX_CHARS}-character path bound"
        )
    if mode == "smoke":
        if raw:
            raise UsageError("--manifest is only valid for --mode first-stage")
        return None
    if not raw:
        raise UsageError("--manifest is required for --mode first-stage")
    if not _manifest_path_is_safe(raw):
        raise UsageError(
            "--manifest must be a bounded repo-relative POSIX .json/.yaml/.yml "
            "path with ordinary non-hidden segments"
        )
    return Path(raw)


def validate_request(
    argv: argparse.Namespace,
    *,
    env: Mapping[str, str],
    secret_factory: Callable[[], str],
) -> QualificationRequest:
    """Validate the bounded CLI shape before any process or service runs."""
    raw_mode = getattr(argv, "mode", "")
    if not isinstance(raw_mode, str) or len(raw_mode) > RAW_MODE_MAX_CHARS:
        allowed = ", ".join(sorted(MODE_SETTINGS))
        raise UsageError(
            f"unsupported mode; approved modes: {allowed} (raw input bound "
            f"{RAW_MODE_MAX_CHARS} characters)"
        )
    mode = raw_mode.strip()
    if mode not in MODE_SETTINGS:
        allowed = ", ".join(sorted(MODE_SETTINGS))
        raise UsageError(f"unsupported mode; approved modes: {allowed}")
    revision_sha = _validate_sha(getattr(argv, "revision_sha", ""), "--revision-sha")
    lane_identity = _validate_lane_identity(argv)
    if lane_identity.lane == LANE_PULL_REQUEST:
        accepted_revisions = {
            value
            for value in (
                lane_identity.base_sha,
                lane_identity.head_sha,
                lane_identity.merge_sha,
            )
            if value is not None
        }
        if revision_sha not in accepted_revisions:
            raise UsageError(
                "--revision-sha must be one of the declared pull-request "
                "--base-sha, --head-sha or --merge-sha"
            )
    scenario_group = _validate_scenario_group(argv)
    workflow_sha_raw = getattr(argv, "workflow_sha", None)
    workflow_sha = (
        _validate_sha(workflow_sha_raw, "--workflow-sha") if workflow_sha_raw else None
    )
    policy = (getattr(argv, "runner_policy", "hosted") or "hosted").strip().lower()
    if policy not in ("hosted", "local"):
        raise UsageError("--runner-policy must be hosted or local")
    origin_raw = getattr(argv, "origin", "") or ""
    if not str(origin_raw).strip():
        raise UsageError("--origin is required")
    try:
        origin = Path(origin_raw).resolve()
    except OSError as error:
        raise UsageError("--origin must be a resolvable path") from error
    manifest = _validate_manifest_path(getattr(argv, "manifest", None), mode)
    try:
        repo_root = Path(getattr(argv, "repo_root", "") or "").resolve()
    except OSError as error:
        raise UsageError("--repo-root must be a resolvable path") from error
    try:
        repo_root_is_dir = repo_root.is_dir()
    except OSError:
        repo_root_is_dir = False
    if not repo_root_is_dir:
        raise UsageError("--repo-root must be an existing checkout directory")
    try:
        scratch_root = Path(getattr(argv, "scratch_root", "") or "").resolve()
    except OSError as error:
        raise UsageError("--scratch-root must be a resolvable path") from error
    run_key = _resolve_run_key(getattr(argv, "run_key", None), env, secret_factory)
    invocation_token = _resolve_invocation_token(
        getattr(argv, "invocation_token", None), env
    )
    reference_base_raw = getattr(argv, "reference_base_sha", None)
    reference_sha_raw = getattr(argv, "reference_sha256", None)
    reference_binding: ReferenceBinding | None = None
    if reference_base_raw is not None or reference_sha_raw is not None:
        if reference_base_raw is None or reference_sha_raw is None:
            raise UsageError(
                "--reference-base-sha and --reference-sha256 must be supplied together"
            )
        reference_base_sha = _validate_optional_lane_sha(
            reference_base_raw, "--reference-base-sha"
        )
        reference_sha256 = _validate_reference_sha256(
            reference_sha_raw, "--reference-sha256"
        )
        if mode != "first-stage":
            raise UsageError(
                "reference-bound base is only valid for --mode first-stage"
            )
        if lane_identity.lane not in (
            LANE_SCHEDULE,
            LANE_MANUAL_DISPATCH,
            LANE_RELEASE,
        ):
            raise UsageError(
                "reference-bound base is only valid on the schedule, "
                "manual_dispatch or release lanes"
            )
        if manifest is None:
            raise UsageError("reference-bound base requires --manifest")
        assert reference_base_sha is not None
        reference_binding = _verify_reference_binding(
            repo_root,
            base_sha=reference_base_sha,
            reference_sha256=reference_sha256,
            manifest_path=manifest,
        )
    return QualificationRequest(
        mode=mode,
        revision_sha=revision_sha,
        workflow_sha=workflow_sha,
        origin=origin,
        manifest=manifest,
        runner_policy=policy,
        repo_root=repo_root,
        scratch_root=scratch_root,
        run_key=run_key,
        invocation_token=invocation_token,
        lane=lane_identity,
        scenario_group=scenario_group,
        reference_binding=reference_binding,
    )


# --- Compose parsing and production-parity checks ---------------------------


class _ComposeLoader(yaml.SafeLoader):
    """Safe YAML loader that understands Compose !override / !reset tags."""


def _construct_override(loader: yaml.SafeLoader, node: yaml.Node) -> Any:
    if isinstance(node, yaml.SequenceNode):
        return loader.construct_sequence(node, deep=True)
    if isinstance(node, yaml.MappingNode):
        return loader.construct_mapping(node, deep=True)
    return loader.construct_scalar(node)


_ComposeLoader.add_constructor("!override", _construct_override)
_ComposeLoader.add_constructor("!reset", lambda _loader, _node: None)


def _load_compose_document(path: Path) -> dict[str, Any]:
    document = yaml.load(path.read_text(encoding="utf-8"), Loader=_ComposeLoader)
    if not isinstance(document, dict):
        raise ValueError(f"{path.name} is not a YAML mapping")
    return document


def _resolve_compose_default(value: Any) -> Any:
    """Resolve a full-string ``${VAR:-default}`` interpolation to its default."""
    if not isinstance(value, str):
        return value
    match = _COMPOSE_VAR_RE.fullmatch(value)
    if not match:
        if value.startswith("${") and value.endswith("}"):
            raise ValueError("required compose variable has no default")
        return value
    default, required_marker = match.group(3), match.group(4)
    if required_marker is not None:
        raise ValueError("required compose variable has no default")
    if default is None:
        raise ValueError("bare compose variable has no default")
    return default


def _parse_memory_bytes(value: Any) -> int:
    resolved = _resolve_compose_default(value)
    if isinstance(resolved, bool):
        raise ValueError("boolean memory value")
    if isinstance(resolved, int):
        if resolved < 0 or resolved > MAX_SAFE_METRIC_INT:
            raise ValueError("unrecognised memory value")
        return resolved
    if isinstance(resolved, float):
        raise ValueError("unrecognised memory value")
    text = str(resolved).strip()
    try:
        if text.isdigit():
            if len(text) > 20:
                raise ValueError("unrecognised memory value")
            parsed_int = int(text)
            if parsed_int > MAX_SAFE_METRIC_INT:
                raise ValueError("unrecognised memory value")
            return parsed_int
        match = re.fullmatch(r"([0-9]+)(?:\.([0-9]+))?\s*([kmgt]?)i?b?", text, re.I)
        if not match:
            raise ValueError("unrecognised memory value")
        whole, fraction, unit = match.group(1), match.group(2) or "", match.group(3)
        if len(whole) + len(fraction) > 32:
            raise ValueError("unrecognised memory value")
        factor = {"": 1, "k": 1024, "m": 1024**2, "g": 1024**3, "t": 1024**4}.get(
            unit.lower()
        )
        if factor is None:
            raise ValueError("unrecognised memory unit")
        numerator = int(whole + fraction)
        denominator = 10 ** len(fraction)
        scaled = numerator * factor
        if scaled % denominator != 0:
            raise ValueError("unrecognised memory value")
        value = scaled // denominator
        if value < 0 or value > MAX_SAFE_METRIC_INT:
            raise ValueError("unrecognised memory value")
        return value
    except (ValueError, OverflowError) as error:
        raise ValueError("unrecognised memory value") from error


def _parse_cpus(value: Any) -> float:
    resolved = _resolve_compose_default(value)
    try:
        parsed = float(str(resolved).strip())
    except (TypeError, ValueError, OverflowError) as error:
        raise ValueError("unrecognised CPU value") from error
    if not math.isfinite(parsed) or parsed < 0:
        raise ValueError("unrecognised CPU value")
    return parsed


def _extract_declared_limits(service: Mapping[str, Any]) -> dict[str, Any]:
    deploy = service.get("deploy") or {}
    resources = deploy.get("resources") if isinstance(deploy, dict) else {}
    limits = resources.get("limits") if isinstance(resources, dict) else {}
    limits = limits if isinstance(limits, dict) else {}
    cpus_raw = limits.get("cpus")
    memory_raw = limits.get("memory")
    if memory_raw is None:
        memory_raw = service.get("mem_limit")
    if cpus_raw is None or memory_raw is None:
        raise ValueError("service does not declare CPU and memory limits")
    return {
        "cpus": _parse_cpus(cpus_raw),
        "memory_bytes": _parse_memory_bytes(memory_raw),
    }


def _extract_production_parity(path: Path) -> tuple[dict[str, Any], list[str]]:
    problems: list[str] = []
    document = _load_compose_document(path)
    services = document.get("services")
    if not isinstance(services, dict):
        return {}, ["compose document has no services mapping"]
    images: dict[str, Any] = {}
    limits: dict[str, Any] = {}
    expected_images = {"db": PRODUCTION_DB_IMAGE, "redis": PRODUCTION_REDIS_IMAGE}
    for name, expected_image in expected_images.items():
        service = services.get(name)
        if not isinstance(service, dict):
            problems.append(f"production compose is missing service {name}")
            continue
        images[name] = service.get("image")
        if service.get("image") != expected_image:
            problems.append(
                f"production compose image for {name} does not match the approved pin"
            )
    for name in ("db", "app", "rq-worker", "redis"):
        service = services.get(name)
        if not isinstance(service, dict):
            problems.append(f"production compose is missing service {name}")
            continue
        try:
            observed = _extract_declared_limits(service)
        except ValueError as error:
            problems.append(f"{name}: {error}")
            continue
        limits[name] = observed
        if observed != PRODUCTION_LIMITS[name]:
            problems.append(
                f"production compose limits for {name} do not match the approved limits"
            )
    for name in ("app", "rq-worker"):
        service = services.get(name)
        if isinstance(service, dict):
            images[name] = service.get("image")
    return {"images": images, "limits": limits}, problems


def _check_override_preserves_production_pins(path: Path) -> list[str]:
    problems: list[str] = []
    document = _load_compose_document(path)
    services = document.get("services") or {}
    if not isinstance(services, dict):
        return ["qualification override has no services mapping"]
    forbidden = {"image", "build", "deploy", "mem_limit", "memswap_limit"}
    for body in services.values():
        if not isinstance(body, dict):
            continue
        violated = sorted(forbidden & set(body))
        if violated:
            problems.append("qualification override alters pin/limit keys")
    return problems


def _declared_cross_revision_pull_request(request: QualificationRequest) -> bool:
    """Whether the arm is a declared cross-revision pull_request checkout.

    On the ``pull_request`` lane the workflow checkout is the PR merge
    revision while the base arm origin is the PR base revision (and the
    candidate arm origin is the PR head revision). When the declared arm
    revision differs from the workflow-checkout revision, production parity
    verifies the origin compose independently against the approved pins and
    limits instead of requiring byte equality with the workflow checkout.
    Manual-dispatch and same-revision runs keep the byte-equality contract.
    """
    if request.lane.lane != LANE_PULL_REQUEST:
        return False
    workflow_revision = request.workflow_sha or request.lane.merge_sha
    if workflow_revision is None:
        return False
    return request.revision_sha != workflow_revision


def _production_parity(
    request: QualificationRequest,
) -> tuple[dict[str, Any], list[str]]:
    """Verify production pins/limits on the workflow root and the origin."""
    problems: list[str] = []
    compose_path = request.repo_root / PRODUCTION_COMPOSE
    override_path = request.repo_root / QUALIFICATION_OVERRIDE
    root_sha = _sha256_file(compose_path)
    override_sha = _sha256_file(override_path)
    parity: dict[str, Any] = {
        "postgres_image": PRODUCTION_DB_IMAGE,
        "redis_image": PRODUCTION_REDIS_IMAGE,
        "limits": PRODUCTION_LIMITS,
        "compose_sha256": {"workflow_root": root_sha},
        "override_sha256": override_sha,
        "smoke_services": ["db", "redis"],
        "not_started_services": [
            "app",
            "migrate",
            "rq-worker",
            "queue-metrics",
            "nginx",
        ],
        "deviations": [
            "smoke starts only db and redis; app/worker/migrate limits are "
            "verified from compose and not exercised by the smoke",
            "a shared GitHub-hosted runner is not assumed quiet; smoke timings "
            "are suitability evidence and never capacity evidence",
        ],
    }
    if root_sha is None:
        problems.append(f"missing {PRODUCTION_COMPOSE} in the workflow checkout")
        return parity, problems
    if override_sha is None:
        problems.append(f"missing {QUALIFICATION_OVERRIDE} in the workflow checkout")
    else:
        try:
            problems.extend(_check_override_preserves_production_pins(override_path))
        except (OSError, ValueError, yaml.YAMLError) as error:
            problems.append(
                f"qualification override is not parseable: {type(error).__name__}"
            )
    try:
        root_pins, root_problems = _extract_production_parity(compose_path)
        parity["declared_images"] = root_pins.get("images", {})
        parity["declared_limits"] = root_pins.get("limits", {})
        problems.extend(root_problems)
    except (OSError, ValueError, yaml.YAMLError) as error:
        problems.append(f"production compose is not parseable: {type(error).__name__}")
    cross_revision = _declared_cross_revision_pull_request(request)
    origin_path = request.origin / PRODUCTION_COMPOSE
    origin_sha = _sha256_file(origin_path)
    parity["compose_sha256"]["origin"] = origin_sha
    if origin_sha is None:
        problems.append(f"origin checkout is missing {PRODUCTION_COMPOSE}")
    else:
        if not cross_revision and origin_sha != root_sha:
            problems.append(
                f"origin {PRODUCTION_COMPOSE} differs from the workflow checkout"
            )
        try:
            _pins, origin_problems = _extract_production_parity(origin_path)
            problems.extend(f"origin: {item}" for item in origin_problems)
        except (OSError, ValueError, yaml.YAMLError) as error:
            problems.append(
                f"origin production compose is not parseable: {type(error).__name__}"
            )
    if cross_revision:
        origin_override_path = request.origin / QUALIFICATION_OVERRIDE
        origin_override_sha = _sha256_file(origin_override_path)
        if origin_override_sha is None:
            problems.append(f"origin checkout is missing {QUALIFICATION_OVERRIDE}")
        else:
            try:
                problems.extend(
                    f"origin: {item}"
                    for item in _check_override_preserves_production_pins(
                        origin_override_path
                    )
                )
            except (OSError, ValueError, yaml.YAMLError) as error:
                problems.append(
                    "origin qualification override is not parseable: "
                    f"{type(error).__name__}"
                )
    return parity, problems


# --- Host probes and statistics ---------------------------------------------


def _parse_proc_meminfo(text: str) -> MemoryInfo | None:
    values: dict[str, int] = {}
    max_kib = MAX_SAFE_METRIC_INT // 1024
    for line in text.splitlines():
        if ":" not in line:
            continue
        key, raw = line.split(":", 1)
        parts = raw.strip().split()
        if not parts:
            continue
        parsed, error = _parse_nonnegative_int_metric(parts[0], max_value=max_kib)
        if error is not None:
            if key.strip() in ("MemTotal", "MemAvailable"):
                return None
            continue
        assert parsed is not None
        values[key.strip()] = parsed * 1024
    total = values.get("MemTotal")
    if total is None:
        return None
    return MemoryInfo(total_bytes=total, available_bytes=values.get("MemAvailable"))


def _read_host_memory() -> MemoryInfo | None:
    proc_meminfo = Path("/proc/meminfo")
    try:
        if proc_meminfo.is_file():
            parsed = _parse_proc_meminfo(proc_meminfo.read_text(encoding="utf-8"))
            if parsed is not None:
                return parsed
    except OSError:
        pass
    if sys.platform == "win32":
        try:
            import ctypes

            class _MemoryStatusEx(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            status = _MemoryStatusEx()
            status.dwLength = ctypes.sizeof(_MemoryStatusEx)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return MemoryInfo(
                    total_bytes=int(status.ullTotalPhys),
                    available_bytes=int(status.ullAvailPhys),
                )
        except Exception:
            return None
    try:
        pages = os.sysconf("SC_PHYS_PAGES")
        page_size = os.sysconf("SC_PAGE_SIZE")
        if pages > 0 and page_size > 0:
            return MemoryInfo(total_bytes=pages * page_size)
    except (AttributeError, OSError, ValueError):
        return None
    return None


def _read_proc_stat_cpu(
    path: Path = Path("/proc/stat"),
) -> tuple[int, int, int] | None:
    """Read aggregate user/system/idle/steal counters from ``/proc/stat``."""
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.startswith("cpu "):
                continue
            fields: list[int] = []
            for part in line.split()[1:9]:
                value, error = _parse_nonnegative_int_metric(part)
                if error is not None:
                    return None
                assert value is not None
                fields.append(value)
            while len(fields) < 8:
                fields.append(0)
            user, nice, system, idle, iowait, irq, softirq, steal = fields[:8]
            total = user + nice + system + idle + iowait + irq + softirq + steal
            idle_all = idle + iowait
            return total, idle_all, steal
    except (OSError, ValueError):
        return None
    return None


def _read_host_duty_cycle(
    *, interval_seconds: float = 0.25, windows: int = 2
) -> DutyCycleProbe | None:
    """Sample two short host CPU windows for the declared noise rule."""
    if not Path("/proc/stat").is_file():
        return None
    readings: list[tuple[int, int, int]] = []
    for index in range(windows + 1):
        reading = _read_proc_stat_cpu()
        if reading is None:
            return None
        readings.append(reading)
        if index < windows:
            time.sleep(interval_seconds)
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
    return DutyCycleProbe(
        busy_fractions=tuple(busy),
        steal_fractions=tuple(steal),
        drift_fraction=drift,
        max_busy_fraction=max(busy),
        max_steal_fraction=max(steal),
    )


def _host_probe_unavailable(reason: str, iterations: int) -> dict[str, Any]:
    return {
        "available": False,
        "unavailable_reason": reason,
        "method": HOST_PROBE_METHOD,
        "iterations": iterations,
        "elapsed_ms": None,
        "ops_per_second": None,
        "gating": False,
        "report_only": True,
    }


def _host_probe_spin(iterations: int) -> int:
    value = 0
    for index in range(iterations):
        value = (value + index) ^ (index >> 1)
    return value


def host_throughput_probe(
    *,
    proc_stat_path: Path = Path("/proc/stat"),
    clock: Callable[[], float] = time.perf_counter,
    iterations: int = HOST_PROBE_ITERATIONS,
) -> dict[str, Any]:
    """Return a small bounded report-only host CPU throughput probe.

    The probe is symmetric (the runner executes from the PR checkout), cheap
    and non-gating. A missing or malformed ``/proc/stat`` or any probe failure
    returns a typed unavailable record; it never fails the cell or changes the
    qualification verdict.
    """
    if (
        not isinstance(iterations, int)
        or isinstance(iterations, bool)
        or iterations < 1
    ):
        return _host_probe_unavailable("invalid_iterations", 0)
    try:
        first_line = proc_stat_path.read_text(
            encoding="utf-8", errors="replace"
        ).splitlines()[0]
    except (OSError, UnicodeError):
        return _host_probe_unavailable("proc_stat_unavailable", iterations)
    except IndexError:
        return _host_probe_unavailable("proc_stat_malformed", iterations)
    except Exception:  # noqa: BLE001 - probe failure is report-only
        return _host_probe_unavailable("probe_failed", iterations)
    if not first_line.startswith("cpu "):
        return _host_probe_unavailable("proc_stat_malformed", iterations)
    try:
        started = float(clock())
        checksum = _host_probe_spin(iterations)
        elapsed = float(clock()) - started
    except Exception:  # noqa: BLE001 - probe failure is report-only
        return _host_probe_unavailable("probe_failed", iterations)
    if not math.isfinite(elapsed) or elapsed <= 0:
        return _host_probe_unavailable("probe_elapsed_invalid", iterations)
    if not math.isfinite(float(checksum)):
        return _host_probe_unavailable("probe_checksum_invalid", iterations)
    return {
        "available": True,
        "unavailable_reason": None,
        "method": HOST_PROBE_METHOD,
        "iterations": iterations,
        "elapsed_ms": round(elapsed * 1000.0, 3),
        "ops_per_second": round(iterations / elapsed, 3),
        "gating": False,
        "report_only": True,
    }


def _median(values: Sequence[float]) -> float:
    ordered = sorted(values)
    count = len(ordered)
    if count == 0:
        return 0.0
    middle = count // 2
    if count % 2:
        return ordered[middle]
    return ordered[middle - 1] / 2.0 + ordered[middle] / 2.0


def run_stats(durations_ms: Sequence[float]) -> dict[str, Any]:
    """Nearest-rank p95, median, spread and half-to-half A/A drift."""
    ordered: list[float] = []
    for value in durations_ms:
        try:
            parsed = float(value)
        except (OverflowError, TypeError, ValueError):
            return {
                "count": len(durations_ms),
                "unavailable": "timing_statistics_unavailable",
            }
        if not math.isfinite(parsed) or parsed < 0:
            return {
                "count": len(durations_ms),
                "unavailable": "timing_statistics_unavailable",
            }
        ordered.append(parsed)
    ordered.sort()
    count = len(ordered)
    if count == 0:
        return {"count": 0}
    try:
        rank = math.ceil(0.95 * count)
        median_all = _median(ordered)
        half = count // 2
        first = ordered[:half]
        second = ordered[half:] if count % 2 == 0 else ordered[half + 1 :]
        drift = None
        if first and second and median_all > 0:
            drift = abs(_median(second) - _median(first)) / median_all
        stats = {
            "count": count,
            "median_ms": round(median_all, 3),
            "p95_ms": round(ordered[rank - 1], 3),
            "min_ms": round(ordered[0], 3),
            "max_ms": round(ordered[-1], 3),
            "spread_ms": round(ordered[-1] - ordered[0], 3),
            "aa_median_drift_fraction": (
                round(drift, 6) if drift is not None else None
            ),
        }
    except (OverflowError, ValueError, ZeroDivisionError):
        return {
            "count": count,
            "unavailable": "timing_statistics_unavailable",
        }
    for value in stats.values():
        if (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and not math.isfinite(float(value))
        ):
            return {
                "count": count,
                "unavailable": "timing_statistics_unavailable",
            }
    return stats


def evaluate_noise(
    *,
    stats: Mapping[str, Any],
    duty_probe: DutyCycleProbe | None,
    max_drift_fraction: float = NOISE_MAX_DRIFT_FRACTION,
) -> dict[str, Any]:
    """Apply the PO noise rule: reject when A/A or host-probe drift exceeds 5 %."""
    components: list[dict[str, Any]] = []
    rejected = False
    drift = stats.get("aa_median_drift_fraction")
    if drift is None:
        components.append({
            "component": "aa_probe",
            "available": False,
            "reason": "no measured half-to-half sample pair",
        })
    else:
        passed = float(drift) <= max_drift_fraction
        components.append({
            "component": "aa_probe",
            "available": True,
            "drift_fraction": round(float(drift), 6),
            "threshold": max_drift_fraction,
            "passed": passed,
        })
        if not passed:
            rejected = True
    if duty_probe is None:
        components.append({
            "component": "host_duty_cycle",
            "available": False,
            "reason": "host CPU duty-cycle probe unavailable",
        })
    else:
        passed = duty_probe.drift_fraction <= max_drift_fraction
        components.append({
            "component": "host_duty_cycle",
            "available": True,
            **duty_probe.to_dict(),
            "threshold": max_drift_fraction,
            "passed": passed,
        })
        if not passed:
            rejected = True
    available_any = any(component["available"] for component in components)
    status = "rejected" if rejected else ("stable" if available_any else "unavailable")
    stable = status == "stable"
    return {
        "rule": {
            "source": ".ai/research/519-po-capacity-decision.md",
            "text": (
                "reject comparisons when an A/A median or host probe drifts by "
                "more than 5%"
            ),
            "max_drift_fraction": max_drift_fraction,
        },
        "status": status,
        "stable": stable,
        "comparison_permitted": stable,
        "capacity_claim_allowed": False,
        "components": components,
    }


# --- Suitability ------------------------------------------------------------


def _existing_ancestor(path: Path, fallback: Path) -> Path:
    candidate = path
    while True:
        try:
            exists = candidate.exists()
        except OSError as error:
            raise OSError("scratch path metadata unavailable") from error
        if exists:
            return candidate
        parent = candidate.parent
        if parent == candidate:
            return fallback
        candidate = parent


def _resolve_disk_targets(
    request: QualificationRequest, deps: RunnerDeps
) -> DiskTargets:
    """Locate the scratch filesystem and the Docker data-root filesystem."""
    scratch = _existing_ancestor(request.scratch_root, request.repo_root)
    outcome = _run(
        deps, ["docker", "info", "--format", "{{.DockerRootDir}}"], timeout=20
    )
    if not outcome.ok:
        reason = outcome.unavailable or f"exit {outcome.returncode}"
        return DiskTargets(scratch=scratch, docker_data=None, docker_reason=reason)
    lines = [line.strip() for line in outcome.stdout.splitlines() if line.strip()]
    raw = lines[0] if lines else ""
    if not raw:
        return DiskTargets(
            scratch=scratch,
            docker_data=None,
            docker_reason="docker info returned no DockerRootDir",
        )
    candidate = Path(raw)
    if not (raw.startswith("/") or candidate.is_absolute()):
        return DiskTargets(
            scratch=scratch,
            docker_data=None,
            docker_reason="DockerRootDir is not an absolute path",
        )
    return DiskTargets(scratch=scratch, docker_data=candidate)


def _probe_disk_usage(
    deps: RunnerDeps,
    target: Path | None,
    *,
    reason: str | None = None,
) -> dict[str, Any]:
    """Measure one filesystem; absence is a typed unavailable record."""
    if target is None:
        return {"available": False, "reason": reason or "filesystem path unavailable"}
    try:
        usage = deps.disk_usage(target)
    except Exception as error:  # noqa: BLE001 - unreadable filesystem is typed
        return {"available": False, "reason": type(error).__name__}
    if usage is None:
        return {"available": False, "reason": "disk usage probe unavailable"}
    try:
        raw_values = {
            "free_bytes": usage.free,
            "total_bytes": usage.total,
            "used_bytes": usage.used,
        }
    except (AttributeError, TypeError, ValueError):
        return {"available": False, "reason": "disk usage probe malformed"}
    free_bytes, free_error = _coerce_nonnegative_int_value(raw_values["free_bytes"])
    if free_error is not None:
        return {"available": False, "reason": f"disk_usage_{free_error}"}
    total_bytes, total_error = _coerce_nonnegative_int_value(raw_values["total_bytes"])
    if total_error is not None:
        return {"available": False, "reason": f"disk_usage_{total_error}"}
    assert free_bytes is not None and total_bytes is not None
    if total_bytes <= 0:
        return {"available": False, "reason": "disk_usage_total_nonpositive"}
    if free_bytes > total_bytes:
        return {"available": False, "reason": "disk_usage_free_exceeds_total"}
    used_bytes, used_error = _coerce_nonnegative_int_value(raw_values["used_bytes"])
    if used_error is not None:
        return {"available": False, "reason": f"disk_usage_{used_error}"}
    assert used_bytes is not None
    if used_bytes > total_bytes:
        return {"available": False, "reason": "disk_usage_used_exceeds_total"}
    if free_bytes + used_bytes > total_bytes:
        return {"available": False, "reason": "disk_usage_components_exceed_total"}
    return {
        "available": True,
        "free_bytes": free_bytes,
        "total_bytes": total_bytes,
        "used_bytes": used_bytes,
    }


def _same_checkout_root(left: Path, right: Path) -> bool:
    """Compare two checkout paths with Windows case normalization."""
    try:
        left_resolved = left.resolve()
        right_resolved = right.resolve()
    except OSError:
        return False
    if os.name == "nt":
        return str(left_resolved).casefold() == str(right_resolved).casefold()
    return left_resolved == right_resolved


def _verify_git_head(
    deps: RunnerDeps, label: str, path: Path, expected_sha: str
) -> tuple[bool, str, str | None]:
    try:
        path_is_dir = path.is_dir()
    except OSError:
        path_is_dir = False
    if not path_is_dir:
        return False, "", f"{label} directory is missing"
    top_outcome = _run(
        deps, ["git", "rev-parse", "--show-toplevel"], cwd=path, timeout=20
    )
    if not top_outcome.ok:
        reason = top_outcome.unavailable or f"exit {top_outcome.returncode}"
        return (
            False,
            "",
            f"{label} is not a Git checkout root "
            f"(git rev-parse --show-toplevel failed: {reason})",
        )
    toplevel_lines = [
        line.strip() for line in top_outcome.stdout.splitlines() if line.strip()
    ]
    if not toplevel_lines or not _same_checkout_root(path, Path(toplevel_lines[0])):
        return (
            False,
            "",
            f"{label} is not its own Git checkout/worktree root "
            "(git rev-parse --show-toplevel resolves to a parent repository)",
        )
    outcome = _run(deps, ["git", "rev-parse", "HEAD"], cwd=path, timeout=20)
    if not outcome.ok:
        reason = outcome.unavailable or f"exit {outcome.returncode}"
        return (
            False,
            "",
            f"{label} git rev-parse HEAD failed ({reason})",
        )
    observed = outcome.stdout.strip().lower()
    if observed != expected_sha:
        return (
            False,
            observed,
            f"{label} HEAD does not match the expected revision",
        )
    return True, observed, None


def _identity_verification(
    request: QualificationRequest, deps: RunnerDeps
) -> tuple[dict[str, Any], list[dict[str, Any]], list[str]]:
    """Verify the current dispatch SHA and both checkout heads for a request.

    Shared by suitability collection and the reused-report execution path so a
    supplied report cannot bypass execution-time identity verification.
    """
    env = deps.env
    checks: list[dict[str, Any]] = []
    failures: list[str] = []

    def check(
        name: str,
        passed: bool,
        detail: str = "",
        measured: Any = None,
    ) -> None:
        entry: dict[str, Any] = {"name": name, "passed": bool(passed)}
        if detail:
            entry["detail"] = detail
        if measured is not None:
            entry["measured"] = measured
        checks.append(entry)
        if not passed:
            failures.append(f"{name}: {detail}" if detail else name)

    env_sha = env.get("GITHUB_SHA")
    env_sha_norm = env_sha.strip().lower() if env_sha else None
    lane = request.lane
    if lane.lane == LANE_PULL_REQUEST:
        declared = {
            value
            for value in (lane.base_sha, lane.head_sha, lane.merge_sha)
            if value is not None
        }
        if env_sha_norm is not None:
            if lane.merge_sha is not None:
                check(
                    "merge_sha_matches_github_sha",
                    env_sha_norm == lane.merge_sha,
                    "GITHUB_SHA on a pull_request event must equal the declared merge SHA",
                )
            check(
                "revision_matches_lane_identity",
                request.revision_sha in declared
                or (lane.merge_sha is None and request.revision_sha == env_sha_norm),
                "--revision-sha must be the declared PR base, head or merge SHA",
            )
        elif request.runner_policy == "hosted":
            check(
                "revision_matches_dispatch_sha",
                False,
                "GITHUB_SHA is required on the hosted lane",
            )
        else:
            check(
                "revision_matches_lane_identity",
                request.revision_sha in declared,
                "--revision-sha must be the declared PR base, head or merge SHA",
            )
    elif env_sha_norm is not None:
        allowed_revision = request.revision_sha == env_sha_norm
        if (
            not allowed_revision
            and request.reference_binding is not None
            and request.mode == "first-stage"
            and request.lane.lane
            in (
                LANE_SCHEDULE,
                LANE_MANUAL_DISPATCH,
                LANE_RELEASE,
            )
        ):
            allowed_revision = (
                request.revision_sha == request.reference_binding.base_sha
            )
        check(
            "revision_matches_dispatch_sha",
            allowed_revision,
            "--revision-sha does not match the dispatched GITHUB_SHA",
        )
    elif request.runner_policy == "hosted":
        check(
            "revision_matches_dispatch_sha",
            False,
            "GITHUB_SHA is required on the hosted lane",
        )
    if request.workflow_sha and env_sha_norm:
        check(
            "workflow_sha_matches_github_sha",
            request.workflow_sha == env_sha_norm,
            "--workflow-sha does not match GITHUB_SHA",
        )
    workflow_sha = request.workflow_sha or env_sha_norm
    if workflow_sha is not None:
        check(
            "workflow_sha_exact",
            bool(_SHA_RE.fullmatch(workflow_sha)),
            "workflow revision must be an exact 40-character SHA",
        )
        ok, _observed, reason = _verify_git_head(
            deps, "workflow checkout", request.repo_root, workflow_sha
        )
        check("workflow_checkout_revision", ok, reason or "")
    elif request.runner_policy == "hosted":
        check(
            "workflow_sha_exact",
            False,
            "the workflow revision is required on the hosted lane",
        )
    origin_ok, origin_head, origin_reason = _verify_git_head(
        deps, "qualification origin", request.origin, request.revision_sha
    )
    check("origin_revision", origin_ok, origin_reason or "")
    revisions = {
        "revision_sha": request.revision_sha,
        "workflow_sha": workflow_sha,
        "lane_identity": request.lane.to_dict(),
        "origin": {
            "requested_sha": request.revision_sha,
            "verified": origin_ok,
            "head": origin_head if origin_ok else "",
        },
    }
    return revisions, checks, failures


def _live_runner_context(
    request: QualificationRequest, env: Mapping[str, str]
) -> tuple[dict[str, Any], dict[str, Any], str]:
    github_actions = env.get("GITHUB_ACTIONS", "").lower() == "true"
    environment = env.get("RUNNER_ENVIRONMENT") or "unknown"
    if github_actions and environment == "github-hosted":
        runner_class = "github-hosted"
    elif github_actions:
        runner_class = "self-hosted"
    else:
        runner_class = "local"
    runner = {
        "policy": request.runner_policy,
        "class": runner_class,
        "environment": environment,
        "github_actions": github_actions,
        "os": env.get("RUNNER_OS") or platform.system(),
        "arch": env.get("RUNNER_ARCH") or platform.machine(),
        "image_os": env.get("ImageOS"),
        "image_version": env.get("ImageVersion"),
        "platform": platform.platform(),
        "python": platform.python_version(),
    }
    github = {
        "workflow": env.get("GITHUB_WORKFLOW"),
        "run_id": env.get("GITHUB_RUN_ID"),
        "run_attempt": env.get("GITHUB_RUN_ATTEMPT"),
        "event_name": env.get("GITHUB_EVENT_NAME"),
        "ref": env.get("GITHUB_REF"),
        "ref_name": env.get("GITHUB_REF_NAME"),
        "sha": env.get("GITHUB_SHA"),
        "repository": env.get("GITHUB_REPOSITORY"),
    }
    return runner, github, runner_class


def _hosted_runner_eligibility_checks(
    request: QualificationRequest, deps: RunnerDeps
) -> tuple[list[dict[str, Any]], list[str], dict[str, Any], dict[str, Any]]:
    """Live hosted-runner and dispatch eligibility checks shared by all paths."""
    runner, github, runner_class = _live_runner_context(request, deps.env)
    checks: list[dict[str, Any]] = []
    failures: list[str] = []

    def check(
        name: str,
        passed: bool,
        detail: str = "",
        measured: Any = None,
    ) -> None:
        entry: dict[str, Any] = {"name": name, "passed": bool(passed)}
        if detail:
            entry["detail"] = detail
        if measured is not None:
            entry["measured"] = measured
        checks.append(entry)
        if not passed:
            failures.append(f"{name}: {detail}" if detail else name)

    if request.runner_policy == "hosted":
        check(
            "github_actions",
            runner["github_actions"],
            "GITHUB_ACTIONS must be true",
        )
        check(
            "github_hosted_runner",
            runner_class == "github-hosted",
            "only the standard GitHub-hosted runner is approved; "
            "self-hosted or dedicated runners are not",
            {"environment": runner["environment"]},
        )
        check(
            "linux_x64_runner",
            runner["os"] == "Linux" and runner["arch"] == "X64",
            "the approved runner is standard Ubuntu x64",
            {"os": runner["os"], "arch": runner["arch"]},
        )
        image_os = str(runner["image_os"] or "")
        check(
            "ubuntu_runner_image",
            "ubuntu" in image_os.lower(),
            "the approved runner image is Ubuntu (ubuntu-24.04)",
            {"image_os": runner["image_os"]},
        )
        repository = github["repository"]
        repository_ok = (
            isinstance(repository, str)
            and "/" in repository
            and repository.split("/", 1)[0].strip() != ""
            and repository.split("/", 1)[1].strip() != ""
        )
        run_identity_ok = (
            bool(github["run_id"])
            and str(github["run_id"]).isdigit()
            and bool(github["run_attempt"])
            and str(github["run_attempt"]).isdigit()
        )
        if request.lane.lane == LANE_MANUAL_DISPATCH:
            # Original manual workflow_dispatch eligibility contract: unchanged
            # check names and postures for the Product-Owner manual lane.
            check(
                "workflow_dispatch_event",
                github["event_name"] == "workflow_dispatch",
                "only manual workflow_dispatch is approved",
                {"event_name": github["event_name"]},
            )
            check(
                "workflow_identity",
                github["workflow"] == WORKFLOW_NAME,
                f"expected workflow {WORKFLOW_NAME!r}",
                {"workflow": github["workflow"]},
            )
            check(
                "run_identity",
                run_identity_ok,
                "github.run_id and github.run_attempt must be present numeric identifiers",
                {
                    "run_id": github["run_id"],
                    "run_attempt": github["run_attempt"],
                },
            )
            check(
                "repository_identity",
                repository_ok,
                "GITHUB_REPOSITORY must identify the intended repository",
                {"repository": repository},
            )
            check(
                "dispatch_ref",
                isinstance(github["ref"], str) and bool(github["ref"].strip()),
                "GITHUB_REF must be present for a manual dispatch",
                {"ref": github["ref"]},
            )
        else:
            lane = request.lane
            check(
                "lane_event_name",
                github["event_name"] in LANE_EVENTS[lane.lane]
                and github["event_name"] == lane.event_name,
                f"GITHUB_EVENT_NAME must match the declared {lane.lane} lane event "
                f"{lane.event_name!r}",
                {"event_name": github["event_name"], "expected": lane.event_name},
            )
            check(
                "workflow_present",
                isinstance(github["workflow"], str)
                and bool(github["workflow"].strip()),
                "GITHUB_WORKFLOW must be present for the declared lane",
                {"workflow": github["workflow"]},
            )
            check(
                "run_identity",
                run_identity_ok,
                "github.run_id and github.run_attempt must be present numeric identifiers",
                {
                    "run_id": github["run_id"],
                    "run_attempt": github["run_attempt"],
                },
            )
            check(
                "repository_identity",
                repository_ok,
                "GITHUB_REPOSITORY must identify the intended repository",
                {"repository": repository},
            )
            ref_check_name = {
                LANE_PULL_REQUEST: "pull_request_ref",
                LANE_SCHEDULE: "schedule_ref",
                LANE_RELEASE: "release_ref",
            }[lane.lane]
            ref_value = github["ref"]
            check(
                ref_check_name,
                isinstance(ref_value, str)
                and bool(ref_value.strip())
                and ref_value == lane.lane_ref,
                f"GITHUB_REF must match the declared {lane.lane} lane ref "
                f"{lane.lane_ref!r}",
                {"ref": ref_value, "expected": lane.lane_ref},
            )
    return checks, failures, runner, github


def _tool_version(
    deps: RunnerDeps, argv: Sequence[str], timeout: float = 30.0
) -> tuple[str | None, str | None]:
    outcome = _run(deps, argv, timeout=timeout)
    if not outcome.ok:
        reason = outcome.unavailable or f"exit {outcome.returncode}"
        return None, reason
    lines = [line.strip() for line in outcome.stdout.splitlines() if line.strip()]
    value = lines[0] if lines else ""
    if not value:
        return None, "empty version output"
    return value[:200], None


def collect_suitability(
    request: QualificationRequest,
    deps: RunnerDeps,
) -> tuple[dict[str, Any], bool]:
    """Measure the runner envelope and fail closed when the mode cannot fit."""
    settings = MODE_SETTINGS[request.mode]
    checks: list[dict[str, Any]] = []
    failures: list[str] = []

    def check(
        name: str,
        passed: bool,
        detail: str = "",
        measured: Any = None,
    ) -> None:
        entry: dict[str, Any] = {"name": name, "passed": bool(passed)}
        if detail:
            entry["detail"] = detail
        if measured is not None:
            entry["measured"] = measured
        checks.append(entry)
        if not passed:
            failures.append(f"{name}: {detail}" if detail else name)

    runner_checks, runner_failures, runner, github = _hosted_runner_eligibility_checks(
        request, deps
    )
    checks.extend(runner_checks)
    failures.extend(runner_failures)
    revisions, identity_checks, identity_failures = _identity_verification(
        request, deps
    )
    checks.extend(identity_checks)
    failures.extend(identity_failures)

    cpu_count = deps.cpu_counter()
    memory = deps.memory_reader()
    disk_targets = _resolve_disk_targets(request, deps)
    scratch_disk = _probe_disk_usage(deps, disk_targets.scratch)
    docker_disk = _probe_disk_usage(
        deps, disk_targets.docker_data, reason=disk_targets.docker_reason
    )
    memory_dict = (
        {
            "total_bytes": memory.total_bytes,
            "available_bytes": memory.available_bytes,
        }
        if memory is not None
        else None
    )
    scratch_free = scratch_disk["free_bytes"] if scratch_disk["available"] else None
    docker_free = docker_disk["free_bytes"] if docker_disk["available"] else None
    measured_frees = [
        value for value in (scratch_free, docker_free) if value is not None
    ]
    free_floor = min(measured_frees) if measured_frees else None
    derived_scratch = (
        min(
            settings.max_scratch_bytes,
            max(0, free_floor - settings.min_free_disk_bytes),
        )
        if free_floor is not None
        else None
    )
    scratch_free_label = (
        f"{scratch_free // MIB} MiB" if scratch_free is not None else "unavailable"
    )
    docker_free_label = (
        f"{docker_free // MIB} MiB" if docker_free is not None else "unavailable"
    )
    check(
        "cpu_envelope",
        cpu_count is not None and cpu_count >= settings.min_cpu_count,
        f"mode {request.mode} requires at least {settings.min_cpu_count} logical CPUs",
        {"cpu_count": cpu_count, "minimum": settings.min_cpu_count},
    )
    check(
        "memory_envelope",
        memory is not None
        and memory.total_bytes >= settings.min_memory_total_bytes
        and memory.available_bytes is not None
        and memory.available_bytes >= settings.min_memory_available_bytes,
        (
            f"mode {request.mode} requires at least "
            f"{settings.min_memory_total_bytes // MIB} MiB total and "
            f"{settings.min_memory_available_bytes // MIB} MiB available memory"
        ),
        {
            "total_bytes": memory.total_bytes if memory else None,
            "available_bytes": memory.available_bytes if memory else None,
            "minimum_total_bytes": settings.min_memory_total_bytes,
            "minimum_available_bytes": settings.min_memory_available_bytes,
        },
    )
    check(
        "disk_envelope",
        scratch_disk["available"]
        and free_floor is not None
        and derived_scratch is not None
        and free_floor >= settings.min_free_disk_bytes + settings.min_scratch_bytes
        and derived_scratch >= settings.min_scratch_bytes,
        (
            f"mode {request.mode} needs measured free disk >= "
            f"{settings.min_free_disk_bytes // MIB} MiB reserve + "
            f"{settings.min_scratch_bytes // MIB} MiB minimum scratch on the "
            f"scratch and Docker data filesystems; scratch free is "
            f"{scratch_free_label}, Docker data free is {docker_free_label}"
        ),
        {
            "free_bytes": free_floor,
            "scratch_free_bytes": scratch_free,
            "docker_free_bytes": docker_free,
            "reserve_bytes": settings.min_free_disk_bytes,
            "scratch_budget_bytes": derived_scratch,
            "min_scratch_bytes": settings.min_scratch_bytes,
            "max_scratch_bytes": settings.max_scratch_bytes,
            "scratch_probe_available": scratch_disk["available"],
            "docker_data_probe_available": docker_disk["available"],
        },
    )
    docker_required = request.runner_policy == "hosted"
    if docker_disk["available"] and docker_free is not None:
        docker_disk_ok = (
            docker_free >= settings.min_free_disk_bytes + settings.min_scratch_bytes
        )
        docker_disk_detail = (
            f"Docker data-root filesystem free is {docker_free_label}; "
            f"reserve + minimum scratch requires "
            f"{(settings.min_free_disk_bytes + settings.min_scratch_bytes) // MIB} MiB"
        )
    elif docker_required:
        docker_disk_ok = False
        docker_disk_detail = (
            "Docker data-root filesystem probe unavailable: "
            f"{docker_disk.get('reason', 'unknown')}"
        )
    else:
        docker_disk_ok = True
        docker_disk_detail = (
            "local policy: Docker data-root filesystem unavailable; the scratch "
            "filesystem governs and no capacity claim is allowed"
        )
    check(
        "docker_data_disk_envelope",
        docker_disk_ok,
        docker_disk_detail,
        {
            "available": docker_disk["available"],
            "free_bytes": docker_free,
            "reason": docker_disk.get("reason"),
            "enforced": docker_required,
        },
    )

    tools: dict[str, str | None] = {
        "python_version": platform.python_version(),
    }
    docker_version, docker_reason = _tool_version(
        deps, ["docker", "version", "--format", "{{.Server.Version}}"]
    )
    tools["docker_version"] = docker_version
    check(
        "docker_available",
        docker_version is not None,
        docker_reason or "docker server version unavailable",
    )
    compose_version, compose_reason = _tool_version(
        deps, ["docker", "compose", "version"]
    )
    tools["docker_compose_version"] = compose_version
    check(
        "docker_compose_available",
        compose_version is not None,
        compose_reason or "docker compose version unavailable",
    )
    git_version, git_reason = _tool_version(deps, ["git", "--version"])
    tools["git_version"] = git_version
    check(
        "git_available",
        git_version is not None,
        git_reason or "git version unavailable",
    )
    uv_version, _ = _tool_version(deps, ["uv", "--version"])
    tools["uv_version"] = uv_version

    parity, parity_problems = _production_parity(request)
    check(
        "production_parity",
        not parity_problems,
        "; ".join(parity_problems),
        {
            "postgres_image": parity["postgres_image"],
            "redis_image": parity["redis_image"],
            "limits": parity["limits"],
        },
    )

    budgets = {
        "wall_budget_seconds": settings.wall_budget_seconds,
        "min_free_disk_bytes": settings.min_free_disk_bytes,
        "min_scratch_bytes": settings.min_scratch_bytes,
        "max_scratch_bytes": settings.max_scratch_bytes,
        "disk_free_bytes": free_floor,
        "free_floor_bytes": free_floor,
        "scratch_free_bytes": scratch_free,
        "docker_free_bytes": docker_free,
        "scratch_budget_bytes": derived_scratch,
        "min_memory_total_bytes": settings.min_memory_total_bytes,
        "min_memory_available_bytes": settings.min_memory_available_bytes,
        "min_cpu_count": settings.min_cpu_count,
    }
    verdict = "passed" if not failures else "refused"
    document: dict[str, Any] = {
        "schema_version": SUITABILITY_SCHEMA_VERSION,
        "generated_at": _now_iso(),
        "mode": request.mode,
        "verdict": verdict,
        "passed": not failures,
        "runner": runner,
        "github": github,
        "revisions": revisions,
        "resources": {
            "cpu_count": cpu_count,
            "memory": memory_dict,
            "disk": {
                "free_floor_bytes": free_floor,
                "scratch": {
                    **scratch_disk,
                    "path_label": "<scratch-filesystem>",
                },
                "docker_data": {
                    **docker_disk,
                    "path_label": "<docker-data-filesystem>",
                },
            },
        },
        "budgets": budgets,
        "tools": tools,
        "production_parity": parity,
        "checks": checks,
        "failures": failures,
    }
    return document, not failures


# --- Smoke manifest and probe SQL -------------------------------------------


def _smoke_recipe() -> dict[str, Any]:
    return {
        "name": "synthetic-suitability-smoke",
        "version": "v1",
        "rows": SMOKE_PROBE_ROWS,
        "expected_count": SMOKE_PROBE_ROWS,
        "expected_sum": SMOKE_PROBE_EXPECTED_SUM,
        "query": (
            "EXPLAIN (ANALYZE, FORMAT JSON) "
            "SELECT count(*), sum(value) FROM qualification_probe WHERE value > 0"
        ),
        "setup_sql": (
            "CREATE TABLE qualification_probe (id integer PRIMARY KEY, "
            "value integer NOT NULL); "
            "INSERT INTO qualification_probe SELECT i, i "
            f"FROM generate_series(1, {SMOKE_PROBE_ROWS}) AS i"
        ),
        "correctness_sql": "SELECT count(*), sum(value) FROM qualification_probe",
        "refusal_sql": "SELECT 1 / 0",
        "warmup_samples": SMOKE_WARMUP_SAMPLES,
        "measured_samples": SMOKE_MEASURED_SAMPLES,
    }


def build_smoke_manifest(
    request: QualificationRequest,
    suitability: Mapping[str, Any],
) -> tuple[dict[str, Any], str]:
    recipe = _smoke_recipe()
    recipe_sha = _canonical_sha256(recipe)
    parity = suitability["production_parity"]
    manifest: dict[str, Any] = {
        "schema_version": MANIFEST_SCHEMA_VERSION,
        "mode": "smoke",
        "revision_sha": request.revision_sha,
        "workflow_sha": suitability["revisions"].get("workflow_sha"),
        "run_key": request.run_key,
        "approved_cells": [],
        "first_stage_contract": {
            "cells": list(APPROVED_FIRST_STAGE_CELLS),
            "kind_map": FIRST_STAGE_CELL_KINDS,
            "budget_seconds": list(APPROVED_FIRST_STAGE_BUDGET_SECONDS),
            "scope_note": (
                "smoke does not run first-stage cells; task 510 owns the "
                "approved 60-90 minute campaign"
            ),
        },
        "recipe": {**recipe, "sha256": recipe_sha},
        "production_parity": {
            "postgres_image": parity["postgres_image"],
            "redis_image": parity["redis_image"],
            "limits": parity["limits"],
            "compose_sha256": parity["compose_sha256"],
            "override_sha256": parity["override_sha256"],
            "deviations": parity["deviations"],
        },
        "noise_rule": {
            "source": ".ai/research/519-po-capacity-decision.md",
            "max_drift_fraction": NOISE_MAX_DRIFT_FRACTION,
        },
        "budgets": {
            "wall_budget_seconds": MODE_SETTINGS[request.mode].wall_budget_seconds,
            "disk_free_bytes": suitability["budgets"]["disk_free_bytes"],
            "scratch_budget_bytes": suitability["budgets"]["scratch_budget_bytes"],
        },
        "capacity_claim": "none",
    }
    return manifest, _canonical_sha256(manifest)


# --- First-stage manifest contract ------------------------------------------


def _validate_manifest_yaml_subset(text: str) -> None:
    """Reject YAML anchors/aliases and merge keys before any construction."""
    stack: list[list[Any]] = []

    def enter_node() -> None:
        if stack and stack[-1][0] == "map":
            stack[-1][1] = not bool(stack[-1][1])

    try:
        for event in yaml.parse(text, Loader=yaml.SafeLoader):
            if (
                isinstance(event, yaml.AliasEvent)
                or getattr(event, "anchor", None) is not None
            ):
                raise ManifestError(
                    "manifest YAML anchors and aliases are not supported"
                )
            if getattr(event, "tag", None) == "tag:yaml.org,2002:merge":
                raise ManifestError("manifest YAML merge keys are not supported")
            if isinstance(event, yaml.MappingStartEvent):
                enter_node()
                stack.append(["map", True])
            elif isinstance(event, yaml.SequenceStartEvent):
                enter_node()
                stack.append(["seq", False])
            elif isinstance(event, yaml.ScalarEvent):
                is_key = bool(stack and stack[-1][0] == "map" and stack[-1][1])
                style = getattr(event, "style", None)
                if is_key and style is None and event.value == "<<":
                    raise ManifestError("manifest YAML merge keys are not supported")
                enter_node()
            elif isinstance(event, (yaml.MappingEndEvent, yaml.SequenceEndEvent)):
                if stack:
                    stack.pop()
    except ManifestError:
        raise
    except (
        yaml.YAMLError,
        RecursionError,
        MemoryError,
        OverflowError,
        ValueError,
    ) as error:
        raise ManifestError("manifest is not valid finite YAML") from error


def _parse_first_stage_document(raw: bytes, suffix: str) -> dict[str, Any]:
    kind = "JSON" if suffix.lower() == ".json" else "YAML"
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as error:
        raise ManifestError("manifest is not valid UTF-8") from error
    if suffix.lower() == ".json":
        try:
            document = _parse_finite_json_text(text)
        except (
            ValueError,
            RecursionError,
            MemoryError,
            OverflowError,
        ) as error:
            raise ManifestError(f"manifest is not valid finite {kind}") from error
    else:
        _validate_manifest_yaml_subset(text)
        try:
            document = yaml.safe_load(text)
        except (
            ValueError,
            RecursionError,
            MemoryError,
            OverflowError,
            yaml.YAMLError,
        ) as error:
            raise ManifestError(f"manifest is not valid finite {kind}") from error
    if not isinstance(document, dict):
        raise ManifestError("manifest must be a JSON/YAML mapping")
    problem = _structured_value_problem(
        document,
        max_depth=MAX_MANIFEST_DEPTH,
        max_expanded_bytes=MAX_MANIFEST_EXPANDED_BYTES,
        max_expanded_nodes=MAX_MANIFEST_EXPANDED_NODES,
    )
    if problem is not None:
        detail = {
            "depth": "exceeds the bounded nesting depth",
            "non_finite": "contains non-finite numbers",
            "non_string_key": "keys must be strings",
            "int_range": "contains an integer beyond the serialization bound",
            "cycle": "contains a cyclic structure",
            "expanded": "exceeds the expanded size bound",
        }.get(problem, "contains unsupported value types")
        raise ManifestError(f"manifest {detail}")
    return document


def load_first_stage_manifest(request: QualificationRequest) -> FirstStageManifest:
    """Validate the approved first-stage manifest contract.

    The approved scope is exact: the five PO-named cells and a 60-90 minute
    budget. A Cartesian matrix, 10x/soak/export cells or an unapproved budget
    are refused here rather than silently executed.
    """
    if request.manifest is None:
        raise ManifestError("first-stage requires --manifest")
    try:
        root = request.origin.resolve()
        target = (root / request.manifest).resolve()
    except OSError as error:
        raise ManifestError("manifest is unreadable") from error
    if root not in target.parents:
        raise ManifestError("manifest path escapes the disposable origin")
    try:
        target_is_file = target.is_file()
    except OSError as error:
        raise ManifestError("manifest is unreadable") from error
    if not target_is_file:
        raise FileNotFoundError(str(request.manifest))
    try:
        with target.open("rb") as handle:
            raw = handle.read(MAX_MANIFEST_BYTES + 1)
    except OSError as error:
        raise ManifestError("manifest is unreadable") from error
    if len(raw) > MAX_MANIFEST_BYTES:
        raise ManifestError("manifest exceeds the 512 KiB bound")
    document = _parse_first_stage_document(raw, target.suffix)
    if document.get("schema_version") != MANIFEST_SCHEMA_VERSION:
        raise ManifestError(
            f"manifest schema_version must be {MANIFEST_SCHEMA_VERSION!r}"
        )
    if document.get("mode") != "first-stage":
        raise ManifestError("manifest mode must be 'first-stage'")
    if "revision_sha" in document:
        raise ManifestError(
            "manifest must not embed revision_sha; the runner binds the "
            "dispatched checked-out revision and the manifest path/file digest "
            "in run evidence"
        )
    budget = document.get("budget_seconds")
    if (
        isinstance(budget, bool)
        or not isinstance(budget, int)
        or not (
            APPROVED_FIRST_STAGE_BUDGET_SECONDS[0]
            <= budget
            <= APPROVED_FIRST_STAGE_BUDGET_SECONDS[1]
        )
    ):
        raise ManifestError(
            "manifest budget_seconds must be an integer in the approved "
            f"{APPROVED_FIRST_STAGE_BUDGET_SECONDS[0]}-"
            f"{APPROVED_FIRST_STAGE_BUDGET_SECONDS[1]} second first-stage budget"
        )
    recipe = document.get("recipe")
    if not isinstance(recipe, dict) or not recipe:
        raise ManifestError("manifest requires a non-empty recipe mapping")
    recipe_name = recipe.get("name")
    recipe_sha = recipe.get("sha256")
    if not isinstance(recipe_name, str) or not recipe_name.strip():
        raise ManifestError("manifest recipe.name must be a non-empty string")
    if not isinstance(recipe_sha, str) or not re.fullmatch(r"[0-9a-f]{64}", recipe_sha):
        raise ManifestError("manifest recipe.sha256 must be a full SHA-256")
    cells_raw = document.get("cells")
    if not isinstance(cells_raw, list) or not cells_raw:
        raise ManifestError("manifest cells must be a non-empty list")
    cells: list[FirstStageCell] = []
    seen: set[str] = set()
    for index, cell in enumerate(cells_raw):
        if not isinstance(cell, dict):
            raise ManifestError(f"manifest cells[{index}] must be a mapping")
        name = cell.get("name")
        if not isinstance(name, str) or name not in FIRST_STAGE_CELL_KINDS:
            raise ManifestError(
                f"manifest cells[{index}] uses an unapproved cell name; approved "
                f"cells are {', '.join(APPROVED_FIRST_STAGE_CELLS)}"
            )
        if name in seen:
            raise ManifestError(
                f"manifest cells[{index}] duplicates an earlier approved cell"
            )
        seen.add(name)
        kind = cell.get("kind")
        if kind != FIRST_STAGE_CELL_KINDS[name]:
            raise ManifestError(
                f"manifest cells[{index}] must declare kind "
                f"{FIRST_STAGE_CELL_KINDS[name]!r}"
            )
        samples = cell.get("samples")
        if samples is not None and (
            isinstance(samples, bool)
            or not isinstance(samples, int)
            or not 1 <= samples <= 30
        ):
            raise ManifestError(
                f"manifest cells[{index}] samples must be an integer between 1 and 30"
            )
        scenario = cell.get("scenario")
        if scenario is not None:
            if not isinstance(scenario, dict):
                raise ManifestError(
                    f"manifest cells[{index}] scenario must be a mapping"
                )
            command = scenario.get("command")
            if (
                not isinstance(command, list)
                or not command
                or len(command) > 64
                or any(
                    not isinstance(item, str) or not item or "\x00" in item
                    for item in command
                )
            ):
                raise ManifestError(
                    f"manifest cells[{index}] scenario.command must be a bounded "
                    "argv list"
                )
            timeout = scenario.get("timeout_seconds")
            if timeout is not None and (
                isinstance(timeout, bool)
                or not isinstance(timeout, int)
                or not 1 <= timeout <= budget
            ):
                raise ManifestError(
                    f"manifest cells[{index}] scenario.timeout_seconds must be "
                    "within budget"
                )
            scenario = {
                "command": list(command),
                "timeout_seconds": timeout,
            }
        cells.append(
            FirstStageCell(
                name=name,
                kind=str(kind),
                samples=samples,
                scenario=scenario,
            )
        )
    missing = [name for name in APPROVED_FIRST_STAGE_CELLS if name not in seen]
    if missing:
        raise ManifestError(
            "manifest is missing approved first-stage cells: " + ", ".join(missing)
        )
    try:
        retained_manifest = json.dumps(
            {"manifest": document},
            indent=2,
            sort_keys=True,
            allow_nan=False,
        )
        manifest_retained_bytes = _artifact_encoded_size(retained_manifest)
    except (TypeError, ValueError, RecursionError, OverflowError, MemoryError) as error:
        raise ManifestError(
            "manifest exceeds the retained result size bound"
        ) from error
    if manifest_retained_bytes > MAX_MANIFEST_RETAINED_BYTES:
        raise ManifestError("manifest exceeds the retained result size bound")
    return FirstStageManifest(
        document=document,
        path=request.manifest.as_posix(),
        sha256=_sha256_bytes(raw),
        budget_seconds=budget,
        cells=tuple(cells),
    )


# --- Revision plan and smoke execution --------------------------------------


def _build_revision_plan(
    request: QualificationRequest,
) -> RevisionPlan:
    sanitized = request.run_key.replace("-", "_")
    run_dir = request.scratch_root / request.run_key
    return RevisionPlan(
        sha=request.revision_sha,
        origin=request.origin,
        project=f"mkobi-qual-{request.run_key}",
        secret_dir_name=f"qualification-{request.run_key}",
        secret_dir=request.repo_root
        / "docker"
        / "secrets"
        / f"qualification-{request.run_key}",
        database_name=f"qual_{sanitized}",
        queue_name=f"qual_{sanitized}",
        run_dir=run_dir,
        staging_dir=run_dir / "staging",
        env_file=run_dir / "qualification.env",
    )


def _write_private_file(
    path: Path, content: str, *, mode: int = PRIVATE_FILE_MODE
) -> None:
    path.write_text(content, encoding="utf-8")
    try:
        os.chmod(path, mode)
    except OSError:
        pass


def _ownership_marker_document(
    *,
    run_key: str,
    repo_root: Path,
    scratch_root: Path,
    env: Mapping[str, str],
    invocation_token: str,
) -> dict[str, Any]:
    run_id = env.get("GITHUB_RUN_ID")
    attempt = env.get("GITHUB_RUN_ATTEMPT")
    workflow_sha = env.get("GITHUB_SHA")
    material = "\n".join((
        OWNERSHIP_SCHEMA_VERSION,
        run_key,
        str(repo_root),
        str(scratch_root),
        run_id or "",
        attempt or "",
        workflow_sha or "",
        invocation_token,
    ))
    return {
        "schema_version": OWNERSHIP_SCHEMA_VERSION,
        "namespace": run_key,
        "run_key": run_key,
        "github_run_id": run_id,
        "github_run_attempt": attempt,
        "workflow_sha": workflow_sha,
        "invocation_token": invocation_token,
        "owner_token": _sha256_bytes(material.encode("utf-8")),
    }


def _expected_ownership_marker(
    request: QualificationRequest, deps: RunnerDeps
) -> dict[str, Any]:
    return _ownership_marker_document(
        run_key=request.run_key,
        repo_root=request.repo_root,
        scratch_root=request.scratch_root,
        env=deps.env,
        invocation_token=request.invocation_token,
    )


def _write_ownership_marker_in_directory(
    directory: Path,
    request: QualificationRequest,
    deps: RunnerDeps,
) -> None:
    payload = _expected_ownership_marker(request, deps)
    content = json.dumps(payload, indent=2, sort_keys=True, allow_nan=False) + "\n"
    _write_private_file(directory / OWNERSHIP_MARKER_NAME, content)


def _read_ownership_marker(path: Path) -> dict[str, Any] | None:
    try:
        with path.open("rb") as handle:
            raw = handle.read(64 * 1024 + 1)
        if len(raw) > 64 * 1024:
            return None
        document = json.loads(raw.decode("utf-8"))
    except (
        OSError,
        UnicodeDecodeError,
        ValueError,
        RecursionError,
        MemoryError,
        OverflowError,
    ):
        return None
    return document if isinstance(document, dict) else None


def _marker_file_present(path: Path) -> bool:
    try:
        return (path / OWNERSHIP_MARKER_NAME).is_file()
    except OSError:
        return False


def _marker_ownership_status(path: Path, expected: Mapping[str, Any]) -> str:
    """Return per-path ownership status at the moment it is checked."""
    exists = _path_state(path)
    if exists is None:
        return "metadata_unavailable"
    if not exists:
        return "absent"
    marker = _read_ownership_marker(path / OWNERSHIP_MARKER_NAME)
    if marker is None:
        return "unowned"
    if marker != expected:
        return "mismatch"
    return "owned"


def _cleanup_ownership_state(
    run_dir: Path,
    secret_dir: Path,
    run_key: str,
    repo_root: Path,
    scratch_root: Path,
    invocation_token: str,
    deps: RunnerDeps,
) -> str:
    expected = _ownership_marker_document(
        run_key=run_key,
        repo_root=repo_root,
        scratch_root=scratch_root,
        env=deps.env,
        invocation_token=invocation_token,
    )
    statuses = (
        _marker_ownership_status(run_dir, expected),
        _marker_ownership_status(secret_dir, expected),
    )
    if "metadata_unavailable" in statuses:
        return "metadata_unavailable"
    if statuses == ("absent", "absent"):
        return "no_namespace"
    if "unowned" in statuses:
        return "unowned"
    if "mismatch" in statuses:
        return "mismatch"
    return "owned"


def _compose_argv(request: QualificationRequest, plan: RevisionPlan) -> list[str]:
    return [
        "docker",
        "compose",
        "-p",
        plan.project,
        "--env-file",
        str(plan.env_file),
        "-f",
        str(request.repo_root / PRODUCTION_COMPOSE),
        "-f",
        str(request.repo_root / QUALIFICATION_OVERRIDE),
    ]


def _record_step(
    steps: list[dict[str, Any]],
    name: str,
    outcome: CommandOutcome,
    *,
    required: bool = True,
) -> None:
    entry: dict[str, Any] = {
        "step": name,
        "exit_code": outcome.returncode,
        "ok": outcome.ok,
    }
    if outcome.unavailable:
        entry["unavailable"] = outcome.unavailable
    steps.append(entry)
    if required and not outcome.ok:
        reason = outcome.unavailable or f"exit {outcome.returncode}"
        raise _RunAbort(f"{name}_failed:{reason}")


def _coerce_nonnegative_int_value(
    value: Any,
    *,
    max_value: int = MAX_SAFE_METRIC_INT,
    allow_integral_float: bool = False,
) -> tuple[int | None, str | None]:
    """Validate an integer-like metric before conversion (no truncation)."""
    if isinstance(value, bool):
        return None, "invalid_type"
    if isinstance(value, int):
        if value < 0:
            return None, "negative"
        if value > max_value:
            return None, "out_of_range"
        return value, None
    if isinstance(value, float):
        if not math.isfinite(value):
            return None, "non_finite"
        if value < 0:
            return None, "negative"
        if not value.is_integer():
            return None, "fractional"
        if not allow_integral_float:
            return None, "invalid_type"
        if value > max_value:
            return None, "out_of_range"
        return int(value), None
    return None, "invalid_type"


def _parse_inspect_limits(stdout: str) -> dict[str, Any] | None:
    try:
        payload = json.loads(stdout.strip())
    except (
        json.JSONDecodeError,
        ValueError,
        RecursionError,
        MemoryError,
        OverflowError,
    ):
        return None
    if not isinstance(payload, dict):
        return None
    values: dict[str, int] = {}
    for key in ("nano_cpus", "cpu_quota", "cpu_period", "memory"):
        raw = payload.get(key)
        if raw is None:
            raw = 0
        value, error = _coerce_nonnegative_int_value(raw)
        if error is not None:
            return None
        assert value is not None
        values[key] = value
    nano_cpus = values["nano_cpus"]
    cpu_quota = values["cpu_quota"]
    cpu_period = values["cpu_period"]
    memory = values["memory"]
    try:
        if nano_cpus > 0:
            cpus = nano_cpus / 1_000_000_000
        elif cpu_quota > 0 and cpu_period > 0:
            cpus = cpu_quota / cpu_period
        else:
            cpus = 0.0
    except (OverflowError, ValueError, ZeroDivisionError):
        return None
    if not math.isfinite(cpus) or cpus < 0:
        return None
    status = payload.get("status")
    if status is not None and not isinstance(status, str):
        return None
    return {
        "cpus": round(cpus, 6),
        "memory_bytes": memory,
        "status": status,
    }


def _parse_nonnegative_int_metric(
    text: str, *, max_value: int = MAX_SAFE_METRIC_INT
) -> tuple[int | None, str | None]:
    stripped = text.strip()
    if not stripped or not stripped.isdigit():
        return None, "unparseable"
    if len(stripped) > 20:
        return None, "out_of_range"
    try:
        value = int(stripped)
    except (ValueError, OverflowError):
        return None, "unparseable"
    if value < 0 or value > max_value:
        return None, "out_of_range"
    return value, None


def _parse_explain_execution_ms_result(
    stdout: str, *, max_ms: float = MAX_TIMING_SAMPLE_MS
) -> tuple[float | None, str | None]:
    try:
        payload = json.loads(stdout.strip())
    except (
        json.JSONDecodeError,
        ValueError,
        RecursionError,
        MemoryError,
        OverflowError,
    ):
        return None, "timing_parse_failed"
    if isinstance(payload, list):
        payload = payload[0] if payload else None
    if not isinstance(payload, dict):
        return None, "timing_parse_failed"
    value = payload.get("Execution Time")
    if not (isinstance(value, (int, float)) and not isinstance(value, bool)):
        return None, "timing_parse_failed"
    try:
        parsed = float(value)
    except (OverflowError, ValueError):
        return None, "timing_parse_failed"
    if not math.isfinite(parsed) or parsed < 0 or math.copysign(1.0, parsed) < 0:
        return None, "timing_parse_failed"
    if parsed > max_ms:
        return None, "timing_sample_out_of_range"
    return parsed, None


def _parse_explain_execution_ms(stdout: str) -> float | None:
    return _parse_explain_execution_ms_result(stdout)[0]


def _parse_memory_mib(raw: str) -> float | None:
    usage = raw.strip().split("/", 1)[0].strip()
    for suffix, factor in (
        ("GiB", 1024.0),
        ("MiB", 1.0),
        ("KiB", 1.0 / 1024.0),
        ("B", 1.0 / MIB),
    ):
        if usage.endswith(suffix):
            text = usage[: -len(suffix)].strip()
            try:
                number = float(text)
            except (ValueError, OverflowError):
                return None
            if (
                not math.isfinite(number)
                or number < 0
                or math.copysign(1.0, number) < 0
            ):
                return None
            parsed = number * factor
            if (
                not math.isfinite(parsed)
                or parsed < 0
                or math.copysign(1.0, parsed) < 0
                or parsed > MAX_SAFE_METRIC_INT
            ):
                return None
            return parsed
    return None


def _directory_bytes(paths: Sequence[Path]) -> tuple[int | None, str | None]:
    total = 0
    for root in paths:
        try:
            try:
                root_stat = root.stat()
            except FileNotFoundError:
                continue
            if stat.S_ISREG(root_stat.st_mode):
                total += root_stat.st_size
                continue
            stack = [root]
            while stack:
                current = stack.pop()
                with os.scandir(current) as entries:
                    for entry in entries:
                        entry_stat = entry.stat(follow_symlinks=False)
                        if stat.S_ISDIR(entry_stat.st_mode):
                            stack.append(Path(entry.path))
                        elif stat.S_ISREG(entry_stat.st_mode):
                            total += entry_stat.st_size
        except OSError:
            return None, "owned_scratch_metadata_unavailable"
    return total, None


def _artifact_encoded_size(rendered: str) -> int:
    """Return the on-disk encoded size including final newline translation."""
    text = rendered + "\n"
    size = len(text.encode("utf-8"))
    if os.linesep != "\n":
        size += text.count("\n") * (len(os.linesep) - 1)
    return size


def _minimal_result_document() -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _now_iso(),
        "mode": None,
        "status": "failed",
        "exit_code": EXIT_FAILED,
        "capacity_claim": "none",
        "failures": ["result_serialization_failed"],
    }


def _json_safe_evidence(value: Any, *, depth: int = 0) -> tuple[Any, list[str]]:
    if depth > 64:
        return {"unavailable": "depth_limit"}, ["depth_limit"]
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return value, []
    if isinstance(value, int):
        if value >= _STRUCTURED_INT_MAGNITUDE or value <= -_STRUCTURED_INT_MAGNITUDE:
            return {"unavailable": "int_range"}, ["int_range"]
        return value, []
    if isinstance(value, float):
        if not math.isfinite(value):
            return {"unavailable": "non_finite"}, ["non_finite"]
        return value, []
    if isinstance(value, Mapping):
        safe_map: dict[str, Any] = {}
        reasons: list[str] = []
        for key, child in value.items():
            if not isinstance(key, str):
                reasons.append("non_string_key")
                continue
            safe_child, child_reasons = _json_safe_evidence(child, depth=depth + 1)
            safe_map[key] = safe_child
            reasons.extend(child_reasons)
        return safe_map, reasons
    if isinstance(value, (list, tuple)):
        safe_list: list[Any] = []
        reasons: list[str] = []
        for child in value:
            safe_child, child_reasons = _json_safe_evidence(child, depth=depth + 1)
            safe_list.append(safe_child)
            reasons.extend(child_reasons)
        return safe_list, reasons
    return {"unavailable": "unsupported_type"}, ["unsupported_type"]


def _safe_field_label(key: Any, index: int) -> str:
    if isinstance(key, str) and key:
        return key
    return f"<{type(key).__name__}:{index}>"


def _compact_result_document(document: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(document, Mapping) or (
        "cells" not in document and "cleanup" not in document and "run" not in document
    ):
        return _minimal_result_document()
    allowed = (
        "schema_version",
        "generated_at",
        "mode",
        "status",
        "exit_code",
        "capacity_claim",
        "manifest_path",
        "manifest_sha256",
        "manifest_binding",
        "noise",
        "blockers",
        "failures",
        "failure_codes",
    )
    compact: dict[str, Any] = {}
    top_truncated: list[str] = []
    for key in allowed:
        if key in document:
            safe_value, reasons = _json_safe_evidence(document[key])
            compact[key] = safe_value
            if reasons:
                top_truncated.append(key)
    cleanup = document.get("cleanup")
    if isinstance(cleanup, Mapping):
        safe_cleanup, cleanup_reasons = _json_safe_evidence(cleanup)
        compact["cleanup"] = safe_cleanup
        if cleanup_reasons:
            top_truncated.append("cleanup")
    run = document.get("run")
    if isinstance(run, Mapping):
        compact_run: dict[str, Any] = {}
        run_truncated: list[str] = []
        for key in (
            "status",
            "failures",
            "cleanup",
            "refusals",
            "correctness",
            "timings",
            "production_parity",
            "resources",
        ):
            if key in run:
                safe_value, reasons = _json_safe_evidence(run[key])
                compact_run[key] = safe_value
                if reasons:
                    run_truncated.append(key)
        metrics = run.get("metrics")
        if isinstance(metrics, Mapping):
            compact_metrics: dict[str, Any] = {}
            metrics_truncated: list[str] = []
            if "storage" in metrics:
                safe_storage, storage_reasons = _json_safe_evidence(metrics["storage"])
                compact_metrics["storage"] = safe_storage
                if storage_reasons:
                    metrics_truncated.append("storage")
            omitted_metrics = sorted(
                _safe_field_label(key, index)
                for index, key in enumerate(metrics)
                if key != "storage"
            )
            combined_metrics = sorted(set(omitted_metrics) | set(metrics_truncated))
            if combined_metrics:
                compact_metrics["truncated_fields"] = combined_metrics
            compact_run["metrics"] = compact_metrics
        omitted_run_labels = [
            _safe_field_label(key, index)
            for index, key in enumerate(run)
            if key not in compact_run
        ]
        omitted_run = sorted(set(omitted_run_labels) | set(run_truncated))
        if omitted_run:
            compact_run["truncated_fields"] = omitted_run
        compact["run"] = compact_run
    cells = document.get("cells")
    if isinstance(cells, list):
        compact_cells: list[dict[str, Any]] = []
        for cell in cells:
            if not isinstance(cell, Mapping):
                continue
            entry: dict[str, Any] = {}
            cell_truncated: list[str] = []
            for key in ("cell", "cell_kind", "status", "failures", "cleanup"):
                if key in cell:
                    safe_value, reasons = _json_safe_evidence(cell[key])
                    entry[key] = safe_value
                    if reasons:
                        cell_truncated.append(key)
            omitted_cell_labels = [
                _safe_field_label(key, index)
                for index, key in enumerate(cell)
                if key not in entry
            ]
            omitted_cell = sorted(set(omitted_cell_labels) | set(cell_truncated))
            if omitted_cell:
                entry["truncated_fields"] = omitted_cell
            compact_cells.append(entry)
        compact["cells"] = compact_cells
    compact["status"] = "failed"
    compact["exit_code"] = EXIT_FAILED
    failures = compact.get("failures")
    failure_list = list(failures) if isinstance(failures, list) else []
    failure_list.append("result_artifact_truncated")
    compact["failures"] = failure_list
    if top_truncated:
        compact["truncated_fields"] = sorted(set(top_truncated))
    compact["truncated"] = True
    compact["truncation_note"] = (
        "result artifact compacted to bounded evidence; cell statuses and "
        "cleanup/disk history preserved"
    )
    return compact


def _render_within_cap(document: Any, max_bytes: int) -> tuple[str | None, bool]:
    """Stream pretty JSON and stop as soon as the encoded artifact exceeds cap."""
    encoder = json.JSONEncoder(
        indent=2,
        sort_keys=True,
        allow_nan=False,
        ensure_ascii=True,
    )
    chunks: list[str] = []
    raw_size = 0
    newline_count = 0
    newline_extra = (len(os.linesep) - 1) if os.linesep != "\n" else 0
    try:
        for chunk in encoder.iterencode(document):
            raw_size += len(chunk)
            newline_count += chunk.count("\n")
            projected = raw_size + 1 + (newline_count + 1) * newline_extra
            if projected > max_bytes:
                return None, False
            chunks.append(chunk)
    except (TypeError, ValueError, RecursionError, OverflowError, MemoryError):
        return None, False
    rendered = "".join(chunks)
    final_size = raw_size + 1 + (newline_count + 1) * newline_extra
    if final_size > max_bytes:
        return None, False
    return rendered, True


def _dump_result(path: Path | None, document: Mapping[str, Any]) -> bool:
    if path is None:
        return True
    rendered, serialized = _render_within_cap(document, MAX_RESULT_ARTIFACT_BYTES)
    if not serialized:
        compact = _compact_result_document(document)
        compact_rendered, compact_ok = _render_within_cap(
            compact, MAX_RESULT_ARTIFACT_BYTES
        )
        if compact_ok and compact_rendered is not None:
            rendered = compact_rendered
        else:
            rendered = json.dumps(
                _minimal_result_document(),
                indent=2,
                sort_keys=True,
                allow_nan=False,
            )
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(rendered + "\n", encoding="utf-8")
    except (OSError, ValueError, TypeError, UnicodeError):
        return False
    return serialized


def _write_disposable_material(
    request: QualificationRequest,
    plan: RevisionPlan,
    deps: RunnerDeps,
) -> None:
    """Create run-scoped synthetic credentials and no-log environment file."""
    redis_password = deps.secret_factory()
    env_values = {
        "IMAGE_TAG": f"qualification-{request.run_key}",
        "QUALIFICATION_RUN_KEY": request.run_key,
        "QUALIFICATION_REVISION_SHA": request.revision_sha,
        "QUALIFICATION_SECRET_DIR": plan.secret_dir_name,
        "DATABASE__PASSWORD": deps.secret_factory(),
        "MKOBI_APP_PASSWORD": deps.secret_factory(),
        "JWT__SECRET_KEY": deps.secret_factory(),
        "ADMIN_USERNAME": (
            "qualification-admin-"
            f"{_sha256_bytes(request.run_key.encode('utf-8'))[:12]}@example.org"
        ),
        "ADMIN_PASSWORD": deps.secret_factory(),
        "CORS_ORIGINS": '["https://qualification.example.org"]',
    }
    # The mounted Redis files must be readable by the container redis user
    # after the Alpine entrypoint drops privileges; the directory stays 0700.
    _write_private_file(
        plan.secret_dir / "redis_password",
        redis_password,
        mode=CONTAINER_READABLE_SECRET_MODE,
    )
    _write_private_file(
        plan.secret_dir / "redis.conf",
        f"dir /data\nrequirepass {redis_password}\n",
        mode=CONTAINER_READABLE_SECRET_MODE,
    )
    _write_private_file(
        plan.env_file,
        "".join(f"{key}={value}\n" for key, value in env_values.items()),
    )


def _smoke_result_skeleton(plan: RevisionPlan, manifest_sha: str) -> dict[str, Any]:
    return {
        "revision_sha": plan.sha,
        "manifest_sha256": manifest_sha,
        "status": "failed",
        "resources": {
            "project": plan.project,
            "secret_dir": "<docker-secrets>",
            "database_name": plan.database_name,
            "queue_name": plan.queue_name,
            "staging_dir": "<scratch>",
        },
        "steps": [],
        "production_parity": {},
        "correctness": {},
        "refusals": {},
        "timings": {},
        "metrics": {},
        "cleanup": {},
        "failures": [],
    }


def _run_smoke(
    request: QualificationRequest,
    deps: RunnerDeps,
    suitability: Mapping[str, Any],
) -> tuple[int, dict[str, Any]]:
    manifest, manifest_sha = build_smoke_manifest(request, suitability)
    settings = MODE_SETTINGS[request.mode]
    deadline = deps.monotonic() + settings.wall_budget_seconds
    plan = _build_revision_plan(request)
    for path in (plan.run_dir, plan.staging_dir, plan.secret_dir, plan.env_file):
        if _path_state(path) is True:
            raise FileExistsError("run namespace already exists")
    result = _smoke_result_skeleton(plan, manifest_sha)
    failures: list[str] = result["failures"]
    steps: list[dict[str, Any]] = result["steps"]
    env_written = False
    secrets_written = False
    db_created = False
    services_started = False
    compose_argv = _compose_argv(request, plan)
    db_id: str | None = None
    redis_id: str | None = None
    probe_statement_batches = 0
    owns_run_dir = False
    owns_staging_dir = False
    owns_secret_dir = False

    def psql(database: str, sql: str, timeout: float = 30.0) -> CommandOutcome:
        nonlocal probe_statement_batches
        probe_statement_batches += 1
        return _run(
            deps,
            [
                *compose_argv,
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

    def check_deadline(stage: str) -> None:
        if deps.monotonic() > deadline:
            raise _RunAbort(f"wall_budget_exceeded_at_{stage}")

    disk_targets = _resolve_disk_targets(request, deps)
    disk_samples: list[dict[str, Any]] = []
    disk_state: dict[str, Any] = {
        "peak_used_bytes": {"scratch": None, "docker_data": None},
        "minimum_free_bytes": {"scratch": None, "docker_data": None},
        "peak_owned_scratch_bytes": 0,
        "current_owned_scratch_bytes": 0,
        "owned_scratch_accounting": "complete",
        "owned_scratch_error": None,
        "effective_scratch_budget_bytes": int(
            suitability["budgets"]["scratch_budget_bytes"]
        ),
        "reserve_bytes": settings.min_free_disk_bytes,
        "min_scratch_bytes": settings.min_scratch_bytes,
    }

    def storage_history() -> dict[str, Any]:
        """Current sampled storage history; kept even when a later stage fails."""
        before_free = None
        after_free = None
        if disk_samples:
            first_scratch = disk_samples[0].get("scratch", {})
            last_scratch = disk_samples[-1].get("scratch", {})
            if first_scratch.get("available"):
                before_free = first_scratch.get("free_bytes")
            if last_scratch.get("available"):
                after_free = last_scratch.get("free_bytes")
        return {
            "disk_free_before_bytes": before_free,
            "disk_free_after_bytes": after_free,
            "scratch_bytes": disk_state["current_owned_scratch_bytes"],
            "scratch_budget_bytes": suitability["budgets"]["scratch_budget_bytes"],
            "effective_scratch_budget_bytes": disk_state[
                "effective_scratch_budget_bytes"
            ],
            "reserve_bytes": settings.min_free_disk_bytes,
            "min_scratch_bytes": settings.min_scratch_bytes,
            "scratch_high_water_bytes": disk_state["peak_owned_scratch_bytes"],
            "owned_scratch_accounting": disk_state["owned_scratch_accounting"],
            "owned_scratch_error": disk_state["owned_scratch_error"],
            "peak_used_bytes": dict(disk_state["peak_used_bytes"]),
            "minimum_free_bytes": dict(disk_state["minimum_free_bytes"]),
            "disk_samples": list(disk_samples),
            "last_sample_stage": (disk_samples[-1]["stage"] if disk_samples else None),
            "sample_count": len(disk_samples),
        }

    # Populate storage history incrementally so a failed smoke keeps every
    # sample and allowance value measured up to the abort.
    result["metrics"]["storage"] = storage_history()

    def sample_disk(stage: str) -> dict[str, Any]:
        """Measure both filesystems and enforce reserve plus measured allowance."""
        owned_bytes, owned_error = _directory_bytes([plan.run_dir, plan.secret_dir])
        scratch_probe = _probe_disk_usage(deps, disk_targets.scratch)
        docker_probe = _probe_disk_usage(
            deps, disk_targets.docker_data, reason=disk_targets.docker_reason
        )
        sample = {
            "stage": stage,
            "scratch": scratch_probe,
            "docker_data": docker_probe,
            "owned_scratch_bytes": owned_bytes,
            "owned_scratch_accounting": (
                "complete" if owned_error is None else "unavailable"
            ),
            "owned_scratch_error": owned_error,
        }
        disk_samples.append(sample)
        measured: list[tuple[str, dict[str, Any]]] = []
        if scratch_probe["available"]:
            measured.append(("scratch", scratch_probe))
        if docker_probe["available"]:
            measured.append(("docker_data", docker_probe))
        for label, probe in measured:
            free = int(probe["free_bytes"])
            used = int(probe["used_bytes"])
            previous_min = disk_state["minimum_free_bytes"][label]
            disk_state["minimum_free_bytes"][label] = (
                free if previous_min is None else min(previous_min, free)
            )
            previous_peak = disk_state["peak_used_bytes"][label]
            disk_state["peak_used_bytes"][label] = (
                used if previous_peak is None else max(previous_peak, used)
            )
        if owned_error is not None or owned_bytes is None:
            disk_state["owned_scratch_accounting"] = "unavailable"
            disk_state["owned_scratch_error"] = owned_error
            result["metrics"]["storage"] = storage_history()
            raise _RunAbort(f"scratch_accounting_unavailable_at_{stage}")
        disk_state["owned_scratch_accounting"] = "complete"
        disk_state["owned_scratch_error"] = None
        disk_state["peak_owned_scratch_bytes"] = max(
            int(disk_state["peak_owned_scratch_bytes"]), owned_bytes
        )
        disk_state["current_owned_scratch_bytes"] = owned_bytes
        result["metrics"]["storage"] = storage_history()
        if not scratch_probe["available"]:
            raise _RunAbort(f"disk_probe_unavailable_scratch_at_{stage}")
        if request.runner_policy == "hosted" and not docker_probe["available"]:
            raise _RunAbort(f"disk_probe_unavailable_docker_data_at_{stage}")
        for label, probe in measured:
            if int(probe["free_bytes"]) < settings.min_free_disk_bytes:
                raise _RunAbort(
                    f"disk_reserve_exceeded_{label}_at_{stage}:"
                    f"free={int(probe['free_bytes']) // MIB}MiB,"
                    f"reserve={settings.min_free_disk_bytes // MIB}MiB"
                )
        headrooms = [
            int(probe["free_bytes"]) - settings.min_free_disk_bytes
            for _label, probe in measured
        ]
        if not headrooms:
            raise _RunAbort(f"disk_headroom_unavailable_at_{stage}")
        headroom = min(headrooms)
        if headroom < settings.min_scratch_bytes:
            raise _RunAbort(
                f"disk_scratch_headroom_below_minimum_at_{stage}:"
                f"headroom={headroom // MIB}MiB,"
                f"minimum={settings.min_scratch_bytes // MIB}MiB"
            )
        allowed_now = min(int(disk_state["effective_scratch_budget_bytes"]), headroom)
        if allowed_now < settings.min_scratch_bytes:
            raise _RunAbort(
                f"disk_scratch_allowance_below_minimum_at_{stage}:"
                f"allowance={allowed_now // MIB}MiB"
            )
        disk_state["effective_scratch_budget_bytes"] = allowed_now
        result["metrics"]["storage"] = storage_history()
        if owned_bytes > allowed_now:
            raise _RunAbort(
                f"scratch_allowance_exceeded_at_{stage}:"
                f"owned={owned_bytes},allowance={allowed_now}"
            )
        return sample

    try:
        check_deadline("start")
        sample_disk("before_pull")
        plan.run_dir.mkdir(parents=True, exist_ok=False)
        owns_run_dir = True
        _write_ownership_marker_in_directory(plan.run_dir, request, deps)
        plan.staging_dir.mkdir(parents=True, exist_ok=False)
        owns_staging_dir = True
        _write_ownership_marker_in_directory(plan.staging_dir, request, deps)
        plan.secret_dir.mkdir(parents=True, exist_ok=False)
        owns_secret_dir = True
        _write_ownership_marker_in_directory(plan.secret_dir, request, deps)
        try:
            os.chmod(plan.secret_dir, 0o700)
        except OSError:
            pass
        _write_disposable_material(request, plan, deps)
        secrets_written = True
        env_written = True

        _record_step(
            steps,
            "compose_config",
            _run(deps, [*compose_argv, "config", "--quiet"], timeout=60),
        )
        check_deadline("after_config")
        _record_step(
            steps,
            "compose_pull",
            _run(deps, [*compose_argv, "pull", "db", "redis"], timeout=300),
        )
        check_deadline("after_pull")
        sample_disk("after_pull")
        _record_step(
            steps,
            "compose_up",
            _run(
                deps,
                [
                    *compose_argv,
                    "up",
                    "--detach",
                    "--wait",
                    "--wait-timeout",
                    "180",
                    "--no-build",
                    "db",
                    "redis",
                ],
                timeout=240,
            ),
        )
        services_started = True
        sample_disk("after_up")

        for service in ("db", "redis"):
            outcome = _run(deps, [*compose_argv, "ps", "-q", service], timeout=30)
            _record_step(steps, f"resolve_{service}_container", outcome)
            identifier = (
                outcome.stdout.strip().splitlines()[0] if outcome.stdout.strip() else ""
            )
            if not identifier:
                raise _RunAbort(f"{service}_container_id_missing")
            if service == "db":
                db_id = identifier
            else:
                redis_id = identifier

        observed_limits: dict[str, Any] = {}
        for service, identifier in (("db", db_id), ("redis", redis_id)):
            outcome = _run(
                deps,
                [
                    "docker",
                    "inspect",
                    "--format",
                    (
                        '{"nano_cpus":{{.HostConfig.NanoCpus}},'
                        '"memory":{{.HostConfig.Memory}},'
                        '"cpu_quota":{{.HostConfig.CpuQuota}},'
                        '"cpu_period":{{.HostConfig.CpuPeriod}},'
                        '"status":"{{.State.Status}}"}'
                    ),
                    str(identifier),
                ],
                timeout=30,
            )
            _record_step(steps, f"inspect_{service}", outcome)
            parsed = _parse_inspect_limits(outcome.stdout)
            if parsed is None:
                failures.append(f"{service}_limits_unparseable")
                observed_limits[service] = {
                    "unavailable": f"{service}_limits_unparseable"
                }
                continue
            observed_limits[service] = parsed
            expected = PRODUCTION_LIMITS[service]
            if abs(float(parsed["cpus"]) - float(expected["cpus"])) > 1e-6 or int(
                parsed["memory_bytes"]
            ) != int(expected["memory_bytes"]):
                raise _RunAbort(f"{service}_limits_mismatch")
            if parsed.get("status") != "running":
                raise _RunAbort(f"{service}_not_running")

        settings_outcome = psql(
            "postgres",
            "SELECT current_setting('server_version_num'), "
            "current_setting('max_connections'), "
            "current_setting('superuser_reserved_connections')",
        )
        _record_step(steps, "postgres_settings", settings_outcome)
        parts = [part.strip() for part in settings_outcome.stdout.strip().split("|")]
        if len(parts) != 3:
            raise _RunAbort("postgres_settings_unparseable")
        parsed_settings: list[int] = []
        for part in parts:
            value, error = _parse_nonnegative_int_metric(part)
            if error is not None:
                raise _RunAbort(f"postgres_settings_{error}")
            assert value is not None
            parsed_settings.append(value)
        server_version_num, max_connections, reserved_connections = parsed_settings
        if not 180000 <= server_version_num < 190000:
            raise _RunAbort("postgres_major_not_18")
        if max_connections != 100 or reserved_connections != 3:
            raise _RunAbort("postgres_connection_ceiling_mismatch")
        result["production_parity"] = {
            "postgres_version_num": server_version_num,
            "max_connections": max_connections,
            "superuser_reserved_connections": reserved_connections,
            "declared_limits": {
                "db": PRODUCTION_LIMITS["db"],
                "app": PRODUCTION_LIMITS["app"],
                "rq-worker": PRODUCTION_LIMITS["rq-worker"],
                "redis": PRODUCTION_LIMITS["redis"],
            },
            "observed_limits": observed_limits,
            "smoke_started_services": ["db", "redis"],
            "smoke_not_started_services": [
                "app",
                "migrate",
                "rq-worker",
                "queue-metrics",
                "nginx",
            ],
            "deviations": list(
                suitability.get("production_parity", {}).get("deviations", [])
            ),
        }

        create_outcome = psql("postgres", f'CREATE DATABASE "{plan.database_name}"')
        _record_step(steps, "create_disposable_database", create_outcome)
        db_created = True
        exists_outcome = psql(
            "postgres",
            f"SELECT count(*) FROM pg_database WHERE datname = '{plan.database_name}'",
        )
        _record_step(steps, "verify_disposable_database", exists_outcome)
        if exists_outcome.stdout.strip() != "1":
            raise _RunAbort("disposable_database_missing")

        setup_outcome = psql(plan.database_name, _smoke_recipe()["setup_sql"])
        _record_step(steps, "seed_synthetic_probe", setup_outcome)
        correctness_outcome = psql(
            plan.database_name, _smoke_recipe()["correctness_sql"]
        )
        _record_step(steps, "correctness_oracle", correctness_outcome)
        correctness_parts = [
            part.strip() for part in correctness_outcome.stdout.strip().split("|")
        ]
        if len(correctness_parts) != 2:
            raise _RunAbort("correctness_oracle_unparseable")
        observed_values: list[int] = []
        for part in correctness_parts:
            value, error = _parse_nonnegative_int_metric(part)
            if error is not None:
                raise _RunAbort(f"correctness_oracle_{error}")
            assert value is not None
            observed_values.append(value)
        observed_count, observed_sum = observed_values
        correctness_passed = (
            observed_count == SMOKE_PROBE_ROWS
            and observed_sum == SMOKE_PROBE_EXPECTED_SUM
        )
        result["correctness"] = {
            "kind": "synthetic_insert_select_aggregate",
            "expected_count": SMOKE_PROBE_ROWS,
            "observed_count": observed_count,
            "expected_sum": SMOKE_PROBE_EXPECTED_SUM,
            "observed_sum": observed_sum,
            "passed": correctness_passed,
        }
        if not correctness_passed:
            raise _RunAbort("correctness_oracle_failed")

        refusal_outcome = psql(plan.database_name, _smoke_recipe()["refusal_sql"])
        refusal_text = refusal_outcome.stdout + refusal_outcome.stderr
        postgres_refused = (
            refusal_outcome.returncode not in (0, None)
            and "division by zero" in refusal_text.lower()
        )
        result["refusals"]["postgres_division_by_zero"] = {
            "expected_refused": True,
            "observed_refused": postgres_refused,
            "passed": postgres_refused,
        }
        if not postgres_refused:
            raise _RunAbort("postgres_refusal_oracle_failed")
        sample_disk("after_seed")

        warmups = int(settings.warmup_samples or 0)
        measured = int(settings.measured_samples or 0)
        durations: list[float] = []
        unavailable_timing_samples = 0
        timing_unavailable_labels: list[str] = []
        for index in range(warmups + measured):
            check_deadline("timings")
            timing_outcome = psql(plan.database_name, _smoke_recipe()["query"])
            _record_step(
                steps,
                "warmup_query" if index < warmups else "measured_query",
                timing_outcome,
            )
            execution_ms, timing_reason = _parse_explain_execution_ms_result(
                timing_outcome.stdout
            )
            if execution_ms is None:
                unavailable_timing_samples += 1
                reason = timing_reason or "timing_parse_failed"
                if reason not in timing_unavailable_labels:
                    timing_unavailable_labels.append(reason)
                continue
            if index >= warmups:
                durations.append(execution_ms)
        stats = run_stats(durations)
        unavailable_labels = list(timing_unavailable_labels)
        if "unavailable" in stats:
            unavailable_timing_samples += len(durations)
            stat_label = str(stats["unavailable"])
            if stat_label not in unavailable_labels:
                unavailable_labels.append(stat_label)
        for label in unavailable_labels:
            failures.append(label)
        if unavailable_labels:
            result["status"] = "failed"
        result["timings"] = {
            "scope": "synthetic suitability smoke; not capacity evidence",
            "warmup_samples": warmups,
            "measured_samples": measured,
            "samples_ms": [round(value, 3) for value in durations],
            "stats": stats,
            "statement_batches": 0,
            "unavailable_samples": unavailable_timing_samples,
            "unavailable_labels": unavailable_labels,
        }

        redis_ping = _run(
            deps,
            [
                *compose_argv,
                "exec",
                "-T",
                "redis",
                "sh",
                "-c",
                'REDISCLI_AUTH="$(cat /run/secrets/redis_password)" redis-cli ping',
            ],
            timeout=30,
        )
        _record_step(steps, "redis_authenticated_ping", redis_ping)
        if redis_ping.stdout.strip() != "PONG":
            raise _RunAbort("redis_ping_unexpected")
        queue_outcome = _run(
            deps,
            [
                *compose_argv,
                "exec",
                "-T",
                "redis",
                "sh",
                "-c",
                'REDISCLI_AUTH="$(cat /run/secrets/redis_password)" '
                f'redis-cli LLEN "rq:queue:{plan.queue_name}"',
            ],
            timeout=30,
        )
        _record_step(steps, "redis_queue_depth", queue_outcome)
        queue_depth_raw = queue_outcome.stdout.strip()
        queue_depth_parsed, queue_depth_error = _parse_nonnegative_int_metric(
            queue_depth_raw
        )
        if queue_depth_error is not None:
            queue_depth_value: Any = {"unavailable": f"queue_depth_{queue_depth_error}"}
            failures.append(f"queue_depth_{queue_depth_error}")
        else:
            queue_depth_value = queue_depth_parsed
        wrong_auth = _run(
            deps,
            [
                *compose_argv,
                "exec",
                "-T",
                "redis",
                "sh",
                "-c",
                "REDISCLI_AUTH=wrong-qualification-probe redis-cli ping",
            ],
            timeout=30,
        )
        wrong_auth_text = (wrong_auth.stdout + wrong_auth.stderr).lower()
        redis_refused = any(
            marker in wrong_auth_text
            for marker in ("wrongpass", "noauth", "invalid password")
        )
        result["refusals"]["redis_wrong_auth"] = {
            "expected_refused": True,
            "observed_refused": redis_refused,
            "passed": redis_refused,
        }
        if not redis_refused:
            raise _RunAbort("redis_refusal_oracle_failed")

        db_size_outcome = psql(
            plan.database_name, "SELECT pg_database_size(current_database())"
        )
        _record_step(steps, "database_size", db_size_outcome)
        db_size_text = db_size_outcome.stdout.strip()
        db_size_parsed, db_size_error = _parse_nonnegative_int_metric(db_size_text)
        if db_size_error is not None:
            database_size_value: Any = {"unavailable": f"database_size_{db_size_error}"}
            failures.append(f"database_size_{db_size_error}")
        else:
            database_size_value = db_size_parsed

        resident_memory: dict[str, Any] = {}
        for service, identifier in (("db", db_id), ("redis", redis_id)):
            stats_outcome = _run(
                deps,
                [
                    "docker",
                    "stats",
                    "--no-stream",
                    "--format",
                    "{{.MemUsage}}",
                    str(identifier),
                ],
                timeout=30,
            )
            if stats_outcome.ok:
                parsed = _parse_memory_mib(stats_outcome.stdout)
                if parsed is None:
                    label = f"{service}_memory_unparseable"
                    resident_memory[service] = {"unavailable": label}
                    failures.append(label)
                else:
                    resident_memory[service] = {"mib": round(parsed, 1)}
            else:
                reason = stats_outcome.unavailable or f"exit {stats_outcome.returncode}"
                label = f"{service}_memory_unavailable"
                resident_memory[service] = {"unavailable": reason}
                failures.append(label)

        sample_disk("end")
        result["timings"]["statement_batches"] = probe_statement_batches
        result["metrics"] = {
            "queue_depth": queue_depth_value,
            "queue_name": plan.queue_name,
            "database_name": plan.database_name,
            "database_size_bytes": database_size_value,
            "resident_memory_mib": resident_memory,
            "storage": storage_history(),
            "postgres_statement_batches": probe_statement_batches,
            "sql_counts_scope": (
                "runner-issued psql statement batches for the synthetic probe; "
                "pg_stat_statements is not installed in the production image"
            ),
            "residency_scope": "one-shot docker stats sample; not a peak counter",
        }
        result["steps"] = steps
        if not failures:
            result["status"] = "passed"
    except _RunAbort as error:
        failures.append(str(error))
        result["status"] = "failed"
    except Exception as error:  # noqa: BLE001 - fail closed and prove cleanup
        failures.append(f"run_unexpected_error:{type(error).__name__}")
        result["status"] = "failed"
    finally:
        cleanup: dict[str, Any] = {
            "database": {"status": "not_created"},
            "compose": {"status": "not_required"},
            "filesystem": {},
            "failures": [],
            "passed": True,
        }
        compose_absence_proved = True
        if db_created and env_written:
            drop_outcome = _run(
                deps,
                [
                    *compose_argv,
                    "exec",
                    "-T",
                    "db",
                    "psql",
                    "-U",
                    "postgres",
                    "-d",
                    "postgres",
                    "-v",
                    "ON_ERROR_STOP=1",
                    "-tA",
                    "-c",
                    f'DROP DATABASE IF EXISTS "{plan.database_name}"',
                ],
                timeout=30,
            )
            absent_outcome = _run(
                deps,
                [
                    *compose_argv,
                    "exec",
                    "-T",
                    "db",
                    "psql",
                    "-U",
                    "postgres",
                    "-d",
                    "postgres",
                    "-tA",
                    "-c",
                    "SELECT count(*) FROM pg_database "
                    f"WHERE datname = '{plan.database_name}'",
                ],
                timeout=30,
            )
            database_absent = absent_outcome.ok and absent_outcome.stdout.strip() == "0"
            cleanup["database"] = {
                "status": (
                    "dropped" if drop_outcome.ok and database_absent else "failed"
                ),
                "drop_exit_code": drop_outcome.returncode,
                "absent_verified": database_absent,
            }
            if not (drop_outcome.ok and database_absent):
                cleanup["passed"] = False
                cleanup["failures"].append("database_cleanup_unproved")
        if env_written:
            down_outcome = _run(
                deps,
                [*compose_argv, "down", "-v", "--remove-orphans"],
                timeout=180,
            )
            leftovers = {
                "containers": _run(
                    deps,
                    [
                        "docker",
                        "ps",
                        "-aq",
                        "--filter",
                        f"label=com.docker.compose.project={plan.project}",
                    ],
                    timeout=30,
                ),
                "volumes": _run(
                    deps,
                    [
                        "docker",
                        "volume",
                        "ls",
                        "-q",
                        "--filter",
                        f"label=com.docker.compose.project={plan.project}",
                    ],
                    timeout=30,
                ),
                "networks": _run(
                    deps,
                    [
                        "docker",
                        "network",
                        "ls",
                        "-q",
                        "--filter",
                        f"label=com.docker.compose.project={plan.project}",
                    ],
                    timeout=30,
                ),
            }
            absent_map = {
                kind: outcome.ok and not outcome.stdout.strip()
                for kind, outcome in leftovers.items()
            }
            compose_clean = down_outcome.ok and all(absent_map.values())
            compose_absence_proved = compose_clean
            cleanup["compose"] = {
                "status": "removed" if compose_clean else "failed",
                "down_exit_code": down_outcome.returncode,
                "services_started": services_started,
                "absent": absent_map,
            }
            if not compose_clean:
                cleanup["passed"] = False
                cleanup["failures"].append("compose_cleanup_unproved")
        if compose_absence_proved:
            removal = _remove_owned_namespace_paths(
                plan,
                owns_run_dir=owns_run_dir,
                owns_staging_dir=owns_staging_dir,
                owns_secret_dir=owns_secret_dir,
                expected=_expected_ownership_marker(request, deps),
            )
            removed = removal["removed"]
            cleanup["filesystem"] = {
                "scratch_removed": removed["run_dir"],
                "staging_removed": removed["staging_dir"],
                "secret_dir_removed": removed["secret_dir"],
                "secrets_written": secrets_written,
                "owned_paths": removal["owned_paths"],
                "kept_paths": removal["kept_paths"],
                "ownership_checks": removal["ownership_checks"],
                "ownership_conflicts": removal["conflicts"],
                "ownership_marker_present": removal["ownership_marker_present"],
                "preserved_for_cleanup_retry": removal["preserved_for_cleanup_retry"],
            }
            for failure in removal["failures"]:
                cleanup["passed"] = False
                cleanup["failures"].append(failure)
            if (
                removal["failures"]
                and "filesystem_cleanup_unproved" not in cleanup["failures"]
            ):
                cleanup["passed"] = False
                cleanup["failures"].append("filesystem_cleanup_unproved")
            if removal["failures"] or removal["conflicts"]:
                if "run_dir_unowned_child_conflict" in removal["failures"]:
                    reason = "unowned child path preserved; parent left in place"
                elif removal["preserved_for_cleanup_retry"]:
                    reason = (
                        "filesystem removal unproved; ownership marker retained "
                        "for fallback cleanup retry"
                    )
                elif removal["conflicts"]:
                    reason = (
                        "unowned or mismatched path preserved without deletion; "
                        "no matching ownership proof"
                    )
                else:
                    reason = "filesystem removal unproved; ownership marker not present"
                cleanup["filesystem"]["reason"] = reason
        else:
            # Keep the run-scoped env file and secret directory so the
            # workflow's always-cleanup step can retry Compose teardown and
            # prove absence instead of skipping an already-deleted state.
            run_state = _path_state(plan.run_dir)
            secret_state = _path_state(plan.secret_dir)
            metadata_known = run_state is not None and secret_state is not None
            scratch_removed = run_state is False if metadata_known else False
            secret_removed = secret_state is False if metadata_known else False
            preserved = (run_state or secret_state) if metadata_known else True
            marker_present = any(
                _marker_file_present(path)
                for path in (plan.run_dir, plan.staging_dir, plan.secret_dir)
            )
            cleanup["filesystem"] = {
                "scratch_removed": scratch_removed,
                "secret_dir_removed": secret_removed,
                "secrets_written": secrets_written,
                "ownership_marker_present": marker_present,
                "preserved_for_cleanup_retry": bool(preserved and marker_present),
                "reason": (
                    "compose absence unproved; run-scoped env/secret state "
                    "retained for fallback cleanup retry"
                ),
            }
            cleanup["passed"] = False
            if not any(
                failure == "compose_cleanup_unproved" for failure in cleanup["failures"]
            ):
                cleanup["failures"].append("compose_cleanup_unproved")
        result["cleanup"] = cleanup
        if not cleanup["passed"]:
            result["status"] = "failed"
            failures.extend(cleanup["failures"])

    stats = result.get("timings", {}).get("stats", {})
    try:
        duty_probe = deps.duty_cycle_reader()
    except Exception:  # noqa: BLE001 - unavailable probe is recorded
        duty_probe = None
    noise = evaluate_noise(stats=stats, duty_probe=duty_probe)
    all_passed = result["status"] == "passed"
    cleanup_passed = bool(result.get("cleanup", {}).get("passed"))
    if all_passed and cleanup_passed and noise["status"] == "stable":
        status = "passed"
        exit_code = EXIT_OK
    else:
        status = "failed"
        exit_code = EXIT_FAILED
        if noise["status"] != "stable":
            failures.append(f"noise_rule_{noise['status']}")
    document: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _now_iso(),
        "mode": request.mode,
        "status": status,
        "exit_code": exit_code,
        "capacity_claim": "none",
        "runner": suitability["runner"],
        "github": suitability["github"],
        "revisions": suitability["revisions"],
        "suitability": suitability,
        "suitability_sha256": _canonical_sha256(suitability),
        "manifest": manifest,
        "manifest_path": None,
        "manifest_sha256": manifest_sha,
        "manifest_binding": {
            "checked_out_revision_sha": request.revision_sha,
            "workflow_sha": suitability.get("revisions", {}).get("workflow_sha"),
            "manifest_path": None,
            "manifest_sha256": manifest_sha,
            "recipe_sha256": manifest["recipe"]["sha256"],
            "binding": (
                "generated runtime smoke manifest bound to the checked-out "
                "revision and recipe digest"
            ),
        },
        "noise": noise,
        "run": result,
        "cleanup": {
            "passed": cleanup_passed,
            "failures": list(result.get("cleanup", {}).get("failures", [])),
        },
        "failures": failures,
    }
    return exit_code, document


# --- First-stage execution --------------------------------------------------


def _run_cell_scenario(
    request: QualificationRequest,
    deps: RunnerDeps,
    plan: RevisionPlan,
    cell: FirstStageCell,
    manifest: FirstStageManifest,
    disk_allowance: Mapping[str, Any],
    deadline: float,
    *,
    mark_process_started: Callable[[], None] | None = None,
) -> dict[str, Any]:
    """Execute one manifest-declared scenario command for the revision.

    The command is authored by task 510 inside the candidate manifest; this
    runner only supplies the run-scoped context, enforces the remaining wall
    budget, validates the sanitized JSON result and proves cleanup of the
    assigned namespace.
    """
    assert cell.scenario is not None
    command = list(cell.scenario["command"])
    timeout_seconds = cell.scenario.get("timeout_seconds")
    remaining = deadline - deps.monotonic()
    if remaining <= 0:
        return {
            "cell": cell.name,
            "status": "failed",
            "failure": "wall_budget_exceeded",
        }
    timeout = min(float(timeout_seconds or remaining), remaining)
    plan.run_dir.mkdir(parents=True, exist_ok=True)
    plan.staging_dir.mkdir(parents=True, exist_ok=True)
    cell_dir = plan.run_dir / cell.name
    cell_dir.mkdir(parents=True, exist_ok=True)
    output_path = cell_dir / "result.json"
    context_path = cell_dir / "context.json"
    context = {
        "schema_version": CELL_CONTEXT_SCHEMA_VERSION,
        "run_key": request.run_key,
        "revision_sha": plan.sha,
        "workflow_sha": request.workflow_sha,
        "origin_revision": request.revision_sha,
        "cell": cell.name,
        "cell_kind": cell.kind,
        "manifest_path": manifest.path,
        "manifest_sha256": manifest.sha256,
        "budget_seconds": manifest.budget_seconds,
        "disk_allowance": dict(disk_allowance),
        "resources": {
            "project": plan.project,
            "database_name": plan.database_name,
            "queue_name": plan.queue_name,
            "secret_dir": f"docker/secrets/{plan.secret_dir_name}",
            "staging_dir": "<scratch>",
        },
        "production_parity": {
            "postgres_image": PRODUCTION_DB_IMAGE,
            "redis_image": PRODUCTION_REDIS_IMAGE,
            "limits": PRODUCTION_LIMITS,
            "compose_files": [
                str(PRODUCTION_COMPOSE),
                str(QUALIFICATION_OVERRIDE),
            ],
        },
        "approved_cells": list(APPROVED_FIRST_STAGE_CELLS),
        "capacity_claim": "none",
    }
    _write_private_file(
        context_path,
        json.dumps(context, indent=2, sort_keys=True, allow_nan=False) + "\n",
    )
    env = _merged_env(
        deps,
        {
            "MKOBI_QUALIFICATION_RUN_KEY": request.run_key,
            "MKOBI_QUALIFICATION_REVISION_SHA": plan.sha,
            "MKOBI_QUALIFICATION_CELL": cell.name,
            "MKOBI_QUALIFICATION_PROJECT": plan.project,
            "MKOBI_QUALIFICATION_DATABASE": plan.database_name,
            "MKOBI_QUALIFICATION_QUEUE": plan.queue_name,
            "MKOBI_QUALIFICATION_MANIFEST_PATH": manifest.path,
            "MKOBI_QUALIFICATION_MANIFEST_SHA256": manifest.sha256,
            "MKOBI_QUALIFICATION_DISK_RESERVE_BYTES": str(
                disk_allowance["reserve_bytes"]
            ),
            "MKOBI_QUALIFICATION_SCRATCH_BUDGET_BYTES": str(
                disk_allowance["scratch_budget_bytes"]
            ),
            "MKOBI_QUALIFICATION_DISK_FREE_FLOOR_BYTES": str(
                disk_allowance.get("measured_free_floor_bytes")
            ),
            "MKOBI_QUALIFICATION_ORIGIN": str(plan.origin),
            "MKOBI_QUALIFICATION_STAGING_DIR": str(plan.staging_dir),
            "MKOBI_QUALIFICATION_ENV_FILE": str(plan.env_file),
            "MKOBI_QUALIFICATION_SECRET_DIR": str(plan.secret_dir),
            "MKOBI_QUALIFICATION_OUTPUT": str(output_path),
            "MKOBI_QUALIFICATION_CONTEXT": str(context_path),
            "MKOBI_QUALIFICATION_REPO_ROOT": str(request.repo_root),
        },
    )
    probe_before = host_throughput_probe()
    started = deps.monotonic()
    try:
        outcome = _run(deps, command, cwd=plan.origin, env=env, timeout=timeout)
    except Exception:
        # An unexpected seam exception after the launch boundary is conservatively
        # treated as possibly having started a child.
        if mark_process_started is not None:
            mark_process_started()
        raise
    if outcome.launch_started is not False and mark_process_started is not None:
        mark_process_started()
    elapsed_ms = round((deps.monotonic() - started) * 1000.0, 3)
    probe_after = host_throughput_probe()
    result: dict[str, Any] = {
        "cell": cell.name,
        "cell_kind": cell.kind,
        "status": "failed",
        "command": {
            "returncode": outcome.returncode,
            "stdout_bytes": len(outcome.stdout.encode("utf-8")),
            "stderr_bytes": len(outcome.stderr.encode("utf-8")),
            "duration_ms": elapsed_ms,
        },
        "cleanup": {},
        "failures": [],
    }
    if outcome.unavailable:
        result["failures"].append(f"scenario_unavailable:{outcome.unavailable}")
    elif outcome.returncode != 0:
        result["failures"].append(f"scenario_exit:{outcome.returncode}")
    parsed, scenario_result_failure = _load_scenario_result(output_path)
    if scenario_result_failure is not None:
        result["failures"].append(scenario_result_failure)
    if parsed is not None:
        schema_ok = parsed.get("schema_version") == CELL_RESULT_SCHEMA_VERSION
        cell_ok = parsed.get("cell") == cell.name
        cell_status = parsed.get("status")
        status_ok = cell_status in ("passed", "failed", "blocked")
        if not schema_ok:
            result["failures"].append("scenario_result_schema_mismatch")
        if not cell_ok:
            result["failures"].append("scenario_result_cell_mismatch")
        if not status_ok:
            result["failures"].append("scenario_result_status_invalid")
        if schema_ok and cell_ok and status_ok:
            result["status"] = cell_status
            allowed = {
                "metrics",
                "oracles",
                "timings",
                "resource",
                "notes",
                "blockers",
                "noise",
            }
            for key in allowed:
                if key in parsed:
                    result[key] = parsed[key]
    if result["failures"]:
        result["status"] = "failed"
    if outcome.launch_started is False:
        result["cleanup"] = {
            "passed": True,
            "checks": {"not_required": True},
            "note": "confirmed pre-spawn launch failure; no child started",
        }
        return result
    cleanup_checks: dict[str, Any] = {}
    for kind, argv in (
        (
            "containers",
            [
                "docker",
                "ps",
                "-aq",
                "--filter",
                f"label=com.docker.compose.project={plan.project}",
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
                f"label=com.docker.compose.project={plan.project}",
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
                f"label=com.docker.compose.project={plan.project}",
            ],
        ),
    ):
        check = _run(deps, argv, timeout=30)
        cleanup_checks[kind] = check.ok and not check.stdout.strip()
    try:
        shutil.rmtree(cell_dir)
    except OSError:
        pass
    cleanup_checks["scratch_removed"] = _path_state(cell_dir) is False
    cleanup_passed = all(cleanup_checks.values())
    result["cleanup"] = {"passed": cleanup_passed, "checks": cleanup_checks}
    if not cleanup_passed:
        result["status"] = "failed"
        result["failures"].append("cell_cleanup_unproved")
    if result["status"] == "passed":
        # Report-only host probe around the scenario run: only on a clean cell
        # so failed-cell artifacts keep their bounded size contract.
        result["host_probe"] = {
            "report_only": True,
            "gating": False,
            "before": probe_before,
            "after": probe_after,
        }
    return result


def _run_first_stage(
    request: QualificationRequest,
    deps: RunnerDeps,
    suitability: Mapping[str, Any],
    manifest: FirstStageManifest,
) -> tuple[int, dict[str, Any]]:
    deadline = deps.monotonic() + manifest.budget_seconds
    plan = _build_revision_plan(request)
    settings = MODE_SETTINGS["first-stage"]
    disk_state = suitability.get("resources", {}).get("disk", {})
    disk_allowance = {
        "reserve_bytes": settings.min_free_disk_bytes,
        "min_scratch_bytes": settings.min_scratch_bytes,
        "max_scratch_bytes": settings.max_scratch_bytes,
        "measured_free_floor_bytes": suitability["budgets"].get("free_floor_bytes"),
        "scratch_budget_bytes": suitability["budgets"].get("scratch_budget_bytes"),
        "scratch_probe": disk_state.get("scratch", {}),
        "docker_data_probe": disk_state.get("docker_data", {}),
        "scope": (
            "derived from observed usable disk at suitability; reserve and "
            "scratch budget apply on the filesystems holding scratch and "
            "Docker data"
        ),
    }
    cell_results: list[dict[str, Any]] = []
    blockers: list[dict[str, Any]] = []
    failures: list[str] = []
    cleanup_result: dict[str, Any] = {
        "passed": True,
        "failures": [],
        "note": "no disposable services started",
    }
    selected_cells = set(SCENARIO_GROUPS[request.scenario_group])
    any_scenario = any(
        cell.scenario is not None and cell.name in selected_cells
        for cell in manifest.cells
    )
    setup_started = False
    owns_run_dir = False
    owns_staging_dir = False
    owns_secret_dir = False
    scenario_started = False
    setup_cleanup_only = False
    setup_error_code: str | None = None

    def mark_process_started() -> None:
        nonlocal scenario_started
        scenario_started = True

    try:
        if any_scenario:
            if any(
                _path_state(path) is not False
                for path in (
                    plan.run_dir,
                    plan.staging_dir,
                    plan.secret_dir,
                    plan.env_file,
                )
            ):
                raise FileExistsError("run namespace already exists")
            setup_started = True
            plan.run_dir.mkdir(parents=True, exist_ok=False)
            owns_run_dir = True
            _write_ownership_marker_in_directory(plan.run_dir, request, deps)
            plan.staging_dir.mkdir(parents=True, exist_ok=False)
            owns_staging_dir = True
            _write_ownership_marker_in_directory(plan.staging_dir, request, deps)
            plan.secret_dir.mkdir(parents=True, exist_ok=False)
            owns_secret_dir = True
            _write_ownership_marker_in_directory(plan.secret_dir, request, deps)
            try:
                os.chmod(plan.secret_dir, 0o700)
            except OSError:
                pass
            _write_disposable_material(request, plan, deps)
        for cell in manifest.cells:
            if cell.name not in selected_cells:
                cell_results.append({
                    "cell": cell.name,
                    "kind": cell.kind,
                    "status": "not_selected",
                    "scenario_group": request.scenario_group,
                    "selection_reason": (
                        "bounded scenario group excludes this approved cell; "
                        "the approved manifest declaration is unchanged"
                    ),
                })
                continue
            if cell.scenario is None:
                blockers.append({
                    "code": "cell_scenario_not_declared",
                    "cell": cell.name,
                    "kind": cell.kind,
                    "owner": "510",
                    "detail": (
                        "the approved first-stage cell has no scenario "
                        "command in the manifest; task 510 owns the managed "
                        "harness and fixture adaptation"
                    ),
                })
                cell_results.append({
                    "cell": cell.name,
                    "kind": cell.kind,
                    "status": "blocked",
                })
                continue
            cell_result = _run_cell_scenario(
                request,
                deps,
                plan,
                cell,
                manifest,
                disk_allowance,
                deadline,
                mark_process_started=mark_process_started,
            )
            cell_results.append(cell_result)
            if cell_result["status"] == "failed":
                failures.append(f"{cell.name}:failed")
            elif cell_result["status"] == "blocked":
                blockers.append({
                    "code": "cell_scenario_blocked",
                    "cell": cell.name,
                    "owner": "510",
                    "detail": "scenario command reported a blocked cell",
                })
    except Exception as error:  # noqa: BLE001 - cleanup and structured evidence
        setup_error_code = (
            "filesystem_error" if isinstance(error, OSError) else "unexpected_error"
        )
        failures.append(setup_error_code)
        if not scenario_started:
            setup_cleanup_only = True
    finally:
        if setup_cleanup_only or (setup_started and not scenario_started):
            cleanup_result = _cleanup_owned_setup_paths(
                plan,
                owns_run_dir=owns_run_dir,
                owns_staging_dir=owns_staging_dir,
                owns_secret_dir=owns_secret_dir,
                expected_marker=_expected_ownership_marker(request, deps),
            )
            if not cleanup_result["passed"]:
                failures.extend(
                    f"cleanup:{item}" for item in cleanup_result["failures"]
                )
        elif setup_started:
            cleanup_result = _cleanup_project(
                request.repo_root,
                request.scratch_root,
                request.run_key,
                deps,
                request.invocation_token,
            )
            if not cleanup_result["passed"]:
                failures.extend(
                    f"cleanup:{item}" for item in cleanup_result["failures"]
                )
    if failures:
        status = "failed"
        exit_code = EXIT_FAILED
    elif blockers:
        status = "blocked"
        exit_code = EXIT_BLOCKED
    else:
        status = "passed"
        exit_code = EXIT_OK
    result: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _now_iso(),
        "mode": request.mode,
        "status": status,
        "exit_code": exit_code,
        "capacity_claim": "none",
        "scenario_group": request.scenario_group,
        "runner": suitability["runner"],
        "github": suitability["github"],
        "revisions": suitability["revisions"],
        "suitability": suitability,
        "suitability_sha256": _canonical_sha256(suitability),
        "manifest": manifest.document,
        "manifest_path": manifest.path,
        "manifest_sha256": manifest.sha256,
        "manifest_binding": {
            "checked_out_revision_sha": request.revision_sha,
            "origin_head": suitability
            .get("revisions", {})
            .get("origin", {})
            .get("head"),
            "workflow_sha": suitability.get("revisions", {}).get("workflow_sha"),
            "manifest_path": manifest.path,
            "manifest_sha256": manifest.sha256,
            "binding": (
                "manifest file hashed from the exact checked-out revision; "
                "manifest embeds no revision field"
            ),
        },
        "noise": {
            "rule": {
                "source": ".ai/research/519-po-capacity-decision.md",
                "max_drift_fraction": NOISE_MAX_DRIFT_FRACTION,
            },
            "status": "not_evaluated",
            "comparison_permitted": False,
            "capacity_claim_allowed": False,
            "detail": (
                "first-stage cells must supply their own A/A or duty-cycle "
                "evidence in the scenario result"
            ),
        },
        "run": None,
        "cells": cell_results,
        "blockers": blockers,
        "cleanup": cleanup_result,
        "failures": failures,
    }
    if setup_error_code is not None:
        result["error_code"] = setup_error_code
    return exit_code, result


# --- Cleanup command --------------------------------------------------------


def _path_state(path: Path) -> bool | None:
    """Return path existence, or None when metadata cannot be read."""
    try:
        return path.exists()
    except OSError:
        return None


def _remove_owned_path(path: Path, expected: Mapping[str, Any]) -> tuple[bool, str]:
    """Remove an owned directory only when its marker still matches expected.

    Per-path ownership is re-checked immediately before deletion. Non-marker
    contents are removed first and the marker is unlinked last; any failure
    before marker unlink leaves the marker untouched and present.
    """
    status = _marker_ownership_status(path, expected)
    if status == "absent":
        return True, status
    if status != "owned":
        return False, status
    marker = path / OWNERSHIP_MARKER_NAME
    try:
        marker_is_file = marker.is_file()
    except OSError:
        return False, "metadata_unavailable"
    if not marker_is_file:
        return False, "unowned"
    try:
        with os.scandir(path) as entries:
            children = list(entries)
    except FileNotFoundError:
        return True, "absent"
    except OSError:
        return False, "metadata_unavailable"
    classified: list[tuple[bool, str, str]] = []
    for entry in children:
        if entry.name == OWNERSHIP_MARKER_NAME:
            continue
        try:
            is_dir = entry.is_dir(follow_symlinks=False)
        except OSError:
            return False, "owned"
        classified.append((is_dir, entry.name, entry.path))
    # Remove directories first, then files, with the marker excluded until last.
    classified.sort(key=lambda item: (not item[0], item[1]))
    for is_dir, _name, child_path in classified:
        try:
            if is_dir:
                shutil.rmtree(child_path)
            else:
                os.unlink(child_path)
        except FileNotFoundError:
            continue
        except OSError:
            return False, "owned"
    # Re-check the marker immediately before unlinking it.
    marker_status = _marker_ownership_status(path, expected)
    if marker_status != "owned":
        return False, marker_status if marker_status != "absent" else "unowned"
    try:
        os.unlink(marker)
    except FileNotFoundError:
        pass
    except OSError:
        return False, "owned"
    try:
        os.rmdir(path)
    except FileNotFoundError:
        return True, "owned"
    except OSError:
        return False, "owned"
    return True, "owned"


def _remove_owned_namespace_paths(
    plan: RevisionPlan,
    *,
    owns_run_dir: bool,
    owns_staging_dir: bool,
    owns_secret_dir: bool,
    expected: Mapping[str, Any],
) -> dict[str, Any]:
    """Verify and remove owned namespace paths, preserving unowned children.

    Every existing path is re-verified against the expected ownership marker
    immediately before deletion by ``_remove_owned_path``. A replaced or
    unowned path is kept and reported as a conflict/failure.
    """
    entries = (
        ("run_dir", plan.run_dir, owns_run_dir),
        ("staging_dir", plan.staging_dir, owns_staging_dir),
        ("secret_dir", plan.secret_dir, owns_secret_dir),
    )
    owned_paths = [name for name, _path, owned in entries if owned]
    removed = {"run_dir": False, "staging_dir": False, "secret_dir": False}
    statuses = {
        "run_dir": "absent",
        "staging_dir": "absent",
        "secret_dir": "absent",
    }
    failures: list[str] = []
    conflicts: list[str] = []
    if owns_staging_dir:
        removed["staging_dir"], statuses["staging_dir"] = _remove_owned_path(
            plan.staging_dir, expected
        )
        if not removed["staging_dir"]:
            if statuses["staging_dir"] == "owned":
                # An owned path with matching markers that failed removal is a
                # retry condition, not an ownership/provenance conflict.
                failures.append("staging_dir_removal_unproved")
            else:
                failures.append(f"staging_dir_{statuses['staging_dir']}_preserved")
                conflicts.append(f"staging_dir_{statuses['staging_dir']}")
    else:
        staging_state = _path_state(plan.staging_dir)
        removed["staging_dir"] = staging_state is False
        statuses["staging_dir"] = (
            "not_owned"
            if staging_state is True
            else ("absent" if staging_state is False else "metadata_unavailable")
        )
        if staging_state is True and owns_run_dir:
            conflicts.append("staging_dir_not_owned")
    staging_blocks_parent = _path_state(plan.staging_dir) is not False
    if owns_run_dir:
        if staging_blocks_parent:
            removed["run_dir"] = False
            statuses["run_dir"] = _marker_ownership_status(plan.run_dir, expected)
            if "staging_dir_not_owned" in conflicts:
                failures.append("run_dir_unowned_child_conflict")
            else:
                failures.append("run_dir_child_removal_unproved")
        else:
            removed["run_dir"], statuses["run_dir"] = _remove_owned_path(
                plan.run_dir, expected
            )
            if not removed["run_dir"]:
                if statuses["run_dir"] == "owned":
                    failures.append("run_dir_removal_unproved")
                else:
                    failures.append(f"run_dir_{statuses['run_dir']}_preserved")
                    conflicts.append(f"run_dir_{statuses['run_dir']}")
    else:
        run_state = _path_state(plan.run_dir)
        removed["run_dir"] = run_state is False
        statuses["run_dir"] = (
            "not_owned"
            if run_state is True
            else ("absent" if run_state is False else "metadata_unavailable")
        )
    if owns_secret_dir:
        removed["secret_dir"], statuses["secret_dir"] = _remove_owned_path(
            plan.secret_dir, expected
        )
        if not removed["secret_dir"]:
            if statuses["secret_dir"] == "owned":
                failures.append("secret_dir_removal_unproved")
            else:
                failures.append(f"secret_dir_{statuses['secret_dir']}_preserved")
                conflicts.append(f"secret_dir_{statuses['secret_dir']}")
    else:
        secret_state = _path_state(plan.secret_dir)
        removed["secret_dir"] = secret_state is False
        statuses["secret_dir"] = (
            "not_owned"
            if secret_state is True
            else ("absent" if secret_state is False else "metadata_unavailable")
        )
        if secret_state is True:
            conflicts.append("secret_dir_not_owned")
    kept_paths = [name for name, path, _owned in entries if _path_state(path) is True]
    owned_remaining = any(
        owned and _path_state(path) is not False
        for _name, path, owned in entries
        if owned
    )
    marker_present = any(_marker_file_present(path) for _name, path, _owned in entries)
    owned_existing = [
        path for _name, path, owned in entries if owned and _path_state(path) is True
    ]
    owned_marker_present = bool(owned_existing) and all(
        _marker_ownership_status(path, expected) == "owned" for path in owned_existing
    )
    return {
        "owned_paths": owned_paths,
        "removed": removed,
        "ownership_checks": statuses,
        "failures": failures,
        "conflicts": conflicts,
        "kept_paths": kept_paths,
        "ownership_marker_present": marker_present,
        "preserved_for_cleanup_retry": bool(
            owned_remaining and owned_marker_present and not conflicts
        ),
    }


def _cleanup_owned_setup_paths(
    plan: RevisionPlan,
    *,
    owns_run_dir: bool,
    owns_staging_dir: bool,
    owns_secret_dir: bool,
    expected_marker: Mapping[str, Any],
) -> dict[str, Any]:
    removal = _remove_owned_namespace_paths(
        plan,
        owns_run_dir=owns_run_dir,
        owns_staging_dir=owns_staging_dir,
        owns_secret_dir=owns_secret_dir,
        expected=expected_marker,
    )
    removed = removal["removed"]
    failures = list(removal["failures"])
    if removal["preserved_for_cleanup_retry"]:
        reason = (
            "owned path removal unproved; ownership marker retained for "
            "fallback cleanup retry"
        )
    elif removal["conflicts"]:
        reason = (
            "unowned or mismatched path preserved without deletion; "
            "no matching ownership proof"
        )
    elif removal["failures"]:
        reason = "filesystem removal unproved; ownership marker not present"
    else:
        reason = "removed" if removal["owned_paths"] else "not_owned_paths_preserved"
    return {
        "database": {"status": "not_created"},
        "compose": {"status": "not_required"},
        "filesystem": {
            "scratch_removed": removed["run_dir"],
            "staging_removed": removed["staging_dir"],
            "secret_dir_removed": removed["secret_dir"],
            "owned_paths": removal["owned_paths"],
            "kept_paths": removal["kept_paths"],
            "ownership_checks": removal["ownership_checks"],
            "ownership_conflicts": removal["conflicts"],
            "ownership_marker_present": removal["ownership_marker_present"],
            "preserved_for_cleanup_retry": removal["preserved_for_cleanup_retry"],
            "reason": reason,
        },
        "failures": failures,
        "passed": not failures,
        "note": (
            "partial setup cleanup removed only invocation-owned paths; "
            "no services started"
        ),
    }


def _cleanup_project(
    repo_root: Path,
    scratch_root: Path,
    run_key: str,
    deps: RunnerDeps,
    invocation_token: str,
) -> dict[str, Any]:
    """Tear down and prove absence of the run-scoped namespace."""
    project = f"mkobi-qual-{run_key}"
    run_dir = scratch_root / run_key
    env_file = run_dir / "qualification.env"
    secret_dir = repo_root / "docker" / "secrets" / f"qualification-{run_key}"
    expected = _ownership_marker_document(
        run_key=run_key,
        repo_root=repo_root,
        scratch_root=scratch_root,
        env=deps.env,
        invocation_token=invocation_token,
    )
    result: dict[str, Any] = {
        "run_key": run_key,
        "project": project,
        "down": "not_required",
        "absent": {},
        "filesystem": {},
        "passed": True,
        "failures": [],
    }
    try:
        env_file_present = env_file.is_file()
    except OSError:
        env_file_present = False
        result["down"] = "unproved"
        result["failures"].append(f"{project}:compose_down_unproved")
    if env_file_present:
        argv = [
            "docker",
            "compose",
            "-p",
            project,
            "--env-file",
            str(env_file),
            "-f",
            str(repo_root / PRODUCTION_COMPOSE),
            "-f",
            str(repo_root / QUALIFICATION_OVERRIDE),
            "down",
            "-v",
            "--remove-orphans",
        ]
        down = _run(deps, argv, timeout=180)
        result["down"] = "removed" if down.ok else "unproved"
        if not down.ok:
            result["failures"].append(f"{project}:compose_down_unproved")
    for kind, argv in (
        (
            "containers",
            [
                "docker",
                "ps",
                "-aq",
                "--filter",
                f"label=com.docker.compose.project={project}",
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
                f"label=com.docker.compose.project={project}",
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
                f"label=com.docker.compose.project={project}",
            ],
        ),
    ):
        check = _run(deps, argv, timeout=30)
        absent = check.ok and not check.stdout.strip()
        result["absent"][kind] = absent
        if not absent:
            result["passed"] = False
            result["failures"].append(f"{project}:{kind}_present_or_unproved")
    resources_proved = (
        result["down"] != "unproved"
        and bool(result["absent"])
        and all(result["absent"].values())
    )
    if resources_proved:
        staging_path = run_dir / "staging"
        staging_removed, staging_status = _remove_owned_path(staging_path, expected)
        staging_block = _path_state(staging_path) is not False
        ownership_checks: dict[str, str] = {}
        removed: dict[str, bool] = {}
        kept_paths: list[str] = []
        conflicts: list[str] = []
        if staging_block:
            kept_paths.append("staging_dir")
            if staging_status not in ("owned", "absent"):
                conflicts.append(f"staging_dir_{staging_status}")
                result["passed"] = False
                result["failures"].append(
                    f"{project}:staging_dir_{staging_status}_preserved"
                )
            else:
                # Owned staging with matching markers failed removal; record a
                # retryable failure, not an ownership/provenance conflict.
                result["passed"] = False
                result["failures"].append(f"{project}:staging_dir_removal_unproved")
            run_status = _marker_ownership_status(run_dir, expected)
            ownership_checks["scratch"] = run_status
            removed["scratch"] = False
            kept_paths.append("scratch")
            result["passed"] = False
            result["failures"].append(f"{project}:scratch_child_removal_unproved")
        else:
            run_removed, run_status = _remove_owned_path(run_dir, expected)
            ownership_checks["scratch"] = run_status
            removed["scratch"] = run_removed
            if not run_removed:
                kept_paths.append("scratch")
                result["passed"] = False
                if run_status == "owned":
                    result["failures"].append(
                        f"{project}:scratch_filesystem_not_removed"
                    )
                else:
                    conflicts.append(f"scratch_{run_status}")
                    result["failures"].append(
                        f"{project}:scratch_{run_status}_preserved"
                    )
        secret_removed, secret_status = _remove_owned_path(secret_dir, expected)
        ownership_checks["secret_dir"] = secret_status
        removed["secret_dir"] = secret_removed
        if not secret_removed:
            kept_paths.append("secret_dir")
            result["passed"] = False
            if secret_status == "owned":
                result["failures"].append(
                    f"{project}:secret_dir_filesystem_not_removed"
                )
            else:
                conflicts.append(f"secret_dir_{secret_status}")
                result["failures"].append(
                    f"{project}:secret_dir_{secret_status}_preserved"
                )
        owned_remaining = any(
            ownership_checks[name] == "owned" and not removed[name]
            for name in ("scratch", "secret_dir")
        )
        owned_existing = [
            path
            for path in (run_dir, staging_path, secret_dir)
            if _path_state(path) is True
        ]
        owned_marker_present = bool(owned_existing) and all(
            _marker_ownership_status(path, expected) == "owned"
            for path in owned_existing
        )
        marker_present = any(
            _marker_file_present(path) for path in (run_dir, staging_path, secret_dir)
        )
        retry_preserved = bool(
            owned_remaining and owned_marker_present and not conflicts
        )
        if kept_paths:
            if retry_preserved:
                reason = (
                    "ownership path removal unproved; ownership marker retained "
                    "for fallback cleanup retry"
                )
            elif conflicts:
                reason = (
                    "unowned or mismatched path preserved without deletion; "
                    "no matching ownership proof"
                )
            else:
                reason = "filesystem removal unproved; ownership marker not present"
        else:
            reason = "removed"
        result["filesystem"] = {
            "scratch_removed": removed["scratch"],
            "secret_dir_removed": removed["secret_dir"],
            "kept_paths": kept_paths,
            "ownership_checks": ownership_checks,
            "ownership_conflicts": conflicts,
            "ownership_marker_present": marker_present,
            "preserved_for_cleanup_retry": retry_preserved,
            "reason": reason,
        }
    else:
        run_state = _path_state(run_dir)
        secret_state = _path_state(secret_dir)
        metadata_known = run_state is not None and secret_state is not None
        scratch_removed = run_state is False if metadata_known else False
        secret_removed = secret_state is False if metadata_known else False
        preserved = (run_state or secret_state) if metadata_known else True
        owned_marker_present = any(
            _marker_ownership_status(path, expected) == "owned"
            for path in (run_dir, run_dir / "staging", secret_dir)
            if _path_state(path) is True
        )
        marker_present = any(
            _marker_file_present(path)
            for path in (run_dir, run_dir / "staging", secret_dir)
        )
        result["filesystem"] = {
            "scratch_removed": scratch_removed,
            "secret_dir_removed": secret_removed,
            "ownership_marker_present": marker_present,
            "preserved_for_cleanup_retry": bool(preserved and owned_marker_present),
            "reason": (
                "compose absence unproved; run-scoped env/secret state retained "
                "for fallback cleanup retry"
            ),
        }
        result["passed"] = False
    if result["down"] == "unproved":
        result["passed"] = False
    return result


# --- Output helpers and command handlers ------------------------------------


def _print_structured(document: Mapping[str, Any]) -> None:
    """Print a compact sanitized line; never print credentials or raw output."""
    try:
        line = json.dumps(document, sort_keys=True, allow_nan=False)
    except (TypeError, ValueError, RecursionError, OverflowError, MemoryError):
        line = json.dumps(
            {"status": "failed", "failures": ["result_serialization_failed"]},
            sort_keys=True,
            allow_nan=False,
        )
    sys.stdout.write(line + "\n")


def _result_for_unavailable(
    request: QualificationRequest | None,
    suitability: Mapping[str, Any] | None,
    message: str,
) -> dict[str, Any]:
    document: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _now_iso(),
        "mode": request.mode if request else None,
        "status": "unavailable",
        "exit_code": EXIT_UNAVAILABLE,
        "capacity_claim": "none",
        "failures": [message],
    }
    if suitability is not None:
        document["suitability"] = suitability
        document["suitability_sha256"] = _canonical_sha256(suitability)
        document["runner"] = suitability.get("runner")
        document["github"] = suitability.get("github")
        document["revisions"] = suitability.get("revisions")
    if request is not None and request.reference_binding is not None:
        binding_record = _reference_binding_record(request, document, None)
        if binding_record is not None:
            document["reference_binding"] = binding_record
    return document


def _validate_suitability_report_document(
    document: Mapping[str, Any], request: QualificationRequest
) -> None:
    """Validate every report field that downstream execution reads.

    Malformed types are refused with a bounded static schema error before the
    smoke or first-stage execution path can touch the report. Diagnostics use
    fixed field labels and never echo report-controlled keys or values.
    """

    def fail(message: str) -> None:
        raise SuitabilityReportError("suitability_report_invalid_schema", message)

    def require_key(mapping: Mapping[str, Any], key: str, path: str) -> Any:
        if key not in mapping:
            fail(f"{path}.{key} is required")
        return mapping[key]

    def require_dict(value: Any, path: str) -> dict[str, Any]:
        if not isinstance(value, dict):
            fail(f"{path} must be an object")
        return value

    def require_list(value: Any, path: str) -> list[Any]:
        if not isinstance(value, list):
            fail(f"{path} must be a list")
        return value

    def require_str(value: Any, path: str, *, allow_none: bool = False) -> None:
        if value is None and allow_none:
            return
        if not isinstance(value, str):
            fail(
                f"{path} must be a string or null"
                if allow_none
                else f"{path} must be a string"
            )

    def require_bool(value: Any, path: str) -> None:
        if not isinstance(value, bool):
            fail(f"{path} must be a boolean")

    def require_int(value: Any, path: str, *, allow_none: bool = False) -> None:
        if value is None and allow_none:
            return
        if isinstance(value, bool) or not isinstance(value, int):
            fail(
                f"{path} must be an integer or null"
                if allow_none
                else f"{path} must be an integer"
            )

    def require_number(value: Any, path: str) -> None:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            fail(f"{path} must be a number")
        if isinstance(value, float) and not math.isfinite(value):
            fail(f"{path} must be a finite number")

    def validate_limit(value: Any, path: str) -> None:
        limit = require_dict(value, path)
        require_number(
            require_key(limit, "cpus", path),
            f"{path}.cpus",
        )
        require_int(
            require_key(limit, "memory_bytes", path),
            f"{path}.memory_bytes",
        )
        for key in limit:
            if not isinstance(key, str):
                fail(f"{path} keys must be strings")
            if key not in ("cpus", "memory_bytes"):
                fail(f"{path} contains an unsupported field")

    def validate_limits_mapping(value: Any, path: str) -> None:
        mapping = require_dict(value, path)
        for service in ("db", "app", "rq-worker", "redis"):
            validate_limit(
                require_key(mapping, service, path),
                f"{path}.{service}",
            )
        for key in mapping:
            if not isinstance(key, str):
                fail(f"{path} keys must be strings")
            if key not in ("db", "app", "rq-worker", "redis"):
                fail(f"{path} contains an unsupported service entry")

    expected_top = (
        "schema_version",
        "generated_at",
        "mode",
        "verdict",
        "passed",
        "runner",
        "github",
        "revisions",
        "resources",
        "budgets",
        "tools",
        "production_parity",
        "checks",
        "failures",
    )
    for key in expected_top:
        require_key(document, key, "report")
    schema_version = document["schema_version"]
    if (
        not isinstance(schema_version, str)
        or schema_version != SUITABILITY_SCHEMA_VERSION
    ):
        fail("report.schema_version is not supported")
    require_str(document["generated_at"], "report.generated_at")
    mode = document["mode"]
    if not isinstance(mode, str) or mode != request.mode:
        fail("report.mode does not match --mode")
    verdict = document["verdict"]
    if not isinstance(verdict, str) or verdict != "passed":
        fail("report.verdict is not passed")
    if document["passed"] is not True:
        fail("report.passed must be true")

    runner = require_dict(document["runner"], "report.runner")
    for key in ("policy", "class", "environment", "os", "arch", "platform", "python"):
        require_str(require_key(runner, key, "report.runner"), f"report.runner.{key}")
    for key in ("image_os", "image_version"):
        require_str(
            require_key(runner, key, "report.runner"),
            f"report.runner.{key}",
            allow_none=True,
        )
    require_bool(
        require_key(runner, "github_actions", "report.runner"),
        "report.runner.github_actions",
    )

    github = require_dict(document["github"], "report.github")
    for key in (
        "workflow",
        "run_id",
        "run_attempt",
        "event_name",
        "ref",
        "ref_name",
        "sha",
        "repository",
    ):
        require_str(
            require_key(github, key, "report.github"),
            f"report.github.{key}",
            allow_none=True,
        )

    revisions = require_dict(document["revisions"], "report.revisions")
    revision_sha = require_key(revisions, "revision_sha", "report.revisions")
    require_str(revision_sha, "report.revisions.revision_sha")
    if revision_sha != request.revision_sha:
        fail("report.revisions.revision_sha does not match --revision-sha")
    require_str(
        require_key(revisions, "workflow_sha", "report.revisions"),
        "report.revisions.workflow_sha",
        allow_none=True,
    )
    origin = require_dict(
        require_key(revisions, "origin", "report.revisions"),
        "report.revisions.origin",
    )
    require_str(
        require_key(origin, "requested_sha", "report.revisions.origin"),
        "report.revisions.origin.requested_sha",
    )
    require_bool(
        require_key(origin, "verified", "report.revisions.origin"),
        "report.revisions.origin.verified",
    )
    require_str(
        require_key(origin, "head", "report.revisions.origin"),
        "report.revisions.origin.head",
    )

    budgets = require_dict(document["budgets"], "report.budgets")
    for key in (
        "wall_budget_seconds",
        "min_free_disk_bytes",
        "min_scratch_bytes",
        "max_scratch_bytes",
        "disk_free_bytes",
        "free_floor_bytes",
        "scratch_budget_bytes",
        "min_memory_total_bytes",
        "min_memory_available_bytes",
        "min_cpu_count",
    ):
        require_int(
            require_key(budgets, key, "report.budgets"), f"report.budgets.{key}"
        )
    for key in ("scratch_free_bytes", "docker_free_bytes"):
        require_int(
            require_key(budgets, key, "report.budgets"),
            f"report.budgets.{key}",
            allow_none=True,
        )

    resources = require_dict(document["resources"], "report.resources")
    require_int(
        require_key(resources, "cpu_count", "report.resources"),
        "report.resources.cpu_count",
        allow_none=True,
    )
    memory = require_key(resources, "memory", "report.resources")
    if memory is not None:
        memory_dict = require_dict(memory, "report.resources.memory")
        require_int(
            require_key(memory_dict, "total_bytes", "report.resources.memory"),
            "report.resources.memory.total_bytes",
        )
        require_int(
            require_key(memory_dict, "available_bytes", "report.resources.memory"),
            "report.resources.memory.available_bytes",
            allow_none=True,
        )
    disk = require_dict(
        require_key(resources, "disk", "report.resources"),
        "report.resources.disk",
    )
    require_int(
        require_key(disk, "free_floor_bytes", "report.resources.disk"),
        "report.resources.disk.free_floor_bytes",
    )
    for probe_name in ("scratch", "docker_data"):
        probe_path = f"report.resources.disk.{probe_name}"
        probe = require_dict(
            require_key(disk, probe_name, "report.resources.disk"),
            probe_path,
        )
        require_bool(
            require_key(probe, "available", probe_path), f"{probe_path}.available"
        )
        require_str(
            require_key(probe, "path_label", probe_path),
            f"{probe_path}.path_label",
        )
        if probe["available"]:
            for key in ("free_bytes", "total_bytes", "used_bytes"):
                require_int(
                    require_key(probe, key, probe_path),
                    f"{probe_path}.{key}",
                )
        else:
            require_str(
                require_key(probe, "reason", probe_path),
                f"{probe_path}.reason",
            )

    tools = require_dict(document["tools"], "report.tools")
    for key, value in tools.items():
        if not isinstance(key, str):
            fail("report.tools keys must be strings")
        require_str(value, "report.tools value", allow_none=True)

    parity = require_dict(document["production_parity"], "report.production_parity")
    for key in ("postgres_image", "redis_image", "override_sha256"):
        require_str(
            require_key(parity, key, "report.production_parity"),
            f"report.production_parity.{key}",
        )
    validate_limits_mapping(
        require_key(parity, "limits", "report.production_parity"),
        "report.production_parity.limits",
    )
    compose_sha = require_dict(
        require_key(parity, "compose_sha256", "report.production_parity"),
        "report.production_parity.compose_sha256",
    )
    for key, value in compose_sha.items():
        if not isinstance(key, str):
            fail("report.production_parity.compose_sha256 keys must be strings")
        require_str(
            value,
            "report.production_parity.compose_sha256 value",
            allow_none=True,
        )
    deviations = require_list(
        require_key(parity, "deviations", "report.production_parity"),
        "report.production_parity.deviations",
    )
    for item in deviations:
        require_str(item, "report.production_parity.deviations item")
    if "declared_images" in parity:
        declared_images = require_dict(
            parity["declared_images"],
            "report.production_parity.declared_images",
        )
        for service in ("db", "app", "rq-worker", "redis"):
            require_str(
                require_key(
                    declared_images,
                    service,
                    "report.production_parity.declared_images",
                ),
                f"report.production_parity.declared_images.{service}",
            )
        for key, value in declared_images.items():
            if not isinstance(key, str):
                fail("report.production_parity.declared_images keys must be strings")
            if key not in ("db", "app", "rq-worker", "redis"):
                fail(
                    "report.production_parity.declared_images contains an unsupported service entry"
                )
            require_str(
                value,
                f"report.production_parity.declared_images.{key}",
            )
    if "declared_limits" in parity:
        validate_limits_mapping(
            parity["declared_limits"],
            "report.production_parity.declared_limits",
        )
    for key in ("smoke_services", "not_started_services"):
        if key in parity:
            items = require_list(
                parity[key],
                f"report.production_parity.{key}",
            )
            for item in items:
                require_str(item, f"report.production_parity.{key} item")

    checks = require_list(document["checks"], "report.checks")
    for index, entry in enumerate(checks):
        entry_path = f"report.checks[{index}]"
        entry_dict = require_dict(entry, entry_path)
        require_str(require_key(entry_dict, "name", entry_path), f"{entry_path}.name")
        require_bool(
            require_key(entry_dict, "passed", entry_path),
            f"{entry_path}.passed",
        )
        if "detail" in entry_dict:
            require_str(entry_dict["detail"], f"{entry_path}.detail")
    failures = require_list(document["failures"], "report.failures")
    for index, value in enumerate(failures):
        require_str(value, f"report.failures[{index}]")


def _parse_finite_json_text(text: str) -> Any:
    """Parse JSON while rejecting non-finite tokens and exponent overflow."""

    def reject_constant(token: str) -> Any:
        raise ValueError("non-finite JSON constant")

    def parse_finite_float(token: str) -> float:
        value = float(token)
        if not math.isfinite(value):
            raise ValueError("non-finite JSON number")
        return value

    return json.loads(
        text,
        parse_constant=reject_constant,
        parse_float=parse_finite_float,
    )


def _structured_value_problem(
    value: Any,
    *,
    max_depth: int,
    max_expanded_bytes: int = 2 * 1024 * 1024,
    max_expanded_nodes: int = 1_000_000,
) -> str | None:
    """Return a static reason when a parsed structure exceeds execution bounds.

    Shared acyclic references are allowed; only references to an active
    ancestor are rejected as cycles. Subtree depth, expanded-byte and
    expanded-node results are memoized per object, so references are charged
    each time they appear without expanding the traversal exponentially.
    """
    active: set[int] = set()
    memo: dict[int, tuple[str | None, int, int, int]] = {}

    def visit(item: Any, depth: int) -> tuple[str | None, int, int, int]:
        if depth > max_depth:
            return "depth", 1, 0, 0
        if isinstance(item, bool):
            return None, 1, 5, 1
        if item is None:
            return None, 1, 4, 1
        if isinstance(item, str):
            return None, 1, len(json.dumps(item, ensure_ascii=True)), 1
        if isinstance(item, int):
            if item >= _STRUCTURED_INT_MAGNITUDE or item <= -_STRUCTURED_INT_MAGNITUDE:
                return "int_range", 1, 0, 0
            digits = (abs(item).bit_length() * 30103) // 100000 + 1
            return None, 1, digits + (1 if item < 0 else 0), 1
        if isinstance(item, float):
            if not math.isfinite(item):
                return "non_finite", 1, 0, 0
            return None, 1, 24, 1
        if isinstance(item, (dict, list)):
            ident = id(item)
            if ident in active:
                return "cycle", 1, 0, 0
            if ident in memo:
                problem, height, expanded_bytes, expanded_nodes = memo[ident]
                if problem is not None:
                    return problem, height, expanded_bytes, expanded_nodes
                if depth + height - 1 > max_depth:
                    return "depth", height, expanded_bytes, expanded_nodes
                if (
                    expanded_bytes > max_expanded_bytes
                    or expanded_nodes > max_expanded_nodes
                ):
                    return "expanded", height, expanded_bytes, expanded_nodes
                return None, height, expanded_bytes, expanded_nodes
            active.add(ident)
            height = 1
            expanded_bytes = 2
            expanded_nodes = 1
            problem: str | None = None
            if isinstance(item, dict):
                for key, child in item.items():
                    if not isinstance(key, str):
                        problem = "non_string_key"
                        break
                    key_bytes = len(json.dumps(key, ensure_ascii=True)) + 1
                    child_problem, child_height, child_bytes, child_nodes = visit(
                        child, depth + 1
                    )
                    if child_problem is not None:
                        problem = child_problem
                        break
                    height = max(height, 1 + child_height)
                    expanded_bytes += key_bytes + child_bytes + 1
                    expanded_nodes += 1 + child_nodes
                    if (
                        expanded_bytes > max_expanded_bytes
                        or expanded_nodes > max_expanded_nodes
                    ):
                        problem = "expanded"
                        break
            else:
                for child in item:
                    child_problem, child_height, child_bytes, child_nodes = visit(
                        child, depth + 1
                    )
                    if child_problem is not None:
                        problem = child_problem
                        break
                    height = max(height, 1 + child_height)
                    expanded_bytes += child_bytes + 1
                    expanded_nodes += child_nodes
                    if (
                        expanded_bytes > max_expanded_bytes
                        or expanded_nodes > max_expanded_nodes
                    ):
                        problem = "expanded"
                        break
            active.discard(ident)
            memo[ident] = (problem, height, expanded_bytes, expanded_nodes)
            return problem, height, expanded_bytes, expanded_nodes
        return "unsupported_type", 1, 0, 0

    problem, _height, _expanded_bytes, _expanded_nodes = visit(value, 1)
    return problem


def _load_scenario_result(
    output_path: Path,
) -> tuple[dict[str, Any] | None, str | None]:
    try:
        output_is_file = output_path.is_file()
    except OSError:
        return None, "scenario_result_unreadable"
    if not output_is_file:
        return None, "scenario_result_missing"
    try:
        with output_path.open("rb") as handle:
            raw = handle.read(MAX_SCENARIO_RESULT_BYTES + 1)
    except OSError:
        return None, "scenario_result_unreadable"
    if len(raw) > MAX_SCENARIO_RESULT_BYTES:
        return None, "scenario_result_too_large"
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return None, "scenario_result_unparseable"
    try:
        loaded = _parse_finite_json_text(text)
    except (ValueError, RecursionError, MemoryError, OverflowError):
        return None, "scenario_result_unparseable"
    if not isinstance(loaded, dict):
        return None, "scenario_result_unparseable"
    problem = _structured_value_problem(
        loaded,
        max_depth=MAX_SCENARIO_RESULT_DEPTH,
        max_expanded_bytes=MAX_SCENARIO_RESULT_EXPANDED_BYTES,
        max_expanded_nodes=MAX_SCENARIO_RESULT_EXPANDED_NODES,
    )
    if problem == "depth":
        return None, "scenario_result_too_deep"
    if problem is not None:
        return None, "scenario_result_unparseable"
    return loaded, None


def _load_suitability_report(
    path: Path, request: QualificationRequest
) -> dict[str, Any]:
    try:
        report_is_file = path.is_file()
    except OSError as error:
        raise SuitabilityReportError(
            "suitability_report_unreadable", "--suitability report is unreadable"
        ) from error
    if not report_is_file:
        raise SuitabilityReportError(
            "suitability_report_not_found", "--suitability report does not exist"
        )
    try:
        with path.open("rb") as handle:
            raw = handle.read(MAX_SUITABILITY_REPORT_BYTES + 1)
    except OSError as error:
        raise SuitabilityReportError(
            "suitability_report_unreadable", "--suitability report is unreadable"
        ) from error
    if len(raw) > MAX_SUITABILITY_REPORT_BYTES:
        raise SuitabilityReportError(
            "suitability_report_too_large",
            "--suitability report exceeds the bounded size",
        )
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as error:
        raise SuitabilityReportError(
            "suitability_report_invalid_utf8",
            "--suitability report is not valid UTF-8",
        ) from error
    try:
        document = _parse_finite_json_text(text)
    except (ValueError, RecursionError, MemoryError, OverflowError) as error:
        raise SuitabilityReportError(
            "suitability_report_invalid_json",
            "--suitability report is not valid JSON",
        ) from error
    if not isinstance(document, dict):
        raise SuitabilityReportError(
            "suitability_report_not_object",
            "--suitability report must be a JSON object",
        )
    problem = _structured_value_problem(
        document,
        max_depth=MAX_SUITABILITY_REPORT_DEPTH,
        max_expanded_bytes=MAX_SUITABILITY_REPORT_EXPANDED_BYTES,
        max_expanded_nodes=MAX_SUITABILITY_REPORT_EXPANDED_NODES,
    )
    if problem == "depth":
        raise SuitabilityReportError(
            "suitability_report_too_deep",
            "--suitability report exceeds the bounded nesting depth",
        )
    if problem == "expanded":
        raise SuitabilityReportError(
            "suitability_report_too_large",
            "--suitability report exceeds the expanded size bound",
        )
    if problem is not None:
        raise SuitabilityReportError(
            "suitability_report_invalid_json",
            "--suitability report is not valid JSON",
        )
    _validate_suitability_report_document(document, request)
    return document


def _normalized_env_value(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _suitability_report_identity_problems(
    report: Mapping[str, Any],
    request: QualificationRequest,
    deps: RunnerDeps,
    current_revisions: Mapping[str, Any],
) -> tuple[list[dict[str, Any]], list[str]]:
    """Bind a reused suitability report to the current dispatch and run identity."""
    checks: list[dict[str, Any]] = []
    failures: list[str] = []

    def check(
        name: str,
        passed: bool,
        detail: str = "",
        measured: Any = None,
    ) -> None:
        entry: dict[str, Any] = {"name": name, "passed": bool(passed)}
        if detail:
            entry["detail"] = detail
        if measured is not None:
            entry["measured"] = measured
        checks.append(entry)
        if not passed:
            failures.append(f"{name}: {detail}" if detail else name)

    report_revisions = report.get("revisions")
    if not isinstance(report_revisions, dict):
        report_revisions = {}
    report_workflow = report_revisions.get("workflow_sha")
    current_workflow = current_revisions.get("workflow_sha")
    check(
        "report_revision_sha",
        report_revisions.get("revision_sha") == request.revision_sha,
        "supplied suitability report revision does not match the request",
        {
            "report": report_revisions.get("revision_sha"),
            "request": request.revision_sha,
        },
    )
    check(
        "report_workflow_sha",
        report_workflow == current_workflow,
        "supplied suitability report workflow revision does not match the current checkout",
        {"report": report_workflow, "current": current_workflow},
    )
    report_lane = report_revisions.get("lane_identity")
    expected_lane = request.lane.to_dict()
    check(
        "report_lane_identity",
        isinstance(report_lane, dict) and report_lane == expected_lane,
        "supplied suitability report lane identity does not match the request lane",
        {"report": report_lane, "request": expected_lane},
    )
    report_origin = report_revisions.get("origin")
    if not isinstance(report_origin, dict):
        report_origin = {}
    current_origin = current_revisions.get("origin")
    if not isinstance(current_origin, dict):
        current_origin = {}
    check(
        "report_origin_revision",
        report_origin.get("requested_sha") == request.revision_sha
        and report_origin.get("head") == current_origin.get("head"),
        "supplied suitability report origin does not match the current checkout head",
        {
            "report_requested_sha": report_origin.get("requested_sha"),
            "report_head": report_origin.get("head"),
            "current_head": current_origin.get("head"),
        },
    )
    report_runner = report.get("runner")
    if not isinstance(report_runner, dict):
        report_runner = {}
    check(
        "report_runner_policy",
        report_runner.get("policy") == request.runner_policy,
        "supplied suitability report runner policy does not match --runner-policy",
        {
            "report": report_runner.get("policy"),
            "request": request.runner_policy,
        },
    )
    if request.runner_policy == "hosted":
        check(
            "report_runner_class",
            report_runner.get("class") == "github-hosted",
            "supplied suitability report was not produced by the approved hosted runner",
            {"report": report_runner.get("class")},
        )
    report_github = report.get("github")
    if not isinstance(report_github, dict):
        report_github = {}
    env = deps.env
    current_github = {
        "workflow": env.get("GITHUB_WORKFLOW"),
        "run_id": env.get("GITHUB_RUN_ID"),
        "run_attempt": env.get("GITHUB_RUN_ATTEMPT"),
        "event_name": env.get("GITHUB_EVENT_NAME"),
        "ref": env.get("GITHUB_REF"),
        "ref_name": env.get("GITHUB_REF_NAME"),
        "sha": env.get("GITHUB_SHA"),
        "repository": env.get("GITHUB_REPOSITORY"),
    }
    mismatches: dict[str, dict[str, str | None]] = {}
    for key, current_value in current_github.items():
        report_value = _normalized_env_value(report_github.get(key))
        expected_value = _normalized_env_value(current_value)
        if report_value != expected_value:
            mismatches[key] = {"report": report_value, "current": expected_value}
    check(
        "report_github_identity",
        not mismatches,
        "supplied suitability report belongs to a different workflow run, ref or dispatch",
        {"mismatches": mismatches},
    )
    return checks, failures


def _complete_artifact(
    output: Path | None,
    document: Mapping[str, Any],
    *,
    exit_code: int,
    stdout_document: Mapping[str, Any],
) -> int:
    if not _dump_result(output, document):
        _print_structured({
            "status": "failed",
            "failures": ["result_serialization_failed"],
        })
        return EXIT_FAILED
    _print_structured(stdout_document)
    return exit_code


def _sanitize_checks(entries: Any) -> list[dict[str, Any]]:
    if not isinstance(entries, (list, tuple)):
        return []
    return [
        {
            "name": str(entry.get("name", "check")),
            "passed": bool(entry.get("passed")),
        }
        for entry in entries
        if isinstance(entry, Mapping)
    ]


def _resolve_output_path(value: str | None) -> tuple[Path | None, bool]:
    if not value:
        return None, True
    try:
        return Path(value).resolve(), True
    except OSError:
        return Path(value), False


def _direct_failure_payload(code: str) -> str:
    return (
        "{\n"
        '  "capacity_claim": "none",\n'
        f'  "error_code": "{code}",\n'
        '  "exit_code": 1,\n'
        f'  "failures": ["{code}"],\n'
        f'  "generated_at": "{_now_iso()}",\n'
        '  "mode": null,\n'
        f'  "schema_version": "{SCHEMA_VERSION}",\n'
        '  "status": "failed"\n'
        "}\n"
    )


def _write_direct_failure_artifact(output: Path | None, code: str) -> bool:
    if output is None:
        return True
    try:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(_direct_failure_payload(code), encoding="utf-8")
        return True
    except Exception:  # noqa: BLE001 - guarded failure emitter
        return False


def _emit_output_path_failure(output: Path | None) -> int:
    _write_direct_failure_artifact(output, "output_path_unresolved")
    _print_structured({
        "status": "failed",
        "exit_code": EXIT_FAILED,
        "error_code": "output_path_unresolved",
        "failures": ["output_path_unresolved"],
    })
    return EXIT_FAILED


def _sanitized_suitability_refusal(
    suitability: Mapping[str, Any], request: QualificationRequest
) -> dict[str, Any]:
    raw_checks = suitability.get("checks")
    checks: list[dict[str, Any]] = []
    if isinstance(raw_checks, (list, tuple)):
        for entry in raw_checks:
            if not isinstance(entry, Mapping):
                continue
            name = str(entry.get("name", "check"))
            check_entry: dict[str, Any] = {
                "name": name,
                "passed": bool(entry.get("passed")),
            }
            detail = entry.get("detail")
            if isinstance(detail, str) and detail:
                check_entry["detail"] = detail
            if (
                name
                in (
                    "disk_envelope",
                    "docker_data_disk_envelope",
                    "production_parity",
                )
                and "measured" in entry
            ):
                check_entry["measured"] = entry["measured"]
            checks.append(check_entry)
    failure_codes = [entry["name"] for entry in checks if not entry["passed"]]
    failures: list[str] = []
    for entry in checks:
        if entry["passed"]:
            continue
        detail = entry.get("detail")
        failures.append(f"{entry['name']}: {detail}" if detail else entry["name"])
    if not failures:
        failures = failure_codes or ["suitability_refused"]
    document: dict[str, Any] = {
        "schema_version": SUITABILITY_SCHEMA_VERSION,
        "generated_at": _now_iso(),
        "mode": request.mode,
        "verdict": "refused",
        "passed": False,
        "failures": failures,
        "failure_codes": failure_codes,
        "checks": checks,
    }
    budgets = suitability.get("budgets")
    if isinstance(budgets, Mapping):
        document["budgets"] = dict(budgets)
    resources = suitability.get("resources")
    if isinstance(resources, Mapping):
        document["resources"] = resources
    return document


def _emit_handler_failure(output: Path | None, code: str) -> int:
    _write_direct_failure_artifact(output, code)
    _print_structured({
        "status": "failed",
        "exit_code": EXIT_FAILED,
        "error_code": code,
        "failures": [code],
    })
    return EXIT_FAILED


def _handle_suitability_inner(
    args: argparse.Namespace, deps: RunnerDeps, output: Path | None
) -> int:
    try:
        request = validate_request(
            args, env=deps.env, secret_factory=deps.secret_factory
        )
    except UsageError as error:
        _print_structured({"status": "invalid", "error": str(error)})
        return EXIT_USAGE
    suitability, passed = collect_suitability(request, deps)
    if passed:
        artifact_document: Mapping[str, Any] = suitability
        summary_verdict = suitability["verdict"]
        summary_failures = suitability["failures"]
    else:
        artifact_document = _sanitized_suitability_refusal(suitability, request)
        summary_verdict = artifact_document["verdict"]
        summary_failures = artifact_document["failures"]
    output_written = False
    artifact_ok = True
    if output is not None:
        artifact_ok = _dump_result(output, artifact_document)
        output_written = artifact_ok
    summary = {
        "schema_version": SUITABILITY_SCHEMA_VERSION,
        "mode": request.mode,
        "verdict": summary_verdict,
        "failures": summary_failures,
        "budgets": artifact_document["budgets"],
        "output_written": output_written,
    }
    _print_structured(summary)
    if not artifact_ok:
        return EXIT_FAILED
    return EXIT_OK if passed else EXIT_UNAVAILABLE


def _handle_run_inner(
    args: argparse.Namespace, deps: RunnerDeps, output: Path | None
) -> int:
    try:
        request = validate_request(
            args, env=deps.env, secret_factory=deps.secret_factory
        )
    except UsageError as error:
        document = {
            "schema_version": SCHEMA_VERSION,
            "generated_at": _now_iso(),
            "status": "invalid",
            "exit_code": EXIT_USAGE,
            "capacity_claim": "none",
            "failures": [str(error)],
        }
        return _complete_artifact(
            output,
            document,
            exit_code=EXIT_USAGE,
            stdout_document={"status": "invalid", "error": str(error)},
        )

    suitability: dict[str, Any] | None = None
    reverified_identity: dict[str, Any] | None = None
    if getattr(args, "suitability", None):
        try:
            report_path = Path(args.suitability).resolve()
            suitability = _load_suitability_report(report_path, request)
        except SuitabilityReportError as error:
            document = _result_for_unavailable(None, None, str(error))
            document["mode"] = request.mode
            document["error_code"] = error.code
            document["error_codes"] = [error.code]
            return _complete_artifact(
                output,
                document,
                exit_code=EXIT_UNAVAILABLE,
                stdout_document={
                    "status": "unavailable",
                    "error_code": error.code,
                    "error": str(error),
                },
            )
        except (OSError, ValueError):
            document = _result_for_unavailable(
                None, None, "--suitability report path is unreadable"
            )
            document["mode"] = request.mode
            document["error_code"] = "suitability_report_unreadable"
            document["error_codes"] = ["suitability_report_unreadable"]
            return _complete_artifact(
                output,
                document,
                exit_code=EXIT_UNAVAILABLE,
                stdout_document={
                    "status": "unavailable",
                    "error_code": "suitability_report_unreadable",
                    "error": "--suitability report path is unreadable",
                },
            )
        (
            live_runner_checks,
            live_runner_failures,
            _live_runner,
            _live_github,
        ) = _hosted_runner_eligibility_checks(request, deps)
        current_revisions, identity_checks, identity_failures = _identity_verification(
            request, deps
        )
        report_checks, report_failures = _suitability_report_identity_problems(
            suitability, request, deps, current_revisions
        )
        if live_runner_failures or identity_failures or report_failures:
            all_checks = [*live_runner_checks, *identity_checks, *report_checks]
            sanitized_checks = [
                {
                    "name": str(entry.get("name", "check")),
                    "passed": bool(entry.get("passed")),
                }
                for entry in all_checks
                if isinstance(entry, Mapping)
            ]
            failure_codes = [
                entry["name"] for entry in sanitized_checks if not entry["passed"]
            ]
            document = _result_for_unavailable(
                request,
                None,
                "supplied suitability report does not pass the current live runner "
                "and checkout identity checks",
            )
            document["failures"] = failure_codes or [
                "suitability_report_identity_rejected"
            ]
            document["suitability_identity"] = {
                "passed": False,
                "checks": sanitized_checks,
                "failure_codes": failure_codes,
            }
            return _complete_artifact(
                output,
                document,
                exit_code=EXIT_UNAVAILABLE,
                stdout_document={
                    "status": "unavailable",
                    "failures": document["failures"],
                },
            )
        reverified_identity = {
            "passed": True,
            "checks": [
                *live_runner_checks,
                *identity_checks,
                *report_checks,
            ],
            "revisions": current_revisions,
            "runner_policy": request.runner_policy,
        }
    else:
        suitability, passed = collect_suitability(request, deps)
        if not passed:
            sanitized_checks = _sanitize_checks(suitability.get("checks"))
            failure_codes = [
                entry["name"] for entry in sanitized_checks if not entry["passed"]
            ]
            document = _result_for_unavailable(
                request, None, "suitability refused the run"
            )
            document["failures"] = failure_codes or ["suitability_refused"]
            document["failure_codes"] = failure_codes
            document["suitability_checks"] = sanitized_checks
            return _complete_artifact(
                output,
                document,
                exit_code=EXIT_UNAVAILABLE,
                stdout_document={
                    "status": "unavailable",
                    "failures": document["failures"],
                },
            )

    if request.mode == "smoke":
        exit_code, result = _run_smoke(request, deps, suitability)
    else:
        try:
            manifest = load_first_stage_manifest(request)
        except FileNotFoundError:
            result = _result_for_unavailable(
                request,
                suitability,
                "first-stage manifest is missing from the disposable origin",
            )
            result["status"] = "blocked"
            result["exit_code"] = EXIT_BLOCKED
            result["manifest_path"] = (
                request.manifest.as_posix() if request.manifest is not None else None
            )
            result["manifest_binding"] = {
                "checked_out_revision_sha": request.revision_sha,
                "origin_head": suitability
                .get("revisions", {})
                .get("origin", {})
                .get("head"),
                "workflow_sha": suitability.get("revisions", {}).get("workflow_sha"),
                "manifest_path": result["manifest_path"],
                "manifest_sha256": None,
                "binding": "manifest missing from the exact checked-out revision",
            }
            result["blockers"] = [
                {
                    "code": "manifest_missing",
                    "owner": "510",
                    "detail": (
                        "manifest is not present at the dispatched revision; "
                        "task 510 owns the pinned first-stage manifest"
                    ),
                }
            ]
            if reverified_identity is not None:
                result["suitability_identity"] = reverified_identity
            return _complete_artifact(
                output,
                result,
                exit_code=EXIT_BLOCKED,
                stdout_document={"status": "blocked", "blockers": result["blockers"]},
            )
        except ManifestError as error:
            document = {
                "schema_version": SCHEMA_VERSION,
                "generated_at": _now_iso(),
                "mode": request.mode,
                "status": "invalid",
                "exit_code": EXIT_USAGE,
                "capacity_claim": "none",
                "suitability": suitability,
                "suitability_sha256": _canonical_sha256(suitability),
                "failures": [str(error)],
            }
            if reverified_identity is not None:
                document["suitability_identity"] = reverified_identity
            return _complete_artifact(
                output,
                document,
                exit_code=EXIT_USAGE,
                stdout_document={"status": "invalid", "error": str(error)},
            )
        if (
            request.reference_binding is not None
            and manifest.sha256 != request.reference_binding.manifest_sha256
        ):
            result = _result_for_unavailable(
                request,
                suitability,
                "first-stage manifest digest does not match the protected "
                "reference binding",
            )
            result["status"] = "invalid"
            result["exit_code"] = EXIT_USAGE
            result["manifest_path"] = manifest.path
            result["manifest_sha256"] = manifest.sha256
            if reverified_identity is not None:
                result["suitability_identity"] = reverified_identity
            return _complete_artifact(
                output,
                result,
                exit_code=EXIT_USAGE,
                stdout_document={
                    "status": "invalid",
                    "error": (
                        "first-stage manifest digest does not match the "
                        "protected reference binding"
                    ),
                },
            )
        exit_code, result = _run_first_stage(request, deps, suitability, manifest)

    if reverified_identity is not None:
        result["suitability_identity"] = reverified_identity
    if request.reference_binding is not None:
        binding_record = _reference_binding_record(request, result, deps.env)
        if binding_record is not None:
            result["reference_binding"] = binding_record
    if not _dump_result(output, result):
        _print_structured({
            "status": "failed",
            "exit_code": EXIT_FAILED,
            "failures": ["result_serialization_failed"],
        })
        return EXIT_FAILED
    _print_structured({
        "schema_version": result["schema_version"],
        "mode": result["mode"],
        "status": result["status"],
        "exit_code": result["exit_code"],
        "manifest_sha256": result.get("manifest_sha256"),
        "failures": result.get("failures", []),
        "blockers": result.get("blockers", []),
        "noise_status": result.get("noise", {}).get("status"),
    })
    return exit_code


def _handle_cleanup_inner(
    args: argparse.Namespace, deps: RunnerDeps, output: Path | None
) -> int:
    run_key_raw = str(getattr(args, "run_key", "") or "").strip().lower()
    if not _RUN_KEY_RE.fullmatch(run_key_raw):
        _print_structured({"status": "invalid", "error": "invalid --run-key"})
        return EXIT_USAGE
    try:
        repo_root = Path(args.repo_root).resolve()
        scratch_root = Path(args.scratch_root).resolve()
    except OSError:
        return _emit_handler_failure(output, "filesystem_error")
    try:
        repo_root_is_dir = repo_root.is_dir()
    except OSError:
        repo_root_is_dir = False
    if not repo_root_is_dir:
        _print_structured({"status": "invalid", "error": "invalid --repo-root"})
        return EXIT_USAGE
    try:
        invocation_token = _resolve_invocation_token(
            getattr(args, "invocation_token", None), deps.env
        )
    except UsageError as error:
        _print_structured({"status": "invalid", "error": str(error)})
        return EXIT_USAGE
    run_dir = scratch_root / run_key_raw
    secret_dir = repo_root / "docker" / "secrets" / f"qualification-{run_key_raw}"
    ownership = _cleanup_ownership_state(
        run_dir=run_dir,
        secret_dir=secret_dir,
        run_key=run_key_raw,
        repo_root=repo_root,
        scratch_root=scratch_root,
        invocation_token=invocation_token,
        deps=deps,
    )
    if ownership not in ("owned", "no_namespace"):
        failures = [f"namespace_ownership_{ownership}"]
        document = {
            "run_key": run_key_raw,
            "project": f"mkobi-qual-{run_key_raw}",
            "down": "not_required",
            "absent": {},
            "filesystem": {
                "scratch_removed": _path_state(run_dir) is False,
                "secret_dir_removed": _path_state(secret_dir) is False,
                "preserved_for_cleanup_retry": False,
                "ownership": ownership,
            },
            "ownership": ownership,
            "passed": False,
            "failures": failures,
            "note": (
                "namespace ownership is not proved for this invocation; "
                "pre-existing resources were left untouched"
            ),
        }
        return _complete_artifact(
            output,
            document,
            exit_code=EXIT_FAILED,
            stdout_document={
                "status": "failed",
                "ownership": ownership,
                "failures": failures,
            },
        )
    document = _cleanup_project(
        repo_root, scratch_root, run_key_raw, deps, invocation_token
    )
    document["ownership"] = ownership
    checks = document.get("filesystem", {}).get("ownership_checks")
    if isinstance(checks, Mapping):
        statuses = [value for value in checks.values() if value != "absent"]
        if any(
            value in ("mismatch", "unowned", "metadata_unavailable")
            for value in statuses
        ):
            document["ownership"] = "mismatch" if "mismatch" in statuses else "unowned"
        elif statuses and all(value == "owned" for value in statuses):
            document["ownership"] = "owned"
    final_ownership = document["ownership"]
    return _complete_artifact(
        output,
        document,
        exit_code=EXIT_OK if document["passed"] else EXIT_FAILED,
        stdout_document={
            "status": "clean" if document["passed"] else "failed",
            "ownership": final_ownership,
            "failures": document["failures"],
        },
    )


def _handle_suitability(args: argparse.Namespace, deps: RunnerDeps) -> int:
    raw_output = getattr(args, "output", None)
    output: Path | None = (
        Path(raw_output) if isinstance(raw_output, str) and raw_output else None
    )
    try:
        resolved, output_ok = _resolve_output_path(raw_output)
        if not output_ok:
            return _emit_output_path_failure(resolved)
        output = resolved
        return _handle_suitability_inner(args, deps, output)
    except Exception as error:  # noqa: BLE001 - structured boundary
        code = "filesystem_error" if isinstance(error, OSError) else "unexpected_error"
        return _emit_handler_failure(output, code)


def _handle_run(args: argparse.Namespace, deps: RunnerDeps) -> int:
    raw_output = getattr(args, "output", None)
    output: Path | None = (
        Path(raw_output) if isinstance(raw_output, str) and raw_output else None
    )
    try:
        resolved, output_ok = _resolve_output_path(raw_output)
        if not output_ok:
            return _emit_output_path_failure(resolved)
        output = resolved
        return _handle_run_inner(args, deps, output)
    except Exception as error:  # noqa: BLE001 - structured boundary
        code = "filesystem_error" if isinstance(error, OSError) else "unexpected_error"
        return _emit_handler_failure(output, code)


def _handle_cleanup(args: argparse.Namespace, deps: RunnerDeps) -> int:
    raw_output = getattr(args, "output", None)
    output: Path | None = (
        Path(raw_output) if isinstance(raw_output, str) and raw_output else None
    )
    try:
        resolved, output_ok = _resolve_output_path(raw_output)
        if not output_ok:
            return _emit_output_path_failure(resolved)
        output = resolved
        return _handle_cleanup_inner(args, deps, output)
    except Exception as error:  # noqa: BLE001 - structured boundary
        code = "filesystem_error" if isinstance(error, OSError) else "unexpected_error"
        return _emit_handler_failure(output, code)


# --- Argument parser --------------------------------------------------------


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # pragma: no cover - argparse API
        raise UsageError("invalid command-line arguments")


def _add_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--mode", required=True, help="Approved mode: smoke or first-stage"
    )
    parser.add_argument(
        "--revision-sha", required=True, help="Exact 40-hex revision SHA to qualify"
    )
    parser.add_argument(
        "--workflow-sha",
        default=None,
        help="Exact workflow revision SHA (hosted: github.sha)",
    )
    parser.add_argument(
        "--origin", required=True, help="Disposable checkout at the exact revision"
    )
    parser.add_argument(
        "--runner-policy",
        default="hosted",
        choices=("hosted", "local"),
        help="hosted is the approved policy; local is explicit non-capacity reproduction",
    )
    parser.add_argument("--repo-root", default=str(Path(__file__).resolve().parents[2]))
    parser.add_argument(
        "--scratch-root",
        default=str(
            Path(__file__).resolve().parents[2] / ".ai" / "tmp" / "qualification"
        ),
    )
    parser.add_argument("--run-key", default=None)
    parser.add_argument(
        "--invocation-token",
        default=None,
        help="Per-invocation ownership token emitted by workflow validation",
    )
    parser.add_argument("--output", default=None)
    parser.add_argument(
        "--manifest",
        default=None,
        help="First-stage repo-relative manifest path (validated in the exact origin)",
    )
    parser.add_argument(
        "--lane",
        default=LANE_MANUAL_DISPATCH,
        help=(
            "Explicit caller-supplied lane: manual_dispatch (default), "
            "pull_request, schedule or release"
        ),
    )
    parser.add_argument(
        "--event-name",
        default=None,
        help="Explicit event name for the declared lane (validated against it)",
    )
    parser.add_argument(
        "--lane-ref",
        default=None,
        help=(
            "Explicit lane ref: pull refs/pull/<n>/merge, scheduled "
            "refs/heads/<branch> or approved release refs/tags|heads/<name>"
        ),
    )
    parser.add_argument(
        "--base-sha",
        default=None,
        help="Pull-request base revision SHA (pull_request lane)",
    )
    parser.add_argument(
        "--head-sha",
        default=None,
        help="Pull-request head revision SHA (pull_request lane)",
    )
    parser.add_argument(
        "--merge-sha",
        default=None,
        help="Pull-request merge revision SHA (pull_request lane)",
    )
    parser.add_argument(
        "--scenario-group",
        default=SCENARIO_GROUP_ALL,
        help=(
            "Approved scenario group: all (default first-stage contract), "
            "read_options (bounded read/options cells) or a bounded "
            "single-cell exceeded-cell group (read_options_baseline_1x, "
            "read_options_read_3x)"
        ),
    )


def _build_parser() -> _Parser:
    parser = _Parser(
        prog="qualification_runner.py",
        description=(
            "Approved manual performance qualification lane: suitability, "
            "bounded synthetic smoke and first-stage cell contract."
        ),
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    suitability = subparsers.add_parser("suitability")
    _add_common(suitability)
    run = subparsers.add_parser("run")
    _add_common(run)
    run.add_argument("--suitability", default=None)
    run.add_argument(
        "--reference-base-sha",
        default=None,
        help=(
            "Authorized base-arm revision bound to the verified protected "
            "reference baseline (first-stage non-PR comparison only)"
        ),
    )
    run.add_argument(
        "--reference-sha256",
        default=None,
        help="Verified protected reference content SHA-256 for the base binding",
    )
    cleanup = subparsers.add_parser("cleanup")
    cleanup.add_argument(
        "--repo-root", default=str(Path(__file__).resolve().parents[2])
    )
    cleanup.add_argument("--scratch-root", required=True)
    cleanup.add_argument("--run-key", required=True)
    cleanup.add_argument(
        "--invocation-token",
        default=None,
        help="Per-invocation ownership token emitted by workflow validation",
    )
    cleanup.add_argument("--output", default=None)
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    deps: RunnerDeps | None = None,
) -> int:
    """CLI entry point; tests inject seams through ``deps``."""
    try:
        active_deps = deps or RunnerDeps()
        parser = _build_parser()
        args = parser.parse_args(list(argv) if argv is not None else None)
    except UsageError as error:
        _print_structured({"status": "invalid", "error": str(error)})
        return EXIT_USAGE
    except Exception as error:  # noqa: BLE001 - bootstrap boundary
        code = "filesystem_error" if isinstance(error, OSError) else "bootstrap_error"
        _print_structured({
            "status": "failed",
            "exit_code": EXIT_FAILED,
            "error_code": code,
            "failures": [code],
        })
        return EXIT_FAILED
    if args.command == "suitability":
        return _handle_suitability(args, active_deps)
    if args.command == "run":
        return _handle_run(args, active_deps)
    if args.command == "cleanup":
        return _handle_cleanup(args, active_deps)
    _print_structured({"status": "invalid", "error": "unknown command"})
    return EXIT_USAGE


if __name__ == "__main__":
    raise SystemExit(main())
