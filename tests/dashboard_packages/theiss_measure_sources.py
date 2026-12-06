"""Read-only capacity probe for a bounded Theiss source inventory.

What this module measures
-------------------------
For every member of an explicitly supplied inventory it records the compressed
size, the expanded byte count, source and eligible row counts, the aggregate
rows and frame bytes each packaged chart grain produces, and the process
high-water bytes, CPU time and stage times of the run. It reuses the production
bounded path exactly as it is: ``CSVLoader.checked_scan`` (which streams the gzip
member in fixed chunks and refuses at the expanded-byte ceiling), the trusted
package preprocessor resolved through the registry, ``CSVLoader.checked_batches``
and the same grouped reduction ``data/processing/package_batch.py`` performs.
Every capacity limit is read from ``ManagedBatchSettings``; this module adds no
production constant.

What this module is *not*
-------------------------
The 35-file real export inventory described in plan 23 **does not exist** in this
repository — only its aggregate size was ever recorded — so the tests drive this
probe with a **deterministic synthetic corpus** scaling that shape down. The
report labels itself ``inventory: "synthetic"`` unless the caller passes an
explicit ``scope``. Running the real inventory is a separate, Codex-owned step;
nothing produced here is evidence about real data.

The probe is strictly read-only: it opens no database session, performs no
network access, never publishes dashboard data, writes only beneath an output
directory it created itself, and copies each member into a temporary workspace
so the source files are never opened for writing. A complete run leaves exactly
one artefact, its numeric report; a stopped run leaves nothing at all.

Probe-local stop bounds
-----------------------
``max_seconds``, ``max_disk_bytes`` and ``max_rss_bytes`` belong to the probe's
own stop manifest and are reported separately from the production limits, so a
measurement run can be bounded without inventing a production constant.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import logging
import math
import os
import shutil
import sys
import tempfile
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from types import ModuleType

import polars as pl
from polars.exceptions import PanicException as _PolarsPanicException

from mkobi.config import ManagedBatchSettings
from mkobi.dashboard_packages.models import DashboardPackageDefinition
from mkobi.dashboard_packages.registry import get_preprocessor, load_dashboard_package
from mkobi.data.loaders.loader import CSVLoader
from mkobi.models.data import LoaderConfig
from mkobi.models.enums import ErrorCode
from mkobi.utils.exceptions import AppException

logger = logging.getLogger(__name__)

# One read chunk of the byte probe. It mirrors the production loader's own probe
# chunk, so "stopped within one chunk of the ceiling" means the same thing in a
# measurement as it does during an import.
SCAN_CHUNK_BYTES = 1 << 20

SYNTHETIC_INVENTORY = "synthetic"
REPORT_FILENAME = "capacity-report.json"
WORKSPACE_MEMBERS = "members"
# Every private scratch child carries this prefix; ``_remove_workspace`` refuses
# to delete a directory that does not.
SCRATCH_PREFIX = "mkobi-measure-"

PRODUCTION_LIMIT_FIELDS: tuple[str, ...] = (
    "max_members",
    "max_member_compressed_bytes",
    "max_total_compressed_bytes",
    "max_member_expanded_bytes",
    "max_total_expanded_bytes",
    "max_intermediate_bytes",
    "max_aggregate_rows",
    "chunk_rows",
    "job_timeout_seconds",
)

REPORT_KEYS: tuple[str, ...] = (
    "inventory",
    "sanitized",
    "state",
    "stopped_reason",
    "error_code",
    "counts",
    "cardinality",
    "grains",
    "members",
    "limits",
    "resource",
    "stage_seconds",
    "temporary_high_water_bytes",
    "outputs",
    "cleanup",
)

COUNTS_KEYS: tuple[str, ...] = (
    "member_count",
    "compressed_bytes",
    "expanded_bytes",
    "source_rows",
    "eligible_rows",
    "excluded_rows",
    "aggregate_rows",
)

GRAIN_KEYS: tuple[str, ...] = (
    "code",
    "chart_id",
    "dimensions",
    "measure_ids",
    "parts",
    "rows",
    "frame_bytes",
)

BASE_GRAIN: tuple[str, ...] = (
    "date",
    "audience",
    "category",
    "advertiser",
    "brand",
    "source_channel",
)

# The loader's own malformed-archive vocabulary: a refusal raised from it is a
# typed ``INVALID_FILE_TYPE``. Anything else surfaced by the read loop is a
# genuine I/O fault and keeps its class name as the reported code.
MALFORMED_ARCHIVE_ERRORS: tuple[type[Exception], ...] = (
    gzip.BadGzipFile,
    EOFError,
    OSError,
    ValueError,
    _PolarsPanicException,
)


class MeasurementState(StrEnum):
    """Whether the inventory was measured in full, partly, or not at all."""

    COMPLETE = "complete"
    PARTIAL = "partial"
    BLOCKED = "blocked"


class MemberState(StrEnum):
    """One member's outcome in a run; ``PENDING`` never reports numbers."""

    MEASURED = "measured"
    REFUSED = "refused"
    STOPPED = "stopped"
    PENDING = "pending"


class StopReason(StrEnum):
    """Why a run stopped early; the report carries ``None`` when it did not."""

    DEADLINE = "deadline"
    DISK_BUDGET = "disk_budget"
    RSS_BUDGET = "rss_budget"
    MEMBER_COUNT = "member_count"
    EXPANSION_CAP = "expansion_cap"
    AGGREGATE_ROWS = "aggregate_rows"
    INVALID_ARCHIVE = "invalid_archive"
    INVALID_SOURCE = "invalid_source"
    SOURCE_CHANGED = "source_changed"


