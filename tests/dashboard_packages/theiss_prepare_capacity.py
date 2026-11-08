"""Worker-equivalent capacity adapter around the production batch preparation call.

What this module measures
-------------------------
The ingestion worker stages every member of one batch into a single private
staging root and then calls ``mkobi.data.processing.package_batch.prepare_batch``
exactly once for the complete inventory. That synchronous call is the only place
whose counters are the true preparation charge: it writes every member *part* and
then the final global merge, and its cumulative ``intermediate_rows`` /
``intermediate_bytes`` cover both.

This adapter repeats exactly that shape, with synthetic or authorized inputs, and
returns sanitized evidence. It does **not** re-implement preparation: the
production callable is used unchanged, with the caller's explicit
``ManagedBatchSettings`` as every charge.

What this module is *not*
-------------------------
It owns no database session, queue, lease, network call or publication. The
disposable binding, admission and claim are minted from the installed Theiss
package definition just as ``test_batch_preparation.py`` does; nothing is
persisted. Every write happens beneath a private scratch child that is removed
before the evidence is returned. Hard wall/memory/disk ceilings are the caller's
responsibility (task 044), not this adapter's.
"""

from __future__ import annotations

import hashlib
import logging
import shutil
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from uuid import uuid4

from mkobi.config import ManagedBatchSettings
from mkobi.dashboard_packages.registry import load_dashboard_package
from mkobi.data.processing.package_batch import prepare_batch
from mkobi.models.dashboard_package import (
    DashboardPackageBinding,
    DashboardPackageRuntimeIds,
    definition_fingerprints,
)
from mkobi.models.enums import ErrorCode, FileExtensionEnum
from mkobi.models.ingestion_batch import (
    BatchAdmission,
    BatchMemberDeclaration,
    ExecutionClaim,
    FrozenBatchContext,
    PreparedBatch,
    PreparedMember,
)
from mkobi.utils.batch_staging import BatchStaging
from mkobi.utils.exceptions import AppException

from tests.dashboard_packages.theiss_measure_sources import (
    CleanupState,
    allocate_scratch,
    member_digest,
    read_rss_bytes,
)

logger = logging.getLogger(__name__)

DEFAULT_DASHBOARD = "theiss"
GENERATION = 1


class CapacityState(StrEnum):
    """Whether the inventory was prepared in full or stopped on a typed refusal."""

    COMPLETE = "complete"
    STOPPED = "stopped"


class CapacityStop(StrEnum):
    """Why a run stopped instead of returning a complete charge."""

    AGGREGATE_ROWS = "aggregate_rows"
    INTERMEDIATE_BYTES = "intermediate_bytes"
    EXPANDED_BYTES = "expanded_bytes"
    COMPRESSED_BYTES = "compressed_bytes"
    MEMBER_COUNT = "member_count"
    SOURCE_CHANGED = "source_changed"
    CANCELLED = "cancelled"
    REFUSED = "refused"


class CapacityError(RuntimeError):
    """A configuration or ownership error detected before any work starts."""


class CapacityCancelled(RuntimeError):
    """The cooperative stop hook asked the run to end."""


REPORT_KEYS: tuple[str, ...] = (
    "state",
    "sanitized",
    "stop",
    "error_code",
    "counts",
    "members",
    "graphs",
    "resource",
    "inventory",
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
    "intermediate_rows",
    "intermediate_bytes",
)

MEMBER_KEYS: tuple[str, ...] = (
    "name",
    "compressed_bytes",
    "expanded_bytes",
    "source_rows",
    "eligible_rows",
    "aggregate_rows",
    "intermediate_bytes",
)

GRAPH_KEYS: tuple[str, ...] = (
    "code",
    "parts",
    "rows",
    "bytes",
)


# --- Evidence ----------------------------------------------------------------


@dataclass(frozen=True)
class MemberEvidence:
    """One member's part facts; the name is a position, never a file name."""

    position: int
    compressed_bytes: int
    expanded_bytes: int
    source_rows: int
    eligible_rows: int
    aggregate_rows: int
    intermediate_bytes: int

    def as_report(self) -> dict[str, object]:
        return {
            "name": f"member_{self.position:02d}",
            "compressed_bytes": self.compressed_bytes,
            "expanded_bytes": self.expanded_bytes,
            "source_rows": self.source_rows,
            "eligible_rows": self.eligible_rows,
            "aggregate_rows": self.aggregate_rows,
            "intermediate_bytes": self.intermediate_bytes,
        }


