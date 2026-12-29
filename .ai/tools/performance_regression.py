"""Matched performance regression and cumulative-drift comparison gate.

This module is the focused comparison/regression layer for the continuous
assurance batch (PERF-04 / OBJ-033, task 515). It consumes the immutable
first-stage reference, manifest and scenario produced by task 510 and calls
``.ai/tools/qualification_runner.py`` once per revision as the single
single-revision executor; it never forks a parallel benchmark framework and
never builds on the retired-route ``load_profile.py``.

Authority and fixed policy
--------------------------
* The protected reference is **immutable**: its identity tuple (path,
  canonical-LF content SHA-256, schema, fixture/recipe/oracle identity and
  linked manifest digest) is pinned below and verified at run start. Missing,
  malformed or mismatched identity is a typed fail-closed ``invalid_reference``.
  This module never writes, rewrites or regenerates the reference or manifest.
* The 510 first-stage reference is **initial and noise-rejected**:
  ``comparison_permitted`` is false in every recorded cell and the recorded
  read cells are noise-rejected. Noise is re-evaluated per comparison from the
  observed A/A and host duty-cycle evidence; where comparison is not permitted
  the fixed-reference comparison returns ``inconclusive`` (no pass). Recorded
  values are never treated as calibrated pass/fail thresholds.
* The approved regression rule (Product Owner, 2026-12-21) and the PR-lane
  design calibrations (Tech Lead design decisions under the Product Owner
  regression-detection requirement, 2026-12-22; ``PERF-R19``/``PERF-R20``,
  confirmed by the User): on a noise-stable comparison a slowdown greater than
  +10 % against the matched base or the fixed reference is a regression. The
  shape timing verdict is derived from the MEDIAN delta at the unchanged +10 %
  boundary; p95 stays reported as supporting evidence and the absolute
  ``dia_200ms_p95`` target verdict is computed from p95 and stays separate.
  CPU-percent resource counters (unit ``percent``) exceed only when BOTH the
  relative > +10 % boundary AND an absolute increase greater than 5.0
  percentage points hold; memory resource counters (unit ``MiB``) exceed only
  when BOTH the relative > +10 % boundary AND an absolute increase greater than
  32 MiB hold; storage/database bytes, SQL counts, queue depth and every other
  counter keep the relative-only boundary. On the bounded PR envelope
  (``pr_bounded``) single-observation publication-stage timing deltas are
  reported unchanged but are advisory and non-gating; the
  ``first_stage_approved`` envelope keeps publication-stage gating. The
  noise-rejection threshold is envelope-aware: 15 % A/A median and host
  duty-cycle drift on the bounded PR envelope (``pr_bounded``) only, 5 % on
  every other envelope and for the reference/qualification rule
  (``NOISE_MAX_DRIFT_FRACTION`` from the runner). Noise drift above the
  effective threshold or insufficient samples is inconclusive: at most one
  bounded confirmation rerun within the approved envelope, then no-pass. A
  verdict is never derived from a rejected comparison.
* A bounded automatic harness retry (Tech Lead design decision D5, confirmed by
  the User) on ``pr_bounded``: when an arm's runner result is a runner failure
  and the bounded attribution identifies the transient hosted-harness
  ``stack:up_app`` health failure, that arm is retried once within the
  remaining envelope wall budget. No other failure is retried, the wall budget
  is never extended or reset, the retry is recorded in the report and the
  verdict rules are unchanged.
* Two independent verdict objects are emitted: ``regression_verdict``
  (pass/regression/inconclusive/unavailable/skip_non_impact/invalid_reference/
  fail) and absolute ``target_verdict`` (``dia_200ms_p95``,
  ``obj_011_c1_10x_30s``, ``obj_011_c2_refusal``, ``task_362``). A known
  baseline target miss stays a miss and never becomes a regression pass; a
  regression never alters a target verdict; a pre-existing target miss never
  fails the regression gate by itself.
* The bounded PR envelope (Product Owner 2026-12-21): maximum 15-minute job,
  matched base+candidate arms on the bounded read/options scenario group
  (``baseline_1x`` and ``read_3x``), at most one confirmation rerun within
  budget and scratch <= 3 GiB; sanitized artifacts are retained 7 days.
  Heavier scale/cardinality/concurrency/sustained coverage requires a
  separately PO-authorized envelope; missing authorization is not capacity
  proof and ``capacity_claim`` stays ``none``.
* Impact routing is a conservative pure callable for task 516: deterministic
  guards run on every PR regardless; runtime comparison is ``runtime_required``
  for performance-relevant changes and for shared/cross-cutting/unknown/empty
  or unresolvable scope (all bounded relevant scenarios), only a reviewed
  proven non-impact allowlist yields ``runtime_skip_non_impact`` with a
  recorded reason, and ``invalid_routing`` fails closed. ``test-shadow`` stays
  advisory and unchanged.

Exit contract (same vocabulary shape as the qualification runner)
------------------------------------------------------------------
``0`` pass; ``1`` fail (regression, bad correctness, invalid reference,
missing required evidence, invalid routing, resource/cleanup failure);
``2`` inconclusive/unavailable after the bounded confirmation rerun (no pass);
``3`` usage or invalid input/envelope.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import json
import math
import re
import subprocess
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import ROUND_CEILING, Decimal, InvalidOperation
from enum import StrEnum
from pathlib import Path
from typing import Any, TypeGuard

_REPO_ROOT = Path(__file__).resolve().parents[2]
_RUNNER_PATH = Path(__file__).resolve().parent / "qualification_runner.py"


def _load_runner() -> Any:
    """Load the sibling ``qualification_runner`` module once."""
    name = "qualification_runner_for_performance_regression"
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(name, _RUNNER_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {_RUNNER_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


_runner = _load_runner()

REPORT_SCHEMA_VERSION = "mkobi.performance-regression-report/v1"
ROUTING_SCHEMA_VERSION = "mkobi.impact-routing/v1"
POLICY_VERSION = "mkobi.performance-regression-policy/v1"

# --- Fixed policy ------------------------------------------------------------

# Reference/qualification noise rule (unchanged 5 %); the bounded PR envelope
# carries its own approved 15 % threshold (Tech Lead design calibration under
# the Product Owner regression-detection requirement, 2026-12-22;
# PERF-R19/PERF-R20) so the reference rule is never rewritten.
NOISE_MAX_DRIFT_FRACTION = float(_runner.NOISE_MAX_DRIFT_FRACTION)
PR_ENVELOPE_NOISE_MAX_DRIFT_FRACTION = 0.15
REGRESSION_MAX_SLOWDOWN_FRACTION = 0.10
CPU_PERCENT_UNIT = "percent"
CPU_PERCENT_ABSOLUTE_FLOOR_PERCENT_POINTS = 5.0
MEMORY_UNIT = "MiB"
MEMORY_MIB_ABSOLUTE_FLOOR_MIB = 32.0
NOISE_RULE_SOURCE = (
    "PERF-R19/PERF-R20 / Tech Lead PR-lane calibration decision under the "
    "Product Owner regression-detection requirement"
)
PUBLICATION_STAGE_ADVISORY_STATUS = "advisory"
PUBLICATION_STAGE_ADVISORY_SOURCE = (
    "PERF-R20 / Tech Lead PR-lane calibration decision under the Product "
    "Owner regression-detection requirement"
)
# Counterbalanced bounded regression confirmation (task 539; Tech Lead design
# ruling under the Product Owner regression-detection requirement, PERF-R22).
# It applies only on the bounded PR envelope for the matched base/candidate
# comparison and never changes a threshold, noise rule, floor or gate.
REGRESSION_CONFIRMATION_TRIGGER_REASON = "matched_boundary_regression"
REGRESSION_CONFIRMATION_SOURCE = (
    "PERF-R22 / Tech Lead design ruling under the Product Owner "
    "regression-detection requirement; re-entered by PERF-R27 under the "
    "Product Owner regression-detection requirement"
)
REGRESSION_CONFIRMATION_MAX_ATTEMPTS = 2
REGRESSION_CONFIRMATION_BUDGET_SAFETY_MARGIN_SECONDS = 30.0
CONFIRMATION_NO_PASS_BUDGET_REASON = "confirmation_wall_budget_insufficient"
CONFIRMATION_NO_PASS_INVALID_REASON = "confirmation_attempt_invalid"
# PERF-R27 re-entry of PERF-R22 (Tech Lead re-entry ruling under the Product
# Owner regression-detection requirement, 2026-12-29): when the full second
# attempt cannot fit the unchanged 900 s envelope, attempt 2 on pr_bounded
# narrows to the cells/shapes/gated counters that exceeded in attempt 1. The
# budget guard scales the attempt-1 elapsed by the narrowed/attempt-1 cell
# ratio (rounded up to the millisecond) and keeps the unchanged 30.0 s reserve.
CONFIRMATION_BUDGET_ESTIMATE_BASIS = (
    "attempt-1 elapsed scaled by the attempt-2 / attempt-1 cell ratio "
    "(rounded up to the millisecond) plus the unchanged 30.0 s safety reserve; "
    "a full attempt 2 keeps attempt-1 elapsed plus the unchanged reserve"
)
TIME_DECOMPOSITION_SOURCE = (
    "arm result timings (cells[].timings.setup.image_build_ms / "
    "stack_ready_ms / migrate_ms, cells[].timings.publication, "
    "cells[].timings.shapes[] measured-sample totals, "
    "cells[].command.duration_ms) and the comparison attempt wall clock"
)
TIME_DECOMPOSITION_CLEANUP_BASIS = (
    "residual of the cell scenario wall (command.duration_ms) after the timed "
    "build, stack readiness, data preparation and measurement phases; it "
    "bounds the scenario teardown/cleanup and other untimed scenario steps"
)
MIN_P95_SAMPLES = 15
P95_METHOD = "nearest_rank_ceil_0.95n"

EXIT_OK = int(_runner.EXIT_OK)
EXIT_FAILED = int(_runner.EXIT_FAILED)
EXIT_UNAVAILABLE = int(_runner.EXIT_UNAVAILABLE)
EXIT_USAGE = int(_runner.EXIT_USAGE)
EXIT_BLOCKED = int(_runner.EXIT_BLOCKED)

GIB = 1024 * 1024 * 1024
MIB = 1024 * 1024
ARTIFACT_RETENTION_DAYS = 7
ARTIFACT_MAX_BYTES = int(_runner.MAX_RESULT_ARTIFACT_BYTES)
PR_ENVELOPE_MAX_WALL_SECONDS = 15 * 60
PR_ENVELOPE_MAX_CONFIRMATION_RERUNS = 1
PR_ENVELOPE_MAX_SCRATCH_BYTES = 3 * GIB

REFERENCE_REL_PATH = (
    "tests/dashboard_packages/fixtures/qualification-first-stage.reference.json"
)
MANIFEST_REL_PATH = (
    "tests/dashboard_packages/fixtures/qualification-first-stage.manifest.yml"
)
FIXTURE_MODULE_REL_PATH = (
    "tests/dashboard_packages/qualification_first_stage_fixture.py"
)
REFERENCE_SCHEMA_VERSION = "mkobi.qualification-reference/v1"
MANIFEST_SCHEMA_VERSION = "mkobi.qualification-manifest/v1"
FIXTURE_ID = "theiss-first-stage-synthetic-v1"
RECIPE_NAME = "theiss-first-stage-synthetic-v1"
RECIPE_SHA256 = "6152abea9430d3004ab086fd8bc02cab5024addc23074ceb038a863465767af6"
RECORDED_REFERENCE_REVISION = "20d87c24c1514b983c980ddde2b84096f77176e6"

# Pinned protected-reference identity tuple. Canonical-LF content digests are
# computed over ``bytes.replace(b"\r\n", b"\n")``: on a Windows checkout with
# ``core.autocrlf=true`` the working tree carries CRLF while the recorded
# manifest digest (and the git blob) is the LF digest. The recorded reference
# and manifest values are never changed by this module.
REFERENCE_IDENTITY_PIN: dict[str, str] = {
    "reference_path": REFERENCE_REL_PATH,
    "reference_content_sha256": (
        "d9167f4d6ab18179b9eba9d705036ba2eb593b6fcb64b962233e7069b14865b5"
    ),
    "reference_schema_version": REFERENCE_SCHEMA_VERSION,
    "fixture_id": FIXTURE_ID,
    "recipe_name": RECIPE_NAME,
    "recipe_sha256": RECIPE_SHA256,
    "oracles_sha256": (
        "de4be91709ca886101465ff27ee40503a27063e9f79a31a9279fd635100761fd"
    ),
    "fixture_module_path": FIXTURE_MODULE_REL_PATH,
    "fixture_module_sha256": (
        "2fb3c0aa23b856ee9b14af58939a1e96a582f9bac8de46ef625665b4ccdc4324"
    ),
    "manifest_path": MANIFEST_REL_PATH,
    "manifest_sha256": (
        "780cab456193016d1084627ff6e116cf24db6fb099616da36d18fc99eaaac91b"
    ),
    "manifest_schema_version": MANIFEST_SCHEMA_VERSION,
    "recorded_revision": RECORDED_REFERENCE_REVISION,
    "recorded_workflow": "performance-qualification",
    "recorded_run_id": "50674529338",
    "recorded_run_attempt": "2",
    "reference_status": "completed",
    "capacity_claim": "none",
}

APPROVED_SCENARIOS: tuple[str, ...] = tuple(_runner.APPROVED_FIRST_STAGE_CELLS)
BOUNDED_PR_SCENARIOS: tuple[str, ...] = tuple(
    _runner.SCENARIO_GROUPS[_runner.SCENARIO_GROUP_READ_OPTIONS]
)
# Publication/concurrency cells are recorded as a single observation by the
# 510 scenario producer (``n == 1``, no percentile invented). Their contract is
# the recorded median/stage value compared under the approved +10% rule when
# the comparison is noise-stable, not a p95 distribution.
SINGLE_OBSERVATION_CELLS: frozenset[str] = frozenset(
    name for name, kind in _runner.FIRST_STAGE_CELL_KINDS.items() if kind != "read"
)
DIA_OPTIONS_READ_CELLS: frozenset[str] = frozenset(
    name for name, kind in _runner.FIRST_STAGE_CELL_KINDS.items() if kind == "read"
)
REQUIRED_SHAPES: tuple[str, ...] = ("full_dashboard", "options_only")
PUBLICATION_STAGE_KEYS: tuple[str, ...] = (
    "create_ms",
    "finalize_ms",
    "publish_ms",
    "queue_wait_ms",
    "upload_ms",
)
PUBLICATION_BATCHES: tuple[str, ...] = ("fresh_1x", "append")
_LANE_IDENTITY_FIELDS: frozenset[str] = frozenset({
    "lane",
    "event_name",
    "ref",
    "base_sha",
    "head_sha",
    "merge_sha",
})
_ESCALATION_REASON_CODES: frozenset[str] = frozenset({
    "missing_scope_escalated",
    "empty_scope_escalated",
    "unmapped_or_cross_cutting",
    "unresolvable_path",
})
REQUIRED_SERVICES: tuple[str, ...] = ("app", "db", "redis", "rq-worker")
REQUIRED_SQL_COUNTERS: tuple[str, ...] = (
    "blks_hit",
    "blks_read",
    "tup_deleted",
    "tup_fetched",
    "tup_inserted",
    "tup_returned",
    "tup_updated",
    "xact_commit",
)

TARGET_NAMES: tuple[str, ...] = (
    "dia_200ms_p95",
    "obj_011_c1_10x_30s",
    "obj_011_c2_refusal",
    "task_362",
)
DIA_OPTIONS_TARGET_MS = 200.0

# Bounded fixed-reference gating exception (task 528; Product Owner decision,
# 2026-12-21). While the verified protected reference does not permit
# comparison (the initial/noise-rejected reference, ``comparison_permitted``
# false) the fixed-reference comparison is evaluated and recorded
# ``inconclusive`` but is advisory and non-gating. The gating state is a pure
# function of the protected reference state: there is no flag, CLI argument,
# environment variable, constant or manifest that enables or disables the
# exception, and a reseeded reference with ``comparison_permitted: true``
# restores gating automatically.
FIXED_REFERENCE_EXCEPTION_STATUS = "advisory"
FIXED_REFERENCE_EXCEPTION_REASON_CODE = "reference_comparison_not_permitted"
FIXED_REFERENCE_EXCEPTION_REASON = (
    "the protected reference does not permit comparison (initial/noise-rejected "
    "reference with comparison_permitted false); the fixed-reference comparison "
    "is inconclusive and advisory (non-gating)"
)
FIXED_REFERENCE_EXCEPTION_OWNER = "tech-lead"
FIXED_REFERENCE_EXCEPTION_AUTHORITY = "product-owner"
FIXED_REFERENCE_EXCEPTION_REENTRY_CONDITION = (
    "becomes gating automatically after an independently reviewed reseed of the "
    "protected reference with comparison_permitted true; no code toggle"
)

_REVISION_RE = re.compile(r"^[0-9a-f]{40}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_PULL_REF_RE = re.compile(r"^refs/pull/[0-9]+/merge$")
_SCHEDULE_REF_RE = re.compile(r"^refs/heads/[A-Za-z0-9][A-Za-z0-9._/-]*$")
_RELEASE_REF_RE = re.compile(r"^refs/(?:tags|heads)/[A-Za-z0-9][A-Za-z0-9._/-]*$")
_FORBIDDEN_REPORT_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"[A-Za-z]:\\\\"),
    re.compile(r"[A-Za-z]:/"),
    re.compile(r"/(?:Users|home|home/runner)/"),
    re.compile(r"(?i)(?:password|secret|token)\s*[:=]\s*\S+"),
)

# Bounded, sanitized runner failure attribution (tasks 526/527). Only typed
# failures/error_code, per-cell failure entries and a bounded stderr excerpt
# reach the report and gate output; never secrets, raw measurement data or
# absolute host paths.
FAILURE_ATTRIBUTION_MAX_ENTRIES = 8
FAILURE_ATTRIBUTION_MAX_TEXT_CHARS = 240
FAILURE_ATTRIBUTION_MAX_STDERR_CHARS = 240
FAILURE_ATTRIBUTION_MAX_STDOUT_SCAN_CHARS = 64 * 1024
_FAILURE_REDACTED = "<redacted>"
_FAILURE_PATH = "<path>"
_FAILURE_SECRET_ASSIGNMENT_RE = re.compile(
    r"""(?ix)
    ["']?[\w.-]*(?:password|passwd|secret|token|api[_-]?key|authorization|credential)[\w.-]*["']?
    \s*[:=]\s*
    (?:"[^"]*"|'[^']*'|\S+)
    """
)
_FAILURE_BEARER_RE = re.compile(r"(?i)\bbearer\s+\S+")
_FAILURE_TOKEN_RE = re.compile(
    r"(?i)\b(?:gh[pousr]_[A-Za-z0-9]{16,}|github_pat_[A-Za-z0-9_]{16,}|"
    r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,})\b"
)
_FAILURE_WINDOWS_PATH_RE = re.compile(r"(?i)(?<![\w])[a-z]:[\\/][^\s'\"<>|]*")
_FAILURE_POSIX_PATH_RE = re.compile(r"(?<![\w.])/(?:[^\s'\"`<>|,;)\]}]+)")

# Bounded automatic harness retry (D5, Tech Lead design decision under the
# Product Owner regression-detection requirement, 2026-12-22; PERF-R20). Only
# the transient hosted-harness stack:up_app health failure class is eligible,
# only on the bounded PR envelope, at most once per arm per comparison attempt
# within the remaining envelope wall budget (900 s unchanged, never extended or
# reset). Every retry event is recorded per attempt/arm.
TRANSIENT_STACK_HEALTH_FAILURE_MARKER = (
    "stack:up_app: app/rq-worker failed to become healthy"
)
TRANSIENT_STACK_RETRY_REASON = "transient_stack_up_app_health"
HARNESS_RETRY_MAX_RETRIES_PER_ARM = 1
HARNESS_RETRY_MAX_RECORDED_EVENTS = 2 * (1 + PR_ENVELOPE_MAX_CONFIRMATION_RERUNS)
_HARNESS_RETRY_ELIGIBLE_CLASSIFICATIONS: frozenset[str] = frozenset({
    "runner_failed",
    "runner_unavailable",
})


class PerformanceRegressionError(ValueError):
    """Base error for typed fail-closed comparison failures."""


class UsageError(PerformanceRegressionError):
    """Invalid CLI input or envelope."""


class InvalidReferenceError(PerformanceRegressionError):
    """Protected reference identity is missing, malformed or mismatched."""

    def __init__(self, code: str, detail: str) -> None:
        self.code = code
        self.detail = detail
        super().__init__(f"{code}: {detail}")


class RunDocumentError(PerformanceRegressionError):
    """A run result or cell result document has an unusable shape."""


# --- Enums and typed documents ----------------------------------------------


class RegressionVerdict(StrEnum):
    PASS = "pass"
    REGRESSION = "regression"
    INCONCLUSIVE = "inconclusive"
    UNAVAILABLE = "unavailable"
    SKIP_NON_IMPACT = "skip_non_impact"
    INVALID_REFERENCE = "invalid_reference"
    FAIL = "fail"


class CellVerdict(StrEnum):
    PASS = "pass"
    REGRESSION = "regression"
    INCONCLUSIVE = "inconclusive"
    UNAVAILABLE = "unavailable"
    FAIL = "fail"
    NOT_SELECTED = "not_selected"


class RouteDecision(StrEnum):
    RUNTIME_REQUIRED = "runtime_required"
    RUNTIME_SKIP_NON_IMPACT = "runtime_skip_non_impact"
    INVALID_ROUTING = "invalid_routing"


class TargetStatus(StrEnum):
    MET = "met"
    MISS = "miss"
    UNMEASURED = "unmeasured"
    NOT_APPLICABLE = "not_applicable"
    BLOCKED = "blocked"


_FAILING_VERDICTS: frozenset[RegressionVerdict] = frozenset({
    RegressionVerdict.REGRESSION,
    RegressionVerdict.INCONCLUSIVE,
    RegressionVerdict.UNAVAILABLE,
    RegressionVerdict.INVALID_REFERENCE,
    RegressionVerdict.FAIL,
})
_RERUN_ELIGIBLE_REASONS: frozenset[str] = frozenset({
    "noise_rejected",
    "noise_unavailable",
    "insufficient_samples",
})


@dataclass(frozen=True)
class Envelope:
    """Bounded execution envelope; only approved envelopes are accepted."""

    name: str
    cells: tuple[str, ...]
    max_wall_seconds: int
    max_confirmation_reruns: int
    max_scratch_bytes: int
    artifact_retention_days: int
    scenario_group: str
    capacity_claim: str = "none"
    requires_po_authorization: bool = False
    noise_max_drift_fraction: float = NOISE_MAX_DRIFT_FRACTION

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "cells": list(self.cells),
            "max_wall_seconds": self.max_wall_seconds,
            "max_confirmation_reruns": self.max_confirmation_reruns,
            "max_scratch_bytes": self.max_scratch_bytes,
            "artifact_retention_days": self.artifact_retention_days,
            "scenario_group": self.scenario_group,
            "capacity_claim": self.capacity_claim,
            "requires_po_authorization": self.requires_po_authorization,
            "noise_max_drift_fraction": self.noise_max_drift_fraction,
        }


BOUNDED_PR_ENVELOPE = Envelope(
    name="pr_bounded",
    cells=BOUNDED_PR_SCENARIOS,
    max_wall_seconds=PR_ENVELOPE_MAX_WALL_SECONDS,
    max_confirmation_reruns=PR_ENVELOPE_MAX_CONFIRMATION_RERUNS,
    max_scratch_bytes=PR_ENVELOPE_MAX_SCRATCH_BYTES,
    artifact_retention_days=ARTIFACT_RETENTION_DAYS,
    scenario_group=_runner.SCENARIO_GROUP_READ_OPTIONS,
    requires_po_authorization=False,
    noise_max_drift_fraction=PR_ENVELOPE_NOISE_MAX_DRIFT_FRACTION,
)
APPROVED_FIRST_STAGE_ENVELOPE = Envelope(
    name="first_stage_approved",
    cells=APPROVED_SCENARIOS,
    max_wall_seconds=int(_runner.APPROVED_FIRST_STAGE_BUDGET_SECONDS[1]),
    max_confirmation_reruns=PR_ENVELOPE_MAX_CONFIRMATION_RERUNS,
    max_scratch_bytes=PR_ENVELOPE_MAX_SCRATCH_BYTES,
    artifact_retention_days=ARTIFACT_RETENTION_DAYS,
    scenario_group=_runner.SCENARIO_GROUP_ALL,
    requires_po_authorization=True,
    noise_max_drift_fraction=NOISE_MAX_DRIFT_FRACTION,
)
ENVELOPES: dict[str, Envelope] = {
    BOUNDED_PR_ENVELOPE.name: BOUNDED_PR_ENVELOPE,
    APPROVED_FIRST_STAGE_ENVELOPE.name: APPROVED_FIRST_STAGE_ENVELOPE,
}

# Declared coverage surfaces. Applied/rendered/export paths are unmeasured in
# the 510 reference and remain typed unmeasured rather than implied coverage.
SCENARIO_COVERAGE: tuple[dict[str, Any], ...] = (
    {
        "surface": "ingestion_publication_fresh",
        "scenarios": ("baseline_1x", "fresh", "read_3x"),
        "api_first": True,
    },
    {
        "surface": "ingestion_publication_append",
        "scenarios": ("append",),
        "api_first": True,
    },
    {
        "surface": "read_full_dashboard",
        "scenarios": ("baseline_1x", "read_3x"),
        "api_first": True,
    },
    {
        "surface": "read_options",
        "scenarios": ("baseline_1x", "read_3x"),
        "api_first": True,
    },
    {
        "surface": "contractual_counters",
        "scenarios": ("baseline_1x", "read_3x", "fresh", "append", "concurrent_load"),
        "api_first": True,
        "counters": (
            "sql_pg_delta",
            "storage",
            "queue",
            "resource_peaks",
            "correctness",
        ),
    },
    {
        "surface": "apply_render_export_browser",
        "scenarios": (),
        "unmeasured_reason": (
            "510 first-stage reference records export/render/Apply as unmeasured; "
            "API-first bounded coverage only, re-entry requires a separately "
            "PO-authorized scenario"
        ),
    },
    {
        "surface": "ten_x_cardinality_concurrency_sustained",
        "scenarios": (),
        "unmeasured_reason": (
            "heavier scale/cardinality/concurrency/sustained coverage requires a "
            "separately PO-authorized envelope; missing authorization is never a "
            "capacity proof"
        ),
    },
)


# --- Canonical digests and reference identity --------------------------------


def canonical_lf_bytes(raw: bytes) -> bytes:
    """Return canonical LF bytes for line-ending-independent identity."""
    return raw.replace(b"\r\n", b"\n")


def canonical_lf_sha256(raw: bytes) -> str:
    return hashlib.sha256(canonical_lf_bytes(raw)).hexdigest()


def canonical_file_lf_sha256(path: Path) -> str:
    return canonical_lf_sha256(path.read_bytes())


def canonical_json_sha256(document: Any) -> str:
    encoded = json.dumps(
        document,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


@dataclass(frozen=True)
class ReferenceIdentityProblem:
    code: str
    detail: str

    def to_dict(self) -> dict[str, str]:
        return {"code": self.code, "detail": self.detail}


@dataclass(frozen=True)
class ReferenceIdentity:
    path: str
    content_sha256: str
    schema_version: str
    fixture_id: str
    recipe_name: str
    recipe_sha256: str
    oracles_sha256: str
    fixture_module_path: str
    fixture_module_sha256: str
    manifest_path: str
    manifest_sha256: str
    manifest_schema_version: str
    recorded_revision: str
    recorded_workflow: str
    recorded_run_id: str
    recorded_run_attempt: int
    artifact_name: str
    artifact_id: str
    attempt_1_caveat_recorded: bool
    reference_status: str
    capacity_claim: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "content_sha256": self.content_sha256,
            "schema_version": self.schema_version,
            "fixture_id": self.fixture_id,
            "recipe_name": self.recipe_name,
            "recipe_sha256": self.recipe_sha256,
            "oracles_sha256": self.oracles_sha256,
            "fixture_module": {
                "path": self.fixture_module_path,
                "sha256": self.fixture_module_sha256,
            },
            "manifest": {
                "path": self.manifest_path,
                "sha256": self.manifest_sha256,
                "schema_version": self.manifest_schema_version,
            },
            "recorded_provenance": {
                "candidate_revision": self.recorded_revision,
                "workflow": self.recorded_workflow,
                "run_id": self.recorded_run_id,
                "run_attempt": self.recorded_run_attempt,
                "artifact_name": self.artifact_name,
                "artifact_id": self.artifact_id,
                "attempt_1_caveat_recorded": self.attempt_1_caveat_recorded,
            },
            "reference_status": self.reference_status,
            "capacity_claim": self.capacity_claim,
        }


@dataclass(frozen=True)
class ProtectedReference:
    """The immutable protected reference plus its verification outcome."""

    identity: ReferenceIdentity | None
    identity_problems: tuple[ReferenceIdentityProblem, ...]
    document: Mapping[str, Any] | None

    @property
    def verified(self) -> bool:
        return self.identity is not None and not self.identity_problems

    @property
    def measured(self) -> Mapping[str, Any]:
        if not isinstance(self.document, Mapping):
            return {}
        measured = self.document.get("measured_reference")
        return measured if isinstance(measured, Mapping) else {}

    @property
    def cells(self) -> Mapping[str, Any]:
        cells = self.measured.get("cells")
        return cells if isinstance(cells, Mapping) else {}

    @property
    def target_provenance(self) -> Mapping[str, Any]:
        if not isinstance(self.document, Mapping):
            return {}
        targets = self.document.get("target_provenance")
        return targets if isinstance(targets, Mapping) else {}

    @property
    def comparison_permitted(self) -> bool:
        return self.measured.get("comparison_permitted") is True

    def fixed_reference_advisory(self) -> dict[str, Any] | None:
        """Return the bounded exception record while the reference forbids comparison.

        The gating state of the fixed-reference comparison is a pure function
        of the verified protected reference state: there is no flag, argument,
        environment variable or manifest that enables or disables the
        exception. A reseeded reference with ``comparison_permitted: true``
        restores gating automatically.
        """
        if self.comparison_permitted:
            return None
        return {
            "status": FIXED_REFERENCE_EXCEPTION_STATUS,
            "reason_code": FIXED_REFERENCE_EXCEPTION_REASON_CODE,
            "reason": FIXED_REFERENCE_EXCEPTION_REASON,
            "gating": False,
            "owner": FIXED_REFERENCE_EXCEPTION_OWNER,
            "authorization_authority": FIXED_REFERENCE_EXCEPTION_AUTHORITY,
            "reentry_condition": FIXED_REFERENCE_EXCEPTION_REENTRY_CONDITION,
        }

    @property
    def noise_summary(self) -> Mapping[str, Any]:
        summary = self.measured.get("noise_summary")
        return summary if isinstance(summary, Mapping) else {}

    def to_report(self) -> dict[str, Any]:
        return {
            "verified": self.verified,
            "identity": (
                self.identity.to_dict() if self.identity is not None else None
            ),
            "problems": [problem.to_dict() for problem in self.identity_problems],
            "comparison_permitted": self.comparison_permitted,
            "capacity_claim": (
                self.identity.capacity_claim if self.identity is not None else None
            ),
        }


def verify_reference_identity(
    repo_root: Path,
) -> tuple[ReferenceIdentity | None, tuple[ReferenceIdentityProblem, ...]]:
    """Verify the protected reference identity tuple at run start.

    Never writes, rewrites or regenerates the reference or manifest. Any
    missing, malformed or mismatched element is a typed problem (fail-closed).
    """
    problems: list[ReferenceIdentityProblem] = []
    reference_path = repo_root / REFERENCE_REL_PATH
    manifest_path = repo_root / MANIFEST_REL_PATH
    fixture_path = repo_root / FIXTURE_MODULE_REL_PATH

    document: Any = None
    raw_reference: bytes | None = None
    try:
        raw_reference = reference_path.read_bytes()
    except OSError:
        problems.append(
            ReferenceIdentityProblem(
                "reference_missing", "protected reference is missing or unreadable"
            )
        )
    if raw_reference is not None:
        try:
            document = json.loads(raw_reference.decode("utf-8"))
        except (UnicodeDecodeError, ValueError, RecursionError):
            problems.append(
                ReferenceIdentityProblem(
                    "reference_invalid_json", "protected reference is not valid JSON"
                )
            )
        if document is not None and not isinstance(document, dict):
            problems.append(
                ReferenceIdentityProblem(
                    "reference_not_object",
                    "protected reference must be a JSON object",
                )
            )
            document = None

    manifest_document: Any = None
    raw_manifest: bytes | None = None
    try:
        raw_manifest = manifest_path.read_bytes()
    except OSError:
        problems.append(
            ReferenceIdentityProblem(
                "manifest_missing", "linked manifest is missing or unreadable"
            )
        )
    if raw_manifest is not None:
        import yaml

        try:
            manifest_document = yaml.safe_load(raw_manifest.decode("utf-8"))
        except (UnicodeDecodeError, ValueError, RecursionError, yaml.YAMLError):
            problems.append(
                ReferenceIdentityProblem(
                    "manifest_invalid", "linked manifest is not valid YAML"
                )
            )
        if manifest_document is not None and not isinstance(manifest_document, dict):
            problems.append(
                ReferenceIdentityProblem(
                    "manifest_not_object", "linked manifest must be a mapping"
                )
            )
            manifest_document = None

    fixture_sha: str | None = None
    try:
        fixture_sha = canonical_file_lf_sha256(fixture_path)
    except OSError:
        problems.append(
            ReferenceIdentityProblem(
                "fixture_module_missing",
                "first-stage fixture/oracle module is missing or unreadable",
            )
        )

    if not isinstance(document, dict):
        return None, tuple(problems)

    def problem(code: str, detail: str) -> None:
        problems.append(ReferenceIdentityProblem(code, detail))

    reference_sha = canonical_lf_sha256(raw_reference or b"")
    if reference_sha != REFERENCE_IDENTITY_PIN["reference_content_sha256"]:
        problem(
            "reference_digest_mismatch",
            "protected reference content digest does not match the pinned identity",
        )
    if document.get("schema_version") != REFERENCE_SCHEMA_VERSION:
        problem(
            "reference_schema_mismatch",
            "protected reference schema_version is not the approved schema",
        )
    fixture_id = document.get("fixture_id")
    if fixture_id != FIXTURE_ID:
        problem(
            "reference_fixture_mismatch",
            "protected reference fixture_id does not match the pinned fixture",
        )
    reference_recipe = document.get("recipe")
    if not isinstance(reference_recipe, Mapping):
        problem(
            "reference_recipe_missing",
            "protected reference recipe mapping is missing",
        )
        recipe_name = ""
        recipe_sha = ""
    else:
        recipe_name = str(reference_recipe.get("name") or "")
        recipe_sha = str(reference_recipe.get("sha256") or "")
        if (
            recipe_name != RECIPE_NAME
            or recipe_sha != RECIPE_SHA256
            or reference_recipe.get("document") is None
        ):
            problem(
                "reference_recipe_mismatch",
                "protected reference recipe identity does not match the pinned recipe",
            )
    oracles = document.get("oracles")
    if not isinstance(oracles, Mapping):
        problem(
            "reference_oracles_missing",
            "protected reference oracle mapping is missing",
        )
        oracles_sha = ""
    else:
        try:
            oracles_sha = canonical_json_sha256(oracles)
        except (TypeError, ValueError, RecursionError):
            oracles_sha = ""
            problem(
                "reference_oracles_invalid",
                "protected reference oracles are not canonical finite JSON",
            )
        if oracles_sha != REFERENCE_IDENTITY_PIN["oracles_sha256"]:
            problem(
                "reference_oracles_mismatch",
                "protected reference oracle identity does not match the pinned oracles",
            )
    if (
        fixture_sha is not None
        and fixture_sha != REFERENCE_IDENTITY_PIN["fixture_module_sha256"]
    ):
        problem(
            "fixture_module_digest_mismatch",
            "first-stage fixture/oracle module digest does not match the pinned identity",
        )

    manifest_sha = canonical_lf_sha256(raw_manifest or b"")
    if (
        raw_manifest is not None
        and manifest_sha != REFERENCE_IDENTITY_PIN["manifest_sha256"]
    ):
        problem(
            "manifest_digest_mismatch",
            "linked manifest digest does not match the pinned manifest digest",
        )
    measured = document.get("measured_reference")
    recorded_manifest = (
        measured.get("manifest") if isinstance(measured, Mapping) else None
    )
    if not isinstance(recorded_manifest, Mapping):
        problem(
            "reference_manifest_binding_missing",
            "protected reference does not bind a linked manifest identity",
        )
    else:
        if recorded_manifest.get("path") != MANIFEST_REL_PATH:
            problem(
                "reference_manifest_path_mismatch",
                "protected reference manifest path differs from the pinned manifest path",
            )
        if recorded_manifest.get("sha256") != REFERENCE_IDENTITY_PIN["manifest_sha256"]:
            problem(
                "reference_manifest_digest_mismatch",
                "recorded manifest digest differs from the pinned manifest digest",
            )
        if recorded_manifest.get("schema_version") != MANIFEST_SCHEMA_VERSION:
            problem(
                "reference_manifest_schema_mismatch",
                "recorded manifest schema differs from the approved manifest schema",
            )
        if recorded_manifest.get("recipe_sha256") != RECIPE_SHA256:
            problem(
                "reference_manifest_recipe_mismatch",
                "recorded manifest recipe digest differs from the pinned recipe",
            )
    if isinstance(manifest_document, dict):
        if manifest_document.get("schema_version") != MANIFEST_SCHEMA_VERSION:
            problem(
                "manifest_schema_mismatch",
                "linked manifest schema_version is not the approved schema",
            )
        manifest_recipe = manifest_document.get("recipe")
        if not isinstance(manifest_recipe, Mapping) or (
            manifest_recipe.get("name"),
            manifest_recipe.get("sha256"),
        ) != (RECIPE_NAME, RECIPE_SHA256):
            problem(
                "manifest_recipe_mismatch",
                "linked manifest recipe identity differs from the pinned recipe",
            )

    recorded_revision = ""
    recorded_workflow = ""
    recorded_run_id = ""
    recorded_run_attempt: int | None = None
    artifact_name = ""
    artifact_id = ""
    caveat_recorded = False
    if not isinstance(measured, Mapping):
        problem(
            "reference_measured_missing",
            "protected reference measured_reference is missing",
        )
    else:
        if document.get("reference_status") != "completed":
            problem(
                "reference_not_completed",
                "protected reference reference_status is not completed",
            )
        if (
            document.get("capacity_claim") != "none"
            or measured.get("capacity_claim") != "none"
        ):
            problem(
                "reference_capacity_claim_changed",
                "protected reference capacity_claim must stay none",
            )
        recorded_revision = str(measured.get("candidate_revision") or "")
        recorded_workflow = str(
            (measured.get("hosted_run") or {}).get("workflow") or ""
        )
        hosted_run = measured.get("hosted_run")
        if not isinstance(hosted_run, Mapping):
            hosted_run = {}
        recorded_run_id = str(hosted_run.get("run_id") or "")
        attempt_value = hosted_run.get("run_attempt")
        if isinstance(attempt_value, int) and not isinstance(attempt_value, bool):
            recorded_run_attempt = attempt_value
        artifact = hosted_run.get("artifact")
        if isinstance(artifact, Mapping):
            artifact_name = str(artifact.get("name") or "")
            artifact_id = str(artifact.get("id") or "")
        caveat = measured.get("attempt_1_caveat")
        caveat_recorded = (
            isinstance(caveat, Mapping) and caveat.get("status") == "failed"
        )
        if recorded_revision != RECORDED_REFERENCE_REVISION:
            problem(
                "reference_revision_mismatch",
                "recorded candidate revision differs from the pinned provenance",
            )
        if recorded_workflow != REFERENCE_IDENTITY_PIN["recorded_workflow"]:
            problem(
                "reference_workflow_mismatch",
                "recorded workflow differs from the pinned provenance",
            )
        if recorded_run_id != REFERENCE_IDENTITY_PIN["recorded_run_id"]:
            problem(
                "reference_run_mismatch",
                "recorded hosted run id differs from the pinned provenance",
            )
        if recorded_run_attempt != int(REFERENCE_IDENTITY_PIN["recorded_run_attempt"]):
            problem(
                "reference_attempt_mismatch",
                "recorded hosted run attempt differs from the pinned provenance",
            )
        if not caveat_recorded:
            problem(
                "reference_attempt_1_caveat_missing",
                "recorded attempt-1 caveat is missing from the protected reference",
            )
        cells = measured.get("cells")
        if not isinstance(cells, Mapping) or set(cells) != set(APPROVED_SCENARIOS):
            problem(
                "reference_cells_mismatch",
                "protected reference cells do not match the approved first-stage cells",
            )
        else:
            for name in APPROVED_SCENARIOS:
                cell = cells.get(name)
                if not isinstance(cell, Mapping):
                    problem(
                        "reference_cell_invalid",
                        f"protected reference cell {name} is not a mapping",
                    )
                    continue
                if (
                    cell.get("status") != "passed"
                    or cell.get("oracle_passed") is not True
                ):
                    problem(
                        "reference_cell_oracle_failed",
                        f"protected reference cell {name} is not a passed exact-oracle cell",
                    )
                cleanup = cell.get("cleanup")
                if (
                    not isinstance(cleanup, Mapping)
                    or cleanup.get("passed") is not True
                ):
                    problem(
                        "reference_cell_cleanup_failed",
                        f"protected reference cell {name} does not prove cleanup",
                    )
    if problems:
        return None, tuple(problems)
    identity = ReferenceIdentity(
        path=REFERENCE_REL_PATH,
        content_sha256=reference_sha,
        schema_version=REFERENCE_SCHEMA_VERSION,
        fixture_id=FIXTURE_ID,
        recipe_name=RECIPE_NAME,
        recipe_sha256=RECIPE_SHA256,
        oracles_sha256=oracles_sha,
        fixture_module_path=FIXTURE_MODULE_REL_PATH,
        fixture_module_sha256=fixture_sha or "",
        manifest_path=MANIFEST_REL_PATH,
        manifest_sha256=manifest_sha,
        manifest_schema_version=MANIFEST_SCHEMA_VERSION,
        recorded_revision=recorded_revision,
        recorded_workflow=recorded_workflow,
        recorded_run_id=recorded_run_id,
        recorded_run_attempt=recorded_run_attempt or 0,
        artifact_name=artifact_name,
        artifact_id=artifact_id,
        attempt_1_caveat_recorded=caveat_recorded,
        reference_status="completed",
        capacity_claim="none",
    )
    return identity, ()


def load_protected_reference(repo_root: Path) -> ProtectedReference:
    """Verify and load the protected reference without ever writing it."""
    identity, problems = verify_reference_identity(repo_root)
    document: Any = None
    try:
        document = json.loads(
            (repo_root / REFERENCE_REL_PATH).read_text(encoding="utf-8")
        )
    except (OSError, ValueError, RecursionError):
        document = None
    return ProtectedReference(
        identity=identity,
        identity_problems=problems,
        document=document if isinstance(document, Mapping) else None,
    )


# --- Run document normalization and safe value access ------------------------


@dataclass(frozen=True)
class RunSnapshot:
    schema_version: str
    cells: Mapping[str, Mapping[str, Any]]
    revisions: Mapping[str, Any]
    lane_identity: Mapping[str, Any]
    runner: Mapping[str, Any]
    production_parity: Mapping[str, Any]
    suitability: Mapping[str, Any]
    cleanup: Mapping[str, Any]
    scenario_group: str | None
    mode: str | None = None
    status: str | None = None
    exit_code: int | None = None
    failures: tuple[Any, ...] | None = None
    blockers: tuple[Any, ...] | None = None
    origin: Mapping[str, Any] = field(default_factory=dict)


def _optional_run_text(value: Any) -> str | None:
    return value if isinstance(value, str) else None


def _optional_run_exit_code(value: Any) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return None


def _optional_run_sequence(value: Any) -> tuple[Any, ...] | None:
    if isinstance(value, (list, tuple)):
        return tuple(value)
    return None


def _is_number(value: Any) -> TypeGuard[int | float]:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def _mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def normalize_run(document: Mapping[str, Any] | None) -> RunSnapshot | None:
    """Normalize a runner result or single cell result into one typed shape."""
    if document is None:
        return None
    if not isinstance(document, Mapping):
        raise RunDocumentError("run document must be a mapping")
    schema = document.get("schema_version")
    if schema == _runner.SCHEMA_VERSION:
        cells_raw = document.get("cells")
        cells: dict[str, Mapping[str, Any]] = {}
        if isinstance(cells_raw, list):
            for entry in cells_raw:
                if not isinstance(entry, Mapping):
                    raise RunDocumentError("run cell entry must be a mapping")
                name = entry.get("cell")
                if not isinstance(name, str) or not name:
                    raise RunDocumentError("run cell entry is missing its cell name")
                cells[name] = entry
        elif isinstance(cells_raw, Mapping):
            for name, entry in cells_raw.items():
                if not isinstance(name, str) or not isinstance(entry, Mapping):
                    raise RunDocumentError("run cell mapping entry is invalid")
                cells[name] = entry
        else:
            raise RunDocumentError("run document cells must be a list or mapping")
        revisions = _mapping(document.get("revisions"))
        suitability = _mapping(document.get("suitability"))
        lane_identity = _mapping(revisions.get("lane_identity"))
        if not lane_identity:
            lane_identity = _mapping(document.get("lane_identity"))
        cleanup = _mapping(document.get("cleanup"))
        parity = _mapping(
            suitability.get("production_parity") or document.get("production_parity")
        )
        scenario_group_raw = document.get("scenario_group")
        scenario_group = (
            scenario_group_raw
            if isinstance(scenario_group_raw, str) and scenario_group_raw
            else None
        )
        return RunSnapshot(
            schema_version=str(schema),
            cells=cells,
            revisions=revisions,
            lane_identity=lane_identity,
            runner=_mapping(document.get("runner")),
            production_parity=parity,
            suitability=suitability,
            cleanup=cleanup,
            scenario_group=scenario_group,
            mode=_optional_run_text(document.get("mode")),
            status=_optional_run_text(document.get("status")),
            exit_code=_optional_run_exit_code(document.get("exit_code")),
            failures=_optional_run_sequence(document.get("failures")),
            blockers=_optional_run_sequence(document.get("blockers")),
            origin=_mapping(revisions.get("origin")),
        )
    if schema in (
        _runner.CELL_RESULT_SCHEMA_VERSION,
        "mkobi.qualification-cell/v1",
    ):
        name = document.get("cell")
        if not isinstance(name, str) or not name:
            raise RunDocumentError("cell result is missing its cell name")
        return RunSnapshot(
            schema_version=str(schema),
            cells={name: document},
            revisions={},
            lane_identity={},
            runner={},
            production_parity={},
            suitability={},
            cleanup=_mapping(document.get("cleanup")),
            scenario_group=None,
            mode=_optional_run_text(document.get("mode")),
            status=_optional_run_text(document.get("status")),
            exit_code=_optional_run_exit_code(document.get("exit_code")),
            failures=_optional_run_sequence(document.get("failures")),
            blockers=_optional_run_sequence(document.get("blockers")),
            origin={},
        )
    raise RunDocumentError("unsupported run document schema_version")


_CLEANUP_ABSENCE_FIELDS = ("containers", "networks", "volumes")
_ARM_REVISION_PROBLEM_CODES = frozenset({
    "revision_identity_missing",
    "revision_mismatch",
    "origin_identity_missing",
    "origin_unverified",
    "origin_requested_sha_invalid",
    "origin_requested_sha_mismatch",
    "origin_head_invalid",
    "origin_head_mismatch",
})
_ARM_FAILED_PROBLEM_CODES = frozenset({
    "document_status_failed",
    "document_exit_code_failed",
    "document_failures_present",
    "document_blockers_present",
    "cell_status_failed",
    "cell_command_failed",
    "cell_failures_present",
    "cell_blockers_present",
})


def _arm_evidence_problems(
    snapshot: RunSnapshot,
    *,
    arm: str,
    expected_revision: str,
    required_cells: Sequence[str],
) -> list[dict[str, str]]:
    """Return bounded typed problems for one arm's stored evidence."""
    problems: list[dict[str, str]] = []

    def add(code: str, detail: str) -> None:
        problems.append({"arm": arm, "code": code, "detail": detail})

    if snapshot.mode is None:
        add("document_mode_missing", "document mode is missing or not a string")
    elif snapshot.mode != "first-stage":
        add("document_mode_invalid", "document mode is not first-stage")
    if snapshot.status is None:
        add("document_status_missing", "document status is missing or not a string")
    elif snapshot.status != "passed":
        add("document_status_failed", "document status is not passed")
    if snapshot.exit_code is None:
        add(
            "document_exit_code_missing",
            "document exit_code is missing or not an integer",
        )
    elif snapshot.exit_code != 0:
        add("document_exit_code_failed", "document exit_code is not zero")
    if snapshot.failures is None:
        add("document_failures_malformed", "document failures is missing or not a list")
    elif snapshot.failures:
        add("document_failures_present", "document failures is not empty")
    if snapshot.blockers is None:
        add("document_blockers_malformed", "document blockers is missing or not a list")
    elif snapshot.blockers:
        add("document_blockers_present", "document blockers is not empty")

    revision = snapshot.revisions.get("revision_sha")
    if not isinstance(revision, str) or not _REVISION_RE.fullmatch(revision):
        add("revision_identity_missing", "revision_sha is missing or malformed")
    elif revision != expected_revision:
        add("revision_mismatch", "revision_sha does not match the pinned revision")
    origin = snapshot.origin
    if not isinstance(origin, Mapping) or not origin:
        add("origin_identity_missing", "origin identity is missing")
    else:
        if origin.get("verified") is not True:
            add("origin_unverified", "origin.verified is not true")
        for field in ("requested_sha", "head"):
            value = origin.get(field)
            if not isinstance(value, str) or not _REVISION_RE.fullmatch(value):
                add(
                    f"origin_{field}_invalid",
                    f"origin.{field} is missing or malformed",
                )
            elif value != expected_revision:
                add(
                    f"origin_{field}_mismatch",
                    f"origin.{field} does not match the pinned revision",
                )

    cleanup = snapshot.cleanup
    if not isinstance(cleanup, Mapping) or not cleanup:
        add("cleanup_missing", "run cleanup proof is missing")
    else:
        passed = cleanup.get("passed")
        if passed is False:
            add("cleanup_failed", "run cleanup.passed is false")
        elif passed is not True:
            add(
                "cleanup_passed_invalid",
                "run cleanup.passed is missing or not a boolean",
            )
        else:
            cleanup_failures = cleanup.get("failures")
            if not isinstance(cleanup_failures, (list, tuple)) or cleanup_failures:
                add(
                    "cleanup_failures_inconsistent",
                    "run cleanup.failures contradicts a passed cleanup",
                )
            absent = cleanup.get("absent")
            if not isinstance(absent, Mapping) or any(
                absent.get(field) is not True for field in _CLEANUP_ABSENCE_FIELDS
            ):
                add(
                    "cleanup_absence_unproved",
                    "run cleanup.absent does not prove containers, networks and volumes absent",
                )
            if cleanup.get("down") != "removed":
                add(
                    "cleanup_down_inconsistent",
                    "run cleanup.down does not record removed",
                )
            filesystem = cleanup.get("filesystem")
            if not isinstance(filesystem, Mapping):
                add(
                    "cleanup_filesystem_missing",
                    "run cleanup.filesystem proof is missing",
                )
            else:
                for field in ("scratch_removed", "secret_dir_removed"):
                    if filesystem.get(field) is not True:
                        add(
                            f"cleanup_{field}_unproved",
                            f"run cleanup.filesystem.{field} is not true",
                        )
                conflicts = filesystem.get("ownership_conflicts")
                if not isinstance(conflicts, (list, tuple)) or conflicts:
                    add(
                        "cleanup_ownership_conflicts",
                        "run cleanup ownership conflicts are present or malformed",
                    )
                kept = filesystem.get("kept_paths")
                if not isinstance(kept, (list, tuple)):
                    add(
                        "cleanup_kept_paths_malformed",
                        "run cleanup kept_paths is missing or not a list",
                    )
                elif kept:
                    add(
                        "cleanup_kept_paths_present",
                        "run cleanup retained paths instead of removing them",
                    )
                if filesystem.get("preserved_for_cleanup_retry") is True:
                    add(
                        "cleanup_preserved_for_retry",
                        "run cleanup was not completed (retained for fallback retry)",
                    )

    for cell_name in required_cells:
        cell = snapshot.cells.get(cell_name)
        if cell is None:
            # Existing comparison path retains the typed unavailable/missing
            # evidence no-pass result for a wholly absent required cell.
            continue
        if not isinstance(cell, Mapping):
            add("cell_malformed", f"cell {cell_name} evidence is malformed")
            continue
        if cell.get("cell") != cell_name:
            add("cell_identity_mismatch", f"cell {cell_name} identity does not match")
        status = cell.get("status")
        if status == "not_selected":
            continue
        if not isinstance(status, str) or not status:
            add(
                "cell_status_missing",
                f"cell {cell_name} status is missing or malformed",
            )
        elif status != "passed":
            add("cell_status_failed", f"cell {cell_name} status is not passed")
        command = cell.get("command")
        if not isinstance(command, Mapping):
            add("cell_command_missing", f"cell {cell_name} command evidence is missing")
        else:
            returncode = command.get("returncode")
            if not isinstance(returncode, int) or isinstance(returncode, bool):
                add(
                    "cell_command_returncode_invalid",
                    f"cell {cell_name} command returncode is missing or malformed",
                )
            elif returncode != 0:
                add(
                    "cell_command_failed",
                    f"cell {cell_name} command returncode is not zero",
                )
            duration_ms = command.get("duration_ms")
            if not _is_number(duration_ms) or float(duration_ms) < 0:
                add(
                    "cell_command_duration_invalid",
                    f"cell {cell_name} command duration_ms is missing or invalid",
                )
        cell_failures = cell.get("failures")
        if not isinstance(cell_failures, (list, tuple)):
            add("cell_failures_malformed", f"cell {cell_name} failures is malformed")
        elif cell_failures:
            add("cell_failures_present", f"cell {cell_name} failures is not empty")
        cell_blockers = cell.get("blockers")
        if not isinstance(cell_blockers, (list, tuple)):
            add("cell_blockers_malformed", f"cell {cell_name} blockers is malformed")
        elif cell_blockers:
            add("cell_blockers_present", f"cell {cell_name} blockers is not empty")
        cell_cleanup = cell.get("cleanup")
        oracle_cleanup = _mapping(_mapping(cell.get("oracles")).get("cleanup"))
        cleanup_values: list[bool | None] = []
        if not isinstance(cell_cleanup, Mapping):
            add("cell_cleanup_missing", f"cell {cell_name} cleanup proof is missing")
        else:
            value = cell_cleanup.get("passed")
            if value is False:
                add("cleanup_failed", f"cell {cell_name} cleanup.passed is false")
            elif value is not True:
                add(
                    "cell_cleanup_passed_invalid",
                    f"cell {cell_name} cleanup.passed is missing or not a boolean",
                )
            cleanup_values.append(value if isinstance(value, bool) else None)
        if not oracle_cleanup:
            add(
                "cell_oracle_cleanup_missing",
                f"cell {cell_name} oracle cleanup proof is missing",
            )
        else:
            value = oracle_cleanup.get("passed")
            if value is False:
                add(
                    "cleanup_failed", f"cell {cell_name} oracle cleanup.passed is false"
                )
            elif value is not True:
                add(
                    "cell_oracle_cleanup_passed_invalid",
                    f"cell {cell_name} oracle cleanup.passed is missing or not a boolean",
                )
            cleanup_values.append(value if isinstance(value, bool) else None)
        if (
            all(value is not None for value in cleanup_values)
            and len(set(cleanup_values)) > 1
        ):
            add(
                "cleanup_evidence_inconsistent",
                f"cell {cell_name} cleanup proofs disagree",
            )
    return problems


def _arm_evidence_reason(
    problems: Sequence[Mapping[str, str]],
) -> tuple[str, str]:
    """Map arm evidence problems to the existing typed fail-closed reasons."""
    codes = [str(problem.get("code") or "") for problem in problems]
    candidate_codes = {
        str(problem.get("code") or "")
        for problem in problems
        if problem.get("arm") == "candidate"
    }
    base_codes = {
        str(problem.get("code") or "")
        for problem in problems
        if problem.get("arm") == "base"
    }
    if "cleanup_failed" in codes:
        return "cleanup_failed", "resource cleanup proof failed for a required arm"
    if candidate_codes & _ARM_REVISION_PROBLEM_CODES:
        return (
            "candidate_revision_mismatch",
            "candidate run revision or origin does not match the pinned candidate SHA",
        )
    if base_codes & _ARM_REVISION_PROBLEM_CODES:
        return (
            "base_revision_mismatch",
            "base run revision or origin does not match the pinned base SHA",
        )
    if any(code in _ARM_FAILED_PROBLEM_CODES for code in codes):
        return (
            "arm_evidence_failed",
            "stored arm evidence reports a failed execution; invalid evidence is never a pass",
        )
    return (
        "invalid_arm_evidence",
        "stored arm evidence is incomplete or internally inconsistent; missing or invalid evidence is never a pass",
    )


# --- Cell measurement extraction --------------------------------------------


@dataclass(frozen=True)
class ShapeTiming:
    shape: str
    n: int | None
    p95_ms: float | None
    median_ms: float | None
    min_ms: float | None
    max_ms: float | None
    spread_ms: float | None
    aa_drift: float | None
    p95_method: str | None
    p95_valid: bool
    p95_unavailable_reason: str | None
    warmups: int | None

    def confidence(self) -> dict[str, Any]:
        spread_fraction: float | None = None
        if (
            _is_number(self.spread_ms)
            and _is_number(self.median_ms)
            and float(self.median_ms) > 0
        ):
            spread_fraction = round(float(self.spread_ms) / float(self.median_ms), 6)
        return {
            "samples": self.n,
            "warmups": self.warmups,
            "cold_warm": {
                "warmups": self.warmups,
                "measured_samples": self.n,
            },
            "p95_valid": self.p95_valid,
            "p95_method": self.p95_method,
            "median_ms": self.median_ms,
            "spread_ms": self.spread_ms,
            "spread_fraction": spread_fraction,
            "aa_median_drift_fraction": self.aa_drift,
        }


@dataclass(frozen=True)
class CounterValue:
    metric: str
    unit: str
    value: float | None
    unavailable_reason: str | None
    required: bool
    source: str


def _shapes_from_cell(cell_doc: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    timings = _mapping(cell_doc.get("timings"))
    shapes = timings.get("shapes")
    if not isinstance(shapes, Mapping):
        shapes = cell_doc.get("shapes")
    if not isinstance(shapes, Mapping):
        return {}
    result: dict[str, Mapping[str, Any]] = {}
    for name, timing in shapes.items():
        if isinstance(name, str) and isinstance(timing, Mapping):
            result[name] = timing
    concurrency = _mapping(cell_doc.get("metrics")).get("concurrency") or cell_doc.get(
        "concurrency"
    )
    if isinstance(concurrency, Mapping):
        aggregate = concurrency.get("aggregate") or concurrency.get("aggregate_stats")
        timing = concurrency.get("timing")
        if isinstance(aggregate, Mapping):
            merged = dict(aggregate)
            if isinstance(timing, Mapping):
                n_value = timing.get("n") or timing.get("count")
                if isinstance(n_value, int) and not isinstance(n_value, bool):
                    merged.setdefault("n", n_value)
                if "warmups" in timing:
                    merged.setdefault("warmups", timing["warmups"])
            result.setdefault("concurrency_aggregate", merged)
    return result


def _shape_timing(shape: str, timing: Mapping[str, Any]) -> ShapeTiming:
    n_raw = timing.get("n", timing.get("count"))
    n: int | None = (
        n_raw
        if isinstance(n_raw, int) and not isinstance(n_raw, bool) and n_raw >= 0
        else None
    )
    p95_raw = timing.get("p95_ms")
    p95: float | None = float(p95_raw) if _is_number(p95_raw) else None
    median_raw = timing.get("median_ms")
    median: float | None = float(median_raw) if _is_number(median_raw) else None
    min_raw = timing.get("min_ms")
    min_ms: float | None = float(min_raw) if _is_number(min_raw) else None
    max_raw = timing.get("max_ms")
    max_ms: float | None = float(max_raw) if _is_number(max_raw) else None
    spread_raw = timing.get("spread_ms")
    spread: float | None = float(spread_raw) if _is_number(spread_raw) else None
    drift_raw = timing.get("aa_median_drift_fraction")
    drift: float | None = float(drift_raw) if _is_number(drift_raw) else None
    method_raw = timing.get("p95_method")
    method = method_raw if isinstance(method_raw, str) else None
    warmups_raw = timing.get("warmups")
    warmups = (
        warmups_raw
        if isinstance(warmups_raw, int) and not isinstance(warmups_raw, bool)
        else None
    )
    reason: str | None = None
    if n is None:
        reason = "sample_count_missing"
    elif n < MIN_P95_SAMPLES:
        reason = "insufficient_samples"
    elif p95 is None:
        reason = "p95_missing"
    elif p95 < 0:
        reason = "p95_invalid"
    elif method != P95_METHOD:
        reason = "p95_method_not_nearest_rank"
    return ShapeTiming(
        shape=shape,
        n=n,
        p95_ms=p95,
        median_ms=median,
        min_ms=min_ms,
        max_ms=max_ms,
        spread_ms=spread,
        aa_drift=drift,
        p95_method=method,
        p95_valid=reason is None,
        p95_unavailable_reason=reason,
        warmups=warmups,
    )


def _cell_correctness(cell_doc: Mapping[str, Any]) -> bool | None:
    oracles = _mapping(cell_doc.get("oracles"))
    correctness = oracles.get("correctness")
    if isinstance(correctness, Mapping):
        passed = correctness.get("passed")
        if isinstance(passed, bool):
            return passed
    passed = oracles.get("passed")
    if isinstance(passed, bool):
        return passed
    oracle_passed = cell_doc.get("oracle_passed")
    if isinstance(oracle_passed, bool):
        return oracle_passed
    return None


def _cell_cleanup_passed(cell_doc: Mapping[str, Any]) -> bool | None:
    oracles = _mapping(cell_doc.get("oracles"))
    cleanup = oracles.get("cleanup")
    if isinstance(cleanup, Mapping) and isinstance(cleanup.get("passed"), bool):
        return bool(cleanup["passed"])
    cleanup = cell_doc.get("cleanup")
    if isinstance(cleanup, Mapping) and isinstance(cleanup.get("passed"), bool):
        return bool(cleanup["passed"])
    return None


def _cell_noise_evidence(cell_doc: Mapping[str, Any]) -> dict[str, Any]:
    noise = _mapping(cell_doc.get("noise"))
    aa_probe = _mapping(noise.get("aa_probe"))
    duty = _mapping(noise.get("host_duty_cycle"))
    aa_values: list[float] = []
    shapes = aa_probe.get("shapes")
    if isinstance(shapes, Mapping):
        for value in shapes.values():
            if _is_number(value):
                aa_values.append(float(value))
    if not aa_values and _is_number(aa_probe.get("max_drift_fraction")):
        aa_values.append(float(aa_probe["max_drift_fraction"]))
    if not aa_values:
        # Fall back to the per-shape temporal A/A drift when the cell noise
        # block omits the aggregated probe.
        for timing in _shapes_from_cell(cell_doc).values():
            drift = timing.get("aa_median_drift_fraction")
            if _is_number(drift):
                aa_values.append(float(drift))
    aa_drift = max(aa_values) if aa_values else None
    duty_probe: Any = None
    if duty.get("available") is True and _is_number(duty.get("drift_fraction")):
        busy_raw = duty.get("busy_fractions")
        busy = tuple(
            float(item)
            for item in (busy_raw if isinstance(busy_raw, (list, tuple)) else ())
            if _is_number(item)
        )
        steal_raw = duty.get("steal_fractions")
        steal = tuple(
            float(item)
            for item in (steal_raw if isinstance(steal_raw, (list, tuple)) else ())
            if _is_number(item)
        )
        max_busy = duty.get("max_busy_fraction")
        max_steal = duty.get("max_steal_fraction")
        duty_probe = _runner.DutyCycleProbe(
            busy_fractions=busy,
            steal_fractions=steal,
            drift_fraction=float(duty["drift_fraction"]),
            max_busy_fraction=float(max_busy)
            if _is_number(max_busy)
            else (max(busy) if busy else 0.0),
            max_steal_fraction=float(max_steal)
            if _is_number(max_steal)
            else (max(steal) if steal else 0.0),
        )
    return {
        "recorded_status": noise.get("status")
        if isinstance(noise.get("status"), str)
        else None,
        "recorded_rejected": noise.get("rejected") is True,
        "aa_median_drift_fraction": aa_drift,
        "duty_probe": duty_probe,
        "max_busy_fraction": float(duty_probe.max_busy_fraction)
        if duty_probe is not None
        else None,
        "available": bool(aa_values) or duty_probe is not None,
    }


def _noise_rule(
    *,
    envelope: Envelope | None,
    max_drift_fraction: float,
) -> dict[str, Any]:
    """Return the reported noise rule with its effective threshold and basis."""
    basis = f"envelope:{envelope.name}" if envelope is not None else "reference_rule"
    return {
        "source": NOISE_RULE_SOURCE,
        "text": (
            "reject comparisons when an A/A median or host probe drifts by more "
            f"than {max_drift_fraction:.0%} on {basis}"
        ),
        "max_drift_fraction": max_drift_fraction,
        "envelope": envelope.name if envelope is not None else None,
        "basis": basis,
    }


def re_evaluate_noise(
    cell_doc: Mapping[str, Any],
    *,
    envelope: Envelope | None = None,
) -> dict[str, Any]:
    """Re-evaluate the envelope's approved noise rule from observed cell evidence.

    Recorded ``comparison_permitted`` is never trusted on its own: the 510
    scenario hard-codes it to false for initial-reference semantics. On the
    bounded PR envelope (effective threshold != the runner/qualification 5 %
    rule) the raw A/A median and host duty-cycle components are re-evaluated
    against the declared envelope threshold, and the scenario's recorded
    5 %-rule rejection status is not honoured as a rejection. Non-PR envelopes
    and the reference rule keep the 5 % rule, where the recorded rejection
    equals the rule. Recorded ``unavailable`` and missing raw noise evidence
    stay fail-closed. The runner's default 5 % rule is unchanged.
    """
    max_drift_fraction = (
        envelope.noise_max_drift_fraction
        if envelope is not None
        else NOISE_MAX_DRIFT_FRACTION
    )
    raw_threshold_re_evaluation = max_drift_fraction != NOISE_MAX_DRIFT_FRACTION
    evidence = _cell_noise_evidence(cell_doc)
    stats: dict[str, Any] = {}
    if evidence["aa_median_drift_fraction"] is not None:
        stats["aa_median_drift_fraction"] = evidence["aa_median_drift_fraction"]
    outcome = _runner.evaluate_noise(
        stats=stats,
        duty_probe=evidence["duty_probe"],
        max_drift_fraction=max_drift_fraction,
    )
    status = outcome["status"]
    recorded_status = evidence["recorded_status"]
    recorded_rejected = recorded_status == "rejected" or bool(
        evidence["recorded_rejected"]
    )
    if recorded_status == "unavailable":
        status = "unavailable"
    elif not raw_threshold_re_evaluation and recorded_rejected:
        # Non-PR envelopes keep the 5 % rule, where the recorded rejection
        # equals the rule and is honoured.
        status = "rejected"
    return {
        "status": status,
        "stable": status == "stable",
        "comparison_permitted": status == "stable",
        "recorded_status": recorded_status,
        "recorded_rejected": recorded_rejected,
        "re_evaluation_basis": (
            "raw_components_at_envelope_threshold"
            if raw_threshold_re_evaluation
            else "recorded_status_and_envelope_rule"
        ),
        "raw_components_available": bool(evidence["available"]),
        "rule": _noise_rule(
            envelope=envelope,
            max_drift_fraction=max_drift_fraction,
        ),
        "components": outcome["components"],
        "aa_median_drift_fraction": evidence["aa_median_drift_fraction"],
        "max_busy_fraction": evidence["max_busy_fraction"],
    }


def _queue_max_depth(queue: Mapping[str, Any]) -> tuple[float | None, str | None]:
    """Return queue depth from the explicit value or the live sample list.

    The live 510 scenario emits ``resource.queue = {"depth_samples": [...],
    "oldest_wait_ms": ...}`` and never emits ``max_depth``; the protected
    reference summary records the derived ``max_depth``. Both shapes are
    normalized here. With neither shape the counter is typed unavailable.
    """
    explicit = queue.get("max_depth")
    if _is_number(explicit):
        return float(explicit), None
    samples = queue.get("depth_samples")
    if isinstance(samples, (list, tuple)):
        depths: list[float] = []
        for sample in samples:
            if not isinstance(sample, Mapping):
                continue
            depth = sample.get("depth")
            if _is_number(depth):
                depths.append(float(depth))
        if depths:
            return max(depths), None
        return None, (
            "queue_depth_samples_empty"
            if not samples
            else "queue_depth_samples_without_depth"
        )
    if "max_depth" in queue:
        return None, "queue_max_depth_invalid"
    return None, "queue_depth_unavailable"


def _counter_values(cell_doc: Mapping[str, Any]) -> dict[str, CounterValue]:
    metrics = _mapping(cell_doc.get("metrics"))
    resource = _mapping(cell_doc.get("resource"))
    counters: dict[str, CounterValue] = {}

    def put(
        metric: str,
        unit: str,
        value: Any,
        *,
        required: bool,
        source: str,
        unavailable_reason: str | None = None,
    ) -> None:
        if _is_number(value):
            counters[metric] = CounterValue(
                metric=metric,
                unit=unit,
                value=float(value),
                unavailable_reason=None,
                required=required,
                source=source,
            )
        else:
            reason = unavailable_reason
            if reason is None:
                if isinstance(value, Mapping) and isinstance(
                    value.get("unavailable"), str
                ):
                    reason = str(value["unavailable"])
                else:
                    reason = "missing_measurement"
            counters[metric] = CounterValue(
                metric=metric,
                unit=unit,
                value=None,
                unavailable_reason=reason,
                required=required,
                source=source,
            )

    sql = metrics.get("sql")
    if not isinstance(sql, Mapping):
        sql = cell_doc.get("sql")
    sql = _mapping(sql)
    pg_delta = _mapping(sql.get("pg_delta"))
    for key in REQUIRED_SQL_COUNTERS:
        put(
            f"sql.pg_delta.{key}",
            "count",
            pg_delta.get(key),
            required=True,
            source="sql.pg_delta",
        )
    statement_counts = sql.get("statement_counts")
    if statement_counts is not None:
        counters["sql.statement_counts"] = CounterValue(
            metric="sql.statement_counts",
            unit="count",
            value=None,
            unavailable_reason=(
                str(statement_counts.get("unavailable"))
                if isinstance(statement_counts, Mapping)
                and isinstance(statement_counts.get("unavailable"), str)
                else "unavailable"
            ),
            required=False,
            source="sql.statement_counts",
        )

    storage = metrics.get("storage")
    if not isinstance(storage, Mapping):
        storage = cell_doc.get("storage")
    storage = _mapping(storage)
    put(
        "storage.peak_owned_scratch_bytes",
        "bytes",
        storage.get("peak_owned_scratch_bytes"),
        required=True,
        source="storage",
    )
    if "sample_count" in storage:
        put(
            "storage.sample_count",
            "count",
            storage.get("sample_count"),
            required=False,
            source="storage",
        )

    queue = resource.get("queue")
    if not isinstance(queue, Mapping):
        queue = cell_doc.get("queue")
    queue = _mapping(queue)
    queue_depth, queue_depth_reason = _queue_max_depth(queue)
    put(
        "queue.max_depth",
        "count",
        queue_depth,
        required=True,
        source="queue",
        unavailable_reason=queue_depth_reason,
    )
    if "oldest_wait_ms" in queue:
        oldest = queue.get("oldest_wait_ms")
        counters["queue.oldest_wait_ms"] = CounterValue(
            metric="queue.oldest_wait_ms",
            unit="ms",
            value=float(oldest) if _is_number(oldest) else None,
            unavailable_reason=(
                str(oldest.get("unavailable"))
                if isinstance(oldest, Mapping)
                and isinstance(oldest.get("unavailable"), str)
                else None
            ),
            required=False,
            source="queue",
        )

    services = cell_doc.get("resource_peaks")
    if not isinstance(services, Mapping):
        services = resource.get("services")
    services = _mapping(services)
    for service in REQUIRED_SERVICES:
        entry = _mapping(services.get(service))
        for field_name, unit in (
            ("peak_cpu_percent", "percent"),
            ("peak_memory_mib", "MiB"),
        ):
            put(
                f"resource_peaks.{service}.{field_name}",
                unit,
                entry.get(field_name),
                required=True,
                source="resource_peaks",
                unavailable_reason=(
                    str(entry.get("unavailable"))
                    if isinstance(entry.get("unavailable"), str)
                    and entry.get("unavailable")
                    else "missing_measurement"
                ),
            )

    database_bytes = cell_doc.get("database_bytes")
    if database_bytes is None:
        database_bytes = resource.get("database_bytes")
    put(
        "database_bytes",
        "bytes",
        database_bytes,
        required=True,
        source="database_bytes",
    )
    return counters


def _publication_timings(cell_doc: Mapping[str, Any]) -> dict[str, float]:
    """Normalize flat and nested publication stage timings from the producer.

    ``baseline_1x``/``read_3x``/``fresh`` store one flat publication dict under
    ``timings.publication`` (the ``fresh_1x`` batch); ``append`` and
    ``concurrent_load`` store the nested ``fresh_1x``/``append`` dicts. Both
    shapes map to ``<batch>.<stage>`` keys so stage deltas stay non-empty for
    every cell where the producer records them.
    """
    timings = _mapping(cell_doc.get("timings"))
    publication = timings.get("publication")
    if not isinstance(publication, Mapping):
        publication = cell_doc.get("publication")
    publication = _mapping(publication)
    result: dict[str, float] = {}
    for batch_name in PUBLICATION_BATCHES:
        batch = publication.get(batch_name)
        if not isinstance(batch, Mapping):
            if batch_name != "fresh_1x":
                continue
            batch = publication
        for key in PUBLICATION_STAGE_KEYS:
            value = batch.get(key)
            if _is_number(value):
                result[f"{batch_name}.{key}"] = float(value)
    return result


def _cell_environment(cell_doc: Mapping[str, Any]) -> dict[str, Any]:
    """Extract the cell-level environment/fixture identity for drift checks."""
    metrics = _mapping(cell_doc.get("metrics"))
    env: dict[str, Any] = {}
    cell_env = _mapping(metrics.get("environment"))
    for key in (
        "postgres_version_num",
        "max_connections",
        "superuser_reserved_connections",
        "started_services",
        "deviations",
    ):
        if key in cell_env:
            env[f"environment.{key}"] = cell_env[key]
    batch = _mapping(metrics.get("batch"))
    if not batch:
        batch = _mapping(cell_doc.get("batch"))
    counts = _mapping(batch.get("counts"))
    if counts:
        env["batch_counts"] = dict(counts)
    sql = metrics.get("sql")
    if not isinstance(sql, Mapping):
        sql = cell_doc.get("sql")
    sql = _mapping(sql)
    if "stored_rows_per_graph_expected" in sql:
        env["stored_rows_per_graph_expected"] = sql.get(
            "stored_rows_per_graph_expected"
        )
    return env


def _run_environment_snapshot(snapshot: RunSnapshot | None) -> dict[str, Any]:
    """Extract a bounded, path-free environment identity from one run."""
    if snapshot is None:
        return {}
    env: dict[str, Any] = {}
    for key in (
        "class",
        "environment",
        "os",
        "arch",
        "image_os",
        "image_version",
        "python",
    ):
        value = snapshot.runner.get(key)
        if value is not None:
            env[f"runner.{key}"] = value
    for key in ("postgres_image", "redis_image"):
        value = snapshot.production_parity.get(key)
        if value is not None:
            env[f"production_parity.{key}"] = value
    resources = _mapping(snapshot.suitability.get("resources"))
    if _is_number(resources.get("cpu_count")):
        env["host.cpu_count"] = resources.get("cpu_count")
    memory = _mapping(resources.get("memory"))
    if _is_number(memory.get("total_bytes")):
        env["host.memory_total_bytes"] = memory.get("total_bytes")
    for name in sorted(snapshot.cells):
        cell_env = _cell_environment(snapshot.cells[name])
        if cell_env:
            env.update(cell_env)
            break
    return env


def _reference_environment_snapshot(measured: Mapping[str, Any]) -> dict[str, Any]:
    """Extract the reference's recorded environment identity for drift checks."""
    env: dict[str, Any] = {}
    runner = _mapping(measured.get("runner"))
    for key in (
        "class",
        "environment",
        "os",
        "arch",
        "image_os",
        "image_version",
        "python",
    ):
        value = runner.get(key)
        if value is not None:
            env[f"runner.{key}"] = value
    parity = _mapping(measured.get("production_parity"))
    for key in ("postgres_image", "redis_image"):
        value = parity.get(key)
        if value is not None:
            env[f"production_parity.{key}"] = value
    host = _mapping(measured.get("host_resources"))
    if _is_number(host.get("cpu_count")):
        env["host.cpu_count"] = host.get("cpu_count")
    if _is_number(host.get("memory_total_bytes")):
        env["host.memory_total_bytes"] = host.get("memory_total_bytes")
    cells = _mapping(measured.get("cells"))
    for name in sorted(cells):
        cell = cells.get(name)
        if isinstance(cell, Mapping):
            env.update(_cell_environment(cell))
            break
    return env


def compare_environments(
    left: Mapping[str, Any], right: Mapping[str, Any]
) -> dict[str, Any]:
    differences: list[dict[str, Any]] = []
    compared: list[str] = []
    for key in sorted(set(left) & set(right)):
        if left[key] != right[key]:
            differences.append({"field": key, "left": left[key], "right": right[key]})
        compared.append(key)
    return {
        "drift_detected": bool(differences),
        "differences": differences,
        "compared_fields": compared,
        "left_fields": sorted(left),
        "right_fields": sorted(right),
    }


# --- Counter and timing comparison helpers ----------------------------------


def _relative_boundary_exceeded(base: float, candidate: float) -> bool:
    """True only when candidate is strictly greater than base * 1.10."""
    if base < 0 or candidate < 0:
        return False
    if candidate < base:
        return False
    if base == 0:
        return candidate > 0
    return Decimal(str(candidate)) > Decimal(str(base)) * (
        Decimal("1") + Decimal(str(REGRESSION_MAX_SLOWDOWN_FRACTION))
    )


def _cpu_percent_floor_exceeded(base: float, candidate: float) -> bool:
    """True only when the absolute increase exceeds the CPU-percent floor."""
    if base < 0 or candidate < 0:
        return False
    return Decimal(str(candidate)) - Decimal(str(base)) > Decimal(
        str(CPU_PERCENT_ABSOLUTE_FLOOR_PERCENT_POINTS)
    )


def _memory_mib_floor_exceeded(base: float, candidate: float) -> bool:
    """True only when the absolute increase exceeds the 32 MiB memory floor."""
    if base < 0 or candidate < 0:
        return False
    return Decimal(str(candidate)) - Decimal(str(base)) > Decimal(
        str(MEMORY_MIB_ABSOLUTE_FLOOR_MIB)
    )


def _exceeds_regression_boundary(
    base: float,
    candidate: float,
    unit: str = "count",
) -> bool:
    """Return True when the candidate exceeds the approved regression boundary.

    Every counter uses the relative boundary of a strict slowdown above
    +10 %. CPU-percent counters (unit ``percent``; PR-lane design calibration,
    2026-12-22) additionally require an absolute increase strictly greater
    than 5.0 percentage points. Memory counters (unit ``MiB``; PR-lane design
    calibration, 2026-12-22) additionally require an absolute increase strictly
    greater than 32 MiB. Decreases and improvements are never flagged.
    """
    if not _relative_boundary_exceeded(base, candidate):
        return False
    if unit == CPU_PERCENT_UNIT:
        return _cpu_percent_floor_exceeded(base, candidate)
    if unit == MEMORY_UNIT:
        return _memory_mib_floor_exceeded(base, candidate)
    return True


def _delta_record(base: float, candidate: float, unit: str) -> dict[str, Any]:
    delta = candidate - base
    relative: float | None
    if base > 0:
        relative = round(delta / base, 6)
    elif candidate == 0:
        relative = 0.0
    else:
        relative = None
    direction = "increase" if delta > 0 else ("decrease" if delta < 0 else "unchanged")
    record: dict[str, Any] = {
        "unit": unit,
        "base": round(base, 4),
        "candidate": round(candidate, 4),
        "delta": round(delta, 4),
        "relative_delta_fraction": relative,
        "direction": direction,
        "regression_boundary_exceeded": _exceeds_regression_boundary(
            base,
            candidate,
            unit,
        ),
    }
    if unit == CPU_PERCENT_UNIT:
        record["boundary_rule"] = (
            "relative > +10% AND absolute increase > "
            f"{CPU_PERCENT_ABSOLUTE_FLOOR_PERCENT_POINTS:.1f} percentage points"
        )
        record["relative_boundary_exceeded"] = _relative_boundary_exceeded(
            base,
            candidate,
        )
        record["absolute_floor_percentage_points"] = (
            CPU_PERCENT_ABSOLUTE_FLOOR_PERCENT_POINTS
        )
        record["absolute_floor_exceeded"] = _cpu_percent_floor_exceeded(
            base,
            candidate,
        )
    elif unit == MEMORY_UNIT:
        record["boundary_rule"] = (
            "relative > +10% AND absolute increase > "
            f"{MEMORY_MIB_ABSOLUTE_FLOOR_MIB:.1f} MiB"
        )
        record["relative_boundary_exceeded"] = _relative_boundary_exceeded(
            base,
            candidate,
        )
        record["absolute_floor_mib"] = MEMORY_MIB_ABSOLUTE_FLOOR_MIB
        record["absolute_floor_exceeded"] = _memory_mib_floor_exceeded(
            base,
            candidate,
        )
    return record


def _compare_counters(
    base_cell: Mapping[str, Any],
    candidate_cell: Mapping[str, Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    base_counters = _counter_values(base_cell)
    candidate_counters = _counter_values(candidate_cell)
    deltas: list[dict[str, Any]] = []
    missing: list[dict[str, Any]] = []
    for metric in sorted(set(base_counters) | set(candidate_counters)):
        base_entry = base_counters.get(metric)
        candidate_entry = candidate_counters.get(metric)
        required = bool(
            (base_entry and base_entry.required)
            or (candidate_entry and candidate_entry.required)
        )
        if (
            base_entry is None
            or candidate_entry is None
            or base_entry.value is None
            or candidate_entry.value is None
        ):
            reason_base = (
                base_entry.unavailable_reason if base_entry is not None else "missing"
            )
            reason_candidate = (
                candidate_entry.unavailable_reason
                if candidate_entry is not None
                else "missing"
            )
            missing.append({
                "metric": metric,
                "required": required,
                "base_reason": reason_base,
                "candidate_reason": reason_candidate,
            })
            continue
        delta = _delta_record(base_entry.value, candidate_entry.value, base_entry.unit)
        deltas.append({"metric": metric, "required": required, **delta})
    return deltas, missing


def _shape_regression(entry: Mapping[str, Any]) -> bool:
    """Return True when the shape's MEDIAN delta exceeds the +10 % boundary.

    The shape regression verdict is median-gated (Product Owner PR-lane
    calibration, 2026-12-22): ``p95_delta``/``p95_valid``/``p95_regression``
    stay reported as supporting evidence but no longer gate the verdict, and
    the absolute ``dia_200ms_p95`` target verdict stays computed from p95 in
    ``_target_verdict`` and separate from this regression verdict.
    """
    return entry.get("median_regression") is True


def _compare_shapes(
    cell: str,
    base_cell: Mapping[str, Any],
    candidate_cell: Mapping[str, Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    base_shapes = _shapes_from_cell(base_cell)
    candidate_shapes = _shapes_from_cell(candidate_cell)
    names = list(REQUIRED_SHAPES) + sorted(
        name
        for name in (set(base_shapes) | set(candidate_shapes))
        if name not in REQUIRED_SHAPES
    )
    deltas: list[dict[str, Any]] = []
    missing: list[dict[str, Any]] = []
    for name in names:
        if name not in base_shapes or name not in candidate_shapes:
            missing.append({
                "metric": f"shape.{name}",
                "required": True,
                "base_reason": "shape_missing" if name not in base_shapes else None,
                "candidate_reason": (
                    "shape_missing" if name not in candidate_shapes else None
                ),
            })
            continue
        base_timing = _shape_timing(name, base_shapes[name])
        candidate_timing = _shape_timing(name, candidate_shapes[name])
        single_observation = (
            cell in SINGLE_OBSERVATION_CELLS
            and base_timing.n == 1
            and candidate_timing.n == 1
        )
        entry: dict[str, Any] = {
            "shape": name,
            "base": base_timing.confidence(),
            "candidate": candidate_timing.confidence(),
        }
        if single_observation:
            entry.update({
                "p95_valid": False,
                "p95_unavailable_reason": "single_observation_not_applicable",
                "p95_regression": False,
                "comparison_basis": "single_observation_median",
            })
            if base_timing.median_ms is None or candidate_timing.median_ms is None:
                entry["median_unavailable"] = "median_missing"
                missing.append({
                    "metric": f"shape.{name}.median_ms",
                    "required": True,
                    "base_reason": (
                        None if base_timing.median_ms is not None else "median_missing"
                    ),
                    "candidate_reason": (
                        None
                        if candidate_timing.median_ms is not None
                        else "median_missing"
                    ),
                })
            else:
                delta = _delta_record(
                    base_timing.median_ms, candidate_timing.median_ms, "ms"
                )
                entry["median_delta"] = delta
                entry["median_regression"] = bool(delta["regression_boundary_exceeded"])
                if (
                    base_timing.p95_ms is not None
                    and candidate_timing.p95_ms is not None
                ):
                    entry["p95_delta"] = _delta_record(
                        base_timing.p95_ms, candidate_timing.p95_ms, "ms"
                    )
            deltas.append(entry)
            continue
        entry["p95_valid"] = base_timing.p95_valid and candidate_timing.p95_valid
        if not entry["p95_valid"]:
            reasons = [
                reason
                for reason in (
                    base_timing.p95_unavailable_reason,
                    candidate_timing.p95_unavailable_reason,
                )
                if reason is not None
            ]
            entry["p95_unavailable_reason"] = (
                "insufficient_samples"
                if "insufficient_samples" in reasons
                else reasons[0]
            )
            entry["p95_regression"] = False
            deltas.append(entry)
            missing.append({
                "metric": f"shape.{name}.p95_ms",
                "required": True,
                "base_reason": base_timing.p95_unavailable_reason,
                "candidate_reason": candidate_timing.p95_unavailable_reason,
            })
            continue
        assert base_timing.p95_ms is not None and candidate_timing.p95_ms is not None
        delta = _delta_record(base_timing.p95_ms, candidate_timing.p95_ms, "ms")
        entry["p95_delta"] = delta
        entry["p95_regression"] = bool(delta["regression_boundary_exceeded"])
        if base_timing.median_ms is None or candidate_timing.median_ms is None:
            entry["median_unavailable"] = "median_missing"
            entry["median_regression"] = False
            missing.append({
                "metric": f"shape.{name}.median_ms",
                "required": True,
                "base_reason": (
                    None if base_timing.median_ms is not None else "median_missing"
                ),
                "candidate_reason": (
                    None if candidate_timing.median_ms is not None else "median_missing"
                ),
            })
        else:
            median_delta = _delta_record(
                base_timing.median_ms, candidate_timing.median_ms, "ms"
            )
            entry["median_delta"] = median_delta
            entry["median_regression"] = bool(
                median_delta["regression_boundary_exceeded"]
            )
        deltas.append(entry)
    return deltas, missing


def _compare_publication(
    base_cell: Mapping[str, Any],
    candidate_cell: Mapping[str, Any],
    *,
    comparison_permitted: bool,
    advisory: bool = False,
) -> list[dict[str, Any]]:
    """Compare normalized publication stages and tie the boundary flag to noise.

    On a noise-stable comparison of the ``first_stage_approved`` envelope a
    stage slowdown greater than +10 % counts in the cell verdict; when the
    comparison is rejected or otherwise not permitted the same delta is
    ``reported_only`` and never drives a verdict. On the ``pr_bounded``
    envelope single-observation publication-stage deltas stay recorded
    unchanged but are advisory/non-gating (PERF-R20, Tech Lead design
    decision under the Product Owner regression-detection requirement).
    """
    base_pub = _publication_timings(base_cell)
    candidate_pub = _publication_timings(candidate_cell)
    advisory_active = advisory and comparison_permitted
    deltas: list[dict[str, Any]] = []
    for key in sorted(set(base_pub) | set(candidate_pub)):
        if key in base_pub and key in candidate_pub:
            delta = _delta_record(base_pub[key], candidate_pub[key], "ms")
            observed_exceeded = bool(delta["regression_boundary_exceeded"])
            if not comparison_permitted or advisory_active:
                delta["regression_boundary_exceeded"] = False
            deltas.append({
                "stage": key,
                "samples": 1,
                "confidence": "single_observation",
                **delta,
                "comparison_permitted": comparison_permitted,
                "reported_only": not comparison_permitted,
                "observed_boundary_exceeded": observed_exceeded,
                "advisory": advisory_active,
                "advisory_status": (
                    PUBLICATION_STAGE_ADVISORY_STATUS if advisory_active else None
                ),
                "advisory_source": (
                    PUBLICATION_STAGE_ADVISORY_SOURCE if advisory_active else None
                ),
                "gating": comparison_permitted and not advisory_active,
            })
        else:
            deltas.append({
                "stage": key,
                "samples": 1,
                "confidence": "single_observation",
                "base": base_pub.get(key),
                "candidate": candidate_pub.get(key),
                "unavailable": "stage_missing_on_one_arm",
                "regression_boundary_exceeded": False,
                "comparison_permitted": comparison_permitted,
                "reported_only": True,
                "advisory": False,
                "advisory_status": None,
                "advisory_source": None,
                "gating": False,
            })
    return deltas


# --- Routing -----------------------------------------------------------------


@dataclass(frozen=True)
class NonImpactEntry:
    rule_id: str
    match: str
    values: tuple[str, ...]
    owner: str
    rationale: str
    reentry: str

    def matches(self, path: str) -> bool:
        if self.match == "prefix":
            return any(path.startswith(value) for value in self.values)
        if self.match == "root_suffix":
            return "/" not in path and any(
                path.endswith(value) for value in self.values
            )
        return False


ROUTING_MAP_REVISION = "mkobi-impact-routing-map/v1"

# Reviewed proven non-impact allowlist. Every entry is a reviewed mapping
# change, never an agent-local bypass; mixed path sets containing any
# performance-relevant or unknown path are never skipped.
NON_IMPACT_ALLOWLIST: tuple[NonImpactEntry, ...] = (
    NonImpactEntry(
        rule_id="docs-only",
        match="prefix",
        values=("docs/",),
        owner="tech-lead",
        rationale="documentation files are not loaded by runtime services",
        reentry="review if a runtime path is added under docs/",
    ),
    NonImpactEntry(
        rule_id="planning-metadata",
        match="prefix",
        values=(
            ".ai/tasks/",
            ".ai/plans/",
            ".ai/research/",
            ".ai/tmp/",
            ".ai/roadmap.yaml",
            ".ai/objectives.yaml",
        ),
        owner="tech-lead",
        rationale="planning and evidence metadata is not loaded by runtime services",
        reentry="review if planning metadata becomes a runtime input",
    ),
    NonImpactEntry(
        rule_id="root-markdown",
        match="root_suffix",
        values=(".md",),
        owner="tech-lead",
        rationale="root markdown documentation is not loaded by runtime services",
        reentry="review if a root markdown file becomes a runtime input",
    ),
)

# Affected scenario classes for performance-relevant paths. Unknown/shared/
# cross-cutting/empty/unresolvable scope always escalates to all bounded
# relevant scenarios of the selected envelope.
_PERFORMANCE_CLASSES: tuple[tuple[str, tuple[str, ...], tuple[str, ...]], ...] = (
    (
        "query-read-path",
        (
            "src/mkobi/services/",
            "src/mkobi/db/repositories/",
            "src/mkobi/dashboard_packages/",
            "src/mkobi/models/",
            "src/mkobi/api/routes/dashboard_queries.py",
        ),
        ("baseline_1x", "read_3x"),
    ),
    (
        "ingestion-publication-path",
        (
            "src/mkobi/services/ingestion_batch_service.py",
            "src/mkobi/services/file_processing.py",
            "src/mkobi/workers/",
            "src/mkobi/db/repositories/ingestion_batch_repo.py",
        ),
        ("baseline_1x", "read_3x", "fresh", "append", "concurrent_load"),
    ),
    (
        "sql-migration",
        ("alembic/",),
        ("baseline_1x", "read_3x", "fresh", "append", "concurrent_load"),
    ),
    (
        "dependencies-config-limits",
        (
            "pyproject.toml",
            "uv.lock",
            "frontend/package.json",
            "frontend/package-lock.json",
            "src/mkobi/config.py",
            "docker/",
        ),
        ("baseline_1x", "read_3x", "fresh", "append", "concurrent_load"),
    ),
    (
        "frontend-runtime",
        ("frontend/src/",),
        ("baseline_1x", "read_3x"),
    ),
    (
        "assurance-tooling",
        (
            ".ai/tools/qualification_runner.py",
            ".ai/tools/performance_regression.py",
            ".ai/tools/load_profile.py",
            ".ai/tools/docker_resource_lifecycle.ps1",
            "tests/dashboard_packages/fixtures/",
            "tests/dashboard_packages/qualification_first_stage_",
            "tests/test_qualification_runner.py",
            "tests/test_performance_regression.py",
            "Makefile.ps1",
            ".github/workflows/",
        ),
        ("baseline_1x", "read_3x", "fresh", "append", "concurrent_load"),
    ),
    (
        "backend-runtime",
        ("src/mkobi/",),
        ("baseline_1x", "read_3x", "fresh", "append", "concurrent_load"),
    ),
)


@dataclass(frozen=True)
class RoutingReason:
    path: str | None
    path_class: str
    rule_id: str | None
    detail: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "class": self.path_class,
            "rule_id": self.rule_id,
            "detail": self.detail,
        }


@dataclass(frozen=True)
class RoutingResult:
    decision: RouteDecision
    rule_id: str | None
    reason_code: str
    reason: str
    base_sha: str | None
    candidate_sha: str | None
    envelope: str
    changed_paths: tuple[str, ...]
    scenarios: tuple[str, ...]
    reasons: tuple[RoutingReason, ...]
    review_map_revision: str = ROUTING_MAP_REVISION

    @property
    def gate_passed(self) -> bool:
        return self.decision is not RouteDecision.INVALID_ROUTING

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": ROUTING_SCHEMA_VERSION,
            "decision": self.decision.value,
            "rule_id": self.rule_id,
            "reason_code": self.reason_code,
            "reason": self.reason,
            "base_sha": self.base_sha,
            "candidate_sha": self.candidate_sha,
            "envelope": self.envelope,
            "changed_paths": list(self.changed_paths),
            "scenarios": list(self.scenarios),
            "deterministic_checks": "required",
            "test_shadow": "advisory_unchanged",
            "review_map_revision": self.review_map_revision,
            "reasons": [item.to_dict() for item in self.reasons],
            "gate_passed": self.gate_passed,
        }


def _invalid_routing(
    *,
    reason_code: str,
    reason: str,
    base_sha: Any = None,
    candidate_sha: Any = None,
    envelope: str,
    changed_paths: Sequence[Any] = (),
) -> RoutingResult:
    return RoutingResult(
        decision=RouteDecision.INVALID_ROUTING,
        rule_id=None,
        reason_code=reason_code,
        reason=reason,
        base_sha=base_sha if isinstance(base_sha, str) else None,
        candidate_sha=candidate_sha if isinstance(candidate_sha, str) else None,
        envelope=envelope,
        changed_paths=tuple(path for path in changed_paths if isinstance(path, str)),
        scenarios=(),
        reasons=(RoutingReason(None, "invalid_routing", None, reason),),
    )


def _path_is_resolvable(path: Any) -> bool:
    if not isinstance(path, str) or not path or len(path) > 1024:
        return False
    if "\x00" in path or "\\" in path or ":" in path or path.startswith("/"):
        return False
    return all(segment not in ("", ".", "..") for segment in path.split("/"))


def _allowed_scenarios(envelope: Envelope) -> tuple[str, ...]:
    return envelope.cells


def route_impact(
    *,
    base_sha: Any,
    candidate_sha: Any,
    changed_paths: Any,
    envelope: Envelope = BOUNDED_PR_ENVELOPE,
) -> RoutingResult:
    """Conservative pure impact selector for the runtime comparison lane."""
    envelope_name = envelope.name
    for label, value in (("base_sha", base_sha), ("candidate_sha", candidate_sha)):
        if not isinstance(value, str) or not _REVISION_RE.fullmatch(value):
            return _invalid_routing(
                reason_code="invalid_revision_identity",
                reason=f"{label} must be a validated 40-hex revision SHA",
                base_sha=base_sha,
                candidate_sha=candidate_sha,
                envelope=envelope_name,
                changed_paths=changed_paths
                if isinstance(changed_paths, (list, tuple))
                else (),
            )
    assert isinstance(base_sha, str) and isinstance(candidate_sha, str)
    bounded = _allowed_scenarios(envelope)
    if changed_paths is None:
        return RoutingResult(
            decision=RouteDecision.RUNTIME_REQUIRED,
            rule_id=None,
            reason_code="missing_scope_escalated",
            reason=(
                "changed-path scope is missing; conservative routing escalates "
                "to all bounded relevant scenarios"
            ),
            base_sha=base_sha,
            candidate_sha=candidate_sha,
            envelope=envelope_name,
            changed_paths=(),
            scenarios=bounded,
            reasons=(
                RoutingReason(
                    None,
                    "unknown",
                    None,
                    "missing scope is not a skip; all bounded relevant scenarios run",
                ),
            ),
        )
    if not isinstance(changed_paths, (list, tuple)):
        return _invalid_routing(
            reason_code="invalid_changed_paths_shape",
            reason="changed_paths must be a sequence of repository-relative paths",
            base_sha=base_sha,
            candidate_sha=candidate_sha,
            envelope=envelope_name,
        )
    paths = list(changed_paths)
    if not paths:
        return RoutingResult(
            decision=RouteDecision.RUNTIME_REQUIRED,
            rule_id=None,
            reason_code="empty_scope_escalated",
            reason=(
                "changed-path scope is empty; conservative routing escalates to "
                "all bounded relevant scenarios"
            ),
            base_sha=base_sha,
            candidate_sha=candidate_sha,
            envelope=envelope_name,
            changed_paths=(),
            scenarios=bounded,
            reasons=(
                RoutingReason(
                    None,
                    "empty",
                    None,
                    "empty scope is not a skip; all bounded relevant scenarios run",
                ),
            ),
        )
    reasons: list[RoutingReason] = []
    all_non_impact = True
    rule_ids: list[str] = []
    selected_groups: set[str] = set()
    escalations: list[str] = []
    for raw_path in paths:
        if not _path_is_resolvable(raw_path):
            all_non_impact = False
            escalations.append("unresolvable_path")
            reasons.append(
                RoutingReason(
                    raw_path if isinstance(raw_path, str) else None,
                    "unknown",
                    None,
                    "unresolvable path escalates to all bounded relevant scenarios",
                )
            )
            continue
        assert isinstance(raw_path, str)
        allow_entry = next(
            (entry for entry in NON_IMPACT_ALLOWLIST if entry.matches(raw_path)),
            None,
        )
        if allow_entry is not None:
            rule_ids.append(allow_entry.rule_id)
            reasons.append(
                RoutingReason(
                    raw_path,
                    "non-impact",
                    allow_entry.rule_id,
                    f"{allow_entry.rationale}; owner {allow_entry.owner}; re-entry {allow_entry.reentry}",
                )
            )
            continue
        all_non_impact = False
        matches: list[tuple[str, tuple[str, ...]]] = []
        for class_name, prefixes, scenarios in _PERFORMANCE_CLASSES:
            if any(
                raw_path == prefix or raw_path.startswith(prefix) for prefix in prefixes
            ):
                matches.append((class_name, scenarios))
        if matches:
            for class_name, scenarios in matches:
                for scenario in scenarios:
                    if scenario in bounded:
                        selected_groups.add(scenario)
                reasons.append(
                    RoutingReason(
                        raw_path,
                        class_name,
                        None,
                        "performance-relevant path requires the bounded runtime comparison",
                    )
                )
        else:
            escalations.append("unmapped_or_cross_cutting")
            reasons.append(
                RoutingReason(
                    raw_path,
                    "cross-cutting",
                    None,
                    "shared/cross-cutting/unknown path escalates to all bounded relevant scenarios",
                )
            )
    if all_non_impact:
        unique_rules = tuple(dict.fromkeys(rule_ids))
        return RoutingResult(
            decision=RouteDecision.RUNTIME_SKIP_NON_IMPACT,
            rule_id=unique_rules[0]
            if len(unique_rules) == 1
            else ",".join(unique_rules),
            reason_code="reviewed_non_impact_allowlist",
            reason=(
                "every changed path matches the reviewed non-impact allowlist; "
                "runtime comparison skipped with a recorded reason; deterministic "
                "guards still run on every PR"
            ),
            base_sha=base_sha,
            candidate_sha=candidate_sha,
            envelope=envelope_name,
            changed_paths=tuple(path for path in paths if isinstance(path, str)),
            scenarios=(),
            reasons=tuple(reasons),
        )
    if escalations:
        scenarios = bounded
        reason_code = escalations[0]
        reason = (
            "shared/cross-cutting/unknown/unresolvable scope defaults to all "
            "bounded relevant scenarios"
        )
    else:
        scenarios = (
            tuple(scenario for scenario in bounded if scenario in selected_groups)
            or bounded
        )
        reason_code = "performance_relevant_change"
        reason = "performance-relevant change requires the bounded runtime comparison"
    return RoutingResult(
        decision=RouteDecision.RUNTIME_REQUIRED,
        rule_id=None,
        reason_code=reason_code,
        reason=reason,
        base_sha=base_sha,
        candidate_sha=candidate_sha,
        envelope=envelope_name,
        changed_paths=tuple(path for path in paths if isinstance(path, str)),
        scenarios=scenarios,
        reasons=tuple(reasons),
    )


def validate_routing_document(
    document: Mapping[str, Any] | None,
    *,
    envelope: Envelope = BOUNDED_PR_ENVELOPE,
) -> RoutingResult:
    """Validate a serialized routing decision (fail-closed invalid_routing)."""
    if not isinstance(document, Mapping):
        return _invalid_routing(
            reason_code="invalid_routing_document",
            reason="routing decision document is missing or not an object",
            envelope=envelope.name,
        )
    if document.get("schema_version") != ROUTING_SCHEMA_VERSION:
        return _invalid_routing(
            reason_code="invalid_routing_document",
            reason="routing decision schema_version is not supported",
            envelope=envelope.name,
        )
    decision_raw = document.get("decision")
    try:
        decision = RouteDecision(str(decision_raw))
    except ValueError:
        return _invalid_routing(
            reason_code="invalid_routing_document",
            reason="routing decision vocabulary is invalid",
            envelope=envelope.name,
        )
    scenarios_raw = document.get("scenarios")
    if not isinstance(scenarios_raw, list) or any(
        not isinstance(item, str) or item not in APPROVED_SCENARIOS
        for item in scenarios_raw
    ):
        return _invalid_routing(
            reason_code="invalid_routing_document",
            reason="routing scenarios must be approved first-stage cell names",
            envelope=envelope.name,
        )
    reason_code = document.get("reason_code")
    reason = document.get("reason")
    if not isinstance(reason_code, str) or not reason_code:
        return _invalid_routing(
            reason_code="invalid_routing_document",
            reason="routing reason_code is required",
            envelope=envelope.name,
        )
    if not isinstance(reason, str) or not reason:
        return _invalid_routing(
            reason_code="invalid_routing_document",
            reason="routing reason is required",
            envelope=envelope.name,
        )
    allowed = set(_allowed_scenarios(envelope))
    if decision is RouteDecision.RUNTIME_REQUIRED:
        if not scenarios_raw:
            return _invalid_routing(
                reason_code="invalid_routing_document",
                reason="runtime_required must select a non-empty bounded scenario set",
                envelope=envelope.name,
            )
        if not set(scenarios_raw) <= allowed:
            return _invalid_routing(
                reason_code="invalid_routing_document",
                reason="routing scenarios exceed the selected envelope",
                envelope=envelope.name,
            )
        if reason_code in _ESCALATION_REASON_CODES and set(scenarios_raw) != allowed:
            return _invalid_routing(
                reason_code="invalid_routing_document",
                reason=(
                    "escalated routing must select every bounded envelope scenario"
                ),
                envelope=envelope.name,
            )
    if decision is RouteDecision.RUNTIME_SKIP_NON_IMPACT and scenarios_raw:
        return _invalid_routing(
            reason_code="invalid_routing_document",
            reason="a non-impact skip must not select runtime scenarios",
            envelope=envelope.name,
        )
    base_sha = document.get("base_sha")
    candidate_sha = document.get("candidate_sha")
    if any(
        not isinstance(item, str) or not _REVISION_RE.fullmatch(item)
        for item in (base_sha, candidate_sha)
    ):
        return _invalid_routing(
            reason_code="invalid_routing_document",
            reason="routing revision identities must be 40-hex SHAs",
            envelope=envelope.name,
        )
    changed_raw = document.get("changed_paths")
    if not isinstance(changed_raw, list) or any(
        not isinstance(item, str) for item in changed_raw
    ):
        return _invalid_routing(
            reason_code="invalid_routing_document",
            reason="routing changed_paths must be a list of strings",
            envelope=envelope.name,
        )
    rule_id = document.get("rule_id")
    if rule_id is not None and not isinstance(rule_id, str):
        return _invalid_routing(
            reason_code="invalid_routing_document",
            reason="routing rule_id must be a string or null",
            envelope=envelope.name,
        )
    reasons_raw = document.get("reasons", [])
    reasons: list[RoutingReason] = []
    if not isinstance(reasons_raw, list):
        return _invalid_routing(
            reason_code="invalid_routing_document",
            reason="routing reasons must be a list",
            envelope=envelope.name,
        )
    for entry in reasons_raw:
        if not isinstance(entry, Mapping):
            return _invalid_routing(
                reason_code="invalid_routing_document",
                reason="routing reason entries must be objects",
                envelope=envelope.name,
            )
        reasons.append(
            RoutingReason(
                entry.get("path") if isinstance(entry.get("path"), str) else None,
                str(entry.get("class") or ""),
                entry.get("rule_id") if isinstance(entry.get("rule_id"), str) else None,
                str(entry.get("detail") or ""),
            )
        )
    return RoutingResult(
        decision=decision,
        rule_id=rule_id,
        reason_code=reason_code,
        reason=reason,
        base_sha=base_sha,
        candidate_sha=candidate_sha,
        envelope=envelope.name,
        changed_paths=tuple(changed_raw),
        scenarios=tuple(scenarios_raw),
        reasons=tuple(reasons),
    )


# --- Verdicts and target status ---------------------------------------------


def _target_read_entry(
    cell_name: str,
    cell_doc: Mapping[str, Any] | None,
    *,
    reference_valid: bool,
) -> dict[str, Any]:
    """Return one selected read cell's absolute target outcome and eligibility."""
    in_scope = cell_name in DIA_OPTIONS_READ_CELLS
    entry: dict[str, Any] = {
        "cell": cell_name,
        "shape": "options_only",
        "scope": "read_cell_options_only" if in_scope else "outside_read_scope",
        "status": (
            TargetStatus.UNMEASURED.value
            if in_scope
            else TargetStatus.NOT_APPLICABLE.value
        ),
        "target_ms": DIA_OPTIONS_TARGET_MS,
        "observed_p95_ms": None,
        "recorded_p95_ms": None,
        "p95_valid": False,
        "p95_method": None,
        "p95_unavailable_reason": None if in_scope else "not_a_read_cell",
        "n": None,
        "warmups": None,
        "bounded_fixture_only": True,
    }
    if not in_scope:
        return entry
    if not reference_valid:
        entry["p95_unavailable_reason"] = "reference_invalid"
        return entry
    if cell_doc is None:
        entry["p95_unavailable_reason"] = "cell_missing"
        return entry
    if cell_doc.get("status") == "not_selected":
        entry["p95_unavailable_reason"] = "cell_not_selected"
        return entry
    options = _shapes_from_cell(cell_doc).get("options_only")
    if not isinstance(options, Mapping):
        entry["p95_unavailable_reason"] = "options_only_missing"
        return entry
    timing = _shape_timing("options_only", options)
    entry["recorded_p95_ms"] = timing.p95_ms
    entry["p95_valid"] = timing.p95_valid
    entry["p95_method"] = timing.p95_method
    entry["p95_unavailable_reason"] = timing.p95_unavailable_reason
    entry["n"] = timing.n
    entry["warmups"] = timing.warmups
    if not timing.p95_valid or timing.p95_ms is None:
        return entry
    entry["observed_p95_ms"] = timing.p95_ms
    entry["status"] = (
        TargetStatus.MET.value
        if timing.p95_ms <= DIA_OPTIONS_TARGET_MS
        else TargetStatus.MISS.value
    )
    return entry


def _target_verdict(
    reference: ProtectedReference,
    candidate_run: RunSnapshot | None,
    selected_cells: Sequence[str],
    *,
    reference_valid: bool,
) -> dict[str, Any]:
    """Emit each selected read's absolute target outcome independently.

    Every selected read cell keeps its own observation, sample eligibility and
    outcome under ``per_read``. The overall ``status`` is the worst read
    outcome (any eligible miss -> miss; met only when every selected read is
    measured and within target; otherwise unmeasured). The absolute target
    verdict stays independent of the regression verdict and capacity claims.
    """
    provenance = reference.target_provenance
    dia_ref = _mapping(provenance.get("dia_200ms_p95"))
    selected = list(dict.fromkeys(selected_cells))
    per_read: dict[str, dict[str, Any]] = {}
    for cell_name in selected:
        cell_doc: Mapping[str, Any] | None = None
        if candidate_run is not None:
            raw_cell = candidate_run.cells.get(cell_name)
            if isinstance(raw_cell, Mapping):
                cell_doc = raw_cell
        per_read[cell_name] = _target_read_entry(
            cell_name, cell_doc, reference_valid=reference_valid
        )
    read_cells = [name for name in selected if name in DIA_OPTIONS_READ_CELLS]
    measured_cells = [
        name
        for name in read_cells
        if per_read[name]["status"] in (TargetStatus.MET.value, TargetStatus.MISS.value)
    ]
    missed_cells = [
        name
        for name in read_cells
        if per_read[name]["status"] == TargetStatus.MISS.value
    ]
    unavailable_cells = [
        name
        for name in read_cells
        if per_read[name]["status"] == TargetStatus.UNMEASURED.value
    ]
    observed: float | None = None
    source_cell: str | None = None
    for name in measured_cells:
        value = per_read[name]["observed_p95_ms"]
        if _is_number(value) and (observed is None or float(value) > observed):
            observed = float(value)
            source_cell = name
    if missed_cells:
        dia_status = TargetStatus.MISS.value
    elif read_cells and not unavailable_cells and measured_cells:
        dia_status = TargetStatus.MET.value
    else:
        dia_status = TargetStatus.UNMEASURED.value
    if not reference_valid:
        detail = "reference identity is invalid; target status is not asserted"
    elif not read_cells:
        detail = (
            "no selected read cells are in the options-only target scope; "
            "non-read cells report not_applicable"
        )
    elif dia_status == TargetStatus.MISS.value:
        detail = (
            "at least one selected read cell exceeded the "
            f"{DIA_OPTIONS_TARGET_MS:g} ms options-only p95 target "
            f"({', '.join(missed_cells)}); bounded first-stage fixture only; "
            "not comparable to the 269,892-row documented shape and never a "
            "capacity claim"
        )
        if unavailable_cells:
            detail += (
                f"; unavailable read cells remain unmeasured: "
                f"{', '.join(unavailable_cells)}"
            )
    elif dia_status == TargetStatus.UNMEASURED.value:
        detail = (
            "one or more selected read cells have no eligible 30-sample "
            "options-only p95 observation "
            f"({', '.join(unavailable_cells) or 'read cells missing'}); "
            "missing or insufficient observations remain explicit unmeasured "
            "and are never reported as met; bounded first-stage fixture only; "
            "not comparable to the 269,892-row documented shape and never a "
            "capacity claim"
        )
    else:
        detail = (
            "all selected read cells met the "
            f"{DIA_OPTIONS_TARGET_MS:g} ms options-only p95 target on the "
            "bounded first-stage fixture only; not comparable to the "
            "269,892-row documented shape and never a capacity claim"
        )
    obj_c1 = _mapping(provenance.get("obj_011_c1_10x_30s"))
    obj_c2 = _mapping(provenance.get("obj_011_c2_refusal"))
    task_362 = provenance.get("task_362")
    return {
        "dia_200ms_p95": {
            "status": dia_status,
            "target_ms": DIA_OPTIONS_TARGET_MS,
            "observed_p95_ms": observed,
            "source_cell": source_cell,
            "scope": "selected_read_cells_options_only",
            "per_read": per_read,
            "measured_cells": measured_cells,
            "missed_cells": missed_cells,
            "unavailable_cells": unavailable_cells,
            "bounded_fixture_only": True,
            "baseline_recorded_status": dia_ref.get("status"),
            "baseline_observed_p95_ms": dia_ref.get("observed_p95_ms"),
            "provenance": "519/507/504",
            "note": detail,
        },
        "obj_011_c1_10x_30s": {
            "status": str(obj_c1.get("status") or TargetStatus.UNMEASURED.value),
            "requirement": str(
                obj_c1.get("requirement") or "10x full-dashboard read within 30 s"
            ),
            "reason": str(
                obj_c1.get("reason")
                or "no 10x workload or cardinality growth is authorized in the first stage"
            ),
        },
        "obj_011_c2_refusal": {
            "status": str(obj_c2.get("status") or TargetStatus.UNMEASURED.value),
            "reason": str(
                obj_c2.get("reason")
                or "fixture below unchanged production output limits; caps not relaxed"
            ),
        },
        "task_362": str(task_362 or TargetStatus.BLOCKED.value),
        "affects_gate": False,
        "note": (
            "absolute target verdicts are independent of the regression verdict; "
            "a known baseline target miss stays a miss and is never converted to a "
            "regression pass or a reason for an initial speedup"
        ),
    }


# --- Comparison -------------------------------------------------------------


@dataclass
class _CellOutcome:
    cell: str
    verdict: CellVerdict
    reason_codes: list[str]
    failures: list[dict[str, Any]]
    noise: dict[str, Any]
    correctness: dict[str, Any]
    shapes: list[dict[str, Any]]
    counters: list[dict[str, Any]]
    publication: list[dict[str, Any]]
    missing: list[dict[str, Any]]
    deltas: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "cell": self.cell,
            "verdict": self.verdict.value,
            "reason_codes": list(dict.fromkeys(self.reason_codes)),
            "failures": self.failures,
            "noise": self.noise,
            "correctness": self.correctness,
            "shapes": self.shapes,
            "counters": self.counters,
            "publication": self.publication,
            "missing_measurements": self.missing,
        }


def _evaluate_side_correctness(
    label: str, cell_doc: Mapping[str, Any] | None
) -> tuple[bool, list[dict[str, Any]], list[str]]:
    failures: list[dict[str, Any]] = []
    reasons: list[str] = []
    if cell_doc is None:
        failures.append({"code": f"{label}_cell_missing", "label": label})
        reasons.append("missing_required_measurement")
        return False, failures, reasons
    correctness = _cell_correctness(cell_doc)
    if correctness is None:
        failures.append({"code": f"{label}_correctness_missing", "label": label})
        reasons.append("missing_required_measurement")
    elif correctness is not True:
        failures.append({"code": f"{label}_correctness_failed", "label": label})
        reasons.append("correctness_failed")
    cleanup = _cell_cleanup_passed(cell_doc)
    if cleanup is not True:
        failures.append({"code": f"{label}_cleanup_failed", "label": label})
        reasons.append("cleanup_failed")
    status = cell_doc.get("status")
    if isinstance(status, str) and status in ("failed", "blocked"):
        failures.append({
            "code": f"{label}_cell_status_{status}",
            "label": label,
            "status": status,
        })
        reasons.append("cell_status_failed")
    return not failures, failures, reasons


def _check_resource_bound(
    cell_doc: Mapping[str, Any], envelope: Envelope
) -> list[dict[str, Any]]:
    failures: list[dict[str, Any]] = []
    metrics = _mapping(cell_doc.get("metrics"))
    storage = metrics.get("storage")
    if not isinstance(storage, Mapping):
        storage = cell_doc.get("storage")
    storage = _mapping(storage)
    peak = storage.get("peak_owned_scratch_bytes")
    if _is_number(peak) and float(peak) > float(envelope.max_scratch_bytes):
        failures.append({
            "code": "resource_bound_exceeded",
            "metric": "storage.peak_owned_scratch_bytes",
            "observed": float(peak),
            "bound": envelope.max_scratch_bytes,
        })
    return failures


_HARD_FAILURE_CODES: frozenset[str] = frozenset({
    "correctness_failed",
    "cleanup_failed",
    "resource_bound_exceeded",
    "cell_status_failed",
    "invalid_reference",
})


def _missing_reasons(missing: Sequence[Mapping[str, Any]]) -> list[str]:
    reasons: list[str] = []
    required_missing = [item for item in missing if item.get("required")]
    if not required_missing:
        return reasons
    insufficient = [
        item
        for item in required_missing
        if "insufficient_samples"
        in (item.get("base_reason"), item.get("candidate_reason"))
    ]
    if len(insufficient) == len(required_missing):
        reasons.append("insufficient_samples")
    else:
        reasons.append("missing_required_measurement")
        if insufficient:
            reasons.append("insufficient_samples")
    return reasons


def _publication_stage_advisory(envelope: Envelope) -> bool:
    """True only on the bounded PR envelope where n=1 publication stages are advisory.

    The advisory state is a pure function of the declared envelope: there is
    no toggle, flag, argument, environment variable or enable/disable constant.
    ``first_stage_approved`` keeps publication-stage gating unchanged.
    """
    return envelope.name == BOUNDED_PR_ENVELOPE.name


def _regression_confirmation_allowed(envelope: Envelope) -> bool:
    """True only on the bounded PR envelope for the matched-base confirmation.

    Like the publication advisory, this is a pure function of the declared
    envelope: no flag, argument, environment variable or toggle enables or
    disables counterbalanced confirmation. ``first_stage_approved`` keeps its
    exact prior behaviour.
    """
    return envelope.name == BOUNDED_PR_ENVELOPE.name


def _cell_verdict_from_evidence(
    *,
    reasons: Sequence[str],
    shapes: Sequence[Mapping[str, Any]],
    counters: Sequence[Mapping[str, Any]],
    publication: Sequence[Mapping[str, Any]],
    noise_status: str,
    comparison_permitted: bool,
) -> CellVerdict:
    if any(code in _HARD_FAILURE_CODES for code in reasons):
        return CellVerdict.FAIL
    if "missing_required_measurement" in reasons:
        return CellVerdict.FAIL
    if noise_status != "stable" or not comparison_permitted:
        return CellVerdict.INCONCLUSIVE
    if "environment_drift" in reasons:
        return CellVerdict.INCONCLUSIVE
    if "insufficient_samples" in reasons:
        return CellVerdict.INCONCLUSIVE
    shape_regressions = [entry for entry in shapes if _shape_regression(entry)]
    counter_regressions = [
        entry
        for entry in counters
        if entry.get("required") and entry.get("regression_boundary_exceeded") is True
    ]
    publication_regressions = [
        entry
        for entry in publication
        if entry.get("regression_boundary_exceeded") is True
        and entry.get("gating") is not False
        and entry.get("advisory") is not True
    ]
    if shape_regressions or counter_regressions or publication_regressions:
        return CellVerdict.REGRESSION
    return CellVerdict.PASS


def _regression_failure(
    shapes: Sequence[Mapping[str, Any]],
    counters: Sequence[Mapping[str, Any]],
    publication: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    return {
        "code": "regression_boundary_exceeded",
        "shapes": [entry["shape"] for entry in shapes if _shape_regression(entry)],
        "counters": [
            entry["metric"]
            for entry in counters
            if entry.get("required")
            and entry.get("regression_boundary_exceeded") is True
        ],
        "publication_stages": [
            entry["stage"]
            for entry in publication
            if entry.get("regression_boundary_exceeded") is True
            and entry.get("gating") is not False
            and entry.get("advisory") is not True
        ],
    }


def _compare_cell_core(
    cell: str,
    baseline_doc: Mapping[str, Any],
    candidate_doc: Mapping[str, Any],
    noise: dict[str, Any],
    *,
    comparison_permitted: bool,
    reasons: list[str],
    failures: list[dict[str, Any]],
    publication_advisory: bool = False,
) -> tuple[
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[dict[str, Any]],
    CellVerdict,
]:
    """Shared measurement comparison used by both matched and reference cells."""
    environment = compare_environments(
        _cell_environment(baseline_doc), _cell_environment(candidate_doc)
    )
    noise["environment"] = environment
    if environment["drift_detected"]:
        reasons.append("environment_drift")
    shapes, shape_missing = _compare_shapes(cell, baseline_doc, candidate_doc)
    counters, counter_missing = _compare_counters(baseline_doc, candidate_doc)
    stage_permitted = comparison_permitted and not environment["drift_detected"]
    publication = _compare_publication(
        baseline_doc,
        candidate_doc,
        comparison_permitted=stage_permitted,
        advisory=publication_advisory,
    )
    missing = [*shape_missing, *counter_missing]
    reasons.extend(_missing_reasons(missing))
    verdict = _cell_verdict_from_evidence(
        reasons=reasons,
        shapes=shapes,
        counters=counters,
        publication=publication,
        noise_status=noise["status"],
        comparison_permitted=comparison_permitted,
    )
    if verdict is CellVerdict.REGRESSION:
        reasons.append("regression_boundary_exceeded")
        failures.append(_regression_failure(shapes, counters, publication))
    return shapes, counters, publication, missing, verdict


def _compare_matched_cell(
    cell: str,
    base_doc: Mapping[str, Any] | None,
    candidate_doc: Mapping[str, Any] | None,
    envelope: Envelope,
) -> _CellOutcome:
    if candidate_doc is None or base_doc is None:
        return _CellOutcome(
            cell=cell,
            verdict=CellVerdict.UNAVAILABLE,
            reason_codes=["missing_required_measurement"],
            failures=[
                {
                    "code": (
                        "candidate_cell_missing"
                        if candidate_doc is None
                        else "base_cell_missing"
                    ),
                    "cell": cell,
                }
            ],
            noise={},
            correctness={},
            shapes=[],
            counters=[],
            publication=[],
            missing=[
                {
                    "metric": f"cell.{cell}",
                    "required": True,
                    "base_reason": "cell_missing" if base_doc is None else None,
                    "candidate_reason": "cell_missing"
                    if candidate_doc is None
                    else None,
                }
            ],
        )
    failures: list[dict[str, Any]] = []
    reasons: list[str] = []
    candidate_ok, candidate_failures, candidate_reasons = _evaluate_side_correctness(
        "candidate", candidate_doc
    )
    base_ok, base_failures, base_reasons = _evaluate_side_correctness("base", base_doc)
    failures.extend(candidate_failures)
    failures.extend(base_failures)
    reasons.extend(candidate_reasons)
    reasons.extend(base_reasons)
    failures.extend(_check_resource_bound(candidate_doc, envelope))
    if any(item["code"] == "resource_bound_exceeded" for item in failures):
        reasons.append("resource_bound_exceeded")
    correctness = {
        "base_ok": base_ok,
        "candidate_ok": candidate_ok,
        "base": _cell_correctness(base_doc),
        "candidate": _cell_correctness(candidate_doc),
    }
    base_noise = re_evaluate_noise(base_doc, envelope=envelope)
    candidate_noise = re_evaluate_noise(candidate_doc, envelope=envelope)
    noise_rule = _noise_rule(
        envelope=envelope,
        max_drift_fraction=envelope.noise_max_drift_fraction,
    )
    noise: dict[str, Any] = {
        "base": base_noise,
        "candidate": candidate_noise,
        "rule": noise_rule,
        "status": "unavailable",
        "comparison_permitted": False,
    }
    statuses = {candidate_noise["status"], base_noise["status"]}
    if "rejected" in statuses:
        noise["status"] = "rejected"
        reasons.append("noise_rejected")
    elif statuses == {"stable"}:
        cross_drift: float | None = None
        if (
            candidate_noise["max_busy_fraction"] is not None
            and base_noise["max_busy_fraction"] is not None
        ):
            cross_drift = round(
                abs(
                    float(base_noise["max_busy_fraction"])
                    - float(candidate_noise["max_busy_fraction"])
                ),
                6,
            )
        noise["cross_arm_duty_drift_fraction"] = cross_drift
        if cross_drift is not None and cross_drift > envelope.noise_max_drift_fraction:
            noise["status"] = "rejected"
            noise["cross_arm_drift_rejected"] = True
            reasons.append("noise_rejected")
        else:
            noise["status"] = "stable"
            noise["comparison_permitted"] = True
    else:
        noise["status"] = "unavailable"
        reasons.append("noise_unavailable")
    shapes, counters, publication, missing, verdict = _compare_cell_core(
        cell,
        base_doc,
        candidate_doc,
        noise,
        comparison_permitted=bool(noise["comparison_permitted"]),
        reasons=reasons,
        failures=failures,
        publication_advisory=_publication_stage_advisory(envelope),
    )
    return _CellOutcome(
        cell=cell,
        verdict=verdict,
        reason_codes=reasons,
        failures=failures,
        noise=noise,
        correctness=correctness,
        shapes=shapes,
        counters=counters,
        publication=publication,
        missing=missing,
    )


def _reference_noise_permitted_by_reference(
    reference: ProtectedReference,
    cell: str,
    envelope: Envelope,
) -> tuple[bool, str]:
    if not reference.comparison_permitted:
        return False, "reference_comparison_not_permitted"
    cell_doc = reference.cells.get(cell)
    if not isinstance(cell_doc, Mapping):
        return False, "reference_cell_missing"
    noise = _mapping(cell_doc.get("noise"))
    if noise.get("status") != "stable" or noise.get("rejected") is True:
        return False, "reference_cell_noise_rejected"
    re_evaluated = re_evaluate_noise(cell_doc, envelope=envelope)
    if re_evaluated["status"] != "stable":
        return False, "reference_cell_noise_not_stable"
    return True, ""


def _compare_reference_cell(
    cell: str,
    reference: ProtectedReference,
    candidate_doc: Mapping[str, Any] | None,
    envelope: Envelope,
) -> _CellOutcome:
    reference_doc = reference.cells.get(cell)
    if not isinstance(reference_doc, Mapping):
        return _CellOutcome(
            cell=cell,
            verdict=CellVerdict.UNAVAILABLE,
            reason_codes=["reference_cell_missing"],
            failures=[{"code": "reference_cell_missing", "cell": cell}],
            noise={},
            correctness={},
            shapes=[],
            counters=[],
            publication=[],
            missing=[
                {
                    "metric": f"cell.{cell}",
                    "required": True,
                    "candidate_reason": None,
                    "base_reason": "reference_cell_missing",
                }
            ],
        )
    if candidate_doc is None:
        return _CellOutcome(
            cell=cell,
            verdict=CellVerdict.UNAVAILABLE,
            reason_codes=["missing_required_measurement"],
            failures=[{"code": "candidate_cell_missing", "cell": cell}],
            noise={},
            correctness={},
            shapes=[],
            counters=[],
            publication=[],
            missing=[
                {
                    "metric": f"cell.{cell}",
                    "required": True,
                    "candidate_reason": "cell_missing",
                    "base_reason": None,
                }
            ],
        )
    failures: list[dict[str, Any]] = []
    reasons: list[str] = []
    candidate_ok, candidate_failures, candidate_reasons = _evaluate_side_correctness(
        "candidate", candidate_doc
    )
    failures.extend(candidate_failures)
    reasons.extend(candidate_reasons)
    failures.extend(_check_resource_bound(candidate_doc, envelope))
    if any(item["code"] == "resource_bound_exceeded" for item in failures):
        reasons.append("resource_bound_exceeded")
    reference_ok, reference_failures, reference_reasons = _evaluate_side_correctness(
        "reference", reference_doc
    )
    if not reference_ok:
        failures.extend(reference_failures)
        failures.append({"code": "reference_correctness_or_cleanup_failed"})
        reasons.extend(reference_reasons)
        reasons.append("invalid_reference")
    permitted_by_reference, permit_reason = _reference_noise_permitted_by_reference(
        reference, cell, envelope
    )
    reference_noise = re_evaluate_noise(reference_doc, envelope=envelope)
    candidate_noise = re_evaluate_noise(candidate_doc, envelope=envelope)
    noise: dict[str, Any] = {
        "reference": reference_noise,
        "candidate": candidate_noise,
        "rule": _noise_rule(
            envelope=envelope,
            max_drift_fraction=envelope.noise_max_drift_fraction,
        ),
        "reference_recorded_permitted": reference.comparison_permitted,
        "permitted_by_reference": permitted_by_reference,
        "permit_reason": permit_reason or None,
        "status": "unavailable",
        "comparison_permitted": False,
    }
    if (
        permitted_by_reference
        and reference_noise["status"] == "stable"
        and candidate_noise["status"] == "stable"
    ):
        cross_drift: float | None = None
        if (
            reference_noise["max_busy_fraction"] is not None
            and candidate_noise["max_busy_fraction"] is not None
        ):
            cross_drift = round(
                abs(
                    float(reference_noise["max_busy_fraction"])
                    - float(candidate_noise["max_busy_fraction"])
                ),
                6,
            )
        noise["cross_arm_duty_drift_fraction"] = cross_drift
        if cross_drift is not None and cross_drift > envelope.noise_max_drift_fraction:
            noise["status"] = "rejected"
            noise["cross_arm_drift_rejected"] = True
            reasons.append("noise_rejected")
        else:
            noise["status"] = "stable"
            noise["comparison_permitted"] = True
    elif not permitted_by_reference:
        noise["status"] = "inconclusive"
        reasons.append(permit_reason or "reference_comparison_not_permitted")
    elif (
        reference_noise["status"] == "rejected"
        or candidate_noise["status"] == "rejected"
    ):
        noise["status"] = "rejected"
        reasons.append("noise_rejected")
    else:
        noise["status"] = "unavailable"
        reasons.append("noise_unavailable")
    comparison_permitted = (
        noise["comparison_permitted"]
        and permitted_by_reference
        and noise["status"] == "stable"
    )
    shapes, counters, publication, missing, verdict = _compare_cell_core(
        cell,
        reference_doc,
        candidate_doc,
        noise,
        comparison_permitted=comparison_permitted,
        reasons=reasons,
        failures=failures,
        publication_advisory=_publication_stage_advisory(envelope),
    )
    correctness = {
        "reference_ok": reference_ok,
        "candidate_ok": candidate_ok,
        "candidate": _cell_correctness(candidate_doc),
    }
    return _CellOutcome(
        cell=cell,
        verdict=verdict,
        reason_codes=reasons,
        failures=failures,
        noise=noise,
        correctness=correctness,
        shapes=shapes,
        counters=counters,
        publication=publication,
        missing=missing,
    )


def _aggregate_verdicts(
    outcomes: Sequence[_CellOutcome],
) -> tuple[CellVerdict, str]:
    if not outcomes:
        return CellVerdict.UNAVAILABLE, "no_selected_scenarios"
    verdicts = [outcome.verdict for outcome in outcomes]
    if CellVerdict.FAIL in verdicts:
        return CellVerdict.FAIL, "correctness_or_resource_failure"
    if CellVerdict.NOT_SELECTED in verdicts:
        return CellVerdict.FAIL, "required_scenario_not_selected"
    if CellVerdict.UNAVAILABLE in verdicts:
        return CellVerdict.UNAVAILABLE, "required_evidence_unavailable"
    if CellVerdict.INCONCLUSIVE in verdicts:
        for outcome in outcomes:
            if outcome.verdict is CellVerdict.INCONCLUSIVE:
                codes = [
                    code
                    for code in outcome.reason_codes
                    if code
                    in (
                        "noise_rejected",
                        "noise_unavailable",
                        "insufficient_samples",
                        "missing_required_measurement",
                        "environment_drift",
                        "reference_comparison_not_permitted",
                        "reference_cell_noise_rejected",
                        "reference_cell_noise_not_stable",
                    )
                ]
                return CellVerdict.INCONCLUSIVE, codes[0] if codes else "inconclusive"
        return CellVerdict.INCONCLUSIVE, "inconclusive"
    if CellVerdict.REGRESSION in verdicts:
        return CellVerdict.REGRESSION, "regression_boundary_exceeded"
    return CellVerdict.PASS, "within_regression_boundary"


def _comparison_section(
    *,
    outcomes: Sequence[_CellOutcome],
    kind: str,
    revisions: Mapping[str, Any],
    extra: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    verdict, reason_code = _aggregate_verdicts(outcomes)
    section: dict[str, Any] = {
        "kind": kind,
        "verdict": verdict.value,
        "reason_code": reason_code,
        "cells": {outcome.cell: outcome.to_dict() for outcome in outcomes},
        "revisions": {
            key: revisions.get(key)
            for key in ("candidate_sha", "base_sha", "reference_revision")
        },
        "noise_comparison_permitted": all(
            bool(outcome.noise.get("comparison_permitted")) for outcome in outcomes
        )
        if outcomes
        else False,
    }
    if extra:
        section.update(extra)
    return section


def _coverage_report(selected: Sequence[str]) -> list[dict[str, Any]]:
    selected_set = set(selected)
    report: list[dict[str, Any]] = []
    for surface in SCENARIO_COVERAGE:
        scenarios = tuple(surface.get("scenarios", ()))
        if surface.get("unmeasured_reason"):
            report.append({
                "surface": surface["surface"],
                "status": "unmeasured",
                "scenarios": [],
                "reason": surface["unmeasured_reason"],
            })
            continue
        covered = [name for name in scenarios if name in selected_set]
        report.append({
            "surface": surface["surface"],
            "status": "covered" if covered else "not_selected_in_envelope",
            "scenarios": covered,
            "all_scenarios": list(scenarios),
            "api_first": bool(surface.get("api_first", False)),
            "reason": None
            if covered
            else "surface scenarios are outside the selected bounded envelope",
        })
    return report


def _sanitize_value(value: Any) -> Any:
    if isinstance(value, str):
        cleaned = value
        for root in (str(_REPO_ROOT), str(_REPO_ROOT).replace("\\", "/")):
            cleaned = cleaned.replace(root, "<repo>")
        return cleaned
    if isinstance(value, Mapping):
        return {str(key): _sanitize_value(child) for key, child in value.items()}
    if isinstance(value, (list, tuple)):
        return [_sanitize_value(item) for item in value]
    if isinstance(value, float) and not math.isfinite(value):
        return {"unavailable": "non_finite"}
    return value


def find_sanitization_problems(report: Mapping[str, Any]) -> list[str]:
    text = json.dumps(report, sort_keys=True, allow_nan=False)
    problems: list[str] = []
    for pattern in _FORBIDDEN_REPORT_PATTERNS:
        if pattern.search(text):
            problems.append(f"forbidden_pattern:{pattern.pattern}")
    return problems


def report_exit_code(verdict: RegressionVerdict | str, reason_code: str = "") -> int:
    """Map the regression verdict to the shared exit vocabulary shape."""
    value = RegressionVerdict(str(verdict))
    if reason_code == "runner_usage_error":
        return EXIT_USAGE
    if value in (RegressionVerdict.PASS, RegressionVerdict.SKIP_NON_IMPACT):
        if reason_code == "envelope_not_authorized":
            return EXIT_UNAVAILABLE
        return EXIT_OK
    if value is RegressionVerdict.INCONCLUSIVE:
        return EXIT_UNAVAILABLE
    if value is RegressionVerdict.UNAVAILABLE:
        return EXIT_UNAVAILABLE
    if value in (
        RegressionVerdict.REGRESSION,
        RegressionVerdict.INVALID_REFERENCE,
        RegressionVerdict.FAIL,
    ):
        return EXIT_FAILED
    return EXIT_FAILED


def _harness_retry_allowed(envelope: Envelope) -> bool:
    """True only on the bounded PR envelope where the transient retry applies."""
    return envelope.name == BOUNDED_PR_ENVELOPE.name


def _empty_harness_retry(envelope: Envelope) -> dict[str, Any]:
    """Return the typed bounded automatic harness-retry record (D5)."""
    return {
        "allowed": _harness_retry_allowed(envelope),
        "attempted": False,
        "attempts": 0,
        "performed": False,
        "skipped": False,
        "skip_reason": None,
        "outcome": None,
        "arm": None,
        "attempt": None,
        "transient_reason": None,
        "reason": "not_needed",
        "remaining_wall_seconds": None,
        "max_wall_seconds": envelope.max_wall_seconds,
        "max_retries_per_arm": HARNESS_RETRY_MAX_RETRIES_PER_ARM,
        "records": [],
    }


def _record_harness_retry_event(
    harness_retry: dict[str, Any],
    record: dict[str, Any],
) -> None:
    """Append one bounded retry event and mirror it onto the latest-event fields."""
    records = harness_retry.get("records")
    if not isinstance(records, list):
        records = []
        harness_retry["records"] = records
    if len(records) < HARNESS_RETRY_MAX_RECORDED_EVENTS:
        records.append(record)
    for key in (
        "attempt",
        "arm",
        "transient_reason",
        "reason",
        "attempted",
        "attempts",
        "performed",
        "skipped",
        "skip_reason",
        "outcome",
        "remaining_wall_seconds",
        "max_wall_seconds",
    ):
        harness_retry[key] = record[key]


def _empty_regression_confirmation(envelope: Envelope) -> dict[str, Any]:
    """Return the typed bounded counterbalanced-confirmation record."""
    return {
        "allowed": _regression_confirmation_allowed(envelope),
        "envelope": envelope.name,
        "source": REGRESSION_CONFIRMATION_SOURCE,
        "trigger": None,
        "triggered": False,
        "attempted": False,
        "outcome": "not_evaluated",
        "reason": "not_evaluated",
        "no_pass_reason": None,
        "max_attempts": min(
            REGRESSION_CONFIRMATION_MAX_ATTEMPTS,
            1 + max(0, envelope.max_confirmation_reruns),
        ),
        "budget": {
            "max_wall_seconds": envelope.max_wall_seconds,
            "safety_margin_seconds": (
                REGRESSION_CONFIRMATION_BUDGET_SAFETY_MARGIN_SECONDS
            ),
            "attempt_1_elapsed_wall_seconds": None,
            "remaining_after_attempt_1_seconds": None,
            "required_seconds": None,
            "sufficient_for_attempt_2": None,
            "attempt_1_cells": [],
            "attempt_2_cells": [],
            "attempt_2_narrowed": None,
            "attempt_2_scenario_group": None,
            "scope_fraction": None,
            "full_attempt_2_required_seconds": None,
            "full_attempt_2_sufficient": None,
            "estimate_basis": CONFIRMATION_BUDGET_ESTIMATE_BASIS,
        },
        "attempts": [],
        "shapes": [],
        "counters": [],
        "diagnostics": {
            "gating": False,
            "report_only": True,
            "attempts": [],
            "host_probe": [],
            "time_decomposition": _confirmation_time_decomposition(()),
        },
    }


def _probe_ops_per_second(probe: Any) -> float | None:
    """Return a finite positive ops/sec value from one probe record."""
    if not isinstance(probe, Mapping) or probe.get("available") is not True:
        return None
    value = probe.get("ops_per_second")
    if not _is_number(value) or not math.isfinite(float(value)) or value <= 0:
        return None
    return float(value)


def _host_probe_summary_from_run(document: Mapping[str, Any] | None) -> dict[str, Any]:
    """Return a bounded report-only summary of the runner's host probes."""
    base: dict[str, Any] = {
        "available": False,
        "unavailable_reason": None,
        "gating": False,
        "report_only": True,
        "cells": [],
    }
    if not isinstance(document, Mapping):
        base["unavailable_reason"] = "run_document_unavailable"
        return base
    cells = document.get("cells")
    if not isinstance(cells, list):
        base["unavailable_reason"] = "cells_unavailable"
        return base
    entries: list[dict[str, Any]] = []
    for cell in cells:
        if not isinstance(cell, Mapping):
            continue
        name = cell.get("cell") if isinstance(cell.get("cell"), str) else None
        probe = cell.get("host_probe")
        if not isinstance(probe, Mapping):
            entries.append({
                "cell": name,
                "available": False,
                "unavailable_reason": "host_probe_missing",
                "before_ops_per_second": None,
                "after_ops_per_second": None,
            })
            continue
        before = _mapping(probe.get("before"))
        after = _mapping(probe.get("after"))
        before_ops = _probe_ops_per_second(before)
        after_ops = _probe_ops_per_second(after)
        available = before_ops is not None and after_ops is not None
        reason: str | None = None
        if not available:
            for source_probe in (before, after):
                candidate = source_probe.get("unavailable_reason")
                if isinstance(candidate, str) and candidate:
                    reason = candidate
                    break
            reason = reason or "host_probe_unavailable"
        entries.append({
            "cell": name,
            "available": available,
            "unavailable_reason": reason,
            "before_ops_per_second": (
                round(before_ops, 3) if before_ops is not None else None
            ),
            "after_ops_per_second": (
                round(after_ops, 3) if after_ops is not None else None
            ),
        })
    base["cells"] = entries
    if entries and all(entry["available"] for entry in entries):
        base["available"] = True
    else:
        base["unavailable_reason"] = next(
            (
                str(entry["unavailable_reason"])
                for entry in entries
                if entry["unavailable_reason"]
            ),
            "host_probe_unavailable",
        )
    return base


def _confirmation_attempt_summary(
    report: Mapping[str, Any],
    *,
    attempt: int,
    arm_order: Sequence[str],
    elapsed_seconds: float,
    remaining_seconds: float,
    base_document: Mapping[str, Any] | None,
    candidate_document: Mapping[str, Any] | None,
    scenario_group: str | None = None,
    measured_cells: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Return the bounded per-attempt confirmation summary."""
    verdict = _mapping(report.get("regression_verdict"))
    comparisons = _mapping(report.get("comparisons"))
    matched = _mapping(comparisons.get("matched_base"))
    cells = _mapping(matched.get("cells"))
    cell_noise: dict[str, str | None] = {}
    for name, cell in cells.items():
        if isinstance(cell, Mapping):
            noise = _mapping(cell.get("noise"))
            status = noise.get("status")
            cell_noise[str(name)] = status if isinstance(status, str) else None
    return {
        "attempt": attempt,
        "arm_order": list(arm_order),
        "scenario_group": scenario_group,
        "measured_cells": (
            list(measured_cells) if measured_cells is not None else sorted(cell_noise)
        ),
        "elapsed_wall_seconds": round(max(0.0, float(elapsed_seconds)), 3),
        "remaining_wall_seconds": round(float(remaining_seconds), 3),
        "verdict": verdict.get("status"),
        "reason_code": verdict.get("reason_code"),
        "noise_status": verdict.get("noise_status"),
        "cell_noise_statuses": cell_noise,
        "matched_verdict": matched.get("verdict"),
        "matched_reason_code": matched.get("reason_code"),
        "host_probe": {
            "base": _host_probe_summary_from_run(base_document),
            "candidate": _host_probe_summary_from_run(candidate_document),
        },
    }


def _regression_confirmation_trigger_reason(
    report: Mapping[str, Any], envelope: Envelope
) -> tuple[str | None, str]:
    """Return ``(trigger, reason)`` for counterbalanced confirmation eligibility.

    Trigger only on the bounded PR envelope when the overall matched-base
    verdict is a noise-stable boundary regression with all hard checks passing
    and a shape median and/or gated counter exceedance. PERF-R22 adjudicates
    the matched-base comparison only: a gating fixed-reference regression is an
    independent veto, so it neither triggers a confirmation retry nor becomes
    rescuable; only the PERF-R18 advisory exception (while the reference is not
    comparison-permitted) remains non-gating.
    """
    if not _regression_confirmation_allowed(envelope):
        return None, "envelope_not_eligible"
    verdict = _mapping(report.get("regression_verdict"))
    if verdict.get("status") != RegressionVerdict.REGRESSION.value:
        return None, "not_regression"
    if verdict.get("reason_code") != "regression_boundary_exceeded":
        return None, "not_boundary_regression"
    comparisons = _mapping(report.get("comparisons"))
    fixed = _mapping(comparisons.get("fixed_reference"))
    fixed_verdict = fixed.get("verdict")
    if fixed_verdict == CellVerdict.REGRESSION.value:
        # PERF-R22 adjudicates the matched-base comparison only. A gating
        # fixed-reference (cumulative-drift) regression is an independent veto
        # that must never be retried to clear it or rescinded by a second
        # attempt.
        return None, "fixed_reference_regression"
    matched = _mapping(comparisons.get("matched_base"))
    if matched.get("verdict") != CellVerdict.REGRESSION.value:
        return None, "matched_not_regression"
    if matched.get("noise_comparison_permitted") is not True:
        return None, "matched_noise_not_stable"
    cells = _mapping(matched.get("cells"))
    if not cells:
        return None, "matched_cells_missing"
    exceedance = False
    for cell in cells.values():
        if not isinstance(cell, Mapping):
            return None, "matched_cell_invalid"
        if cell.get("verdict") not in (
            CellVerdict.PASS.value,
            CellVerdict.REGRESSION.value,
        ):
            return None, "matched_hard_check_failed"
        noise = _mapping(cell.get("noise"))
        if noise.get("status") != "stable":
            return None, "matched_noise_not_stable"
        for entry in cell.get("shapes", []):
            if isinstance(entry, Mapping) and _shape_regression(entry):
                exceedance = True
        for entry in cell.get("counters", []):
            if (
                isinstance(entry, Mapping)
                and entry.get("required") is True
                and entry.get("regression_boundary_exceeded") is True
            ):
                exceedance = True
    if not exceedance:
        return None, "no_matched_boundary_exceedance"
    fixed_advisory = fixed.get("advisory_exception")
    fixed_ok = fixed_verdict == CellVerdict.PASS.value or (
        fixed_verdict == CellVerdict.INCONCLUSIVE.value
        and isinstance(fixed_advisory, Mapping)
    )
    if not fixed_ok:
        return None, "fixed_reference_not_permitted"
    return REGRESSION_CONFIRMATION_TRIGGER_REASON, ""


def _confirmation_exceeded_cells(
    report: Mapping[str, Any],
    selected: Sequence[str],
) -> tuple[str, ...]:
    """Return the attempt-1 cells carrying a gating boundary exceedance.

    A cell is an exceeded-cell confirmation target when at least one shape
    exceeded the unchanged median boundary or at least one required gated
    counter exceeded its unchanged boundary in attempt 1. Non-exceeded cells
    are never re-measured by the narrowed attempt 2.
    """
    cells = _confirmation_matched_cells(report)
    exceeded: set[str] = set()
    for name, cell in cells.items():
        for entry in cell.get("shapes", []):
            if isinstance(entry, Mapping) and _shape_regression(entry):
                exceeded.add(name)
        for entry in cell.get("counters", []):
            if (
                isinstance(entry, Mapping)
                and entry.get("required") is True
                and entry.get("regression_boundary_exceeded") is True
            ):
                exceeded.add(name)
    ordered = [cell for cell in selected if cell in exceeded]
    for name in cells:
        if name in exceeded and name not in ordered:
            ordered.append(name)
    return tuple(ordered)


def _bounded_confirmation_scenario_group(cells: Sequence[str]) -> str | None:
    """Return the bounded runner group selecting exactly ``cells``, or None.

    Only groups whose cells stay inside the bounded PR read/options envelope
    are eligible; the approved-cell vocabulary, the manifest and the mode
    budgets are never widened.
    """
    wanted = tuple(cells)
    if not wanted or len(set(wanted)) != len(wanted):
        return None
    if not set(wanted) <= set(BOUNDED_PR_SCENARIOS):
        return None
    for name, group_cells in _runner.SCENARIO_GROUPS.items():
        if tuple(group_cells) == wanted and set(group_cells) <= set(
            BOUNDED_PR_SCENARIOS
        ):
            return str(name)
    return None


def _milliseconds_field(value: Any) -> float | None:
    """Return a finite non-negative millisecond value, else None."""
    if not _is_number(value):
        return None
    number = float(value)
    if not math.isfinite(number) or number < 0:
        return None
    return number


def _seconds_from_ms(value: float | None) -> float | None:
    if value is None:
        return None
    return round(max(0.0, value) / 1000.0, 3)


def _confirmation_publication_ms(timings: Mapping[str, Any]) -> float | None:
    """Sum finite non-negative publication stage milliseconds (bounded depth)."""
    publication = timings.get("publication")
    if not isinstance(publication, Mapping):
        return None
    total = 0.0
    found = False
    pending: list[Mapping[str, Any]] = [publication]
    inspected = 0
    while pending:
        current = pending.pop()
        for value in current.values():
            inspected += 1
            if inspected > 64:
                return round(total, 3) if found else None
            if isinstance(value, Mapping):
                pending.append(value)
                continue
            number = _milliseconds_field(value)
            if number is not None:
                total += number
                found = True
    return round(total, 3) if found else None


def _confirmation_measurement_ms(timings: Mapping[str, Any]) -> float | None:
    """Sum measured shape sample milliseconds without retaining raw samples."""
    shapes = timings.get("shapes")
    if not isinstance(shapes, Mapping):
        return None
    total = 0.0
    found = False
    inspected = 0
    for entry in shapes.values():
        if not isinstance(entry, Mapping):
            continue
        raw = entry.get("raw_ms")
        if not isinstance(raw, (list, tuple)):
            continue
        for value in raw:
            inspected += 1
            if inspected > 4096:
                return round(total, 3) if found else None
            number = _milliseconds_field(value)
            if number is not None:
                total += number
                found = True
    return round(total, 3) if found else None


def _confirmation_cell_time_decomposition(
    cell_doc: Mapping[str, Any],
) -> dict[str, Any]:
    """Return one cell's bounded observed wall-time phases."""
    name = cell_doc.get("cell") if isinstance(cell_doc.get("cell"), str) else None
    status = cell_doc.get("status") if isinstance(cell_doc.get("status"), str) else None
    command = _mapping(cell_doc.get("command"))
    timings = _mapping(cell_doc.get("timings"))
    setup = _mapping(timings.get("setup"))
    wall_seconds = _seconds_from_ms(_milliseconds_field(command.get("duration_ms")))
    build_seconds = _seconds_from_ms(_milliseconds_field(setup.get("image_build_ms")))
    stack_ready_ms = _milliseconds_field(setup.get("stack_ready_ms"))
    migrate_ms = _milliseconds_field(setup.get("migrate_ms"))
    stack_start_seconds = (
        _seconds_from_ms(max(0.0, stack_ready_ms - (migrate_ms or 0.0)))
        if stack_ready_ms is not None
        else None
    )
    publication_ms = _confirmation_publication_ms(timings)
    preparation_parts = [
        value for value in (migrate_ms, publication_ms) if value is not None
    ]
    data_preparation_seconds = (
        _seconds_from_ms(sum(preparation_parts)) if preparation_parts else None
    )
    measurement_seconds = _seconds_from_ms(_confirmation_measurement_ms(timings))
    known = [
        value
        for value in (
            build_seconds,
            stack_start_seconds,
            data_preparation_seconds,
            measurement_seconds,
        )
        if value is not None
    ]
    cleanup_seconds = (
        round(max(0.0, wall_seconds - sum(known)), 3)
        if wall_seconds is not None and known
        else None
    )
    return {
        "cell": name,
        "status": status,
        "scenario_wall_seconds": wall_seconds,
        "build_seconds": build_seconds,
        "stack_start_seconds": stack_start_seconds,
        "data_preparation_seconds": data_preparation_seconds,
        "measurement_seconds": measurement_seconds,
        "cleanup_seconds": cleanup_seconds,
    }


def _confirmation_arm_time_decomposition(
    arm: str,
    document: Mapping[str, Any] | None,
    *,
    measured_cells: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Return one arm's bounded per-cell time decomposition."""
    base: dict[str, Any] = {
        "arm": arm,
        "available": isinstance(document, Mapping),
        "cells": [],
    }
    if not isinstance(document, Mapping):
        return base
    raw_cells = document.get("cells")
    if not isinstance(raw_cells, list):
        return base
    allowed = set(measured_cells) if measured_cells is not None else None
    entries: list[dict[str, Any]] = []
    for cell in raw_cells:
        if not isinstance(cell, Mapping):
            continue
        if cell.get("status") == "not_selected":
            continue
        name = cell.get("cell")
        if allowed is not None and (not isinstance(name, str) or name not in allowed):
            continue
        entries.append(_confirmation_cell_time_decomposition(cell))
    base["cells"] = entries
    return base


def _confirmation_time_decomposition_attempt(
    *,
    attempt: int,
    arm_order: Sequence[str],
    elapsed_wall_seconds: float,
    measured_cells: Sequence[str],
    base_document: Mapping[str, Any] | None,
    candidate_document: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """Return one attempt's observed build/stack/data/measure/cleanup phases."""
    documents: dict[str, Mapping[str, Any] | None] = {
        "base": base_document,
        "candidate": candidate_document,
    }
    arms = [
        _confirmation_arm_time_decomposition(
            arm,
            documents.get(arm),
            measured_cells=measured_cells,
        )
        for arm in arm_order
    ]
    phase_keys = (
        "build_seconds",
        "stack_start_seconds",
        "data_preparation_seconds",
        "measurement_seconds",
        "cleanup_seconds",
    )
    totals = {key: 0.0 for key in phase_keys}
    counts = {key: 0 for key in phase_keys}
    scenario_wall = 0.0
    wall_found = False
    for arm in arms:
        for cell in arm["cells"]:
            wall = cell.get("scenario_wall_seconds")
            if wall is not None:
                scenario_wall += float(wall)
                wall_found = True
            for key in phase_keys:
                value = cell.get(key)
                if value is not None:
                    totals[key] += float(value)
                    counts[key] += 1
    elapsed = round(max(0.0, float(elapsed_wall_seconds)), 3)
    return {
        "attempt": attempt,
        "arm_order": list(arm_order),
        "measured_cells": list(measured_cells),
        "elapsed_wall_seconds": elapsed,
        "scenario_wall_seconds": round(scenario_wall, 3) if wall_found else None,
        "phases": {
            key: (round(totals[key], 3) if counts[key] else None) for key in phase_keys
        },
        "unattributed_attempt_seconds": (
            round(max(0.0, elapsed - scenario_wall), 3) if wall_found else None
        ),
        "arms": arms,
    }


def _confirmation_time_decomposition(
    attempts: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Return the bounded, sanitized, report-only time decomposition record."""
    return {
        "gating": False,
        "report_only": True,
        "source": TIME_DECOMPOSITION_SOURCE,
        "cleanup_basis": TIME_DECOMPOSITION_CLEANUP_BASIS,
        "attempts": [copy.deepcopy(dict(attempt)) for attempt in attempts],
    }


def _confirmation_scoped_estimate(
    elapsed: Decimal, attempt_1_cells: int, attempt_2_cells: int
) -> Decimal:
    """Return the conservative attempt-2 estimate for the measured cell scope."""
    if attempt_2_cells >= attempt_1_cells:
        return elapsed.quantize(Decimal("0.001"))
    return (elapsed * Decimal(attempt_2_cells) / Decimal(attempt_1_cells)).quantize(
        Decimal("0.001"), rounding=ROUND_CEILING
    )


def _confirmation_budget_decision(
    *,
    envelope: Envelope,
    attempt_elapsed_seconds: float,
    remaining_after_attempt_1_seconds: float,
    attempt_1_cells: int = 1,
    attempt_2_cells: int | None = None,
) -> dict[str, Any]:
    """Return the fail-closed budget guard adapted to the attempt-2 scope.

    PERF-R27 re-entry of PERF-R22: the estimate for the narrowed,
    exceeded-cell-only attempt 2 scales the observed attempt-1 elapsed by the
    attempt-2 / attempt-1 cell ratio (rounded up to the millisecond) and adds
    the unchanged 30.0 s safety reserve. A full attempt 2 keeps the unchanged
    ``attempt_elapsed + reserve`` estimate. The guard refuses whenever the
    remaining envelope time cannot cover the estimate plus the reserve; the
    wall budget is never reset, extended or enlarged.
    """
    elapsed = max(0.0, float(attempt_elapsed_seconds))
    cells_1 = max(1, int(attempt_1_cells))
    cells_2 = cells_1 if attempt_2_cells is None else max(0, int(attempt_2_cells))
    cells_2 = min(cells_2, cells_1)
    elapsed_dec = Decimal(str(elapsed))
    scope_dec = _confirmation_scoped_estimate(elapsed_dec, cells_1, cells_2)
    full_dec = _confirmation_scoped_estimate(elapsed_dec, cells_1, cells_1)
    margin_dec = Decimal(str(REGRESSION_CONFIRMATION_BUDGET_SAFETY_MARGIN_SECONDS))
    required_dec = scope_dec + margin_dec
    full_required_dec = full_dec + margin_dec
    remaining = float(remaining_after_attempt_1_seconds)
    remaining_dec = Decimal(str(remaining))
    sufficient = remaining > 0 and remaining_dec >= required_dec
    full_sufficient = remaining > 0 and remaining_dec >= full_required_dec
    return {
        "required_seconds": float(required_dec.quantize(Decimal("0.001"))),
        "remaining_seconds": round(remaining, 3),
        "sufficient": sufficient,
        "attempt_1_cells": cells_1,
        "attempt_2_cells": cells_2,
        "scope_fraction": round(cells_2 / cells_1, 6),
        "scope_estimate_seconds": float(scope_dec),
        "safety_margin_seconds": REGRESSION_CONFIRMATION_BUDGET_SAFETY_MARGIN_SECONDS,
        "full_attempt_2_required_seconds": float(
            full_required_dec.quantize(Decimal("0.001"))
        ),
        "full_attempt_2_sufficient": full_sufficient,
    }


def _apply_confirmation_budget(
    block: dict[str, Any],
    decision: Mapping[str, Any],
    attempt_meta: Mapping[str, Any],
) -> None:
    """Copy the adopted budget decision onto the report ``budget`` block."""
    block.update({
        "attempt_1_elapsed_wall_seconds": attempt_meta["elapsed_wall_seconds"],
        "remaining_after_attempt_1_seconds": attempt_meta["remaining_wall_seconds"],
        "sufficient_for_attempt_2": bool(decision["sufficient"]),
        "required_seconds": decision["required_seconds"],
        "attempt_1_cells": list(decision.get("attempt_1_cell_names", [])),
        "attempt_2_cells": list(decision.get("attempt_2_cell_names", [])),
        "attempt_2_narrowed": bool(decision.get("attempt_2_narrowed", False)),
        "attempt_2_scenario_group": decision.get("attempt_2_scenario_group"),
        "scope_fraction": decision.get("scope_fraction"),
        "full_attempt_2_required_seconds": decision.get(
            "full_attempt_2_required_seconds"
        ),
        "full_attempt_2_sufficient": decision.get("full_attempt_2_sufficient"),
    })


def _confirmation_number(value: Any) -> float | None:
    if _is_number(value) and math.isfinite(float(value)):
        return float(value)
    return None


def _combine_confirmation_ratios(
    r1: float | None, r2: float | None
) -> tuple[float | None, bool]:
    """Return ``sqrt((1+r1)*(1+r2))`` and its strict > +10 % verdict.

    The boundary comparison is exact in :class:`Decimal` against the unchanged
    ``REGRESSION_MAX_SLOWDOWN_FRACTION``: exactly +10 % is within the boundary.
    A non-finite relative ratio (zero baseline with a positive candidate) cannot
    be shown within the boundary and fails closed as exceeding.
    """
    if r1 is None or r2 is None:
        return None, True
    boundary = Decimal("1") + Decimal(str(REGRESSION_MAX_SLOWDOWN_FRACTION))
    try:
        product = (Decimal("1") + Decimal(str(r1))) * (Decimal("1") + Decimal(str(r2)))
    except InvalidOperation:
        return None, True
    if product < 0:
        return None, True
    exceeded = bool(product > boundary * boundary)
    return round(math.sqrt(float(product)), 6), exceeded


def _confirmation_matched_cells(
    report: Mapping[str, Any],
) -> dict[str, Mapping[str, Any]]:
    comparisons = _mapping(report.get("comparisons"))
    matched = _mapping(comparisons.get("matched_base"))
    cells = _mapping(matched.get("cells"))
    return {
        str(name): cell for name, cell in cells.items() if isinstance(cell, Mapping)
    }


def _build_shape_confirmation_entries(
    attempt1_report: Mapping[str, Any],
    attempt2_report: Mapping[str, Any],
    *,
    remeasured_cells: Sequence[str] | None = None,
) -> tuple[list[dict[str, Any]], str | None]:
    """Combine per-attempt shape median deltas into bounded adjudication rows.

    With ``remeasured_cells`` set (the PERF-R27 narrowed attempt 2), attempt 2
    measured only those cells: non-re-measured cells and shapes that did not
    exceed in attempt 1 keep their attempt-1 disposition standing and are not
    confirmation targets. Without it the unchanged combined-ratio adjudication
    applies to every shape of both attempts.
    """
    cells1 = _confirmation_matched_cells(attempt1_report)
    cells2 = _confirmation_matched_cells(attempt2_report)
    narrowed = remeasured_cells is not None
    remeasured = set(remeasured_cells) if remeasured_cells is not None else None
    invalid_reason: str | None = None
    entries: list[dict[str, Any]] = []
    names = list(dict.fromkeys([*cells1.keys(), *cells2.keys()]))
    for cell_name in names:
        cell1 = cells1.get(cell_name)
        cell2 = cells2.get(cell_name)
        if cell1 is None:
            invalid_reason = invalid_reason or "attempt_cell_missing"
            continue
        shapes1 = {
            str(entry.get("shape")): entry
            for entry in cell1.get("shapes", [])
            if isinstance(entry, Mapping) and isinstance(entry.get("shape"), str)
        }
        cell_re_measured = remeasured is None or cell_name in remeasured
        if not cell_re_measured:
            if cell2 is not None:
                invalid_reason = invalid_reason or "attempt_cell_unexpected"
            for shape_name in shapes1:
                entry1 = shapes1[shape_name]
                delta1 = _mapping(entry1.get("median_delta"))
                r1 = _confirmation_number(delta1.get("relative_delta_fraction"))
                exceeded1 = _shape_regression(entry1)
                if exceeded1:
                    invalid_reason = invalid_reason or "attempt_cell_not_remeasured"
                entries.append({
                    "cell": cell_name,
                    "shape": shape_name,
                    "attempts": [
                        {
                            "attempt": 1,
                            "relative_delta_fraction": r1,
                            "boundary_exceeded": exceeded1,
                        },
                    ],
                    "combined_ratio": None,
                    "combined_boundary_exceeded": False,
                    "disposition": "within_boundary",
                    "re_measured": False,
                    "attempt_1_disposition_standing": True,
                })
            continue
        if cell2 is None:
            invalid_reason = invalid_reason or "attempt_cell_missing"
            continue
        shapes2 = {
            str(entry.get("shape")): entry
            for entry in cell2.get("shapes", [])
            if isinstance(entry, Mapping) and isinstance(entry.get("shape"), str)
        }
        shape_names = list(dict.fromkeys([*shapes1.keys(), *shapes2.keys()]))
        if not shape_names:
            invalid_reason = invalid_reason or "attempt_shapes_missing"
        for shape_name in shape_names:
            entry1 = shapes1.get(shape_name)
            entry2 = shapes2.get(shape_name)
            if entry1 is None or entry2 is None:
                invalid_reason = invalid_reason or "attempt_shape_missing"
                continue
            delta1 = _mapping(entry1.get("median_delta"))
            delta2 = _mapping(entry2.get("median_delta"))
            r1 = _confirmation_number(delta1.get("relative_delta_fraction"))
            r2 = _confirmation_number(delta2.get("relative_delta_fraction"))
            exceeded1 = _shape_regression(entry1)
            exceeded2 = _shape_regression(entry2)
            attempt_records = [
                {
                    "attempt": 1,
                    "relative_delta_fraction": r1,
                    "boundary_exceeded": exceeded1,
                },
                {
                    "attempt": 2,
                    "relative_delta_fraction": r2,
                    "boundary_exceeded": exceeded2,
                },
            ]
            if narrowed and not exceeded1:
                # Attempt 1 kept this shape within the unchanged boundary: its
                # disposition stands and attempt 2 does not re-adjudicate it.
                entries.append({
                    "cell": cell_name,
                    "shape": shape_name,
                    "attempts": attempt_records,
                    "combined_ratio": None,
                    "combined_boundary_exceeded": False,
                    "disposition": "within_boundary",
                    "re_measured": True,
                    "attempt_1_disposition_standing": True,
                })
                continue
            combined_ratio, combined_exceeded = _combine_confirmation_ratios(r1, r2)
            if combined_exceeded:
                disposition = "confirmed_regression"
            elif exceeded1 or exceeded2:
                disposition = "rescinded"
            else:
                disposition = "within_boundary"
            entries.append({
                "cell": cell_name,
                "shape": shape_name,
                "attempts": attempt_records,
                "combined_ratio": combined_ratio,
                "combined_boundary_exceeded": combined_exceeded,
                "disposition": disposition,
                "re_measured": True,
                "attempt_1_disposition_standing": False,
            })
    return entries, invalid_reason


def _counter_attempt_record(
    attempt: int, entry: Mapping[str, Any] | None, exceeded: bool
) -> dict[str, Any]:
    delta = _mapping(entry.get("delta")) if isinstance(entry, Mapping) else {}
    return {
        "attempt": attempt,
        "relative_delta_fraction": _confirmation_number(
            entry.get("relative_delta_fraction")
        )
        if isinstance(entry, Mapping)
        else None,
        "absolute_delta": _confirmation_number(delta.get("delta"))
        if isinstance(entry, Mapping)
        else None,
        "boundary_exceeded": exceeded,
    }


def _build_counter_confirmation_entries(
    attempt1_report: Mapping[str, Any],
    attempt2_report: Mapping[str, Any],
    *,
    remeasured_cells: Sequence[str] | None = None,
) -> tuple[list[dict[str, Any]], str | None]:
    """Combine per-attempt gated counter exceedances (both-attempt rule).

    With ``remeasured_cells`` set (the PERF-R27 narrowed attempt 2), attempt 2
    measured only those cells: non-re-measured cells and counters that did not
    exceed in attempt 1 keep their attempt-1 disposition standing. Without it
    the unchanged both-attempts rule applies to every required counter.
    """
    cells1 = _confirmation_matched_cells(attempt1_report)
    cells2 = _confirmation_matched_cells(attempt2_report)
    narrowed = remeasured_cells is not None
    remeasured = set(remeasured_cells) if remeasured_cells is not None else None
    invalid_reason: str | None = None
    entries: list[dict[str, Any]] = []
    names = list(dict.fromkeys([*cells1.keys(), *cells2.keys()]))
    for cell_name in names:
        cell1 = cells1.get(cell_name)
        cell2 = cells2.get(cell_name)
        if cell1 is None:
            invalid_reason = invalid_reason or "attempt_cell_missing"
            continue
        counters1 = {
            str(entry.get("metric")): entry
            for entry in cell1.get("counters", [])
            if isinstance(entry, Mapping)
            and isinstance(entry.get("metric"), str)
            and entry.get("required") is True
        }
        cell_re_measured = remeasured is None or cell_name in remeasured
        if not cell_re_measured:
            if cell2 is not None:
                invalid_reason = invalid_reason or "attempt_cell_unexpected"
            for metric in counters1:
                entry1 = counters1[metric]
                exceeded1 = bool(entry1.get("regression_boundary_exceeded") is True)
                if exceeded1:
                    invalid_reason = invalid_reason or "attempt_cell_not_remeasured"
                entries.append({
                    "cell": cell_name,
                    "metric": metric,
                    "unit": entry1.get("unit"),
                    "attempts": [_counter_attempt_record(1, entry1, exceeded1)],
                    "boundary_exceeded_in_both": False,
                    "disposition": "within_boundary",
                    "re_measured": False,
                    "attempt_1_disposition_standing": True,
                })
            continue
        if cell2 is None:
            invalid_reason = invalid_reason or "attempt_cell_missing"
            continue
        counters2 = {
            str(entry.get("metric")): entry
            for entry in cell2.get("counters", [])
            if isinstance(entry, Mapping)
            and isinstance(entry.get("metric"), str)
            and entry.get("required") is True
        }
        for metric in list(dict.fromkeys([*counters1.keys(), *counters2.keys()])):
            entry1 = counters1.get(metric)
            entry2 = counters2.get(metric)
            if entry1 is None or entry2 is None:
                invalid_reason = invalid_reason or "attempt_counter_missing"
            exceeded1 = bool(
                entry1 is not None
                and entry1.get("regression_boundary_exceeded") is True
            )
            exceeded2 = bool(
                entry2 is not None
                and entry2.get("regression_boundary_exceeded") is True
            )
            unit = (
                entry1.get("unit")
                if entry1 is not None
                else entry2.get("unit")
                if entry2 is not None
                else None
            )
            attempt_records = [
                _counter_attempt_record(1, entry1, exceeded1),
                _counter_attempt_record(2, entry2, exceeded2),
            ]
            if narrowed and not exceeded1:
                entries.append({
                    "cell": cell_name,
                    "metric": metric,
                    "unit": unit,
                    "attempts": attempt_records,
                    "boundary_exceeded_in_both": False,
                    "disposition": "within_boundary",
                    "re_measured": True,
                    "attempt_1_disposition_standing": True,
                })
                continue
            confirmed = exceeded1 and exceeded2
            if confirmed:
                disposition = "confirmed_regression"
            elif exceeded1 or exceeded2:
                disposition = "rescinded"
            else:
                disposition = "within_boundary"
            entries.append({
                "cell": cell_name,
                "metric": metric,
                "unit": unit,
                "attempts": attempt_records,
                "boundary_exceeded_in_both": confirmed,
                "disposition": disposition,
                "re_measured": True,
                "attempt_1_disposition_standing": False,
            })
    return entries, invalid_reason


def _confirmation_report_validity(report: Mapping[str, Any]) -> tuple[bool, str | None]:
    """Return whether one comparison report is valid for confirmation adjudication."""
    verdict = _mapping(report.get("regression_verdict"))
    status = verdict.get("status")
    if status not in (
        RegressionVerdict.PASS.value,
        RegressionVerdict.REGRESSION.value,
    ):
        candidate = verdict.get("reason_code")
        return False, candidate if isinstance(
            candidate, str
        ) and candidate else "invalid"
    comparisons = _mapping(report.get("comparisons"))
    matched = _mapping(comparisons.get("matched_base"))
    if matched.get("verdict") not in (
        CellVerdict.PASS.value,
        CellVerdict.REGRESSION.value,
    ):
        return False, "matched_verdict_invalid"
    if matched.get("noise_comparison_permitted") is not True:
        return False, "noise_not_stable"
    cells = _mapping(matched.get("cells"))
    if not cells:
        return False, "matched_cells_missing"
    for cell in cells.values():
        if not isinstance(cell, Mapping):
            return False, "matched_cell_invalid"
        if cell.get("verdict") not in (
            CellVerdict.PASS.value,
            CellVerdict.REGRESSION.value,
        ):
            return False, "matched_cell_verdict_invalid"
        noise = _mapping(cell.get("noise"))
        if noise.get("status") != "stable":
            return False, "noise_not_stable"
    fixed = _mapping(comparisons.get("fixed_reference"))
    fixed_verdict = fixed.get("verdict")
    if fixed_verdict == CellVerdict.REGRESSION.value:
        return True, None
    if fixed_verdict == CellVerdict.PASS.value:
        return True, None
    if fixed_verdict == CellVerdict.INCONCLUSIVE.value and isinstance(
        fixed.get("advisory_exception"), Mapping
    ):
        return True, None
    return False, "fixed_reference_not_permitted"


def _confirmation_diagnostics(
    attempts: Sequence[Mapping[str, Any]],
    time_decomposition_attempts: Sequence[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """Return report-only non-gating arm/elapsed/host-probe diagnostics."""
    return {
        "gating": False,
        "report_only": True,
        "attempts": [
            {
                "attempt": attempt.get("attempt"),
                "arm_order": list(attempt.get("arm_order", [])),
                "scenario_group": attempt.get("scenario_group"),
                "measured_cells": list(attempt.get("measured_cells", [])),
                "elapsed_wall_seconds": attempt.get("elapsed_wall_seconds"),
                "remaining_wall_seconds": attempt.get("remaining_wall_seconds"),
            }
            for attempt in attempts
        ],
        "host_probe": [
            {
                "attempt": attempt.get("attempt"),
                "base": _mapping(attempt.get("host_probe")).get("base"),
                "candidate": _mapping(attempt.get("host_probe")).get("candidate"),
            }
            for attempt in attempts
        ],
        "time_decomposition": _confirmation_time_decomposition(
            time_decomposition_attempts
        ),
    }


REFERENCE_BINDING_SCHEMA_VERSION = "mkobi.qualification-reference-binding/v1"
QUALIFICATION_EVIDENCE_SCHEMA_VERSION = "mkobi.qualification-comparison-evidence/v1"
QUALIFICATION_FIRST_STAGE_LANES: tuple[str, ...] = (
    _runner.LANE_SCHEDULE,
    _runner.LANE_MANUAL_DISPATCH,
    _runner.LANE_RELEASE,
)


def _reference_binding_document(
    reference: ProtectedReference,
    manifest_path: str,
) -> tuple[dict[str, Any], list[dict[str, str]]]:
    """Build the protected-reference baseline binding document (fail-closed)."""
    problems: list[dict[str, str]] = []

    def add(code: str, detail: str) -> None:
        problems.append({"code": code, "detail": detail})

    identity = reference.identity if reference.verified else None
    if identity is None:
        add(
            "reference_unverified",
            "the protected reference identity is unavailable or unverified",
        )
    measured = reference.measured
    measured_revision = measured.get("candidate_revision")
    base_revision: str | None = None
    if isinstance(measured_revision, str) and _REVISION_RE.fullmatch(measured_revision):
        base_revision = measured_revision
    else:
        add(
            "reference_provenance_missing",
            "the protected reference has no valid recorded baseline revision",
        )
    if identity is not None:
        recorded_revision = identity.recorded_revision
        if not isinstance(recorded_revision, str) or not _REVISION_RE.fullmatch(
            recorded_revision
        ):
            add(
                "reference_provenance_missing",
                "the protected reference recorded provenance revision is invalid",
            )
        elif base_revision is not None and recorded_revision != base_revision:
            add(
                "base_revision_mismatch",
                "the protected reference recorded provenance disagrees with the "
                "measured baseline revision",
            )
        if (
            not isinstance(identity.content_sha256, str)
            or not _SHA256_RE.fullmatch(identity.content_sha256)
            or identity.content_sha256
            != REFERENCE_IDENTITY_PIN["reference_content_sha256"]
        ):
            add(
                "reference_digest_invalid",
                "the protected reference content digest is not the verified pin",
            )
        if identity.manifest_sha256 != REFERENCE_IDENTITY_PIN["manifest_sha256"]:
            add(
                "manifest_binding_mismatch",
                "the protected reference manifest digest is not the pinned digest",
            )
    hosted_run = _mapping(measured.get("hosted_run"))
    hosted_revision = hosted_run.get("revision_sha")
    if (
        isinstance(hosted_revision, str)
        and base_revision is not None
        and hosted_revision != base_revision
    ):
        add(
            "base_revision_mismatch",
            "the protected reference hosted provenance revision disagrees with "
            "the measured baseline revision",
        )
    manifest_posix = str(manifest_path)
    try:
        normalized_manifest = _runner._validate_manifest_path(
            manifest_posix, "first-stage"
        )
    except _runner.UsageError:
        normalized_manifest = None
        add(
            "manifest_binding_mismatch",
            "the manifest path is not a valid approved first-stage manifest path",
        )
    if normalized_manifest is not None:
        manifest_posix = normalized_manifest.as_posix()
        if identity is not None and manifest_posix != identity.manifest_path:
            add(
                "manifest_binding_mismatch",
                "the manifest path does not match the protected reference "
                "manifest binding",
            )
    recorded_provenance = (
        identity.to_dict().get("recorded_provenance") if identity is not None else None
    )
    document: dict[str, Any] = {
        "schema_version": REFERENCE_BINDING_SCHEMA_VERSION,
        "status": "invalid" if problems else "valid",
        "base_sha": base_revision,
        "reference_path": REFERENCE_REL_PATH,
        "reference_sha256": (identity.content_sha256 if identity is not None else None),
        "manifest_path": manifest_posix,
        "manifest_sha256": (identity.manifest_sha256 if identity is not None else None),
        "recorded_provenance": copy.deepcopy(recorded_provenance),
        "problems": problems,
        "capacity_claim": "none",
    }
    return document, problems


def _build_reference_binding(
    reference: ProtectedReference,
    *,
    base_sha: str,
    candidate_sha: str,
    workflow_sha: str | None,
    manifest_path: str,
    lane_identity: Mapping[str, Any],
) -> tuple[dict[str, Any], list[dict[str, str]]]:
    """Bind both revisions, lane and manifest to the protected reference."""
    document, problems = _reference_binding_document(reference, manifest_path)

    def add(code: str, detail: str) -> None:
        problems.append({"code": code, "detail": detail})

    base_reference = document.get("base_sha")
    if not isinstance(base_reference, str) or base_sha != base_reference:
        add(
            "base_revision_mismatch",
            "base_sha does not match the protected reference baseline revision",
        )
    if not isinstance(candidate_sha, str) or not _REVISION_RE.fullmatch(candidate_sha):
        add(
            "reference_binding_mismatch",
            "candidate_sha is not an exact 40-hex revision",
        )
    if not isinstance(workflow_sha, str) or not _REVISION_RE.fullmatch(workflow_sha):
        add(
            "reference_binding_mismatch",
            "workflow_sha is missing or not an exact 40-hex revision",
        )
    elif isinstance(candidate_sha, str) and workflow_sha != candidate_sha:
        add(
            "reference_binding_mismatch",
            "workflow_sha does not match the dispatched candidate revision",
        )
    lane = _mapping(lane_identity)
    if lane.get("lane") not in QUALIFICATION_FIRST_STAGE_LANES:
        add(
            "lane_not_authorized",
            "reference-bound comparison is only authorized on the schedule, "
            "manual_dispatch or release first-stage lanes",
        )
    document.update({
        "candidate_sha": candidate_sha,
        "workflow_sha": workflow_sha,
        "lane": lane.get("lane"),
        "event_name": lane.get("event_name"),
        "lane_ref": lane.get("ref"),
        "lane_identity": dict(lane),
        "status": "invalid" if problems else "valid",
        "problems": problems,
    })
    return document, problems


def _binding_reason(
    problems: Sequence[Mapping[str, Any]],
) -> tuple[str, str]:
    codes = {str(problem.get("code") or "") for problem in problems}
    unavailable_codes = {
        "reference_unverified",
        "reference_provenance_missing",
        "reference_digest_invalid",
    }
    if codes & unavailable_codes:
        return (
            "reference_binding_unavailable",
            "the protected reference baseline provenance is unavailable or "
            "unverifiable; the bound comparison cannot pass",
        )
    return (
        "reference_binding_mismatch",
        "the comparison revision, lane, manifest, reference or arm evidence "
        "does not match the protected reference binding",
    )


def _qualification_cell_evidence(
    cell_doc: Mapping[str, Any],
) -> dict[str, Any]:
    """Return bounded per-cell runner evidence retained beside the comparison."""
    metrics = _mapping(cell_doc.get("metrics"))
    timings = _mapping(cell_doc.get("timings"))
    targets = metrics.get("targets")
    oracles = cell_doc.get("oracles")
    noise = cell_doc.get("noise")
    uncertainty = timings.get("uncertainty")
    cleanup = cell_doc.get("cleanup")
    failures = cell_doc.get("failures")
    blockers = cell_doc.get("blockers")
    return {
        "status": cell_doc.get("status")
        if isinstance(cell_doc.get("status"), str)
        else None,
        "cell_kind": (
            cell_doc.get("cell_kind")
            if isinstance(cell_doc.get("cell_kind"), str)
            else None
        ),
        "metrics": {
            "targets": copy.deepcopy(targets) if isinstance(targets, Mapping) else {}
        },
        "oracles": copy.deepcopy(oracles) if isinstance(oracles, Mapping) else {},
        "noise": copy.deepcopy(noise) if isinstance(noise, Mapping) else {},
        "uncertainty": (
            copy.deepcopy(uncertainty) if isinstance(uncertainty, Mapping) else {}
        ),
        "cleanup": copy.deepcopy(cleanup) if isinstance(cleanup, Mapping) else {},
        "failures": (
            copy.deepcopy(list(failures)) if isinstance(failures, (list, tuple)) else []
        ),
        "blockers": (
            copy.deepcopy(list(blockers)) if isinstance(blockers, (list, tuple)) else []
        ),
    }


def _qualification_evidence(
    base_run: Mapping[str, Any] | None,
    candidate_run: Mapping[str, Any] | None,
    reference_binding: Mapping[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Retain per-cell runner targets, oracles, uncertainty and cleanup proof."""
    if not isinstance(base_run, Mapping) and not isinstance(candidate_run, Mapping):
        return None
    arms: dict[str, dict[str, Any]] = {}
    for label, document in (("base", base_run), ("candidate", candidate_run)):
        if not isinstance(document, Mapping):
            arms[label] = {
                "available": False,
                "revision_sha": None,
                "cells": {},
                "cleanup": {},
            }
            continue
        cells: dict[str, Any] = {}
        raw_cells = document.get("cells")
        if isinstance(raw_cells, list):
            for cell in raw_cells:
                if isinstance(cell, Mapping) and isinstance(cell.get("cell"), str):
                    cells[cell["cell"]] = _qualification_cell_evidence(cell)
        cleanup = document.get("cleanup")
        arms[label] = {
            "available": True,
            "revision_sha": _mapping(document.get("revisions")).get("revision_sha"),
            "manifest_path": (
                document.get("manifest_path")
                if isinstance(document.get("manifest_path"), str)
                else None
            ),
            "manifest_sha256": (
                document.get("manifest_sha256")
                if isinstance(document.get("manifest_sha256"), str)
                else None
            ),
            "cells": cells,
            "cleanup": copy.deepcopy(cleanup) if isinstance(cleanup, Mapping) else {},
        }
    evidence: dict[str, Any] = {
        "schema_version": QUALIFICATION_EVIDENCE_SCHEMA_VERSION,
        "arms": arms,
        "capacity_claim": "none",
    }
    if reference_binding is not None:
        evidence["reference_sha256"] = reference_binding.get("reference_sha256")
        evidence["base_sha"] = reference_binding.get("base_sha")
        evidence["candidate_sha"] = reference_binding.get("candidate_sha")
        evidence["workflow_sha"] = reference_binding.get("workflow_sha")
        evidence["manifest"] = {
            "path": reference_binding.get("manifest_path"),
            "sha256": reference_binding.get("manifest_sha256"),
        }
    return evidence


def _arm_binding_problems(
    base_doc: Mapping[str, Any] | None,
    candidate_doc: Mapping[str, Any] | None,
    binding: Mapping[str, Any],
) -> tuple[list[dict[str, str]], dict[str, str]]:
    """Validate both arm result documents against the reference binding."""
    problems: list[dict[str, str]] = []
    run_context: dict[str, str] = {}

    def add(detail: str) -> None:
        problems.append({"code": "arm_binding_mismatch", "detail": detail})

    def numeric(value: Any) -> str | None:
        if isinstance(value, int) and not isinstance(value, bool) and value > 0:
            return str(value)
        if isinstance(value, str) and value.isdigit() and value:
            return value
        return None

    expected_arms = (
        ("base", base_doc, binding.get("base_sha")),
        ("candidate", candidate_doc, binding.get("candidate_sha")),
    )
    for label, document, expected_revision in expected_arms:
        if not isinstance(document, Mapping):
            add(f"{label} arm result document is missing")
            continue
        if document.get("mode") != "first-stage":
            add(f"{label} arm result mode is not first-stage")
        revisions = _mapping(document.get("revisions"))
        if revisions.get("revision_sha") != expected_revision:
            add(f"{label} arm revision does not match the bound revision")
        if revisions.get("workflow_sha") != binding.get("workflow_sha"):
            add(f"{label} arm workflow revision does not match the workflow SHA")
        if _mapping(revisions.get("lane_identity")) != _mapping(
            binding.get("lane_identity")
        ):
            add(f"{label} arm lane identity does not match the bound lane")
        if document.get("manifest_path") != binding.get("manifest_path"):
            add(f"{label} arm manifest path does not match the bound manifest")
        if document.get("manifest_sha256") != binding.get("manifest_sha256"):
            add(f"{label} arm manifest digest does not match the bound manifest")
        manifest_binding = _mapping(document.get("manifest_binding"))
        if not manifest_binding:
            add(f"{label} arm result lacks manifest binding evidence")
        else:
            if manifest_binding.get("checked_out_revision_sha") != expected_revision:
                add(
                    f"{label} arm manifest binding revision does not match the "
                    "bound revision"
                )
            if manifest_binding.get("workflow_sha") != binding.get("workflow_sha"):
                add(
                    f"{label} arm manifest binding workflow revision does not "
                    "match the workflow SHA"
                )
            if manifest_binding.get("manifest_path") != binding.get("manifest_path"):
                add(f"{label} arm manifest binding path does not match")
            if manifest_binding.get("manifest_sha256") != binding.get(
                "manifest_sha256"
            ):
                add(f"{label} arm manifest binding digest does not match")
        arm_reference = _mapping(document.get("reference_binding"))
        if arm_reference:
            if arm_reference.get("base_sha") != binding.get("base_sha"):
                add(f"{label} arm reference binding base revision does not match")
            if arm_reference.get("reference_sha256") != binding.get("reference_sha256"):
                add(f"{label} arm reference digest does not match")
        github = _mapping(document.get("github"))
        run_id = numeric(github.get("run_id"))
        run_attempt = numeric(github.get("run_attempt"))
        if run_id is None or run_attempt is None:
            add(f"{label} arm result lacks numeric run/attempt identity")
        if github.get("event_name") != binding.get("event_name"):
            add(f"{label} arm event name does not match the bound event")
        if github.get("sha") != binding.get("workflow_sha"):
            add(f"{label} arm dispatched SHA does not match the workflow SHA")
        observed_ref = github.get("ref")
        if not isinstance(observed_ref, str) or not observed_ref.strip():
            add(f"{label} arm result lacks the observed lane ref")
        bound_ref = binding.get("lane_ref")
        if isinstance(bound_ref, str) and bound_ref and observed_ref != bound_ref:
            add(f"{label} arm observed ref does not match the bound lane ref")
        if run_id is not None and run_attempt is not None:
            if not run_context:
                run_context = {
                    "run_id": run_id,
                    "run_attempt": run_attempt,
                    "ref": str(observed_ref or ""),
                }
            elif (
                run_context["run_id"] != run_id
                or run_context["run_attempt"] != run_attempt
                or run_context["ref"] != str(observed_ref or "")
            ):
                add("base and candidate arm run/attempt/ref identities differ")
    return problems, run_context


def _binding_failure_report(
    *,
    reference: ProtectedReference,
    candidate_sha: str,
    base_sha: str,
    lane_identity: Mapping[str, Any],
    envelope: Envelope,
    binding: Mapping[str, Any] | None,
    problems: Sequence[Mapping[str, Any]],
    reason_code: str,
    reason: str,
    base_doc: Mapping[str, Any] | None = None,
    candidate_doc: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    report = _empty_report(
        workload_id=FIXTURE_ID,
        candidate_sha=candidate_sha,
        base_sha=base_sha,
        lane_identity=lane_identity,
        envelope=envelope,
        reference=reference,
    )
    report["coverage"] = _coverage_report(())
    report["target_verdict"] = _target_verdict(
        reference, None, (), reference_valid=reference.verified
    )
    binding_document = (
        dict(binding)
        if isinstance(binding, Mapping)
        else {"schema_version": REFERENCE_BINDING_SCHEMA_VERSION}
    )
    binding_document["status"] = "invalid"
    binding_document["problems"] = [dict(problem) for problem in problems]
    report["reference_binding"] = binding_document
    if envelope.name == APPROVED_FIRST_STAGE_ENVELOPE.name:
        evidence = _qualification_evidence(base_doc, candidate_doc, binding_document)
        if evidence is not None:
            report["qualification_evidence"] = evidence
    return _finalize_report(
        report,
        verdict=RegressionVerdict.FAIL,
        reason_code=reason_code,
        reason=reason,
        noise_status="unavailable",
    )


def _requires_reference_bound_comparison(
    envelope: Envelope, lane: Mapping[str, Any]
) -> bool:
    return (
        envelope.name == APPROVED_FIRST_STAGE_ENVELOPE.name
        and lane.get("lane") in QUALIFICATION_FIRST_STAGE_LANES
    )


def _empty_report(
    *,
    workload_id: str,
    candidate_sha: str,
    base_sha: str | None,
    lane_identity: Mapping[str, Any] | None,
    envelope: Envelope,
    reference: ProtectedReference,
) -> dict[str, Any]:
    publication_advisory = _publication_stage_advisory(envelope)
    return {
        "schema_version": REPORT_SCHEMA_VERSION,
        "policy_version": POLICY_VERSION,
        "generated_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "policy": {
            "noise_max_drift_fraction": NOISE_MAX_DRIFT_FRACTION,
            "noise_thresholds": {
                "application_envelope": envelope.name,
                "envelope_noise_max_drift_fraction": (
                    envelope.noise_max_drift_fraction
                ),
                "reference_rule": NOISE_MAX_DRIFT_FRACTION,
                "pr_bounded": PR_ENVELOPE_NOISE_MAX_DRIFT_FRACTION,
                "basis": (
                    "envelope-aware noise threshold (PERF-R19/PERF-R20 Tech "
                    "Lead design calibration under the Product Owner "
                    "regression-detection requirement, 2026-12-22)"
                ),
                "source": NOISE_RULE_SOURCE,
            },
            "regression_max_slowdown_fraction": REGRESSION_MAX_SLOWDOWN_FRACTION,
            "shape_timing_boundary": (
                "median delta > +10% gates the shape regression verdict; p95 "
                "stays reported supporting evidence and the absolute "
                "dia_200ms_p95 target verdict is computed from p95 and stays "
                "separate (affects_gate: false)"
            ),
            "min_p95_samples": MIN_P95_SAMPLES,
            "p95_method": P95_METHOD,
            "single_observation_cells": sorted(SINGLE_OBSERVATION_CELLS),
            "max_confirmation_reruns": envelope.max_confirmation_reruns,
            "resource_counter_boundary": (
                "relative > +10% for every counter; CPU-percent counters "
                "(resource_peaks.<service>.peak_cpu_percent, unit percent) also "
                "require an absolute increase greater than "
                f"{CPU_PERCENT_ABSOLUTE_FLOOR_PERCENT_POINTS:.1f} percentage points; "
                "memory counters (resource_peaks.<service>.peak_memory_mib, "
                "unit MiB) also require an absolute increase greater than "
                f"{MEMORY_MIB_ABSOLUTE_FLOOR_MIB:.1f} MiB"
            ),
            "cpu_percent_absolute_floor_percentage_points": (
                CPU_PERCENT_ABSOLUTE_FLOOR_PERCENT_POINTS
            ),
            "memory_mib_absolute_floor_mib": MEMORY_MIB_ABSOLUTE_FLOOR_MIB,
            "publication_stage_boundary": (
                "same approved +10% relative boundary on noise-stable comparisons; "
                "single-observation publication-stage deltas are "
                "advisory/non-gating on pr_bounded and stay gating on "
                "first_stage_approved; rejected/unavailable stage timings are "
                "reported_only"
            ),
            "publication_stage_advisory": publication_advisory,
            "publication_stage_advisory_source": (
                PUBLICATION_STAGE_ADVISORY_SOURCE if publication_advisory else None
            ),
            "regression_confirmation": {
                "allowed": _regression_confirmation_allowed(envelope),
                "envelope": envelope.name,
                "max_attempts": min(
                    REGRESSION_CONFIRMATION_MAX_ATTEMPTS,
                    1 + max(0, envelope.max_confirmation_reruns),
                ),
                "trigger": REGRESSION_CONFIRMATION_TRIGGER_REASON,
                "trigger_rule": (
                    "pr_bounded matched-base comparison only: attempt 1 "
                    "unchanged; attempt 2 only on a noise-stable matched "
                    "boundary regression with all hard checks passing and "
                    "remaining wall budget covering attempt-1 elapsed plus "
                    f"{REGRESSION_CONFIRMATION_BUDGET_SAFETY_MARGIN_SECONDS:.0f}s "
                    "safety margin; a gating fixed-reference regression on "
                    "attempt 1 is an independent veto and is never retried; "
                    "never more than two attempts total and only one rerun "
                    "kind per run; PERF-R27 re-entry: when a full attempt 2 "
                    "cannot fit the unchanged 900 s envelope, attempt 2 "
                    "measures only the cells that exceeded in attempt 1 "
                    "(attempt 1 unchanged; both cells when attempt 1 exceeded "
                    "in both) in [candidate, base] order on fresh isolated "
                    "stacks with the same comparators, thresholds, sample "
                    "counts and warmups, and the budget estimate scales the "
                    "attempt-1 elapsed by the narrowed/attempt-1 cell ratio "
                    "(rounded up) plus the unchanged reserve; a narrowed "
                    "refusal stays fail-closed"
                ),
                "arm_order": {
                    "attempt_1": ["base", "candidate"],
                    "attempt_2": ["candidate", "base"],
                },
                "adjudication": (
                    "shape pair combined_ratio = sqrt((1+r1)*(1+r2)) against "
                    "the unchanged strict > +10% boundary with rescission "
                    "recorded; gated counters confirmed only when the same "
                    "counter exceeds its unchanged boundary (including the CPU "
                    "5.0 pp and memory 32.0 MiB floors where applicable) in "
                    "both attempts; under the narrowed attempt 2 only "
                    "attempt-1 exceedances are confirmation targets and "
                    "non-exceeded scenarios, shapes and counters are recorded "
                    "not re-measured with their attempt-1 disposition "
                    "standing; any confirmed shape/counter -> regression, "
                    "all rescinded with both attempts valid and no gating "
                    "fixed-reference regression on attempt 2 -> pass (a "
                    "gating fixed-reference regression on attempt 2 confirms "
                    "regression and is never rescinded under PERF-R18/R22), "
                    "any invalid/noise-rejected/unavailable/missing/environment/"
                    "routing/budget/hard-check failure -> typed no-pass, never "
                    "a pass"
                ),
                "source": REGRESSION_CONFIRMATION_SOURCE,
            },
            "capacity_claim": "none",
            "initial_reference_semantics": True,
        },
        "workload": {
            "id": workload_id,
            "fixture_id": FIXTURE_ID,
            "manifest_path": MANIFEST_REL_PATH,
            "manifest_sha256": REFERENCE_IDENTITY_PIN["manifest_sha256"],
            "recipe_name": RECIPE_NAME,
            "recipe_sha256": RECIPE_SHA256,
        },
        "reference_identity": reference.to_report(),
        "revisions": {
            "candidate_sha": candidate_sha,
            "base_sha": base_sha,
            "reference_revision": RECORDED_REFERENCE_REVISION,
            "lane_identity": normalize_lane_identity(lane_identity),
        },
        "envelope": envelope.to_dict(),
        "artifact_policy": {
            "retention_days": ARTIFACT_RETENTION_DAYS,
            "bounded_bytes": ARTIFACT_MAX_BYTES,
            "sanitized": True,
            "no_credentials": True,
            "no_raw_samples": True,
            "no_absolute_host_paths": True,
        },
        "capacity_claim": "none",
        "coverage": [],
        "routing": None,
        "comparisons": {},
        "environment": {},
        "cleanup": {},
        "arm_evidence": {"valid": None, "problems": []},
        "regression_confirmation": _empty_regression_confirmation(envelope),
        "confirmation_rerun": {
            "attempted": False,
            "allowed": envelope.max_confirmation_reruns > 0,
            "max_reruns": envelope.max_confirmation_reruns,
            "reason": "not_evaluated",
        },
        "harness_retry": _empty_harness_retry(envelope),
        "regression_verdict": {
            "status": RegressionVerdict.UNAVAILABLE.value,
            "reason_code": "not_evaluated",
            "reason": "comparison not evaluated",
            "noise_status": "unavailable",
            "revisions": {
                "candidate_sha": candidate_sha,
                "base_sha": base_sha,
                "reference_revision": RECORDED_REFERENCE_REVISION,
            },
            "reference_identity": (
                reference.identity.to_dict() if reference.identity else None
            ),
            "gate_passed": False,
            "exit_code": EXIT_UNAVAILABLE,
        },
        "target_verdict": {},
        "exit_code": EXIT_UNAVAILABLE,
    }


def _finalize_report(
    report: dict[str, Any],
    *,
    verdict: RegressionVerdict,
    reason_code: str,
    reason: str,
    noise_status: str,
    rerun_eligible: bool = False,
) -> dict[str, Any]:
    exit_code = report_exit_code(verdict, reason_code)
    report["regression_verdict"] = {
        **report.get("regression_verdict", {}),
        "status": verdict.value,
        "reason_code": reason_code,
        "reason": reason,
        "noise_status": noise_status,
        "gate_passed": verdict
        in (RegressionVerdict.PASS, RegressionVerdict.SKIP_NON_IMPACT)
        and reason_code != "envelope_not_authorized",
        "exit_code": exit_code,
        "rerun_eligible": rerun_eligible,
    }
    report["exit_code"] = exit_code
    sanitized = _sanitize_value(report)
    return sanitized if isinstance(sanitized, dict) else dict(report)


def evaluate_comparison(
    *,
    candidate_run: Mapping[str, Any] | None,
    base_run: Mapping[str, Any] | None,
    reference: ProtectedReference,
    candidate_sha: str,
    base_sha: str | None,
    workload_id: str = FIXTURE_ID,
    envelope: Envelope = BOUNDED_PR_ENVELOPE,
    lane_identity: Mapping[str, Any] | None = None,
    routing: RoutingResult | None = None,
    selected_cells: Sequence[str] | None = None,
    confirmation_rerun: Mapping[str, Any] | None = None,
    deterministic_checks_passed: bool = True,
    reference_binding: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Evaluate matched base/candidate and fixed-reference comparisons.

    Emits two independent verdict objects: ``regression_verdict`` and absolute
    ``target_verdict``. The reference identity is checked first and fails
    closed as ``invalid_reference``. On the bound first-stage lanes the
    protected-reference binding and the retained per-cell runner evidence are
    carried beside the comparison verdicts.
    """
    if not candidate_sha or not _REVISION_RE.fullmatch(candidate_sha):
        raise UsageError("candidate_sha must be an exact 40-hex revision SHA")
    if base_sha is not None and not _REVISION_RE.fullmatch(base_sha):
        raise UsageError("base_sha must be an exact 40-hex revision SHA")
    if workload_id != FIXTURE_ID:
        raise UsageError(
            "workload identity must match the pinned first-stage fixture identity"
        )
    if envelope.name not in ENVELOPES:
        raise UsageError("unsupported envelope")

    report = _empty_report(
        workload_id=workload_id,
        candidate_sha=candidate_sha,
        base_sha=base_sha,
        lane_identity=lane_identity,
        envelope=envelope,
        reference=reference,
    )
    if reference_binding is not None:
        report["reference_binding"] = copy.deepcopy(dict(reference_binding))
    if envelope.name == APPROVED_FIRST_STAGE_ENVELOPE.name:
        evidence = _qualification_evidence(base_run, candidate_run, reference_binding)
        if evidence is not None:
            report["qualification_evidence"] = evidence
    if confirmation_rerun is not None:
        report["confirmation_rerun"] = dict(confirmation_rerun)

    if not reference.verified:
        report["coverage"] = _coverage_report(())
        report["target_verdict"] = _target_verdict(
            reference, None, (), reference_valid=False
        )
        return _finalize_report(
            report,
            verdict=RegressionVerdict.INVALID_REFERENCE,
            reason_code="invalid_reference",
            reason="; ".join(
                f"{problem.code}: {problem.detail}"
                for problem in reference.identity_problems
            )
            or "protected reference identity is not verified",
            noise_status="unavailable",
        )

    if routing is not None:
        report["routing"] = routing.to_dict()
        if routing.decision is RouteDecision.INVALID_ROUTING:
            report["target_verdict"] = _target_verdict(
                reference, None, (), reference_valid=True
            )
            return _finalize_report(
                report,
                verdict=RegressionVerdict.FAIL,
                reason_code="invalid_routing",
                reason=routing.reason,
                noise_status="unavailable",
            )
        if routing.decision is RouteDecision.RUNTIME_SKIP_NON_IMPACT:
            report["coverage"] = _coverage_report(())
            report["target_verdict"] = _target_verdict(
                reference, None, (), reference_valid=True
            )
            if not deterministic_checks_passed:
                return _finalize_report(
                    report,
                    verdict=RegressionVerdict.FAIL,
                    reason_code="deterministic_checks_failed",
                    reason=(
                        "a non-impact runtime skip does not skip deterministic "
                        "guards; deterministic checks failed"
                    ),
                    noise_status="unavailable",
                )
            return _finalize_report(
                report,
                verdict=RegressionVerdict.SKIP_NON_IMPACT,
                reason_code=routing.reason_code,
                reason=routing.reason,
                noise_status="not_applicable",
            )

    required_cells = tuple(selected_cells or envelope.cells)
    if not required_cells or any(cell not in envelope.cells for cell in required_cells):
        report["target_verdict"] = _target_verdict(
            reference, None, (), reference_valid=True
        )
        report["coverage"] = _coverage_report(())
        return _finalize_report(
            report,
            verdict=RegressionVerdict.UNAVAILABLE,
            reason_code="envelope_not_authorized",
            reason=(
                "selected scenarios are outside the approved bounded envelope; "
                "heavier coverage requires a separately PO-authorized envelope"
            ),
            noise_status="unavailable",
        )

    try:
        candidate_snapshot = normalize_run(candidate_run)
        base_snapshot = normalize_run(base_run)
    except RunDocumentError as error:
        report["target_verdict"] = _target_verdict(
            reference, None, required_cells, reference_valid=True
        )
        report["coverage"] = _coverage_report(required_cells)
        return _finalize_report(
            report,
            verdict=RegressionVerdict.FAIL,
            reason_code="invalid_run_document",
            reason=str(error),
            noise_status="unavailable",
        )
    if candidate_snapshot is None:
        report["target_verdict"] = _target_verdict(
            reference, None, required_cells, reference_valid=True
        )
        report["coverage"] = _coverage_report(required_cells)
        return _finalize_report(
            report,
            verdict=RegressionVerdict.FAIL,
            reason_code="missing_required_measurement",
            reason=(
                "candidate run result is missing; missing required evidence is "
                "never a pass"
            ),
            noise_status="unavailable",
        )
    if base_snapshot is None:
        report["coverage"] = _coverage_report(required_cells)
        report["target_verdict"] = _target_verdict(
            reference, candidate_snapshot, required_cells, reference_valid=True
        )
        return _finalize_report(
            report,
            verdict=RegressionVerdict.FAIL,
            reason_code="missing_required_measurement",
            reason=(
                "matched base/candidate comparison requires the base arm result; "
                "missing required evidence is not a pass"
            ),
            noise_status="unavailable",
        )
    arm_problems = [
        *_arm_evidence_problems(
            candidate_snapshot,
            arm="candidate",
            expected_revision=candidate_sha,
            required_cells=required_cells,
        ),
        *_arm_evidence_problems(
            base_snapshot,
            arm="base",
            expected_revision=base_sha or "",
            required_cells=required_cells,
        ),
    ]
    if arm_problems:
        reason_code, reason = _arm_evidence_reason(arm_problems)
        report["coverage"] = _coverage_report(required_cells)
        report["target_verdict"] = _target_verdict(
            reference, None, required_cells, reference_valid=True
        )
        report["cleanup"] = {
            "base_passed": base_snapshot.cleanup.get("passed"),
            "candidate_passed": candidate_snapshot.cleanup.get("passed"),
            "cell_cleanup_proved": all(
                _cell_cleanup_passed(candidate_snapshot.cells.get(cell, {})) is True
                for cell in required_cells
                if cell in candidate_snapshot.cells
            ),
        }
        report["arm_evidence"] = {"valid": False, "problems": arm_problems}
        return _finalize_report(
            report,
            verdict=RegressionVerdict.FAIL,
            reason_code=reason_code,
            reason=reason,
            noise_status="unavailable",
        )
    report["arm_evidence"] = {"valid": True, "problems": []}

    matched_outcomes: list[_CellOutcome] = []
    reference_outcomes: list[_CellOutcome] = []
    for cell in required_cells:
        base_doc = base_snapshot.cells.get(cell)
        candidate_doc = candidate_snapshot.cells.get(cell)
        cell_status = _mapping(candidate_doc).get("status") if candidate_doc else None
        if isinstance(cell_status, str) and cell_status == "not_selected":
            reference_outcomes.append(
                _CellOutcome(
                    cell=cell,
                    verdict=CellVerdict.NOT_SELECTED,
                    reason_codes=["cell_not_selected_in_bounded_lane"],
                    failures=[],
                    noise={},
                    correctness={},
                    shapes=[],
                    counters=[],
                    publication=[],
                    missing=[],
                )
            )
            matched_outcomes.append(reference_outcomes[-1])
            continue
        matched_outcomes.append(
            _compare_matched_cell(cell, base_doc, candidate_doc, envelope)
        )
        reference_outcomes.append(
            _compare_reference_cell(cell, reference, candidate_doc, envelope)
        )

    matched_verdict, matched_reason = _aggregate_verdicts(matched_outcomes)
    reference_verdict, reference_reason = _aggregate_verdicts(reference_outcomes)
    fixed_reference_advisory = reference.fixed_reference_advisory()
    matched_section = _comparison_section(
        outcomes=matched_outcomes,
        kind="matched_base_candidate",
        revisions={
            "candidate_sha": candidate_sha,
            "base_sha": base_sha,
            "reference_revision": RECORDED_REFERENCE_REVISION,
        },
    )
    reference_section = _comparison_section(
        outcomes=reference_outcomes,
        kind="fixed_reference",
        revisions={
            "candidate_sha": candidate_sha,
            "base_sha": base_sha,
            "reference_revision": RECORDED_REFERENCE_REVISION,
        },
        extra={
            "reference_comparison_permitted": reference.comparison_permitted,
            "reference_noise_summary": {
                "comparison_permitted": reference.noise_summary.get(
                    "comparison_permitted"
                ),
                "statuses": reference.noise_summary.get("statuses"),
                "rejected_cells": reference.noise_summary.get("rejected_cells"),
                "stable_cells": reference.noise_summary.get("stable_cells"),
            },
            "gating": fixed_reference_advisory is None,
            "advisory_exception": fixed_reference_advisory,
        },
    )
    report["comparisons"] = {
        "matched_base": matched_section,
        "fixed_reference": reference_section,
    }
    base_env = _run_environment_snapshot(base_snapshot)
    candidate_env = _run_environment_snapshot(candidate_snapshot)
    reference_env = _reference_environment_snapshot(reference.measured)
    report["environment"] = {
        "matched_base": {
            **compare_environments(base_env, candidate_env),
            "base": base_env,
            "candidate": candidate_env,
        },
        "fixed_reference": {
            **compare_environments(reference_env, candidate_env),
            "reference": reference_env,
            "candidate": candidate_env,
        },
    }
    report["coverage"] = _coverage_report(required_cells)
    report["cleanup"] = {
        "base_passed": base_snapshot.cleanup.get("passed"),
        "candidate_passed": candidate_snapshot.cleanup.get("passed"),
        "cell_cleanup_proved": all(
            _cell_cleanup_passed(candidate_snapshot.cells.get(cell, {})) is True
            for cell in required_cells
            if cell in candidate_snapshot.cells
        ),
    }
    report["target_verdict"] = _target_verdict(
        reference,
        candidate_snapshot,
        required_cells,
        reference_valid=True,
    )

    cleanup_failures = [
        outcome
        for outcome in matched_outcomes
        if any(item["code"].endswith("cleanup_failed") for item in outcome.failures)
    ]
    run_cleanup_failed = candidate_snapshot.cleanup.get("passed") is False or (
        base_snapshot.cleanup.get("passed") is False
    )
    matched_reasons = [
        code for outcome in matched_outcomes for code in outcome.reason_codes
    ]
    # Bounded fixed-reference gating exception (task 528; Product Owner
    # decision, 2026-12-21): while the verified protected reference does not
    # permit comparison, an inconclusive fixed-reference comparison is advisory
    # and non-gating. Reference FAIL/UNAVAILABLE and every matched check still
    # gate, so no active check is disabled or weakened.
    reference_is_advisory = (
        fixed_reference_advisory is not None
        and reference_verdict is CellVerdict.INCONCLUSIVE
    )
    gating_reference_verdict = (
        CellVerdict.PASS if reference_is_advisory else reference_verdict
    )

    # Overall aggregation: correctness/resource failure > regression >
    # inconclusive/unavailable > pass. A target miss never drives the gate.
    if (
        run_cleanup_failed
        or any(
            code
            in ("cleanup_failed", "candidate_cleanup_failed", "base_cleanup_failed")
            for code in matched_reasons
        )
        or cleanup_failures
    ):
        verdict = RegressionVerdict.FAIL
        reason_code = "cleanup_failed"
        reason = "resource cleanup proof failed for a required arm"
        noise_status = "unavailable"
        rerun_eligible = False
    elif (
        matched_verdict is CellVerdict.FAIL
        or gating_reference_verdict is CellVerdict.FAIL
    ):
        verdict = RegressionVerdict.FAIL
        failing = (
            matched_outcomes
            if matched_verdict is CellVerdict.FAIL
            else reference_outcomes
        )
        failure_codes = [
            code
            for outcome in failing
            if outcome.verdict is CellVerdict.FAIL
            for code in outcome.reason_codes
            if code
            in (
                "correctness_failed",
                "cleanup_failed",
                "resource_bound_exceeded",
                "cell_status_failed",
                "missing_required_measurement",
                "cell_not_selected_in_bounded_lane",
                "invalid_reference",
            )
        ]
        if "invalid_reference" in failure_codes:
            verdict = RegressionVerdict.INVALID_REFERENCE
            reason_code = "reference_cell_correctness_failed"
            reason = "protected reference cell correctness or cleanup is not proved"
        elif "resource_bound_exceeded" in failure_codes:
            reason_code = "resource_bound_exceeded"
            reason = "candidate exceeded the approved envelope scratch bound"
        elif "correctness_failed" in failure_codes:
            reason_code = "correctness_failed"
            reason = "an arm failed exact-oracle correctness; timing never overrides correctness"
        elif "cleanup_failed" in failure_codes:
            reason_code = "cleanup_failed"
            reason = "resource cleanup proof failed for a required arm"
        elif "missing_required_measurement" in failure_codes or (
            "cell_not_selected_in_bounded_lane" in failure_codes
        ):
            reason_code = "missing_required_measurement"
            reason = (
                "required measurement or selected scenario evidence is missing; "
                "missing required evidence is a failure"
            )
        else:
            reason_code = "cell_failure"
            reason = "a required comparison cell failed"
        noise_status = (
            "rejected" if "noise_rejected" in matched_reasons else "unavailable"
        )
        rerun_eligible = False
    elif (
        matched_verdict is CellVerdict.REGRESSION
        or gating_reference_verdict is CellVerdict.REGRESSION
    ):
        verdict = RegressionVerdict.REGRESSION
        reason_code = "regression_boundary_exceeded"
        sources = []
        if matched_verdict is CellVerdict.REGRESSION:
            sources.append("matched_base")
        if gating_reference_verdict is CellVerdict.REGRESSION:
            sources.append("fixed_reference")
        reason = (
            "noise-stable comparison exceeded the approved +10% regression "
            f"boundary ({', '.join(sources)})"
        )
        noise_status = "stable"
        rerun_eligible = False
    elif (
        matched_verdict in (CellVerdict.INCONCLUSIVE, CellVerdict.UNAVAILABLE)
        or gating_reference_verdict
        in (CellVerdict.INCONCLUSIVE, CellVerdict.UNAVAILABLE)
        or matched_verdict is CellVerdict.NOT_SELECTED
        or gating_reference_verdict is CellVerdict.NOT_SELECTED
    ):
        gating_outcomes = [
            *matched_outcomes,
            *(() if reference_is_advisory else reference_outcomes),
        ]
        failing_codes = [
            code
            for outcome in gating_outcomes
            if outcome.verdict
            in (
                CellVerdict.INCONCLUSIVE,
                CellVerdict.UNAVAILABLE,
                CellVerdict.NOT_SELECTED,
            )
            for code in outcome.reason_codes
        ]
        if (
            matched_verdict is CellVerdict.UNAVAILABLE
            or gating_reference_verdict is CellVerdict.UNAVAILABLE
        ):
            verdict = RegressionVerdict.UNAVAILABLE
        else:
            verdict = RegressionVerdict.INCONCLUSIVE
        # Priority of typed reasons.
        for candidate_code in (
            "reference_comparison_not_permitted",
            "reference_cell_noise_rejected",
            "reference_cell_noise_not_stable",
            "noise_rejected",
            "noise_unavailable",
            "environment_drift",
            "insufficient_samples",
            "missing_required_measurement",
            "cell_not_selected_in_bounded_lane",
            "required_evidence_unavailable",
        ):
            if candidate_code in failing_codes:
                reason_code = candidate_code
                break
        else:
            reason_code = (
                matched_reason
                if matched_verdict not in (CellVerdict.PASS,)
                else reference_reason
            )
        if reason_code == "reference_comparison_not_permitted":
            reason = (
                "the protected reference is initial/noise-rejected "
                "(comparison_permitted is false and recorded read cells are "
                "rejected); the fixed-reference comparison is inconclusive/no-pass "
                "and its recorded values are never treated as calibrated thresholds"
            )
        elif reason_code == "noise_rejected":
            reason = (
                "noise drift exceeded the approved envelope noise rule "
                f"({envelope.noise_max_drift_fraction:.0%} A/A or host-drift on "
                f"envelope {envelope.name}; PERF-R19/PERF-R20 Tech Lead design "
                "under the Product Owner regression-detection requirement); a "
                "verdict is never derived from a rejected comparison"
            )
        elif reason_code == "noise_unavailable":
            reason = "noise evidence is unavailable; comparison is not permitted"
        elif reason_code == "environment_drift":
            reason = "environment drift was detected between the compared arms"
        elif reason_code in ("insufficient_samples", "missing_required_measurement"):
            reason = "required measurement is missing or below the valid sample floor"
        elif reason_code == "cell_not_selected_in_bounded_lane":
            reason = "a required scenario cell was not selected in the bounded lane"
        elif reason_code == "reference_cell_noise_rejected":
            reason = "the recorded reference cell is noise-rejected; comparison is not permitted"
        else:
            reason = "required comparison evidence is inconclusive or unavailable"
        noise_status = (
            "rejected"
            if "noise_rejected" in failing_codes
            else (
                "inconclusive"
                if reason_code.startswith("reference_")
                else "unavailable"
            )
        )
        rerun_eligible = any(code in _RERUN_ELIGIBLE_REASONS for code in failing_codes)
    else:
        verdict = RegressionVerdict.PASS
        reason_code = "within_regression_boundary"
        if fixed_reference_advisory is not None:
            reason = (
                "the matched base/candidate comparison is noise-stable and within "
                "the approved +10% regression boundary, with exact oracles and "
                "cleanup passed; the fixed-reference comparison is advisory and "
                "non-gating while the protected reference does not permit "
                "comparison (reference_comparison_not_permitted)"
            )
        else:
            reason = (
                "every required comparison is noise-stable and within the approved "
                "+10% regression boundary, with exact oracles and cleanup passed"
            )
        noise_status = "stable"
        rerun_eligible = False
    return _finalize_report(
        report,
        verdict=verdict,
        reason_code=reason_code,
        reason=reason,
        noise_status=noise_status,
        rerun_eligible=rerun_eligible,
    )


# --- Runner invocation and bounded orchestration ----------------------------


RunnerInvoker = Callable[[Sequence[str], Path, float], tuple[int, str, str]]
ResultReader = Callable[[Path], Mapping[str, Any] | None]

# Sentinel return codes for invocation failures that are not runner exit codes.
RUNNER_TIMEOUT_RETURNCODE = 124
RUNNER_INVOCATION_ERROR_RETURNCODE = 127


def _normalize_runner_policy(value: Any) -> str:
    if not isinstance(value, str):
        raise UsageError("--runner-policy must be hosted or local")
    policy = value.strip().lower()
    if policy not in ("hosted", "local"):
        raise UsageError("--runner-policy must be hosted or local")
    return policy


def normalize_lane_identity(lane_identity: Mapping[str, Any] | None) -> dict[str, Any]:
    """Validate and normalize the lane identity with the runner's own validator.

    Only ``pull_request`` carries base/head/merge revision identity; schedule
    and release carry the declared ref/event only; manual_dispatch carries no
    identity fields. The returned mapping is the same normalized shape the
    runner records in ``revisions.lane_identity``.
    """
    payload: Mapping[str, Any] = {} if lane_identity is None else lane_identity
    if not isinstance(payload, Mapping):
        raise UsageError("lane identity must be a mapping")
    unknown = sorted(set(payload) - _LANE_IDENTITY_FIELDS)
    if unknown:
        raise UsageError(
            "lane identity carries unsupported fields: "
            + ", ".join(str(item) for item in unknown)
        )
    namespace = argparse.Namespace(
        lane=payload.get("lane"),
        event_name=payload.get("event_name"),
        lane_ref=payload.get("ref"),
        base_sha=payload.get("base_sha"),
        head_sha=payload.get("head_sha"),
        merge_sha=payload.get("merge_sha"),
    )
    try:
        normalized = _runner._validate_lane_identity(namespace)
    except _runner.UsageError as error:
        raise UsageError(str(error)) from error
    document = normalized.to_dict()
    return document if isinstance(document, dict) else {}


def _default_invoke_runner(
    argv: Sequence[str], cwd: Path, timeout: float
) -> tuple[int, str, str]:
    try:
        completed = subprocess.run(
            list(argv),
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=max(1.0, timeout),
            check=False,
        )
    except subprocess.TimeoutExpired:
        return RUNNER_TIMEOUT_RETURNCODE, "", "runner_timeout"
    except OSError as error:
        return RUNNER_INVOCATION_ERROR_RETURNCODE, "", type(error).__name__
    return completed.returncode, completed.stdout or "", completed.stderr or ""


def _call_invoker(
    invoke: RunnerInvoker,
    argv: Sequence[str],
    cwd: Path,
    timeout: float,
) -> tuple[int, str, str]:
    try:
        outcome = invoke(argv, cwd, timeout)
    except subprocess.TimeoutExpired:
        return RUNNER_TIMEOUT_RETURNCODE, "", "runner_timeout"
    except Exception as error:  # noqa: BLE001 - typed invocation boundary
        return RUNNER_INVOCATION_ERROR_RETURNCODE, "", type(error).__name__
    if not isinstance(outcome, tuple) or len(outcome) != 3:
        return (
            RUNNER_INVOCATION_ERROR_RETURNCODE,
            "",
            "runner_invocation_result_invalid",
        )
    code, stdout, stderr = outcome
    if isinstance(code, bool) or not isinstance(code, int):
        return RUNNER_INVOCATION_ERROR_RETURNCODE, "", "runner_returncode_invalid"
    return (
        code,
        stdout if isinstance(stdout, str) else "",
        stderr if isinstance(stderr, str) else "",
    )


def _classify_runner_failure(
    returncode: int,
) -> tuple[RegressionVerdict, str, str]:
    if returncode == RUNNER_TIMEOUT_RETURNCODE:
        return (
            RegressionVerdict.FAIL,
            "runner_timeout",
            "qualification runner timed out within the bounded wall budget",
        )
    if returncode == RUNNER_INVOCATION_ERROR_RETURNCODE:
        return (
            RegressionVerdict.FAIL,
            "runner_invocation_failed",
            "qualification runner invocation could not be completed",
        )
    if returncode == EXIT_USAGE:
        return (
            RegressionVerdict.FAIL,
            "runner_usage_error",
            "qualification runner rejected the invocation as invalid usage",
        )
    if returncode == EXIT_UNAVAILABLE:
        return (
            RegressionVerdict.UNAVAILABLE,
            "runner_unavailable",
            "qualification runner reported an unavailable prerequisite",
        )
    if returncode == EXIT_BLOCKED:
        return (
            RegressionVerdict.UNAVAILABLE,
            "runner_blocked",
            "qualification runner reported an owned blocking condition",
        )
    return (
        RegressionVerdict.FAIL,
        "runner_failed",
        f"qualification runner exited with code {returncode}",
    )


def _transient_stack_health_identified(
    attribution: Mapping[str, Any],
) -> bool:
    """True when the bounded attribution identifies the stack:up_app health class.

    Only the sanitized bounded failure text fields (``failures`` and
    ``cell_failures``) are inspected; no other runner failure is retried.
    """
    for key in ("failures", "cell_failures"):
        entries = attribution.get(key)
        if not isinstance(entries, (list, tuple)):
            continue
        for entry in entries:
            if (
                isinstance(entry, str)
                and TRANSIENT_STACK_HEALTH_FAILURE_MARKER in entry
            ):
                return True
    return False


def _invoke_arm_with_transient_retry(
    *,
    arm: str,
    attempt: int,
    repo_root: Path,
    revision_sha: str,
    output_path: Path,
    run_key: str,
    origin: Path,
    scratch_root: Path,
    invocation_token: str,
    lane_identity: Mapping[str, Any],
    envelope: Envelope,
    workflow_sha: str | None,
    runner_policy: str,
    manifest_path: str = MANIFEST_REL_PATH,
    reference_binding: Mapping[str, Any] | None = None,
    invoke: RunnerInvoker,
    read_result: ResultReader,
    timeout: float,
    remaining_wall_seconds: Callable[[], float],
    harness_retry: dict[str, Any],
    retry_permitted: bool,
    scenario_group: str | None = None,
) -> tuple[int, str, str, Mapping[str, Any] | None]:
    """Invoke one arm once, plus at most one bounded transient stack retry per attempt (D5).

    A retry happens only when the arm exited with a runner failure whose
    bounded attribution identifies the transient hosted-harness
    ``stack:up_app`` health failure, the envelope allows it (``pr_bounded``),
    the arm has not already been retried in this comparison attempt and the
    remaining wall budget is positive. The wall budget is never extended or
    reset; an insufficient remaining budget records a skip marker and returns
    the original failure. Every retry event is recorded per attempt/arm in the
    bounded ``records`` list while the latest event is mirrored on the typed
    top-level fields. ``scenario_group`` selects a bounded runner group for
    this attempt only (PERF-R27 narrowed attempt 2) and never widens the
    envelope's cells.
    """
    argv = build_runner_argv(
        repo_root=repo_root,
        revision_sha=revision_sha,
        output_path=output_path,
        scratch_root=scratch_root,
        origin=origin,
        run_key=run_key,
        invocation_token=invocation_token,
        lane_identity=lane_identity,
        envelope=envelope,
        manifest_path=manifest_path,
        workflow_sha=workflow_sha,
        runner_policy=runner_policy,
        reference_binding=reference_binding,
        scenario_group=scenario_group,
    )
    code, stdout, stderr = _call_invoker(invoke, argv, repo_root, max(1.0, timeout))
    document = read_result(output_path)
    if code == 0:
        return code, stdout, stderr, document
    _verdict, reason_code, _reason = _classify_runner_failure(code)
    if reason_code not in _HARNESS_RETRY_ELIGIBLE_CLASSIFICATIONS:
        return code, stdout, stderr, document
    attribution = _runner_failure_attribution(
        arm=arm,
        returncode=code,
        classification=reason_code,
        result_document=document,
        runner_stdout=stdout,
        runner_stderr=stderr,
    )
    if not _transient_stack_health_identified(attribution):
        return code, stdout, stderr, document
    record: dict[str, Any] = {
        "attempt": attempt,
        "arm": arm,
        "transient_reason": TRANSIENT_STACK_RETRY_REASON,
        "reason": TRANSIENT_STACK_RETRY_REASON,
        "attempted": False,
        "attempts": 0,
        "performed": False,
        "skipped": False,
        "skip_reason": None,
        "outcome": None,
        "remaining_wall_seconds": None,
        "max_wall_seconds": envelope.max_wall_seconds,
    }
    if not _harness_retry_allowed(envelope):
        record["reason"] = "envelope_not_eligible"
        _record_harness_retry_event(harness_retry, record)
        return code, stdout, stderr, document
    if not retry_permitted:
        record["reason"] = "retry_limit_reached"
        _record_harness_retry_event(harness_retry, record)
        return code, stdout, stderr, document
    remaining = remaining_wall_seconds()
    record["remaining_wall_seconds"] = round(remaining, 3)
    if remaining <= 0:
        record["skipped"] = True
        record["skip_reason"] = "insufficient_remaining_wall_budget"
        record["outcome"] = "skipped"
        record["reason"] = "wall_budget_insufficient_for_retry"
        _record_harness_retry_event(harness_retry, record)
        return code, stdout, stderr, document
    retry_output = output_path.with_name(
        f"{output_path.stem}-stackretry{output_path.suffix}"
    )
    retry_argv = build_runner_argv(
        repo_root=repo_root,
        revision_sha=revision_sha,
        output_path=retry_output,
        scratch_root=scratch_root,
        origin=origin,
        run_key=f"{run_key}-stackretry",
        invocation_token=invocation_token,
        lane_identity=lane_identity,
        envelope=envelope,
        manifest_path=manifest_path,
        workflow_sha=workflow_sha,
        runner_policy=runner_policy,
        reference_binding=reference_binding,
        scenario_group=scenario_group,
    )
    record["attempted"] = True
    record["attempts"] = 1
    record["performed"] = True
    retry_code, retry_stdout, retry_stderr = _call_invoker(
        invoke, retry_argv, repo_root, max(1.0, remaining)
    )
    retry_document = read_result(retry_output)
    record["outcome"] = "succeeded" if retry_code == 0 else "failed"
    _record_harness_retry_event(harness_retry, record)
    return retry_code, retry_stdout, retry_stderr, retry_document


def _cleanup_passed_evidence(document: Mapping[str, Any] | None) -> bool | None:
    if not isinstance(document, Mapping):
        return None
    cleanup = document.get("cleanup")
    if isinstance(cleanup, Mapping):
        passed = cleanup.get("passed")
        return passed if isinstance(passed, bool) else None
    return cleanup if isinstance(cleanup, bool) else None


def _sanitize_attribution_text(value: Any, *, max_chars: int) -> str | None:
    """Return bounded sanitized text for one failure attribution field."""
    if not isinstance(value, str):
        return None
    text = value.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        return None
    for root in (str(_REPO_ROOT), str(_REPO_ROOT).replace("\\", "/")):
        text = text.replace(root, "<repo>")
    text = _FAILURE_BEARER_RE.sub(_FAILURE_REDACTED, text)
    text = _FAILURE_SECRET_ASSIGNMENT_RE.sub(_FAILURE_REDACTED, text)
    text = _FAILURE_TOKEN_RE.sub(_FAILURE_REDACTED, text)
    text = _FAILURE_WINDOWS_PATH_RE.sub(_FAILURE_PATH, text)
    text = _FAILURE_POSIX_PATH_RE.sub(_FAILURE_PATH, text)
    text = "".join(ch if ch.isprintable() or ch in "\n\t" else " " for ch in text)
    text = text.strip()
    if not text:
        return None
    if len(text) > max_chars:
        text = text[: max_chars - 3].rstrip() + "..."
    return text


def _bounded_attribution_failures(value: Any) -> list[str]:
    """Return a bounded, deduplicated, sanitized failure-code list."""
    if isinstance(value, str):
        items: Sequence[Any] = [value]
    elif isinstance(value, (list, tuple)):
        items = value[:FAILURE_ATTRIBUTION_MAX_ENTRIES]
    else:
        return []
    failures: list[str] = []
    for item in items:
        text = _sanitize_attribution_text(
            item, max_chars=FAILURE_ATTRIBUTION_MAX_TEXT_CHARS
        )
        if text is not None and text not in failures:
            failures.append(text)
        if len(failures) >= FAILURE_ATTRIBUTION_MAX_ENTRIES:
            break
    return failures


def _structured_failure_fields(
    document: Mapping[str, Any] | None,
) -> tuple[list[str], str | None]:
    """Extract only the typed failures/error_code fields from a document."""
    if not isinstance(document, Mapping):
        return [], None
    failures = _bounded_attribution_failures(document.get("failures"))
    error_code = _sanitize_attribution_text(document.get("error_code"), max_chars=120)
    return failures, error_code


def _cell_failure_check_entries(
    cell_name: str,
    cell: Mapping[str, Any],
    *,
    limit: int,
) -> list[str]:
    """Return bounded sanitized entries for failing correctness checks of a cell."""
    if limit <= 0:
        return []
    oracles = cell.get("oracles")
    if not isinstance(oracles, Mapping):
        return []
    correctness = oracles.get("correctness")
    if not isinstance(correctness, Mapping):
        return []
    checks = correctness.get("checks")
    if not isinstance(checks, (list, tuple)):
        return []
    entries: list[str] = []
    for check in checks:
        if len(entries) >= limit:
            break
        if not isinstance(check, Mapping):
            continue
        if check.get("passed") is not False:
            continue
        name = check.get("name")
        if not isinstance(name, str) or not name.strip():
            continue
        name_text = name.strip()
        detail = check.get("detail")
        composed = f"{cell_name}:{name_text}"
        if isinstance(detail, str) and detail.strip():
            composed = f"{composed}: {detail.strip()}"
        text = _sanitize_attribution_text(
            composed, max_chars=FAILURE_ATTRIBUTION_MAX_TEXT_CHARS
        )
        if text is not None and text not in entries:
            entries.append(text)
    return entries


def _cell_failure_attribution(
    document: Mapping[str, Any] | None,
    *,
    max_entries: int,
) -> list[str]:
    """Collect bounded sanitized per-cell failure entries from an arm document."""
    if max_entries <= 0 or not isinstance(document, Mapping):
        return []
    cells = document.get("cells")
    if not isinstance(cells, (list, tuple)):
        return []
    entries: list[str] = []
    for cell in cells:
        if len(entries) >= max_entries:
            break
        if not isinstance(cell, Mapping):
            continue
        name = cell.get("cell")
        if not isinstance(name, str) or not name.strip():
            continue
        cell_name = name.strip()
        failures = cell.get("failures")
        if isinstance(failures, (list, tuple)):
            for item in failures:
                if len(entries) >= max_entries:
                    break
                if not isinstance(item, str):
                    continue
                text = _sanitize_attribution_text(
                    f"{cell_name}:{item}",
                    max_chars=FAILURE_ATTRIBUTION_MAX_TEXT_CHARS,
                )
                if text is not None and text not in entries:
                    entries.append(text)
        for text in _cell_failure_check_entries(
            cell_name, cell, limit=max_entries - len(entries)
        ):
            if len(entries) >= max_entries:
                break
            if text not in entries:
                entries.append(text)
    return entries


def _parse_runner_stdout_json(stdout: str) -> Mapping[str, Any] | None:
    """Parse the bounded runner stdout JSON summary, never storing raw output."""
    if not isinstance(stdout, str):
        return None
    text = stdout[-FAILURE_ATTRIBUTION_MAX_STDOUT_SCAN_CHARS:]
    if not text.strip():
        return None
    candidates = [text.strip()]
    candidates.extend(
        line.strip() for line in reversed(text.splitlines()) if line.strip()
    )
    for candidate in candidates:
        if not candidate.startswith("{"):
            continue
        try:
            loaded = json.loads(candidate)
        except (UnicodeDecodeError, ValueError, RecursionError):
            continue
        if isinstance(loaded, Mapping):
            return loaded
    return None


def _stderr_failure_excerpt(stderr: str) -> str | None:
    """Return a bounded sanitized stderr excerpt, or None when unhelpful."""
    if not isinstance(stderr, str) or not stderr.strip():
        return None
    bounded = stderr[-FAILURE_ATTRIBUTION_MAX_STDERR_CHARS * 4 :]
    return _sanitize_attribution_text(
        bounded, max_chars=FAILURE_ATTRIBUTION_MAX_STDERR_CHARS
    )


def _runner_failure_attribution(
    *,
    arm: str,
    returncode: int | None,
    classification: str,
    result_document: Mapping[str, Any] | None,
    runner_stdout: str,
    runner_stderr: str,
) -> dict[str, Any]:
    """Build the bounded sanitized runner failure attribution record."""
    stdout_document = _parse_runner_stdout_json(runner_stdout)
    stdout_failures, stdout_error = _structured_failure_fields(stdout_document)
    document_failures, document_error = _structured_failure_fields(result_document)
    failure: dict[str, Any] = {
        "arm": arm,
        "returncode": returncode,
        "classification": classification,
    }
    failures: list[str] = []
    for item in (*stdout_failures, *document_failures):
        if item not in failures:
            failures.append(item)
        if len(failures) >= FAILURE_ATTRIBUTION_MAX_ENTRIES:
            break
    if failures:
        failure["failures"] = failures
    error_code = stdout_error or document_error
    if error_code is not None:
        failure["error_code"] = error_code
    cell_failures = _cell_failure_attribution(
        result_document,
        max_entries=FAILURE_ATTRIBUTION_MAX_ENTRIES - len(failures),
    )
    if cell_failures:
        failure["cell_failures"] = cell_failures
    excerpt = _stderr_failure_excerpt(runner_stderr)
    if excerpt is not None:
        failure["stderr_excerpt"] = excerpt
    return failure


def _runner_failure_report(
    *,
    reference: ProtectedReference,
    candidate_sha: str,
    base_sha: str,
    lane_identity: Mapping[str, Any],
    envelope: Envelope,
    selected_cells: Sequence[str],
    verdict: RegressionVerdict,
    reason_code: str,
    reason: str,
    arm: str,
    returncode: int | None,
    base_doc: Mapping[str, Any] | None = None,
    candidate_doc: Mapping[str, Any] | None = None,
    runner_stdout: str = "",
    runner_stderr: str = "",
    confirmation_rerun: Mapping[str, Any] | None = None,
    harness_retry: Mapping[str, Any] | None = None,
    reference_binding: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    report = _empty_report(
        workload_id=FIXTURE_ID,
        candidate_sha=candidate_sha,
        base_sha=base_sha,
        lane_identity=lane_identity,
        envelope=envelope,
        reference=reference,
    )
    if reference_binding is not None:
        report["reference_binding"] = copy.deepcopy(dict(reference_binding))
    if envelope.name == APPROVED_FIRST_STAGE_ENVELOPE.name:
        evidence = _qualification_evidence(base_doc, candidate_doc, reference_binding)
        if evidence is not None:
            report["qualification_evidence"] = evidence
    if confirmation_rerun is not None:
        report["confirmation_rerun"] = dict(confirmation_rerun)
    if harness_retry is not None:
        report["harness_retry"] = dict(harness_retry)
    cells = tuple(cell for cell in selected_cells if cell in envelope.cells)
    report["coverage"] = _coverage_report(cells)
    report["target_verdict"] = _target_verdict(
        reference, None, cells, reference_valid=reference.verified
    )
    report["cleanup"] = {
        "base_passed": _cleanup_passed_evidence(base_doc),
        "candidate_passed": _cleanup_passed_evidence(candidate_doc),
        "cell_cleanup_proved": False,
    }
    result_document = (
        base_doc if arm == "base" else candidate_doc if arm == "candidate" else None
    )
    report["runner_invocation_failure"] = _runner_failure_attribution(
        arm=arm,
        returncode=returncode,
        classification=reason_code,
        result_document=result_document,
        runner_stdout=runner_stdout,
        runner_stderr=runner_stderr,
    )
    return _finalize_report(
        report,
        verdict=verdict,
        reason_code=reason_code,
        reason=reason,
        noise_status="unavailable",
    )


def _failure_summary_line(document: Mapping[str, Any]) -> str | None:
    """Return a concise single-line gate summary for a runner failure."""
    failure = document.get("runner_invocation_failure")
    if not isinstance(failure, Mapping):
        return None
    parts = ["runner_invocation_failure"]
    for key in ("arm", "returncode", "classification", "error_code"):
        value = failure.get(key)
        if value is not None and not isinstance(value, (Mapping, list, tuple)):
            parts.append(f"{key}={value}")
    failures = failure.get("failures")
    if isinstance(failures, (list, tuple)) and failures:
        parts.append(
            "failures=" + "; ".join(" ".join(str(item).split()) for item in failures)
        )
    cell_failures = failure.get("cell_failures")
    if isinstance(cell_failures, (list, tuple)) and cell_failures:
        parts.append(
            "cell_failures="
            + "; ".join(" ".join(str(item).split()) for item in cell_failures)
        )
    excerpt = failure.get("stderr_excerpt")
    if isinstance(excerpt, str) and excerpt:
        parts.append("stderr=" + " ".join(excerpt.split()))
    line = " ".join(parts)
    if len(line) > 512:
        line = line[:509].rstrip() + "..."
    return line


def _fixed_reference_advisory_from_report(
    report: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Return the advisory exception record from a report, when present."""
    comparisons = report.get("comparisons")
    if not isinstance(comparisons, Mapping):
        return None
    fixed = comparisons.get("fixed_reference")
    if not isinstance(fixed, Mapping):
        return None
    advisory = fixed.get("advisory_exception")
    return dict(advisory) if isinstance(advisory, Mapping) else None


def _fixed_reference_advisory_summary_line(
    document: Mapping[str, Any],
) -> str | None:
    """Return a concise gate-summary line naming the bounded exception."""
    advisory = document.get("fixed_reference_advisory")
    if not isinstance(advisory, Mapping) or advisory.get("gating") is not False:
        return None
    parts = [
        "fixed_reference_advisory",
        f"status={advisory.get('status')}",
        f"reason={advisory.get('reason_code')}",
        "gating=false",
        f"owner={advisory.get('owner')}",
        f"authority={advisory.get('authorization_authority')}",
    ]
    reentry = advisory.get("reentry_condition")
    if isinstance(reentry, str) and reentry:
        parts.append("reentry=" + " ".join(reentry.split()))
    line = " ".join(parts)
    if len(line) > 512:
        line = line[:509].rstrip() + "..."
    return line


def _default_read_result(path: Path) -> Mapping[str, Any] | None:
    try:
        raw = path.read_bytes()
    except OSError:
        return None
    if len(raw) > ARTIFACT_MAX_BYTES:
        return None
    try:
        loaded = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        return None
    return loaded if isinstance(loaded, Mapping) else None


def build_runner_argv(
    *,
    repo_root: Path,
    revision_sha: str,
    output_path: Path,
    scratch_root: Path,
    origin: Path,
    run_key: str,
    invocation_token: str,
    lane_identity: Mapping[str, Any] | None = None,
    envelope: Envelope = BOUNDED_PR_ENVELOPE,
    manifest_path: str = MANIFEST_REL_PATH,
    workflow_sha: str | None = None,
    runner_policy: str = "hosted",
    reference_binding: Mapping[str, Any] | None = None,
    scenario_group: str | None = None,
) -> list[str]:
    """Build the single-revision runner invocation for one revision (one call).

    ``scenario_group`` optionally selects a bounded runner group for one
    invocation (the PERF-R27 narrowed attempt 2); it must stay inside the
    approved group vocabulary and inside the envelope's cells, so an
    invocation can never widen the approved cell set.
    """
    if not _REVISION_RE.fullmatch(revision_sha):
        raise UsageError("revision_sha must be an exact 40-hex revision SHA")
    policy = _normalize_runner_policy(runner_policy)
    lane = normalize_lane_identity(lane_identity)
    lane_name = str(lane.get("lane") or _runner.LANE_MANUAL_DISPATCH)
    if scenario_group is None:
        group = envelope.scenario_group
    else:
        group = str(scenario_group).strip().lower()
    group_cells = _runner.SCENARIO_GROUPS.get(group)
    if group_cells is None:
        raise UsageError(
            "scenario_group must be an approved bounded runner scenario group"
        )
    if not set(group_cells) <= set(envelope.cells):
        raise UsageError(
            "scenario_group cells must stay within the approved envelope cells"
        )
    argv = [
        sys.executable,
        ".ai/tools/qualification_runner.py",
        "run",
        "--mode",
        "first-stage",
        "--revision-sha",
        revision_sha,
        "--origin",
        str(origin),
        "--repo-root",
        str(repo_root),
        "--scratch-root",
        str(scratch_root),
        "--run-key",
        run_key,
        "--invocation-token",
        invocation_token,
        "--manifest",
        manifest_path,
        "--runner-policy",
        policy,
        "--output",
        str(output_path),
        "--lane",
        lane_name,
        "--scenario-group",
        group,
    ]
    if workflow_sha is not None:
        argv.extend(["--workflow-sha", workflow_sha])
    event_name = lane.get("event_name")
    if isinstance(event_name, str) and event_name:
        argv.extend(["--event-name", event_name])
    if lane_name == _runner.LANE_PULL_REQUEST:
        for key, flag in (
            ("ref", "--lane-ref"),
            ("base_sha", "--base-sha"),
            ("head_sha", "--head-sha"),
            ("merge_sha", "--merge-sha"),
        ):
            value = lane.get(key)
            if isinstance(value, str) and value:
                argv.extend([flag, value])
    elif lane_name in (_runner.LANE_SCHEDULE, _runner.LANE_RELEASE):
        lane_ref = lane.get("ref")
        if isinstance(lane_ref, str) and lane_ref:
            argv.extend(["--lane-ref", lane_ref])
    if reference_binding is not None:
        bound_base = reference_binding.get("base_sha")
        bound_reference = reference_binding.get("reference_sha256")
        if (
            not isinstance(bound_base, str)
            or not _REVISION_RE.fullmatch(bound_base)
            or not isinstance(bound_reference, str)
            or not _SHA256_RE.fullmatch(bound_reference)
        ):
            raise UsageError(
                "reference binding requires a valid bound base SHA and "
                "reference content digest"
            )
        argv.extend([
            "--reference-base-sha",
            bound_base,
            "--reference-sha256",
            bound_reference,
        ])
    return argv


def _finalize_confirmation_report(
    base_report: Mapping[str, Any],
    *,
    record: dict[str, Any],
    verdict: RegressionVerdict,
    reason_code: str,
    reason: str,
    noise_status: str,
    matched_verdict: str | None = None,
    matched_reason_code: str | None = None,
) -> dict[str, Any]:
    """Attach the confirmation record and finalize an adjudicated report."""
    report: dict[str, Any] = dict(base_report)
    comparisons = report.get("comparisons")
    if matched_verdict is not None and isinstance(comparisons, dict):
        matched = comparisons.get("matched_base")
        if isinstance(matched, dict):
            matched["verdict"] = matched_verdict
            if matched_reason_code is not None:
                matched["reason_code"] = matched_reason_code
    report["regression_confirmation"] = record
    return _finalize_report(
        report,
        verdict=verdict,
        reason_code=reason_code,
        reason=reason,
        noise_status=noise_status,
    )


def execute_comparison(
    *,
    repo_root: Path,
    candidate_sha: str,
    base_sha: str,
    workflow_sha: str | None,
    lane_identity: Mapping[str, Any] | None,
    scratch_root: Path,
    origin_base: Path,
    origin_candidate: Path,
    run_key: str,
    invocation_token: str,
    envelope: Envelope = BOUNDED_PR_ENVELOPE,
    routing: RoutingResult | None = None,
    selected_cells: Sequence[str] | None = None,
    invoker: RunnerInvoker | None = None,
    result_reader: ResultReader | None = None,
    monotonic: Callable[[], float] = time.monotonic,
    reference: ProtectedReference | None = None,
    runner_policy: str = "hosted",
    manifest_path: str = MANIFEST_REL_PATH,
) -> dict[str, Any]:
    """Run matched base/candidate arms once each and return the typed report.

    The runner is called once per revision per attempt; a confirmation rerun
    is allowed only for a rerun-eligible inconclusive result, at most
    ``envelope.max_confirmation_reruns`` times and only within the remaining
    wall budget. Arms run sequentially, never in parallel. Lane identity is
    validated with the runner's own validator before any runner arm is
    invoked; runner timeouts, usage errors and unavailable exits become typed
    reports with explicit reasons rather than uncaught exceptions. When an arm
    exits non-zero its captured stdout/stderr and readable result document are
    reduced to bounded, sanitized failure attribution under
    ``runner_invocation_failure``. On the bounded PR envelope a transient
    hosted-harness ``stack:up_app`` health failure retries that arm once per
    comparison attempt within the remaining wall budget (D5); the per-arm
    allowance is reset for each comparison attempt while the wall budget is
    never extended or reset. No other failure is retried and the verdict
    rules are unchanged.

    PERF-R27 re-entry of PERF-R22: attempt 1 is unchanged (full bounded suite,
    ``base -> candidate``). On a triggered confirmation the full reversed
    attempt 2 is tried first; when its budget guard refuses, attempt 2 is
    narrowed to the cells that exceeded in attempt 1, still in
    ``[candidate, base]`` order on fresh isolated stacks with the same
    comparators, thresholds, sample counts and warmups, and the guard scales
    the attempt-1 elapsed by the narrowed/attempt-1 cell ratio plus the
    unchanged 30 s reserve. Non-exceeded cells are recorded as not re-measured
    with their attempt-1 disposition standing. Refusal stays the typed
    fail-closed no-pass ``confirmation_wall_budget_insufficient`` (exit 2).

    On the approved first-stage schedule/manual_dispatch/release lanes the base
    arm, candidate arm, workflow revision, manifest and lane are bound to the
    verified protected reference baseline; any missing or mismatched binding
    or arm evidence fails closed before a verdict can pass.
    """
    normalized_lane = normalize_lane_identity(lane_identity)
    policy = _normalize_runner_policy(runner_policy)
    active_reference = reference or load_protected_reference(repo_root)
    invoke = invoker or _default_invoke_runner
    read_result = result_reader or _default_read_result
    binding: dict[str, Any] | None = None
    if _requires_reference_bound_comparison(envelope, normalized_lane):
        binding, binding_problems = _build_reference_binding(
            active_reference,
            base_sha=base_sha,
            candidate_sha=candidate_sha,
            workflow_sha=workflow_sha,
            manifest_path=manifest_path,
            lane_identity=normalized_lane,
        )
        if binding_problems:
            reason_code, reason = _binding_reason(binding_problems)
            return _binding_failure_report(
                reference=active_reference,
                candidate_sha=candidate_sha,
                base_sha=base_sha,
                lane_identity=normalized_lane,
                envelope=envelope,
                binding=binding,
                problems=binding_problems,
                reason_code=reason_code,
                reason=reason,
            )
    if not active_reference.verified:
        # Verify at run start and fail closed before any process runs.
        return evaluate_comparison(
            candidate_run=None,
            base_run=None,
            reference=active_reference,
            candidate_sha=candidate_sha,
            base_sha=base_sha,
            envelope=envelope,
            lane_identity=normalized_lane,
            routing=routing,
            selected_cells=selected_cells,
            reference_binding=binding,
        )
    if routing is not None and routing.decision is not RouteDecision.RUNTIME_REQUIRED:
        return evaluate_comparison(
            candidate_run=None,
            base_run=None,
            reference=active_reference,
            candidate_sha=candidate_sha,
            base_sha=base_sha,
            envelope=envelope,
            lane_identity=normalized_lane,
            routing=routing,
            selected_cells=selected_cells,
            reference_binding=binding,
        )
    allowed_reruns = min(
        max(0, envelope.max_confirmation_reruns),
        PR_ENVELOPE_MAX_CONFIRMATION_RERUNS,
    )
    total_attempts = 1 + allowed_reruns
    started = monotonic()
    last_report: dict[str, Any] | None = None
    confirmation: dict[str, Any] = {
        "attempted": False,
        "allowed": allowed_reruns > 0,
        "max_reruns": allowed_reruns,
        "attempts": 0,
        "reason": "not_needed",
    }
    harness_retry = _empty_harness_retry(envelope)
    regression_confirmation = _empty_regression_confirmation(envelope)
    regression_confirmation["reason"] = "not_triggered"
    attempt_reports: list[dict[str, Any]] = []
    attempt_metas: list[dict[str, Any]] = []
    time_decomposition_attempts: list[dict[str, Any]] = []
    pending_kind = "initial"
    confirmation_trigger: str | None = None
    confirmation_budget: dict[str, Any] | None = None
    confirmation_narrowed = False
    confirmation_cells: tuple[str, ...] = ()
    confirmation_scenario_group: str | None = None
    regression_confirmation_denial = "not_evaluated"
    budget_insufficient_for_confirmation = False

    def remaining_wall_seconds() -> float:
        return float(envelope.max_wall_seconds) - (monotonic() - started)

    def record_time_decomposition(
        *,
        attempt_number: int,
        arm_order: Sequence[str],
        elapsed_seconds: float,
        measured_cells: Sequence[str],
        base_document: Mapping[str, Any] | None,
        candidate_document: Mapping[str, Any] | None,
    ) -> None:
        time_decomposition_attempts.append(
            _confirmation_time_decomposition_attempt(
                attempt=attempt_number,
                arm_order=arm_order,
                elapsed_wall_seconds=elapsed_seconds,
                measured_cells=measured_cells,
                base_document=base_document,
                candidate_document=candidate_document,
            )
        )

    def not_remeasured_cells() -> list[str]:
        if not confirmation_narrowed or not attempt_reports:
            return []
        return [
            name
            for name in _confirmation_matched_cells(attempt_reports[0])
            if name not in confirmation_cells
        ]

    def adjudication_scope() -> dict[str, Any]:
        return {
            "attempt_2_narrowed": confirmation_narrowed,
            "attempt_2_cells": list(confirmation_cells),
            "attempt_2_scenario_group": confirmation_scenario_group,
            "not_remeasured_cells": not_remeasured_cells(),
        }

    def confirmation_failure_report(
        failure_report: Mapping[str, Any],
        *,
        reason_code: str,
        outcome_reason: str,
        no_pass_reason: str,
        reason: str,
        failure_meta: Mapping[str, Any] | None,
        noise_status: str = "unavailable",
    ) -> dict[str, Any]:
        record = dict(regression_confirmation)
        record["budget"] = dict(regression_confirmation["budget"])
        record["attempts"] = [
            *attempt_metas,
            *([dict(failure_meta)] if failure_meta is not None else []),
        ]
        if confirmation_budget is not None and attempt_metas:
            _apply_confirmation_budget(
                record["budget"], confirmation_budget, attempt_metas[0]
            )
        record["diagnostics"] = _confirmation_diagnostics(
            record["attempts"], time_decomposition_attempts
        )
        record["trigger"] = confirmation_trigger
        record["triggered"] = True
        record["attempted"] = True
        record["outcome"] = "no_pass"
        record["reason"] = outcome_reason
        record["no_pass_reason"] = no_pass_reason
        record["adjudication"] = {
            "shape_rule": (
                "combined_ratio = sqrt((1+r1)*(1+r2)); strict > +10% confirms"
            ),
            "counter_rule": (
                "same gated counter exceeds its unchanged boundary in BOTH attempts"
            ),
            "confirmed_shapes": [],
            "confirmed_counters": [],
            "rescinded_shapes": [],
            "rescinded_counters": [],
            "attempt_1_exceedances_rescinded": False,
            "attempt_2_valid": False,
            "invalid_reason": no_pass_reason,
            **adjudication_scope(),
        }
        return _finalize_confirmation_report(
            failure_report,
            record=record,
            verdict=RegressionVerdict.INCONCLUSIVE,
            reason_code=reason_code,
            reason=reason,
            noise_status=noise_status,
        )

    selected = tuple(
        selected_cells
        or (
            routing.scenarios
            if routing is not None
            and routing.decision is RouteDecision.RUNTIME_REQUIRED
            and routing.scenarios
            else envelope.cells
        )
    )
    for attempt in range(1, total_attempts + 1):
        elapsed = monotonic() - started
        remaining = float(envelope.max_wall_seconds) - elapsed
        if remaining <= 0:
            confirmation["reason"] = "wall_budget_exhausted"
            break
        attempt_kind = pending_kind
        attempt_started_at = started + elapsed
        attempt_measured_cells: tuple[str, ...] = selected
        attempt_scenario_group: str | None = None
        if attempt_kind == "regression_confirmation":
            arm_order: tuple[str, ...] = ("candidate", "base")
            if confirmation_cells:
                attempt_measured_cells = confirmation_cells
            if confirmation_narrowed and confirmation_scenario_group is not None:
                attempt_scenario_group = confirmation_scenario_group
        else:
            arm_order = ("base", "candidate")
        # The per-arm transient retry allowance is scoped to one comparison
        # attempt; the envelope wall budget itself is never reset or extended.
        retried_arms: set[str] = set()
        attempt_suffix = "" if attempt == 1 else f"-r{attempt}"
        base_output = (
            scratch_root / f"comparison-{run_key}{attempt_suffix}-base-result.json"
        )
        candidate_output = (
            scratch_root / f"comparison-{run_key}{attempt_suffix}-candidate-result.json"
        )
        base_key = f"{run_key}{attempt_suffix}-base"
        candidate_key = f"{run_key}{attempt_suffix}-candidate"
        base_doc: Mapping[str, Any] | None = None
        candidate_doc: Mapping[str, Any] | None = None
        attempt_budget_stopped = False
        for arm_index, arm in enumerate(arm_order):
            if arm == "base":
                revision_sha = base_sha
                origin = origin_base
                output_path = base_output
                arm_key = base_key
            else:
                revision_sha = candidate_sha
                origin = origin_candidate
                output_path = candidate_output
                arm_key = candidate_key
            arm_remaining = float(envelope.max_wall_seconds) - (monotonic() - started)
            if arm_remaining <= 0:
                if arm_index == 0:
                    confirmation["reason"] = "wall_budget_exhausted"
                    if attempt_kind == "regression_confirmation":
                        regression_confirmation_denial = (
                            "wall_budget_insufficient_for_confirmation"
                        )
                        budget_insufficient_for_confirmation = True
                    attempt_budget_stopped = True
                    break
                failure_report = _runner_failure_report(
                    reference=active_reference,
                    candidate_sha=candidate_sha,
                    base_sha=base_sha,
                    lane_identity=normalized_lane,
                    envelope=envelope,
                    selected_cells=attempt_measured_cells,
                    verdict=RegressionVerdict.FAIL,
                    reason_code="wall_budget_exhausted",
                    reason=(
                        "the approved wall budget was exhausted before the "
                        f"{arm} arm could start; missing required evidence is "
                        "never a pass"
                    ),
                    arm=arm,
                    returncode=None,
                    base_doc=base_doc,
                    candidate_doc=candidate_doc,
                    confirmation_rerun=confirmation,
                    harness_retry=harness_retry,
                    reference_binding=binding,
                )
                if attempt_kind == "regression_confirmation":
                    now = monotonic()
                    failure_elapsed = max(0.0, now - attempt_started_at)
                    failure_remaining = float(envelope.max_wall_seconds) - (
                        now - started
                    )
                    record_time_decomposition(
                        attempt_number=attempt,
                        arm_order=arm_order,
                        elapsed_seconds=failure_elapsed,
                        measured_cells=attempt_measured_cells,
                        base_document=base_doc,
                        candidate_document=candidate_doc,
                    )
                    return confirmation_failure_report(
                        failure_report,
                        reason_code=CONFIRMATION_NO_PASS_BUDGET_REASON,
                        outcome_reason="wall_budget_insufficient_for_confirmation",
                        no_pass_reason="wall_budget_exhausted",
                        reason=(
                            f"counterbalanced confirmation attempt 2 could not "
                            f"start the {arm} arm within the remaining wall "
                            "budget; no-pass (inconclusive), never a pass"
                        ),
                        failure_meta=_confirmation_attempt_summary(
                            failure_report,
                            attempt=attempt,
                            arm_order=arm_order,
                            elapsed_seconds=failure_elapsed,
                            remaining_seconds=failure_remaining,
                            base_document=base_doc,
                            candidate_document=candidate_doc,
                            scenario_group=(
                                attempt_scenario_group or envelope.scenario_group
                            ),
                            measured_cells=attempt_measured_cells,
                        ),
                    )
                return failure_report
            code, stdout, stderr, doc = _invoke_arm_with_transient_retry(
                arm=arm,
                attempt=attempt,
                repo_root=repo_root,
                revision_sha=revision_sha,
                output_path=output_path,
                run_key=arm_key,
                origin=origin,
                scratch_root=scratch_root,
                invocation_token=invocation_token,
                lane_identity=normalized_lane,
                envelope=envelope,
                workflow_sha=workflow_sha,
                runner_policy=policy,
                manifest_path=manifest_path,
                reference_binding=binding,
                invoke=invoke,
                read_result=read_result,
                timeout=arm_remaining,
                remaining_wall_seconds=remaining_wall_seconds,
                harness_retry=harness_retry,
                retry_permitted=arm not in retried_arms,
                scenario_group=attempt_scenario_group,
            )
            if (
                harness_retry.get("attempt") == attempt
                and harness_retry.get("arm") == arm
                and harness_retry.get("attempted")
            ):
                retried_arms.add(arm)
            if arm == "base":
                base_doc = doc
            else:
                candidate_doc = doc
            if code != 0:
                verdict, reason_code, reason = _classify_runner_failure(code)
                failure_report = _runner_failure_report(
                    reference=active_reference,
                    candidate_sha=candidate_sha,
                    base_sha=base_sha,
                    lane_identity=normalized_lane,
                    envelope=envelope,
                    selected_cells=attempt_measured_cells,
                    verdict=verdict,
                    reason_code=reason_code,
                    reason=f"{arm} arm: {reason}",
                    arm=arm,
                    returncode=code,
                    base_doc=base_doc,
                    candidate_doc=candidate_doc,
                    runner_stdout=stdout,
                    runner_stderr=stderr,
                    confirmation_rerun=confirmation,
                    harness_retry=harness_retry,
                    reference_binding=binding,
                )
                if attempt_kind == "regression_confirmation":
                    now = monotonic()
                    failure_elapsed = max(0.0, now - attempt_started_at)
                    failure_remaining = float(envelope.max_wall_seconds) - (
                        now - started
                    )
                    record_time_decomposition(
                        attempt_number=attempt,
                        arm_order=arm_order,
                        elapsed_seconds=failure_elapsed,
                        measured_cells=attempt_measured_cells,
                        base_document=base_doc,
                        candidate_document=candidate_doc,
                    )
                    return confirmation_failure_report(
                        failure_report,
                        reason_code=CONFIRMATION_NO_PASS_INVALID_REASON,
                        outcome_reason="confirmation_attempt_invalid",
                        no_pass_reason=reason_code,
                        reason=(
                            f"counterbalanced confirmation attempt 2 arm {arm} "
                            f"failed ({reason_code}); no-pass (inconclusive), "
                            "never a pass"
                        ),
                        failure_meta=_confirmation_attempt_summary(
                            failure_report,
                            attempt=attempt,
                            arm_order=arm_order,
                            elapsed_seconds=failure_elapsed,
                            remaining_seconds=failure_remaining,
                            base_document=base_doc,
                            candidate_document=candidate_doc,
                            scenario_group=(
                                attempt_scenario_group or envelope.scenario_group
                            ),
                            measured_cells=attempt_measured_cells,
                        ),
                    )
                return failure_report
        if attempt_budget_stopped:
            break
        assert base_doc is not None and candidate_doc is not None
        if binding is not None:
            arm_problems, run_context = _arm_binding_problems(
                base_doc, candidate_doc, binding
            )
            if arm_problems:
                reason_code, reason = _binding_reason(arm_problems)
                return _binding_failure_report(
                    reference=active_reference,
                    candidate_sha=candidate_sha,
                    base_sha=base_sha,
                    lane_identity=normalized_lane,
                    envelope=envelope,
                    binding=binding,
                    problems=arm_problems,
                    reason_code=reason_code,
                    reason=reason,
                    base_doc=base_doc,
                    candidate_doc=candidate_doc,
                )
            if run_context:
                binding["run"] = {
                    "run_id": run_context["run_id"],
                    "run_attempt": run_context["run_attempt"],
                }
                binding["observed_ref"] = run_context["ref"]
                if not binding.get("lane_ref"):
                    binding["lane_ref"] = run_context["ref"]
        if attempt_kind != "regression_confirmation":
            confirmation["attempts"] = attempt
            if attempt > 1:
                confirmation["attempted"] = True
        last_report = evaluate_comparison(
            candidate_run=candidate_doc,
            base_run=base_doc,
            reference=active_reference,
            candidate_sha=candidate_sha,
            base_sha=base_sha,
            envelope=envelope,
            lane_identity=normalized_lane,
            routing=routing,
            selected_cells=attempt_measured_cells,
            confirmation_rerun=confirmation,
            reference_binding=binding,
        )
        last_report["harness_retry"] = dict(harness_retry)
        attempt_end_at = monotonic()
        attempt_elapsed = max(0.0, attempt_end_at - attempt_started_at)
        remaining_after = float(envelope.max_wall_seconds) - (attempt_end_at - started)
        attempt_metas.append(
            _confirmation_attempt_summary(
                last_report,
                attempt=attempt,
                arm_order=arm_order,
                elapsed_seconds=attempt_elapsed,
                remaining_seconds=remaining_after,
                base_document=base_doc,
                candidate_document=candidate_doc,
                scenario_group=attempt_scenario_group or envelope.scenario_group,
                measured_cells=attempt_measured_cells,
            )
        )
        record_time_decomposition(
            attempt_number=attempt,
            arm_order=arm_order,
            elapsed_seconds=attempt_elapsed,
            measured_cells=attempt_measured_cells,
            base_document=base_doc,
            candidate_document=candidate_doc,
        )
        attempt_reports.append(last_report)
        verdict = last_report["regression_verdict"]
        verdict_status = verdict["status"]
        verdict_reason = verdict["reason_code"]
        if attempt_kind == "regression_confirmation":
            break
        if verdict_status != RegressionVerdict.INCONCLUSIVE.value:
            if (
                attempt == 1
                and verdict_status == RegressionVerdict.REGRESSION.value
                and verdict_reason == "regression_boundary_exceeded"
            ):
                trigger, deny_reason = _regression_confirmation_trigger_reason(
                    last_report, envelope
                )
                if trigger is not None and allowed_reruns > 0:
                    confirmation_trigger = trigger
                    attempt_1_cell_count = max(1, len(selected))
                    full_decision = _confirmation_budget_decision(
                        envelope=envelope,
                        attempt_elapsed_seconds=attempt_elapsed,
                        remaining_after_attempt_1_seconds=remaining_after,
                        attempt_1_cells=attempt_1_cell_count,
                        attempt_2_cells=attempt_1_cell_count,
                    )
                    decision = full_decision
                    chosen_cells: tuple[str, ...] = tuple(selected)
                    chosen_group: str | None = None
                    chosen_narrowed = False
                    if not full_decision["sufficient"]:
                        exceeded = _confirmation_exceeded_cells(last_report, selected)
                        if 0 < len(exceeded) < attempt_1_cell_count:
                            narrowed_group = _bounded_confirmation_scenario_group(
                                exceeded
                            )
                            if narrowed_group is not None:
                                decision = _confirmation_budget_decision(
                                    envelope=envelope,
                                    attempt_elapsed_seconds=attempt_elapsed,
                                    remaining_after_attempt_1_seconds=remaining_after,
                                    attempt_1_cells=attempt_1_cell_count,
                                    attempt_2_cells=len(exceeded),
                                )
                                chosen_cells = exceeded
                                chosen_group = narrowed_group
                                chosen_narrowed = True
                    confirmation_budget = dict(decision)
                    confirmation_budget["attempt_1_cell_names"] = list(selected)
                    confirmation_budget["attempt_2_cell_names"] = list(chosen_cells)
                    confirmation_budget["attempt_2_narrowed"] = chosen_narrowed
                    confirmation_budget["attempt_2_scenario_group"] = chosen_group
                    confirmation_narrowed = chosen_narrowed
                    confirmation_cells = chosen_cells
                    confirmation_scenario_group = chosen_group
                    regression_confirmation_denial = ""
                    if decision["sufficient"]:
                        pending_kind = "regression_confirmation"
                        continue
                    budget_insufficient_for_confirmation = True
                    regression_confirmation_denial = (
                        "wall_budget_insufficient_for_confirmation"
                    )
                else:
                    regression_confirmation_denial = deny_reason or "not_eligible"
            else:
                regression_confirmation_denial = "not_matched_boundary_regression"
            break
        if not verdict.get("rerun_eligible"):
            confirmation["reason"] = "not_rerun_eligible"
            break
        if attempt >= total_attempts:
            confirmation["reason"] = "rerun_limit_reached"
            break
        if attempt_end_at - started >= float(envelope.max_wall_seconds):
            confirmation["reason"] = "wall_budget_exhausted"
            break
        confirmation["reason"] = "inconclusive_confirmation_rerun"
        pending_kind = "inconclusive_rerun"
        regression_confirmation_denial = "not_matched_boundary_regression"
    if last_report is None:
        # No attempt could start within the wall budget: never a pass.
        return _runner_failure_report(
            reference=active_reference,
            candidate_sha=candidate_sha,
            base_sha=base_sha,
            lane_identity=normalized_lane,
            envelope=envelope,
            selected_cells=selected,
            verdict=RegressionVerdict.FAIL,
            reason_code="wall_budget_exhausted",
            reason=(
                "no comparison attempt started within the approved wall budget; "
                "missing required evidence is never a pass"
            ),
            arm="none",
            returncode=None,
            confirmation_rerun=confirmation,
            harness_retry=harness_retry,
            reference_binding=binding,
        )
    regression_confirmation["attempts"] = [dict(meta) for meta in attempt_metas]
    regression_confirmation["diagnostics"] = _confirmation_diagnostics(
        attempt_metas, time_decomposition_attempts
    )
    if confirmation_budget is not None and attempt_metas:
        _apply_confirmation_budget(
            regression_confirmation["budget"], confirmation_budget, attempt_metas[0]
        )
    if budget_insufficient_for_confirmation:
        regression_confirmation["trigger"] = confirmation_trigger
        regression_confirmation["triggered"] = True
        regression_confirmation["attempted"] = False
        regression_confirmation["outcome"] = "no_pass"
        regression_confirmation["reason"] = "wall_budget_insufficient_for_confirmation"
        regression_confirmation["no_pass_reason"] = CONFIRMATION_NO_PASS_BUDGET_REASON
        if confirmation_narrowed:
            budget_reason = (
                "counterbalanced confirmation could not fit a narrowed "
                "(exceeded-cell-only) second attempt in the remaining approved "
                "900 s wall budget (per-cell share of attempt-1 elapsed plus "
                "30 s safety margin); no-pass (inconclusive), never a pass"
            )
        else:
            budget_reason = (
                "counterbalanced confirmation could not fit a second attempt in "
                "the remaining approved 900 s wall budget (attempt-1 elapsed "
                "plus safety margin); no-pass (inconclusive), never a pass"
            )
        return _finalize_confirmation_report(
            last_report,
            record=regression_confirmation,
            verdict=RegressionVerdict.INCONCLUSIVE,
            reason_code=CONFIRMATION_NO_PASS_BUDGET_REASON,
            reason=budget_reason,
            noise_status=str(
                last_report["regression_verdict"].get("noise_status") or "stable"
            ),
        )
    if pending_kind == "regression_confirmation" and len(attempt_reports) == 2:
        attempt1_report, attempt2_report = attempt_reports
        remeasured_cells = confirmation_cells if confirmation_narrowed else None
        shapes, shape_invalid = _build_shape_confirmation_entries(
            attempt1_report,
            attempt2_report,
            remeasured_cells=remeasured_cells,
        )
        counters, counter_invalid = _build_counter_confirmation_entries(
            attempt1_report,
            attempt2_report,
            remeasured_cells=remeasured_cells,
        )
        regression_confirmation["shapes"] = shapes
        regression_confirmation["counters"] = counters
        regression_confirmation["trigger"] = confirmation_trigger
        regression_confirmation["triggered"] = True
        regression_confirmation["attempted"] = True
        regression_confirmation["reason"] = "adjudicated"
        attempt2_valid, invalid_code = _confirmation_report_validity(attempt2_report)
        invalid_reason = invalid_code or shape_invalid or counter_invalid
        scope_record = adjudication_scope()
        if not attempt2_valid or invalid_reason is not None:
            no_pass_reason = str(invalid_reason or "invalid_attempt")
            regression_confirmation["outcome"] = "no_pass"
            regression_confirmation["reason"] = "confirmation_attempt_invalid"
            regression_confirmation["no_pass_reason"] = no_pass_reason
            regression_confirmation["adjudication"] = {
                "shape_rule": (
                    "combined_ratio = sqrt((1+r1)*(1+r2)); strict > +10% confirms"
                ),
                "counter_rule": (
                    "same gated counter exceeds its unchanged boundary in BOTH attempts"
                ),
                "confirmed_shapes": [],
                "confirmed_counters": [],
                "rescinded_shapes": [],
                "rescinded_counters": [],
                "attempt_1_exceedances_rescinded": False,
                "attempt_2_valid": False,
                "invalid_reason": no_pass_reason,
                **scope_record,
            }
            return _finalize_confirmation_report(
                attempt2_report,
                record=regression_confirmation,
                verdict=RegressionVerdict.INCONCLUSIVE,
                reason_code=CONFIRMATION_NO_PASS_INVALID_REASON,
                reason=(
                    "counterbalanced confirmation attempt 2 was invalid or "
                    f"failed a hard check ({no_pass_reason}); no-pass "
                    "(inconclusive), never a pass"
                ),
                noise_status=str(
                    attempt2_report["regression_verdict"].get("noise_status")
                    or "unavailable"
                ),
            )
        confirmed_shapes = [
            f"{entry['cell']}:{entry['shape']}"
            for entry in shapes
            if entry["disposition"] == "confirmed_regression"
        ]
        confirmed_counters = [
            f"{entry['cell']}:{entry['metric']}"
            for entry in counters
            if entry["disposition"] == "confirmed_regression"
        ]
        rescinded_shapes = [
            f"{entry['cell']}:{entry['shape']}"
            for entry in shapes
            if entry["disposition"] == "rescinded"
        ]
        rescinded_counters = [
            f"{entry['cell']}:{entry['metric']}"
            for entry in counters
            if entry["disposition"] == "rescinded"
        ]
        rescued = not confirmed_shapes and not confirmed_counters
        regression_confirmation["adjudication"] = {
            "shape_rule": (
                "combined_ratio = sqrt((1+r1)*(1+r2)); strict > +10% confirms"
            ),
            "counter_rule": (
                "same gated counter exceeds its unchanged boundary in BOTH attempts"
            ),
            "confirmed_shapes": confirmed_shapes,
            "confirmed_counters": confirmed_counters,
            "rescinded_shapes": rescinded_shapes,
            "rescinded_counters": rescinded_counters,
            "attempt_1_exceedances_rescinded": rescued,
            "attempt_2_valid": True,
            "invalid_reason": None,
            **scope_record,
        }
        fixed2 = _mapping(
            _mapping(attempt2_report.get("comparisons")).get("fixed_reference")
        )
        fixed2_regression = fixed2.get("verdict") == CellVerdict.REGRESSION.value
        if rescued and not fixed2_regression:
            regression_confirmation["outcome"] = "rescinded_pass"
            regression_confirmation["reason"] = "attempt_1_exceedances_rescinded"
            return _finalize_confirmation_report(
                attempt2_report,
                record=regression_confirmation,
                verdict=RegressionVerdict.PASS,
                reason_code="within_regression_boundary",
                reason=(
                    "counterbalanced confirmation rescinded the attempt-1 "
                    "matched-base exceedance(s): combined shape ratios are "
                    "within the unchanged strict +10% boundary and no gated "
                    "counter exceeded in both attempts, with all hard checks "
                    "passing in both attempts"
                ),
                noise_status="stable",
                matched_verdict=CellVerdict.PASS.value,
                matched_reason_code="within_regression_boundary",
            )
        regression_confirmation["outcome"] = "confirmed_regression"
        regression_confirmation["reason"] = (
            "combined_boundary_exceeded"
            if not rescued
            else "fixed_reference_regression"
        )
        reason = (
            "counterbalanced confirmation confirmed a matched-base regression: "
            "a shape combined ratio exceeded the unchanged strict +10% "
            "boundary or the same gated counter exceeded its unchanged "
            "boundary in both attempts"
            if not rescued
            else (
                "attempt 2's fixed-reference comparison confirmed a regression "
                "under the unchanged active gating rule"
            )
        )
        return _finalize_confirmation_report(
            attempt2_report,
            record=regression_confirmation,
            verdict=RegressionVerdict.REGRESSION,
            reason_code="regression_boundary_exceeded",
            reason=reason,
            noise_status="stable",
            matched_verdict=(
                CellVerdict.REGRESSION.value if not rescued else CellVerdict.PASS.value
            ),
            matched_reason_code=(
                "regression_boundary_exceeded"
                if not rescued
                else "within_regression_boundary"
            ),
        )
    regression_confirmation["outcome"] = "not_triggered"
    regression_confirmation["reason"] = (
        regression_confirmation_denial
        if regression_confirmation_denial
        and regression_confirmation_denial != "not_evaluated"
        else "not_triggered"
    )
    if confirmation["attempts"] == 0:
        confirmation["reason"] = "wall_budget_exhausted"
    last_report["confirmation_rerun"] = dict(confirmation)
    last_report["harness_retry"] = dict(harness_retry)
    last_report["regression_confirmation"] = regression_confirmation
    sanitized = _sanitize_value(last_report)
    return sanitized if isinstance(sanitized, dict) else last_report


# --- Artifact writing and CLI -----------------------------------------------


def write_report(path: Path, report: Mapping[str, Any]) -> int:
    """Write a bounded, sanitized report atomically; never the reference."""
    problems = find_sanitization_problems(report)
    if problems:
        raise PerformanceRegressionError(
            "report sanitization failed: " + ", ".join(problems)
        )
    encoded = (
        json.dumps(report, indent=2, sort_keys=True, ensure_ascii=True, allow_nan=False)
        + "\n"
    ).encode("utf-8")
    if len(encoded) > ARTIFACT_MAX_BYTES:
        raise PerformanceRegressionError("report exceeds the bounded artifact size")
    target = Path(path)
    if target.resolve() in (
        (_REPO_ROOT / REFERENCE_REL_PATH).resolve(),
        (_REPO_ROOT / MANIFEST_REL_PATH).resolve(),
    ):
        raise PerformanceRegressionError("report must never overwrite the reference")
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.tmp")
    temporary.write_bytes(encoded)
    temporary.replace(target)
    return len(encoded)


def _policy_summary_line(document: Mapping[str, Any]) -> str | None:
    """Return a concise line naming the effective calibrated thresholds."""
    policy = document.get("policy")
    if not isinstance(policy, Mapping):
        return None
    thresholds = policy.get("noise_thresholds")
    if not isinstance(thresholds, Mapping):
        return None
    parts = [
        "policy_calibration",
        f"policy_version={document.get('policy_version')}",
        f"envelope={thresholds.get('application_envelope')}",
        "noise_max_drift_fraction="
        f"{thresholds.get('envelope_noise_max_drift_fraction')}",
        f"reference_noise_max_drift_fraction={thresholds.get('reference_rule')}",
        f"noise_rule_source={str(thresholds.get('source') or '').split(' / ')[0]}",
        "shape_timing_basis=median",
        "regression_max_slowdown_fraction="
        f"{policy.get('regression_max_slowdown_fraction')}",
        "cpu_percent_absolute_floor_percentage_points="
        f"{policy.get('cpu_percent_absolute_floor_percentage_points')}",
        f"memory_mib_absolute_floor_mib={policy.get('memory_mib_absolute_floor_mib')}",
        f"publication_stage_advisory={policy.get('publication_stage_advisory')}",
    ]
    confirmation_policy = policy.get("regression_confirmation")
    if isinstance(confirmation_policy, Mapping):
        parts.append(
            "regression_confirmation="
            f"{confirmation_policy.get('trigger')}:"
            "attempt_2_arm_order=candidate_first:PERF-R22+PERF-R27"
        )
    line = " ".join(parts)
    if len(line) > 512:
        line = line[:509].rstrip() + "..."
    return line


def _harness_retry_summary_line(document: Mapping[str, Any]) -> str | None:
    """Return a concise line when the bounded harness retry was attempted/skipped."""
    retry = document.get("harness_retry")
    if not isinstance(retry, Mapping):
        return None
    if not retry.get("attempted") and not retry.get("skipped"):
        return None
    records = retry.get("records")
    record_count = len(records) if isinstance(records, list) else 0
    parts = [
        "harness_retry",
        f"arm={retry.get('arm')}",
        f"attempt={retry.get('attempt')}",
        f"reason={retry.get('reason')}",
        f"attempted={str(bool(retry.get('attempted'))).lower()}",
        f"attempts={retry.get('attempts')}",
        f"outcome={retry.get('outcome')}",
        f"skipped={str(bool(retry.get('skipped'))).lower()}",
        f"records={record_count}",
    ]
    if retry.get("skip_reason") is not None:
        parts.append(f"skip_reason={retry.get('skip_reason')}")
    parts.extend([
        f"remaining_wall_seconds={retry.get('remaining_wall_seconds')}",
        f"max_wall_seconds={retry.get('max_wall_seconds')}",
    ])
    line = " ".join(parts)
    if len(line) > 512:
        line = line[:509].rstrip() + "..."
    return line


def _harness_retry_record_summary_lines(
    document: Mapping[str, Any],
) -> list[str]:
    """Return one concise printed line per bounded per-attempt/arm retry event."""
    retry = document.get("harness_retry")
    if not isinstance(retry, Mapping):
        return []
    records = retry.get("records")
    if not isinstance(records, list):
        return []
    lines: list[str] = []
    for record in records:
        if not isinstance(record, Mapping):
            continue
        parts = [
            "harness_retry_record",
            f"attempt={record.get('attempt')}",
            f"arm={record.get('arm')}",
            f"reason={record.get('reason')}",
            f"transient_reason={record.get('transient_reason')}",
            f"attempted={str(bool(record.get('attempted'))).lower()}",
            f"attempts={record.get('attempts')}",
            f"performed={str(bool(record.get('performed'))).lower()}",
            f"skipped={str(bool(record.get('skipped'))).lower()}",
            f"outcome={record.get('outcome')}",
        ]
        if record.get("skip_reason") is not None:
            parts.append(f"skip_reason={record.get('skip_reason')}")
        parts.extend([
            f"remaining_wall_seconds={record.get('remaining_wall_seconds')}",
            f"max_wall_seconds={record.get('max_wall_seconds')}",
        ])
        line = " ".join(parts)
        if len(line) > 512:
            line = line[:509].rstrip() + "..."
        lines.append(line)
    return lines


def _print(document: Mapping[str, Any]) -> None:
    sys.stdout.write(
        json.dumps(document, sort_keys=True, ensure_ascii=True, allow_nan=False) + "\n"
    )
    summary = _failure_summary_line(document)
    if summary is not None:
        sys.stdout.write(summary + "\n")
    else:
        policy_summary = _policy_summary_line(document)
        if policy_summary is not None:
            sys.stdout.write(policy_summary + "\n")
    advisory_summary = _fixed_reference_advisory_summary_line(document)
    if advisory_summary is not None:
        sys.stdout.write(advisory_summary + "\n")
    retry_summary = _harness_retry_summary_line(document)
    if retry_summary is not None:
        sys.stdout.write(retry_summary + "\n")
    for record_line in _harness_retry_record_summary_lines(document):
        sys.stdout.write(record_line + "\n")


def _parse_paths_argument(values: Sequence[str] | None, file_path: str | None) -> Any:
    if file_path is not None:
        try:
            loaded = json.loads(Path(file_path).read_text(encoding="utf-8"))
        except (OSError, ValueError, RecursionError) as error:
            raise UsageError(
                "--changed-paths-file is unreadable or invalid JSON"
            ) from error
        return loaded
    if values is None:
        return None
    if len(values) == 1 and values[0] == "":
        return []
    return list(values)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="performance_regression.py",
        description=(
            "Matched performance regression and cumulative-drift comparison "
            "gate over the protected 510 first-stage reference."
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)

    route = sub.add_parser("route", help="Conservative impact routing decision")
    route.add_argument("--base-sha", required=True)
    route.add_argument("--head-sha", required=True)
    route.add_argument("--changed-paths", nargs="*", default=None)
    route.add_argument("--changed-paths-file", default=None)
    route.add_argument("--envelope", default=BOUNDED_PR_ENVELOPE.name)
    route.add_argument("--output", default=None)

    compare = sub.add_parser(
        "compare", help="Evaluate existing base/candidate run results"
    )
    compare.add_argument("--candidate-result", required=True)
    compare.add_argument("--base-result", required=True)
    compare.add_argument("--candidate-sha", required=True)
    compare.add_argument("--base-sha", required=True)
    compare.add_argument("--reference", default=None)
    compare.add_argument("--envelope", default=BOUNDED_PR_ENVELOPE.name)
    compare.add_argument("--cells", nargs="*", default=None)
    compare.add_argument("--output", default=None)

    run = sub.add_parser(
        "run",
        help="Invoke the single-revision runner once per revision and compare",
    )
    run.add_argument("--candidate-sha", required=True)
    run.add_argument("--base-sha", required=True)
    run.add_argument("--workflow-sha", default=None)
    run.add_argument("--origin-base", required=True)
    run.add_argument("--origin-candidate", required=True)
    run.add_argument("--scratch-root", required=True)
    run.add_argument("--run-key", required=True)
    run.add_argument("--invocation-token", required=True)
    run.add_argument("--lane", default=_runner.LANE_MANUAL_DISPATCH)
    run.add_argument("--event-name", default=None)
    run.add_argument("--lane-ref", default=None)
    run.add_argument("--merge-sha", default=None)
    run.add_argument("--runner-policy", default="hosted")
    run.add_argument("--envelope", default=BOUNDED_PR_ENVELOPE.name)
    run.add_argument("--manifest", default=None)
    run.add_argument("--changed-paths", nargs="*", default=None)
    run.add_argument("--changed-paths-file", default=None)
    run.add_argument("--output", default=None)

    reference_binding = sub.add_parser(
        "reference-binding",
        help="Verify and emit the protected-reference baseline binding",
    )
    reference_binding.add_argument("--manifest", default=MANIFEST_REL_PATH)
    reference_binding.add_argument("--output", default=None)
    return parser


def _lane_from_args(args: argparse.Namespace) -> dict[str, Any]:
    raw_lane = args.lane if isinstance(args.lane, str) else ""
    lane_name = raw_lane.strip().lower()
    lane: dict[str, Any] = {"lane": raw_lane}
    if args.event_name:
        lane["event_name"] = args.event_name
    if args.lane_ref:
        lane["ref"] = args.lane_ref
    if args.merge_sha:
        lane["merge_sha"] = args.merge_sha
    if lane_name == _runner.LANE_PULL_REQUEST:
        lane["base_sha"] = args.base_sha
        lane["head_sha"] = args.candidate_sha
    return normalize_lane_identity(lane)


def _load_result_file(path_text: str) -> Mapping[str, Any] | None:
    try:
        raw = Path(path_text).read_bytes()
    except OSError:
        return None
    if len(raw) > ARTIFACT_MAX_BYTES:
        return None
    try:
        loaded = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        return None
    return loaded if isinstance(loaded, Mapping) else None


def main(argv: Sequence[str] | None = None) -> int:
    try:
        parser = _build_parser()
        args = parser.parse_args(list(argv) if argv is not None else None)
    except SystemExit as error:  # argparse usage
        return EXIT_USAGE if error.code else EXIT_OK
    try:
        if args.command == "reference-binding":
            document, problems = _reference_binding_document(
                load_protected_reference(_REPO_ROOT), args.manifest
            )
            if args.output:
                write_report(Path(args.output), document)
            _print({
                "schema_version": document["schema_version"],
                "status": document["status"],
                "base_sha": document["base_sha"],
                "reference_sha256": document["reference_sha256"],
                "manifest_path": document["manifest_path"],
                "manifest_sha256": document["manifest_sha256"],
                "problems": document["problems"],
                "exit_code": EXIT_OK if not problems else EXIT_FAILED,
            })
            return EXIT_OK if not problems else EXIT_FAILED

        if args.command == "route":
            envelope = ENVELOPES.get(args.envelope)
            if envelope is None:
                raise UsageError("unsupported envelope")
            if envelope.requires_po_authorization:
                raise UsageError(
                    "envelope requires separate PO authorization for the routing CLI"
                )
            changed_paths = _parse_paths_argument(
                args.changed_paths, args.changed_paths_file
            )
            result = route_impact(
                base_sha=args.base_sha,
                candidate_sha=args.head_sha,
                changed_paths=changed_paths,
                envelope=envelope,
            )
            document = result.to_dict()
            if args.output:
                write_report(Path(args.output), document)
            _print(document)
            return EXIT_OK if result.gate_passed else EXIT_FAILED

        if args.command == "compare":
            envelope = ENVELOPES.get(args.envelope)
            if envelope is None:
                raise UsageError("unsupported envelope")
            if args.reference is not None:
                reference_path = Path(args.reference).resolve()
                if reference_path != (_REPO_ROOT / REFERENCE_REL_PATH).resolve():
                    raise UsageError(
                        "only the protected reference path may be supplied"
                    )
            reference = load_protected_reference(_REPO_ROOT)
            candidate_doc = _load_result_file(args.candidate_result)
            base_doc = _load_result_file(args.base_result)
            report = evaluate_comparison(
                candidate_run=candidate_doc,
                base_run=base_doc,
                reference=reference,
                candidate_sha=args.candidate_sha,
                base_sha=args.base_sha,
                envelope=envelope,
                selected_cells=args.cells,
            )
            if args.output:
                write_report(Path(args.output), report)
            compare_summary: dict[str, Any] = {
                "regression_verdict": report["regression_verdict"],
                "target_verdict": report["target_verdict"],
                "runner_invocation_failure": report.get("runner_invocation_failure"),
                "harness_retry": report.get("harness_retry"),
                "exit_code": report["exit_code"],
            }
            advisory_record = _fixed_reference_advisory_from_report(report)
            if advisory_record is not None:
                compare_summary["fixed_reference_advisory"] = advisory_record
            _print(compare_summary)
            return int(report["exit_code"])

        if args.command == "run":
            envelope = ENVELOPES.get(args.envelope)
            if envelope is None:
                raise UsageError("unsupported envelope")
            lane = _lane_from_args(args)
            if (
                envelope.requires_po_authorization
                and lane.get("lane") == _runner.LANE_PULL_REQUEST
            ):
                raise UsageError(
                    "the first_stage_approved envelope is not authorized for the "
                    "bounded PR lane without a separate PO envelope decision"
                )
            routing: RoutingResult | None = None
            selected_cells = envelope.cells
            if lane.get("lane") == _runner.LANE_PULL_REQUEST:
                changed_paths = _parse_paths_argument(
                    args.changed_paths, args.changed_paths_file
                )
                routing = route_impact(
                    base_sha=args.base_sha,
                    candidate_sha=args.candidate_sha,
                    changed_paths=changed_paths,
                    envelope=envelope,
                )
                if routing.decision is RouteDecision.RUNTIME_REQUIRED:
                    selected_cells = routing.scenarios or envelope.cells
                else:
                    selected_cells = ()
            if (
                routing is not None
                and routing.decision is not RouteDecision.RUNTIME_REQUIRED
            ):
                reference = load_protected_reference(_REPO_ROOT)
                report = evaluate_comparison(
                    candidate_run=None,
                    base_run=None,
                    reference=reference,
                    candidate_sha=args.candidate_sha,
                    base_sha=args.base_sha,
                    envelope=envelope,
                    lane_identity=lane,
                    routing=routing,
                )
            else:
                report = execute_comparison(
                    repo_root=_REPO_ROOT,
                    candidate_sha=args.candidate_sha,
                    base_sha=args.base_sha,
                    workflow_sha=args.workflow_sha,
                    lane_identity=lane,
                    scratch_root=Path(args.scratch_root),
                    origin_base=Path(args.origin_base),
                    origin_candidate=Path(args.origin_candidate),
                    run_key=args.run_key,
                    invocation_token=args.invocation_token,
                    envelope=envelope,
                    routing=routing,
                    selected_cells=selected_cells,
                    runner_policy=args.runner_policy,
                    manifest_path=args.manifest or MANIFEST_REL_PATH,
                )
            if args.output:
                write_report(Path(args.output), report)
            summary: dict[str, Any] = {
                "regression_verdict": report["regression_verdict"],
                "target_verdict": report["target_verdict"],
                "confirmation_rerun": report.get("confirmation_rerun"),
                "harness_retry": report.get("harness_retry"),
                "exit_code": report["exit_code"],
            }
            failure = report.get("runner_invocation_failure")
            if isinstance(failure, Mapping):
                summary["runner_invocation_failure"] = dict(failure)
            advisory_record = _fixed_reference_advisory_from_report(report)
            if advisory_record is not None:
                summary["fixed_reference_advisory"] = advisory_record
            _print(summary)
            return int(report["exit_code"])
    except UsageError as error:
        _print({"status": "invalid", "error": str(error)})
        return EXIT_USAGE
    except PerformanceRegressionError as error:
        _print({"status": "failed", "error": str(error)})
        return EXIT_FAILED
    _print({"status": "invalid", "error": "unknown command"})
    return EXIT_USAGE


if __name__ == "__main__":  # pragma: no cover - CLI entry
    raise SystemExit(main())