class CleanupState(StrEnum):
    """Whether the run removed everything it created outside its report."""

    COMPLETE = "complete"
    FAILED = "failed"


class MeasurementError(RuntimeError):
    """A configuration or ownership error detected before a run starts."""


@dataclass(frozen=True)
class MeasurementTolerances:
    """The probe's own stop bounds, separate from the production limits.

    ``rss_baseline_bytes`` is the resident high-water mark sampled before the run
    starts, so ``max_rss_bytes`` bounds the run's growth rather than the
    interpreter's startup footprint.
    """

    max_seconds: float
    max_disk_bytes: int
    max_rss_bytes: int
    rss_baseline_bytes: int

    def __post_init__(self) -> None:
        # A nonfinite bound silently disables its own stop check: ``nan`` fails
        # every comparison and ``inf`` never fires, so both are rejected here.
        for name in (
            "max_seconds",
            "max_disk_bytes",
            "max_rss_bytes",
            "rss_baseline_bytes",
        ):
            if not math.isfinite(float(getattr(self, name))):
                raise ValueError(f"{name} must be finite")
        if self.max_seconds <= 0:
            raise ValueError("max_seconds must be positive")
        if self.max_disk_bytes <= 0:
            raise ValueError("max_disk_bytes must be positive")
        if self.max_rss_bytes <= 0:
            raise ValueError("max_rss_bytes must be positive")
        if self.rss_baseline_bytes < 0:
            raise ValueError("rss_baseline_bytes cannot be negative")

    def as_report(self) -> dict[str, float | int]:
        """Only the caller-supplied bounds; the baseline is implementation detail."""
        return {
            "max_seconds": self.max_seconds,
            "max_disk_bytes": self.max_disk_bytes,
            "max_rss_bytes": self.max_rss_bytes,
        }


# --- Inventory ---------------------------------------------------------------


@dataclass(frozen=True)
class InventoryMember:
    """One source file named by the caller's own inventory."""

    path: Path

    def __post_init__(self) -> None:
        if not self.path.is_absolute():
            raise MeasurementError("inventory members must be absolute paths")


def gzip_member(path: Path) -> InventoryMember:
    """Interpret a path as one gzip inventory member."""
    return InventoryMember(path)


@dataclass(frozen=True)
class Corpus:
    """An inventory of source files, consumed exactly once by a run."""

    members: tuple[InventoryMember, ...]

    def paths(self) -> tuple[Path, ...]:
        return tuple(member.path for member in self.members)


# --- Results -----------------------------------------------------------------


@dataclass(frozen=True)
class MemberMeasurement:
    """One member's measured facts: counts and sizes only, never rows.

    ``position`` is the member's place in the inventory. The report identifies a
    member by that position, never by its file name: a real export's name can
    carry its own identity, and the report is meant to be pasteable.
    """

    path: Path
    name: str
    state: MemberState
    position: int = 0
    compressed_bytes: int = 0
    expanded_bytes: int = 0
    allowed_expanded_bytes: int = 0
    streamed_high_water_bytes: int = 0
    source_rows: int = 0
    eligible_rows: int = 0
    excluded_rows: int = 0
    aggregate_rows: int = 0
    frame_bytes: int = 0
    error_code: str | None = None

    def as_report(self, position: int | None = None) -> dict[str, object]:
        return {
            "name": f"member_{self.position if position is None else position:02d}",
            "state": self.state.value,
            "compressed_bytes": self.compressed_bytes,
            "expanded_bytes": self.expanded_bytes,
            "allowed_expanded_bytes": self.allowed_expanded_bytes,
            "streamed_high_water_bytes": self.streamed_high_water_bytes,
            "source_rows": self.source_rows,
            "eligible_rows": self.eligible_rows,
            "excluded_rows": self.excluded_rows,
            "aggregate_rows": self.aggregate_rows,
            "frame_bytes": self.frame_bytes,
            "error_code": self.error_code,
        }


@dataclass(frozen=True)
class GrainMeasurement:
    """One chart grain's aggregate size for the whole inventory."""

    code: str
    chart_id: str
    dimensions: tuple[str, ...]
    measure_ids: tuple[str, ...]
    parts: int
    rows: int
    frame_bytes: int

    def as_report(self) -> dict[str, object]:
        return {
            "code": self.code,
            "chart_id": self.chart_id,
            "dimensions": list(self.dimensions),
            "measure_ids": list(self.measure_ids),
            "parts": self.parts,
            "rows": self.rows,
            "frame_bytes": self.frame_bytes,
        }


@dataclass(frozen=True)
class MeasurementCounts:
    """The counters production preparation reports, plus the byte totals."""

    member_count: int = 0
    compressed_bytes: int = 0
    expanded_bytes: int = 0
    source_rows: int = 0
    eligible_rows: int = 0
    excluded_rows: int = 0
    aggregate_rows: int = 0

    def as_report(self) -> dict[str, int]:
        return {name: int(getattr(self, name)) for name in COUNTS_KEYS}