@dataclass(frozen=True)
class GraphEvidence:
    """One merged chart graph: the whole-inventory reduction, never a part."""

    code: str
    parts: int
    rows: int
    bytes: int

    def as_report(self) -> dict[str, object]:
        return {"code": self.code, "parts": self.parts, "rows": self.rows, "bytes": self.bytes}


@dataclass(frozen=True)
class CapacityCounts:
    """Succinct totals; ``intermediate_*`` is the cumulative production charge."""

    member_count: int = 0
    compressed_bytes: int = 0
    expanded_bytes: int = 0
    source_rows: int = 0
    eligible_rows: int = 0
    excluded_rows: int = 0
    aggregate_rows: int = 0
    intermediate_rows: int = 0
    intermediate_bytes: int = 0

    def as_report(self) -> dict[str, int]:
        return {name: int(getattr(self, name)) for name in COUNTS_KEYS}


@dataclass(frozen=True)
class CapacityReport:
    """The immutable sanitized result of one adapter run."""

    state: CapacityState
    stop: CapacityStop | None
    error_code: str | None
    counts: CapacityCounts
    members: tuple[MemberEvidence, ...]
    graphs: tuple[GraphEvidence, ...]
    content_digest: str
    compressed_total: int
    scratch_high_water_bytes: int
    rss_peak_bytes: int
    cpu_seconds: float
    elapsed_seconds: float
    cleanup: CleanupState

    def as_report(self) -> dict[str, object]:
        """A sanitized, JSON-serialisable document of numbers and state names."""
        return {
            "state": self.state.value,
            "sanitized": True,
            "stop": None if self.stop is None else self.stop.value,
            "error_code": self.error_code,
            "counts": self.counts.as_report(),
            "members": [member.as_report() for member in self.members],
            "graphs": [graph.as_report() for graph in self.graphs],
            "resource": {
                "scratch_high_water_bytes": self.scratch_high_water_bytes,
                "rss_peak_bytes": self.rss_peak_bytes,
                "cpu_seconds": round(self.cpu_seconds, 6),
                "elapsed_seconds": round(self.elapsed_seconds, 6),
            },
            "inventory": {
                "content_digest": self.content_digest,
                "compressed_bytes": self.compressed_total,
            },
            "cleanup": self.cleanup.value,
        }


@dataclass(frozen=True)
class PreparedEvidence:
    """What a caller may observe while the private scratch tree still exists.

    It is handed to ``on_prepared`` exactly once, immediately after
    ``prepare_batch`` returns and before cleanup, so a caller can reconcile the
    reported charge with the files that were actually written.
    """

    prepared: PreparedBatch
    staging_root: Path
    staged_originals: tuple[Path, ...]


def serialize_report(report: Mapping[str, object]) -> str:
    """Deterministic JSON, so two runs over one inventory are comparable."""
    import json  # noqa: PLC0415

    return json.dumps(report, indent=2, sort_keys=True)


# --- Disposable production context -------------------------------------------


def disposable_context(
    count: int, *, dashboard: str = DEFAULT_DASHBOARD
) -> tuple[BatchAdmission, ExecutionClaim]:
    """Mint an admission and claim from the installed definition; nothing persists.

    This mirrors ``test_batch_preparation.py``: the binding, runtime graph ids,
    context and members are all in-memory values. The batch id is fresh, so two
    runs can never share a staging root.
    """
    definition = load_dashboard_package(dashboard)
    full, data = definition_fingerprints(definition)
    manifest = definition.manifest
    binding = DashboardPackageBinding(
        package_key=manifest.key,
        schema_version=manifest.schema_version,
        version=manifest.version,
        processor_key=manifest.processor,
        processor_version=manifest.processor_version,
        snapshot=definition,
        fingerprint=full,
        data_contract_fingerprint=data,
        definition_revision=1,
        runtime_ids=DashboardPackageRuntimeIds(
            graphs={chart.id: uuid4() for chart in definition.charts}
        ),
    )
    admission = BatchAdmission(
        id=uuid4(),
        context=FrozenBatchContext(
            dashboard_id=uuid4(),
            uploader_id=uuid4(),
            binding=binding,
            reset_epoch=0,
        ),
        members=tuple(
            BatchMemberDeclaration(
                id=uuid4(),
                ordinal=index,
                filename=f"display{index}.csv.gz",
                extension=FileExtensionEnum.CSV_GZ,
            )
            for index in range(count)
        ),
    )
    claim = ExecutionClaim(batch_id=admission.id, generation=GENERATION, token=uuid4())
    return admission, claim