@dataclass(frozen=True)
class MeasurementReport:
    """The immutable result of one probe run."""

    inventory: str
    state: MeasurementState
    stopped_reason: StopReason | None
    error_code: str | None
    counts: MeasurementCounts
    cardinality: Mapping[str, int]
    grains: tuple[GrainMeasurement, ...]
    members: tuple[MemberMeasurement, ...]
    settings: ManagedBatchSettings
    tolerances: MeasurementTolerances
    rss_baseline_bytes: int
    rss_peak_bytes: int
    cpu_seconds: float
    elapsed_seconds: float
    stage_seconds: Mapping[str, float]
    temporary_high_water_bytes: int
    outputs: tuple[str, ...]
    cleanup: CleanupState

    def as_report(self) -> dict[str, object]:
        """A sanitised, JSON-serialisable document of numbers and state names."""
        return {
            "inventory": self.inventory,
            "sanitized": True,
            "state": self.state.value,
            "stopped_reason": None
            if self.stopped_reason is None
            else self.stopped_reason.value,
            "error_code": self.error_code,
            "counts": self.counts.as_report(),
            "cardinality": {
                name: int(value) for name, value in self.cardinality.items()
            },
            "grains": [grain.as_report() for grain in self.grains],
            "members": [
                member.as_report(position)
                for position, member in enumerate(self.members)
            ],
            "limits": {
                "production": {
                    name: getattr(self.settings, name)
                    for name in PRODUCTION_LIMIT_FIELDS
                },
                "stop_manifest": self.tolerances.as_report(),
            },
            "resource": {
                "rss_baseline_bytes": self.rss_baseline_bytes,
                "rss_peak_bytes": self.rss_peak_bytes,
                "cpu_seconds": round(self.cpu_seconds, 6),
                "elapsed_seconds": round(self.elapsed_seconds, 6),
            },
            "stage_seconds": {
                name: round(float(value), 6)
                for name, value in self.stage_seconds.items()
            },
            "temporary_high_water_bytes": self.temporary_high_water_bytes,
            "outputs": list(self.outputs),
            "cleanup": self.cleanup.value,
        }


# --- Small helpers -----------------------------------------------------------


def serialize_report(report: Mapping[str, object]) -> str:
    """Deterministic JSON, so two runs over one corpus are comparable."""
    return json.dumps(report, indent=2, sort_keys=True)


def error_code_of(error: BaseException) -> str:
    """The stable error vocabulary; never the detail, which may name a file."""
    if isinstance(error, AppException):
        return str(error.code)
    return type(error).__name__


def rss_source() -> str:
    """Which high-water source this platform provides."""
    return "proc_status" if Path("/proc/self/status").is_file() else "getrusage"


def read_rss_bytes() -> int:
    """The process resident high-water mark in bytes, without spawning anything."""
    status = Path("/proc/self/status")
    if status.is_file():
        for line in status.read_text(encoding="utf-8").splitlines():
            if line.startswith("VmHWM:"):
                # ``VmHWM:   12345 kB``; the kernel reports kibibytes.
                return int(line.split()[1]) * 1024
    return int(_maxrss()) * 1024


def _maxrss() -> float:
    """``getrusage`` peak RSS, imported at the edge because it is POSIX-only."""
    return float(_resource().getrusage(_resource().RUSAGE_SELF).ru_maxrss)


def _resource() -> ModuleType:
    if (
        sys.platform == "win32"
    ):  # pragma: no cover - the probe is verified in Linux containers
        raise MeasurementError("getrusage is not available on this platform")
    import resource  # noqa: PLC0415

    return resource


def build_loader(
    definition: DashboardPackageDefinition, *, bytes_limit: int
) -> CSVLoader:
    """The production loader, configured from the packaged processing contract."""
    return CSVLoader(
        LoaderConfig(
            max_file_size=bytes_limit,
            required_columns=[
                field.source for field in definition.processing.fields if field.required
            ],
        )
    )


def prepare_member(
    loader: CSVLoader,
    definition: DashboardPackageDefinition,
    path: Path,
) -> tuple[pl.LazyFrame, pl.LazyFrame]:
    """Validate one member and return ``(source, canonical)``; nothing is collected.

    ``source`` is the raw scan (already validated against the packaged required
    columns) and ``canonical`` is the trusted processor's projection, exactly as
    the preparation path builds them.
    """
    source, _expanded = loader.checked_scan(
        path,
        separator=definition.processing.delimiter,
        encoding=definition.processing.encoding,
        has_header=True,
    )
    canonical = get_preprocessor(
        definition.manifest.processor, definition.manifest.processor_version
    )(source)
    return source, canonical


def chart_keys(definition: DashboardPackageDefinition) -> dict[str, tuple[str, ...]]:
    """The base grain and each distinct chart dimension set, in package order."""
    keys: dict[str, tuple[str, ...]] = {"/".join(BASE_GRAIN): BASE_GRAIN}
    for chart in definition.charts:
        extra = tuple(name for name in chart.dimensions if name not in BASE_GRAIN)
        if extra:
            keys.setdefault("/".join(extra), (*BASE_GRAIN, *extra))
    return keys


def base_cardinality(
    frame: pl.DataFrame, definition: DashboardPackageDefinition | None = None
) -> dict[str, int]:
    """Distinct keys of the base grain and of each distinct chart dimension set."""
    package = definition or load_dashboard_package("theiss")
    return {
        label: frame.select(list(columns)).unique().height
        for label, columns in chart_keys(package).items()
    }


def measure_member(
    path: Path,
    *,
    member_bytes_limit: int,
    total_remaining_bytes: int,
    remaining_seconds: Callable[[], float],
) -> MemberMeasurement:
    """Stream one member's gzip bytes to the production ceiling and stop there.

    This is the read-only byte probe: it opens the archive exactly as the import
    path does, refuses a malformed archive with the loader's own vocabulary, and
    stops the moment the running total passes the smaller of the two budgets or
    ``remaining_seconds()`` is exhausted. It reads no parser and writes nothing,
    which makes it safe on a member too large to prepare.
    """
    limit = max(min(member_bytes_limit, total_remaining_bytes), 1)
    total = 0
    try:
        with gzip.open(path, "rb") as stream:
            while True:
                if remaining_seconds() <= 0:
                    return MemberMeasurement(
                        path=path,
                        name=path.name,
                        state=MemberState.STOPPED,
                        allowed_expanded_bytes=limit,
                        streamed_high_water_bytes=total,
                    )
                chunk = stream.read(SCAN_CHUNK_BYTES)
                if not chunk:
                    break
                total += len(chunk)
                if total > limit:
                    return MemberMeasurement(
                        path=path,
                        name=path.name,
                        state=MemberState.REFUSED,
                        expanded_bytes=total,
                        allowed_expanded_bytes=limit,
                        streamed_high_water_bytes=total,
                        error_code=ErrorCode.FILE_TOO_LARGE.value,
                    )
    except MALFORMED_ARCHIVE_ERRORS:
        return MemberMeasurement(
            path=path,
            name=path.name,
            state=MemberState.REFUSED,
            allowed_expanded_bytes=limit,
            streamed_high_water_bytes=total,
            error_code=ErrorCode.INVALID_FILE_TYPE.value,
        )
    return MemberMeasurement(
        path=path,
        name=path.name,
        state=MemberState.MEASURED,
        expanded_bytes=total,
        allowed_expanded_bytes=limit,
        streamed_high_water_bytes=total,
    )


# --- The probe ---------------------------------------------------------------


@dataclass
class _Run:
    """Mutable bookkeeping of one run; the report is built from it at the end."""

    settings: ManagedBatchSettings
    tolerances: MeasurementTolerances
    elapsed: Callable[[], float]
    deadline_s: float
    wall_started: float
    elapsed_started: float
    workspace: Path
    member_root: Path
    definition: DashboardPackageDefinition
    members: list[MemberMeasurement] = field(default_factory=list)
    stage_seconds: dict[str, float] = field(
        default_factory=lambda: dict.fromkeys(STAGE_NAMES, 0.0)
    )
    counts: dict[str, int] = field(
        default_factory=lambda: dict.fromkeys(COUNTS_KEYS, 0)
    )
    grains: dict[str, GrainMeasurement] = field(default_factory=dict)
    cardinality_keys: dict[str, set[tuple[object, ...]]] = field(default_factory=dict)
    temporary_high_water: int = 0
    state: MeasurementState = MeasurementState.COMPLETE
    stopped_reason: StopReason | None = None
    error_code: str | None = None

    def add_stage(self, name: str, seconds: float) -> None:
        self.stage_seconds[name] += seconds

    def out_of_time(self) -> StopReason | None:
        """The stop bound that has been reached, or ``None`` when time remains.

        Two independent bounds exist: the injected clock against ``deadline_s``
        (what a caller can freeze in a test) and real wall time against
        ``tolerances.max_seconds``. Whichever is reached first stops the run. The
        injected clock is compared as elapsed-since-start, so any monotonic
        reading works, including a clock a test advances by hand.
        """
        if self.remaining_seconds() <= 0:
            return StopReason.DEADLINE
        if time.perf_counter() - self.wall_started > self.tolerances.max_seconds:
            return StopReason.DEADLINE
        return None

    def remaining_seconds(self) -> float:
        """Seconds left on the tighter of the two time bounds; never negative-capped."""
        injected = self.deadline_s - (self.elapsed() - self.elapsed_started)
        wall = self.tolerances.max_seconds - (time.perf_counter() - self.wall_started)
        return min(injected, wall)

    def stop(
        self, state: MeasurementState, reason: StopReason, error: str | None = None
    ) -> None:
        self.state = state
        self.stopped_reason = reason
        self.error_code = error
        logger.info(
            "measurement stopped: state=%s reason=%s code=%s",
            state.value,
            reason.value,
            error,
        )


STAGE_NAMES: tuple[str, ...] = (
    "measure_members",
    "copy_members",
    "scan_members",
    "prepare",
    "reduce",
    "publish",
)