def _stage(
    paths: Sequence[Path],
    staging: BatchStaging,
    admission: BatchAdmission,
    check_cancelled: Callable[[], None] | None,
) -> tuple[tuple[int, str], ...]:
    """Copy each bounded source into the single staging root; hash while copying."""
    staged: list[tuple[int, str]] = []
    for path, declaration in zip(paths, admission.members, strict=True):
        if check_cancelled is not None:
            check_cancelled()
        target = staging.create_parent(declaration.original_reference)
        shutil.copyfile(path, target)
        staged.append((target.stat().st_size, member_digest(target)))
    return tuple(staged)


def _inventory_digest(staged: Sequence[tuple[int, str]]) -> str:
    """A digest of the ordered, verified staged contents: size and SHA-256 each."""
    digest = hashlib.sha256()
    for size, sha256 in staged:
        digest.update(f"{size}:{sha256}\n".encode("ascii"))
    return digest.hexdigest()


def _tree_bytes(root: Path) -> int:
    return sum(path.stat().st_size for path in root.rglob("*") if path.is_file())


def _classify(
    error: AppException,
    settings: ManagedBatchSettings,
    staged: Sequence[tuple[int, str]],
) -> CapacityStop:
    """Name the production budget that produced a ``FILE_TOO_LARGE`` refusal.

    ``prepare_batch`` raises one typed code for every budget and its details are
    not a stable vocabulary, so the budget is identified from the same quantities
    the production call checks, in the same order: member count, then per-member
    and total compressed bytes. A refusal that none of those explains is the
    expanded-byte or intermediate-byte budget, and is named from the measured
    stage: aggregate-row/intermediate-byte refusals happen after staging, so the
    only bound left before writes is expansion.
    """
    if error.code != ErrorCode.FILE_TOO_LARGE:
        return CapacityStop.REFUSED
    detail = error.detail.lower()
    if "aggregate row" in detail:
        return CapacityStop.AGGREGATE_ROWS
    if "intermediate byte" in detail:
        return CapacityStop.INTERMEDIATE_BYTES
    total = sum(size for size, _ in staged)
    if len(staged) > settings.max_members:
        return CapacityStop.MEMBER_COUNT
    if total > settings.max_total_compressed_bytes or any(
        size > settings.max_member_compressed_bytes for size, _ in staged
    ):
        return CapacityStop.COMPRESSED_BYTES
    # The remaining pre-write budget is the expanded-byte ceiling: the loader
    # refuses a decompressed stream over ``max_file_size`` before preparation.
    return CapacityStop.EXPANDED_BYTES


def _member_evidence(members: Sequence[PreparedMember], staged: Sequence[tuple[int, str]]) -> tuple[MemberEvidence, ...]:
    return tuple(
        MemberEvidence(
            position=position,
            compressed_bytes=staged[position][0],
            expanded_bytes=member.preparation.expanded_bytes,
            source_rows=member.preparation.counts.source_rows,
            eligible_rows=member.preparation.counts.eligible_rows,
            aggregate_rows=member.preparation.counts.aggregate_rows,
            intermediate_bytes=member.preparation.intermediate_bytes,
        )
        for position, member in enumerate(members)
    )


def _graph_evidence(prepared: PreparedBatch, definition_order: Sequence[str]) -> tuple[GraphEvidence, ...]:
    return tuple(
        GraphEvidence(
            code=chart_id,
            parts=len(graph.parts),
            rows=sum(part.rows for part in graph.parts),
            bytes=sum(part.bytes for part in graph.parts),
        )
        for chart_id, graph in zip(definition_order, prepared.graphs, strict=True)
    )


def _validate_inputs(paths: Sequence[Path]) -> tuple[Path, ...]:
    if not paths:
        raise CapacityError("an inventory must name at least one member")
    seen: set[Path] = set()
    resolved: list[Path] = []
    for path in paths:
        if not path.is_absolute():
            raise CapacityError("inventory members must be absolute paths")
        canonical = path.resolve()
        if canonical in seen:
            raise CapacityError("duplicate inventory member: two members resolve to the same file")
        seen.add(canonical)
        resolved.append(canonical)
    for path in resolved:
        if not path.is_file():
            raise CapacityError("inventory member is not a file")
    return tuple(resolved)