def measure_sources(
    inventory: Iterable[InventoryMember] | Corpus | Callable[[], Corpus],
    *,
    settings: ManagedBatchSettings,
    tolerances: MeasurementTolerances,
    output_dir: Path,
    workspace: Path | None = None,
    elapsed: Callable[[], float] | None = None,
    deadline_s: float = 3600.0,
    scope: str | None = None,
    definition: DashboardPackageDefinition | None = None,
) -> MeasurementReport:
    """Measure a bounded source inventory without publishing anything.

    The run is read-only and side-effect-free outside ``output_dir``: every member
    is copied into a private scratch **child** that is always removed again, and
    the only file that can survive is ``capacity-report.json`` — written once,
    after the whole inventory succeeded. ``workspace`` is a scratch *parent*: the
    run allocates a fresh private child inside it and removes only that child, so
    the caller's own directory and every file it already holds survive the run.

    Every refusal — a nonfinite bound, a duplicate member, a scratch or output
    location in the input tree, or overlapping scratch and report roots — is
    raised before the scratch child or the report directory is created. The
    package definition is loaded before the scratch child is allocated, and any
    failure after allocation still removes that child.
    """
    if not math.isfinite(float(deadline_s)):
        raise MeasurementError("deadline_s must be finite")
    if deadline_s <= 0:
        raise ValueError("deadline_s must be positive")
    clock = elapsed or time.monotonic
    corpus = _resolve_corpus(inventory)
    if not corpus.members:
        raise MeasurementError("an inventory must name at least one member")
    _ensure_unique_members(corpus)
    output = _ensure_owned_output(output_dir, scope, corpus)
    _ensure_disjoint_roots(workspace, output, scope, corpus)

    # The definition is loaded before anything is allocated: the load is pure
    # (it reads a packaged definition and touches no scratch), so a raised load
    # cannot leave an orphaned ``mkobi-measure-*`` child behind. Everything that
    # can fail after the scratch child exists runs inside the ``try`` below.
    package = definition or load_dashboard_package("theiss")
    root = allocate_scratch(workspace)
    started_wall = time.perf_counter()
    started_cpu = time.process_time()
    run = _Run(
        settings=settings,
        tolerances=tolerances,
        elapsed=clock,
        elapsed_started=clock(),
        deadline_s=deadline_s,
        wall_started=started_wall,
        workspace=root,
        member_root=root / WORKSPACE_MEMBERS,
        definition=package,
    )
    try:
        _run_inventory(run, corpus.members)
    finally:
        cleanup = _remove_workspace(root)
        if cleanup is CleanupState.FAILED:
            logger.warning("the probe workspace could not be fully removed")
    if run.state is MeasurementState.COMPLETE and cleanup is CleanupState.FAILED:
        run.stop(MeasurementState.BLOCKED, StopReason.DISK_BUDGET)
    report = MeasurementReport(
        inventory=scope or SYNTHETIC_INVENTORY,
        state=run.state,
        stopped_reason=run.stopped_reason,
        error_code=run.error_code,
        counts=MeasurementCounts(**run.counts),
        cardinality={label: len(keys) for label, keys in run.cardinality_keys.items()},
        grains=tuple(run.grains.values()),
        members=tuple(run.members),
        settings=settings,
        tolerances=tolerances,
        rss_baseline_bytes=tolerances.rss_baseline_bytes,
        rss_peak_bytes=read_rss_bytes(),
        cpu_seconds=time.process_time() - started_cpu,
        elapsed_seconds=time.perf_counter() - started_wall,
        stage_seconds=dict(run.stage_seconds),
        temporary_high_water_bytes=run.temporary_high_water,
        outputs=(REPORT_FILENAME,) if report_complete(run) else (),
        cleanup=cleanup,
    )
    if report.outputs:
        started = time.perf_counter()
        _publish(report, output)
        run.stage_seconds["publish"] += time.perf_counter() - started
    logger.info(
        "source capacity inventory=%s state=%s reason=%s members=%d eligible_rows=%d",
        report.inventory,
        report.state.value,
        None if report.stopped_reason is None else report.stopped_reason.value,
        report.counts.member_count,
        report.counts.eligible_rows,
    )
    return report


def report_complete(run: _Run) -> bool:
    """True when every member was measured and the run may publish its report."""
    return run.state is MeasurementState.COMPLETE and all(
        member.state is MemberState.MEASURED for member in run.members
    )


def _resolve_corpus(
    inventory: Iterable[InventoryMember] | Corpus | Callable[[], Corpus],
) -> Corpus:
    if isinstance(inventory, Corpus):
        return inventory
    if callable(inventory):
        return inventory()
    return Corpus(members=tuple(inventory))


def _ensure_owned_output(output_dir: Path, scope: str | None, corpus: Corpus) -> Path:
    """Refuse an unowned directory, and one inside the measured sources."""
    resolved = output_dir.resolve()
    _ensure_outside_sources(resolved, "the output directory", scope, corpus)
    if resolved.exists() and any(resolved.iterdir()):
        raise MeasurementError(
            "output directory is not empty, so this run does not own it"
        )
    return resolved


def contains(outer: Path, inner: Path) -> bool:
    """True when ``inner`` is ``outer`` itself or lies beneath it.

    Both paths must already be resolved. The comparison is on path *components*
    (``os.path.commonpath``) rather than on ``Path.parents`` membership or a
    string prefix, so ``/a/members`` is not mistaken for a parent of
    ``/a/members-2``. This is the single declaration of the containment
    predicate; every adapter (the probe, the sizing CLI) imports it.
    """
    outer_text = str(outer)
    inner_text = str(inner)
    return os.path.commonpath([outer_text, inner_text]) == outer_text


# Backward-compatible private alias for callers that used the former name.
_contains = contains


def _ensure_outside_sources(
    resolved: Path, label: str, scope: str | None, corpus: Corpus
) -> None:
    """Refuse a *resolved* location in the source tree or containing a source member.

    The declared ``scope`` is the source-tree root; without one, only the member
    directories themselves are protected. Both ``in``/``under`` directions are
    compared by path components, so a location that merely shares a prefix with
    the tree is not mistaken for one inside it.
    """
    if scope is not None:
        scope_root = Path(scope).resolve()
        if _contains(scope_root, resolved):
            raise MeasurementError(f"{label} must not live beneath the source tree")
    for member in corpus.members:
        if _contains(resolved, member.path.parent.resolve()):
            raise MeasurementError(f"{label} must not contain a source member")


def _ensure_disjoint_roots(
    scratch_parent: Path | None, output: Path, scope: str | None, corpus: Corpus
) -> None:
    """Refuse scratch/report locations that are in, contain or overlap the sources.

    All comparisons are on resolved paths, so a symlink alias of the source tree,
    of a member parent, or of the other root is caught as well.
    """
    if scratch_parent is None:
        return
    scratch = scratch_parent.resolve()
    _ensure_outside_sources(scratch, "the scratch location", scope, corpus)
    # The report dir may legitimately live beside the members; the scratch may
    # not: copy a member into a scratch child of its own directory and a later
    # rmtree would recurse across the source tree, so this direction is refused.
    for member in corpus.members:
        if _contains(member.path.parent.resolve(), scratch):
            raise MeasurementError(
                "the scratch location must not live beneath the source tree"
            )
    if _contains(scratch, output) or _contains(output, scratch):
        raise MeasurementError(
            "the scratch location and the report root must be separate, non-overlapping paths"
        )


def _ensure_unique_members(corpus: Corpus) -> None:
    """Refuse two inventory members that are the same file after resolution."""
    seen: set[Path] = set()
    for member in corpus.members:
        resolved = member.path.resolve()
        if resolved in seen:
            raise MeasurementError(
                "duplicate inventory member: two members resolve to the same file"
            )
        seen.add(resolved)


def allocate_scratch(workspace: Path | None) -> Path:
    """Allocate a fresh private scratch directory and return **only** that child.

    ``workspace`` is treated as a scratch parent, never as the scratch itself: a
    caller may point it at a directory that already holds its own files. When it
    is ``None`` the child is allocated in the system temporary directory instead.
    Pair every call with :func:`_remove_workspace`, which removes the child and
    refuses to recurse into anything else.
    """
    if workspace is None:
        return Path(tempfile.mkdtemp(prefix=SCRATCH_PREFIX))
    workspace.mkdir(parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(prefix=SCRATCH_PREFIX, dir=workspace))


def _prepare_workspace(workspace: Path | None) -> Path:
    """Backward-compatible name for :func:`allocate_scratch`."""
    return allocate_scratch(workspace)


def _remove_workspace(root: Path) -> CleanupState:
    """Remove a scratch directory this module allocated; nothing else.

    Only a directory named with :data:`SCRATCH_PREFIX` is removed, so a caller's
    own scratch parent can never be deleted by a mistaken call.
    """
    if not root.name.startswith(SCRATCH_PREFIX):
        raise MeasurementError(
            "refusing to remove a caller-owned directory: only an allocated scratch "
            "child may be removed"
        )
    shutil.rmtree(root, ignore_errors=True)
    return CleanupState.COMPLETE if not root.exists() else CleanupState.FAILED


def _publish(report: MeasurementReport, output: Path) -> None:
    """Write the single report, atomically, only after a complete run."""
    output.mkdir(parents=True, exist_ok=True)
    target = output / REPORT_FILENAME
    staged = output / f".{REPORT_FILENAME}.partial"
    try:
        staged.write_text(serialize_report(report.as_report()), encoding="utf-8")
        staged.replace(target)
    finally:
        staged.unlink(missing_ok=True)


def _run_inventory(run: _Run, members: tuple[InventoryMember, ...]) -> None:
    """Measure members in order, stopping at the first refusal or stop bound."""
    run.member_root.mkdir(parents=True, exist_ok=True)
    measured: set[Path] = set()
    for index, member in enumerate(members):
        if index >= run.settings.max_members:
            run.stop(
                MeasurementState.PARTIAL,
                StopReason.MEMBER_COUNT,
                ErrorCode.FILE_TOO_LARGE.value,
            )
            break
        if run.out_of_time() is not None:
            run.members.append(
                MemberMeasurement(
                    path=member.path, name=member.path.name, state=MemberState.STOPPED
                )
            )
            measured.add(member.path)
            run.stop(MeasurementState.PARTIAL, StopReason.DEADLINE)
            break
        if (
            read_rss_bytes() - run.tolerances.rss_baseline_bytes
            > run.tolerances.max_rss_bytes
        ):
            run.members.append(
                MemberMeasurement(
                    path=member.path, name=member.path.name, state=MemberState.STOPPED
                )
            )
            measured.add(member.path)
            run.stop(MeasurementState.BLOCKED, StopReason.RSS_BUDGET)
            break
        outcome = _measure_one(run, member, index=index)
        run.members.append(outcome)
        measured.add(member.path)
        if outcome.state in (MemberState.STOPPED, MemberState.REFUSED):
            break
    if run.stopped_reason is not None:
        # Everything after the stop is reported pending and carries no numbers.
        for member in members:
            if member.path not in measured:
                run.members.append(
                    MemberMeasurement(
                        path=member.path,
                        name=member.path.name,
                        state=MemberState.PENDING,
                    )
                )
    run.counts["member_count"] = sum(
        1 for member in run.members if member.state is MemberState.MEASURED
    )