def prepare_capacity(
    paths: Sequence[Path],
    *,
    settings: ManagedBatchSettings,
    scratch_parent: Path,
    check_cancelled: Callable[[], None] | None = None,
    on_prepared: Callable[[PreparedEvidence], None] | None = None,
    dashboard: str = DEFAULT_DASHBOARD,
) -> CapacityReport:
    """Stage the whole inventory once, then measure one production preparation.

    ``settings`` is the caller's explicit ``ManagedBatchSettings`` and is the only
    source of every production charge. ``check_cancelled`` is consulted during
    staging and, unchanged, at the production callback. The private scratch child
    is removed before this function returns, on every path.
    """
    inventory = _validate_inputs(tuple(paths))
    definition = load_dashboard_package(dashboard)
    definition_order = tuple(chart.id for chart in definition.charts)

    started_wall = time.perf_counter()
    started_cpu = time.process_time()
    rss_before = read_rss_bytes()
    scratch = allocate_scratch(scratch_parent)
    admission, claim = disposable_context(len(inventory), dashboard=dashboard)
    staging = BatchStaging(scratch, admission.id)
    staged: tuple[tuple[int, str], ...] = ()
    prepared: PreparedBatch | None = None
    stop: CapacityStop | None = None
    error_code: str | None = None
    high_water = 0
    try:
        try:
            staged = _stage(inventory, staging, admission, check_cancelled)
            prepared = prepare_batch(
                admission,
                claim,
                staging,
                settings,
                check_cancelled=check_cancelled,
            )
        except CapacityCancelled as cancelled:
            logger.info("preparation capacity run cancelled: %s", cancelled)
            stop, error_code = CapacityStop.CANCELLED, None
        except AppException as refusal:
            stop, error_code = _classify(refusal, settings, staged), str(refusal.code)
            logger.info("preparation capacity run stopped: stop=%s", stop.value)
        # The high-water mark is read while every original and intermediate part
        # is still on disk, so it is the true peak the worker would need.
        high_water = _tree_bytes(scratch)
        if prepared is not None and on_prepared is not None:
            on_prepared(_evidence(prepared, staging, admission))
    finally:
        cleanup = _remove_scratch(scratch)

    if stop is not None:
        return CapacityReport(
            state=CapacityState.STOPPED,
            stop=stop,
            error_code=error_code,
            counts=CapacityCounts(compressed_bytes=sum(size for size, _ in staged)),
            members=(),
            graphs=(),
            content_digest=_inventory_digest(staged),
            compressed_total=sum(size for size, _ in staged),
            scratch_high_water_bytes=high_water,
            rss_peak_bytes=max(read_rss_bytes() - rss_before, 0),
            cpu_seconds=time.process_time() - started_cpu,
            elapsed_seconds=time.perf_counter() - started_wall,
            cleanup=cleanup,
        )
    if prepared is None:  # pragma: no cover - a complete run always has a batch
        raise CapacityError("preparation returned no batch for a complete inventory")

    compiled = _member_evidence(prepared.members, staged)
    return CapacityReport(
        state=CapacityState.COMPLETE,
        stop=None,
        error_code=None,
        counts=CapacityCounts(
            member_count=len(prepared.members),
            compressed_bytes=sum(size for size, _ in staged),
            expanded_bytes=sum(member.expanded_bytes for member in compiled),
            source_rows=prepared.counts.source_rows,
            eligible_rows=prepared.counts.eligible_rows,
            excluded_rows=prepared.counts.excluded_rows,
            aggregate_rows=prepared.counts.aggregate_rows,
            intermediate_rows=prepared.intermediate_rows,
            intermediate_bytes=prepared.intermediate_bytes,
        ),
        members=compiled,
        graphs=_graph_evidence(prepared, definition_order),
        content_digest=_inventory_digest(staged),
        compressed_total=sum(size for size, _ in staged),
        scratch_high_water_bytes=high_water,
        rss_peak_bytes=max(read_rss_bytes() - rss_before, 0),
        cpu_seconds=time.process_time() - started_cpu,
        elapsed_seconds=time.perf_counter() - started_wall,
        cleanup=cleanup,
    )


def _evidence(
    prepared: PreparedBatch, staging: BatchStaging, admission: BatchAdmission
) -> PreparedEvidence:
    return PreparedEvidence(
        prepared=prepared,
        staging_root=staging.root,
        staged_originals=tuple(
            staging.resolve(declaration.original_reference) for declaration in admission.members
        ),
    )


def _remove_scratch(scratch: Path) -> CleanupState:
    """Remove only the private child this module allocated."""
    shutil.rmtree(scratch, ignore_errors=True)
    if scratch.exists():
        logger.warning("the preparation scratch child could not be fully removed")
        return CleanupState.FAILED
    return CleanupState.COMPLETE


__all__ = [
    "COUNTS_KEYS",
    "GRAPH_KEYS",
    "MEMBER_KEYS",
    "REPORT_KEYS",
    "CapacityCancelled",
    "CapacityCounts",
    "CapacityError",
    "CapacityReport",
    "CapacityState",
    "CapacityStop",
    "GraphEvidence",
    "MemberEvidence",
    "PreparedEvidence",
    "disposable_context",
    "prepare_capacity",
    "serialize_report",
]