def _measure_one(
    run: _Run, member: InventoryMember, *, index: int
) -> MemberMeasurement:
    """Stage, stream, count and reduce one member; returns its final state."""
    path = member.path
    name = path.name
    if not path.is_file():
        run.stop(MeasurementState.BLOCKED, StopReason.SOURCE_CHANGED)
        return MemberMeasurement(path=path, name=name, state=MemberState.REFUSED)
    compressed = path.stat().st_size
    if (
        compressed > run.settings.max_member_compressed_bytes
        or run.counts["compressed_bytes"] + compressed
        > run.settings.max_total_compressed_bytes
    ):
        run.stop(
            MeasurementState.BLOCKED,
            StopReason.EXPANSION_CAP,
            ErrorCode.FILE_TOO_LARGE.value,
        )
        return MemberMeasurement(
            path=path,
            name=name,
            state=MemberState.REFUSED,
            compressed_bytes=compressed,
            error_code=ErrorCode.FILE_TOO_LARGE.value,
        )

    started = time.perf_counter()
    streamed = measure_member(
        path,
        member_bytes_limit=run.settings.max_member_expanded_bytes,
        total_remaining_bytes=run.settings.max_total_expanded_bytes
        - run.counts["expanded_bytes"],
        remaining_seconds=run.remaining_seconds,
    )
    run.add_stage("measure_members", time.perf_counter() - started)
    if streamed.state is MemberState.STOPPED:
        run.stop(MeasurementState.PARTIAL, StopReason.DEADLINE)
        return MemberMeasurement(
            path=path,
            name=name,
            state=MemberState.STOPPED,
            compressed_bytes=compressed,
            allowed_expanded_bytes=streamed.allowed_expanded_bytes,
            streamed_high_water_bytes=streamed.streamed_high_water_bytes,
        )
    if streamed.state is MemberState.REFUSED:
        reason = (
            StopReason.EXPANSION_CAP
            if streamed.error_code == ErrorCode.FILE_TOO_LARGE.value
            else StopReason.INVALID_ARCHIVE
        )
        run.stop(MeasurementState.BLOCKED, reason, streamed.error_code)
        return MemberMeasurement(
            path=path,
            name=name,
            state=MemberState.REFUSED,
            compressed_bytes=compressed,
            expanded_bytes=streamed.expanded_bytes,
            allowed_expanded_bytes=streamed.allowed_expanded_bytes,
            streamed_high_water_bytes=streamed.streamed_high_water_bytes,
            error_code=streamed.error_code,
        )

    started = time.perf_counter()
    staged = run.member_root / f"{index:04d}{path.suffix}"
    shutil.copyfile(path, staged)
    reserved = _workspace_bytes(run.workspace)
    run.temporary_high_water = max(run.temporary_high_water, reserved)
    run.add_stage("copy_members", time.perf_counter() - started)
    if reserved > run.tolerances.max_disk_bytes:
        staged.unlink(missing_ok=True)
        run.stop(MeasurementState.BLOCKED, StopReason.DISK_BUDGET)
        return MemberMeasurement(
            path=path, name=name, state=MemberState.REFUSED, compressed_bytes=compressed
        )

    started = time.perf_counter()
    loader = build_loader(
        run.definition,
        bytes_limit=min(
            run.settings.max_member_expanded_bytes,
            run.settings.max_total_expanded_bytes - run.counts["expanded_bytes"],
        ),
    )
    try:
        source, canonical = prepare_member(loader, run.definition, staged)
    except (AppException, pl.exceptions.PolarsError, ValueError) as error:
        staged.unlink(missing_ok=True)
        run.add_stage("scan_members", time.perf_counter() - started)
        found = _classify(error)
        run.stop(MeasurementState.BLOCKED, found[0], found[1])
        return MemberMeasurement(
            path=path,
            name=name,
            state=MemberState.REFUSED,
            compressed_bytes=compressed,
            expanded_bytes=streamed.expanded_bytes,
            allowed_expanded_bytes=streamed.allowed_expanded_bytes,
            streamed_high_water_bytes=streamed.streamed_high_water_bytes,
            error_code=found[1],
        )
    run.add_stage("scan_members", time.perf_counter() - started)

    started = time.perf_counter()
    try:
        source_rows = _count_rows(source, run.settings.chunk_rows)
        eligible_rows = _count_rows(canonical, run.settings.chunk_rows)
    except (AppException, pl.exceptions.PolarsError, ValueError) as error:
        staged.unlink(missing_ok=True)
        run.add_stage("prepare", time.perf_counter() - started)
        found = _classify(error)
        run.stop(MeasurementState.BLOCKED, found[0], found[1])
        return MemberMeasurement(
            path=path,
            name=name,
            state=MemberState.REFUSED,
            compressed_bytes=compressed,
            expanded_bytes=streamed.expanded_bytes,
            allowed_expanded_bytes=streamed.allowed_expanded_bytes,
            streamed_high_water_bytes=streamed.streamed_high_water_bytes,
            error_code=found[1],
        )
    run.add_stage("prepare", time.perf_counter() - started)

    started = time.perf_counter()
    try:
        aggregate_rows, frame_bytes = _reduce_grains(run, canonical)
    except _Charged:
        staged.unlink(missing_ok=True)
        run.add_stage("reduce", time.perf_counter() - started)
        return MemberMeasurement(
            path=path,
            name=name,
            state=MemberState.REFUSED,
            compressed_bytes=compressed,
            expanded_bytes=streamed.expanded_bytes,
            allowed_expanded_bytes=streamed.allowed_expanded_bytes,
            streamed_high_water_bytes=streamed.streamed_high_water_bytes,
            error_code=run.error_code,
        )
    finally:
        staged.unlink(missing_ok=True)
    run.add_stage("reduce", time.perf_counter() - started)

    if run.out_of_time() is not None:
        run.stop(MeasurementState.PARTIAL, StopReason.DEADLINE)
        return MemberMeasurement(
            path=path,
            name=name,
            state=MemberState.STOPPED,
            compressed_bytes=compressed,
            expanded_bytes=streamed.expanded_bytes,
            allowed_expanded_bytes=streamed.allowed_expanded_bytes,
            streamed_high_water_bytes=streamed.streamed_high_water_bytes,
        )

    run.counts["compressed_bytes"] += compressed
    run.counts["expanded_bytes"] += streamed.expanded_bytes
    run.counts["source_rows"] += source_rows
    run.counts["eligible_rows"] += eligible_rows
    run.counts["excluded_rows"] += source_rows - eligible_rows
    run.counts["aggregate_rows"] += aggregate_rows
    return MemberMeasurement(
        path=path,
        name=name,
        state=MemberState.MEASURED,
        compressed_bytes=compressed,
        expanded_bytes=streamed.expanded_bytes,
        allowed_expanded_bytes=streamed.allowed_expanded_bytes,
        streamed_high_water_bytes=streamed.streamed_high_water_bytes,
        source_rows=source_rows,
        eligible_rows=eligible_rows,
        excluded_rows=source_rows - eligible_rows,
        aggregate_rows=aggregate_rows,
        frame_bytes=frame_bytes,
    )


def _classify(error: BaseException) -> tuple[StopReason, str]:
    """Map a production refusal to a stop reason and its stable error code."""
    code = (
        str(error.code)
        if isinstance(error, AppException)
        else ErrorCode.VALIDATION_ERROR.value
        if isinstance(error, (pl.exceptions.PolarsError, ValueError))
        else ErrorCode.INVALID_FILE_TYPE.value
    )
    if code == ErrorCode.FILE_TOO_LARGE.value:
        return StopReason.EXPANSION_CAP, code
    if code == ErrorCode.INVALID_FILE_TYPE.value:
        return StopReason.INVALID_ARCHIVE, code
    return StopReason.INVALID_SOURCE, code


def _count_rows(source: pl.LazyFrame, chunk_rows: int) -> int:
    """Count through the production batch boundary, so parser errors stay inside it."""
    iterator = CSVLoader.checked_batches(
        source.select(pl.len().alias("count")), chunk_rows
    )
    try:
        return sum(int(frame.item()) for frame in iterator)
    finally:
        iterator.close()


def _reduce_grains(run: _Run, canonical: pl.LazyFrame) -> tuple[int, int]:
    """Group per packaged chart exactly as preparation does; charge the budgets.

    Every grouped frame is charged against ``max_aggregate_rows`` and
    ``max_intermediate_bytes`` before its bytes reach the high-water mark. A
    charge failure is a production refusal and ends the run.
    """
    rows_total = 0
    bytes_total = 0
    # The aggregate row budget is cumulative over the whole run: a group row is
    # charged as it is produced, not once a member finishes, so a member that
    # crosses the budget mid-grain is refused rather than counted as complete.
    seen = run.counts["aggregate_rows"]
    keys = chart_keys(run.definition)
    retained = list(
        dict.fromkeys(name for columns in keys.values() for name in columns)
    )
    retained += [name for chart in run.definition.charts for name in chart.measure_ids]
    retained = list(dict.fromkeys(retained))
    frame = canonical.select(retained).collect(engine="streaming")
    for label, columns in keys.items():
        run.cardinality_keys.setdefault(label, set()).update(
            frame.select(list(columns)).unique().iter_rows()
        )
    for chart in run.definition.charts:
        grouped = frame.group_by(list(chart.dimensions)).agg([
            pl.col(name).sum().alias(name) for name in chart.measure_ids
        ])
        rows = grouped.height
        frame_bytes = int(grouped.estimated_size())
        seen += rows
        if seen > run.settings.max_aggregate_rows:
            run.stop(
                MeasurementState.BLOCKED,
                StopReason.AGGREGATE_ROWS,
                ErrorCode.FILE_TOO_LARGE.value,
            )
            raise _Charged
        if bytes_total + frame_bytes > run.settings.max_intermediate_bytes:
            run.stop(
                MeasurementState.BLOCKED,
                StopReason.EXPANSION_CAP,
                ErrorCode.FILE_TOO_LARGE.value,
            )
            raise _Charged
        if not grouped.select(
            pl.all_horizontal([
                pl.col(name).is_finite() for name in chart.measure_ids
            ]).all()
        ).item():
            run.stop(
                MeasurementState.BLOCKED,
                StopReason.INVALID_SOURCE,
                ErrorCode.VALIDATION_ERROR.value,
            )
            raise _Charged
        bytes_total += frame_bytes
        rows_total += rows
        run.temporary_high_water = max(run.temporary_high_water, bytes_total)
        previous = run.grains.get(chart.code)
        run.grains[chart.code] = GrainMeasurement(
            code=chart.code,
            chart_id=str(chart.id),
            dimensions=tuple(chart.dimensions),
            measure_ids=tuple(chart.measure_ids),
            parts=(previous.parts if previous else 0) + 1,
            rows=(previous.rows if previous else 0) + rows,
            frame_bytes=(previous.frame_bytes if previous else 0) + frame_bytes,
        )
    return rows_total, bytes_total


def _workspace_bytes(root: Path) -> int:
    return sum(path.stat().st_size for path in root.rglob("*") if path.is_file())


def member_digest(path: Path) -> str:
    """SHA-256 of a member, read in bounded chunks; the probe never mutates it."""
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(SCAN_CHUNK_BYTES), b""):
            digest.update(block)
    return digest.hexdigest()


class _Charged(Exception):
    """Internal control flow: a production budget was exceeded mid-member."""


__all__ = [
    "BASE_GRAIN",
    "COUNTS_KEYS",
    "CleanupState",
    "Corpus",
    "GRAIN_KEYS",
    "GrainMeasurement",
    "InventoryMember",
    "MeasurementCounts",
    "MeasurementError",
    "MeasurementReport",
    "MeasurementState",
    "MeasurementTolerances",
    "MemberMeasurement",
    "MemberState",
    "PRODUCTION_LIMIT_FIELDS",
    "REPORT_FILENAME",
    "REPORT_KEYS",
    "SCAN_CHUNK_BYTES",
    "SCRATCH_PREFIX",
    "SYNTHETIC_INVENTORY",
    "StopReason",
    "allocate_scratch",
    "base_cardinality",
    "build_loader",
    "chart_keys",
    "contains",
    "error_code_of",
    "gzip_member",
    "load_dashboard_package",
    "measure_member",
    "measure_sources",
    "member_digest",
    "prepare_member",
    "read_rss_bytes",
    "rss_source",
    "serialize_report",
]
