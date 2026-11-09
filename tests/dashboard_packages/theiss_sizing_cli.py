"""Bounded, manifest-validated sizing run over the worker preparation path.

What this module is
-------------------
A small operator CLI that makes the worker-equivalent adapter in
``theiss_prepare_capacity`` reproducible in one isolated Linux process. It accepts
a **closed** versioned manifest, resolves every input inside an approved read-only
source root, verifies each input's size and SHA-256 **during** staging, and then
hands the verified paths to the adapter, which calls the production
``prepare_batch`` exactly once.

Contract
--------
* Exit ``0`` — the complete inventory was prepared.
* Exit ``1`` — the run stopped: a production refusal, a cooperative stop
  (``CapacityCancelled`` from ``check_cancelled``) or an exception raised in
  process. Safe partial evidence is written, never approval.
* Exit ``2`` — the preflight refused the manifest (mismatch, escape, duplicate,
  nonfinite bound, or roots inside the input tree). Preparation and publication
  are never reached.

Evidence lifetime
-----------------
The tool writes a **started** evidence document atomically **before** it
prepares anything, and replaces it atomically with the final document when the
run completes, stops or is refused. A hard kill (``SIGKILL``, a default
``SIGTERM`` with no handler installed, or the kernel OOM killer) cannot run
Python code at all, so it cannot replace the document: the report directory
then holds only the started document, which says ``state: "started"``,
``approved: false`` and carries no ``exit_code`` field. A hard kill is reported by the
**runner's own** exit status (``124`` after ``timeout``, ``137`` after an OOM
kill), never by this tool — the tool's exit ``1`` is the *cooperative* stop.

The evidence is sanitized, written atomically (temp file + ``Path.replace``) and
carries the ordered inventory digest plus the candidate identity. Hard wall,
memory and disk limits belong to the container runner described in
``docs/06-backend/testing.md``; this module records the elapsed bound but does not
enforce one itself. It opens no database session, queue or network connection and
publishes nothing.
"""

from __future__ import annotations

import argparse
import errno
import hashlib
import json
import logging
import math
import re
import secrets
import time
from collections.abc import Callable, Mapping, Sequence
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from mkobi.config import ManagedBatchSettings

from tests.dashboard_packages.theiss_measure_sources import contains as _contains
from tests.dashboard_packages.theiss_prepare_capacity import (
    CapacityCancelled,
    CapacityReport,
    CapacityState,
    CapacityStop,
    CleanupState,
    ExpectedMember,
    prepare_capacity,
)

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 1
EVIDENCE_FILENAME = "sizing-evidence.json"
STARTED_EVIDENCE_FILENAME = "sizing-started.json"
DIGEST_PATTERN = r"^[0-9a-f]{64}$"
IMAGE_DIGEST_PATTERN = r"^sha256:[0-9a-f]{64}$"

EXIT_COMPLETE = 0
EXIT_STOPPED = 1
EXIT_REFUSED = 2

HASH_CHUNK_BYTES = 1 << 20
# The hard outer kill sits this far past the cooperative wall deadline, so a
# run that honours its own hook always stops cleanly first.
HARD_TIMEOUT_GRACE_SECONDS = 60.0


class StopReason(StrEnum):
    """Why a run ended with exit 1 rather than a complete inventory."""

    PRODUCTION_REFUSAL = "production_refusal"
    CANCELLED = "cancelled"
    RUNNER_STOP = "runner_stop"
    # The staged bytes did not reproduce the approved ordered-contents digest.
    CONTENTS_MISMATCH = "contents_mismatch"
    # The private scratch child survived, so the run is not a pass.
    CLEANUP_FAILED = "cleanup_failed"
    # A bounded outer resource (the scratch mount) ran out during the run.
    RESOURCE_EXHAUSTED = "resource_exhausted"


class Refusal(StrEnum):
    """Stable preflight refusal types; the detail never names a host path."""

    INVALID_MANIFEST = "invalid_manifest"
    SCHEMA_VERSION = "schema_version"
    UNSUPPORTED_PATH = "unsupported_path"
    PATH_ESCAPE = "path_escape"
    DUPLICATE_INPUT = "duplicate_input"
    SIZE_MISMATCH = "size_mismatch"
    DIGEST_MISMATCH = "digest_mismatch"
    ROOT_INSIDE_SOURCES = "root_inside_sources"
    OVERLAPPING_ROOTS = "overlapping_roots"
    # The run's private directory could not be reserved exclusively.
    RUN_DIRECTORY_OCCUPIED = "run_directory_occupied"
    # A real run's approved isolation envelope is incomplete.
    ENVELOPE_INCOMPLETE = "envelope_incomplete"


class SizingError(RuntimeError):
    """The preflight refused the run before any preparation was attempted."""

    def __init__(self, refusal: Refusal, detail: str) -> None:
        super().__init__(detail)
        self.refusal = refusal
        self.detail = detail


# --- The closed manifest -----------------------------------------------------


class ManifestInput(BaseModel):
    """One expected inventory entry: a relative path, its size and its digest."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    path: str = Field(min_length=1, max_length=512)
    compressed_bytes: int = Field(gt=0)
    sha256: str = Field(pattern=DIGEST_PATTERN)

    @field_validator("path")
    @classmethod
    def relative_posix_path(cls, value: str) -> str:
        """Reject absolute paths, drive letters, backslashes and ``.``/``..`` parts."""
        if value.startswith(("/", "\\")) or ":" in value or "\\" in value:
            raise ValueError("input paths must be relative POSIX paths")
        parts = value.split("/")
        if any(part in ("", ".", "..") for part in parts):
            raise ValueError("input paths must not contain '.', '..' or empty parts")
        return value


class SizingRunManifest(BaseModel):
    """The closed versioned manifest a sizing run is authorized by."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: int = Field(default=SCHEMA_VERSION, ge=1)
    artifact_id: str = Field(min_length=1, max_length=200)
    worker_image_digest: str = Field(pattern=IMAGE_DIGEST_PATTERN)
    wheel_sha256: str = Field(pattern=DIGEST_PATTERN)
    inputs: tuple[ManifestInput, ...] = Field(min_length=1, max_length=64)
    settings: ManagedBatchSettings
    max_elapsed_seconds: float = Field(gt=0)
    max_member_bytes: int = Field(gt=0)

    @field_validator("max_elapsed_seconds")
    @classmethod
    def finite_elapsed(cls, value: float) -> float:
        if value != value or value in (float("inf"), float("-inf")):
            raise ValueError("max_elapsed_seconds must be finite")
        return value

    @field_validator("inputs")
    @classmethod
    def unique_inputs(cls, value: tuple[ManifestInput, ...]) -> tuple[ManifestInput, ...]:
        paths = [entry.path for entry in value]
        if len(set(paths)) != len(paths):
            raise ValueError("manifest input paths must be unique")
        return value


# --- Preflight ---------------------------------------------------------------


def load_manifest(path: Path) -> SizingRunManifest:
    """Parse the closed manifest; any extra field or bound is a refusal."""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise SizingError(Refusal.INVALID_MANIFEST, "the manifest is not readable JSON") from error
    try:
        manifest: SizingRunManifest = SizingRunManifest.model_validate(payload)
    except ValidationError as error:
        raise SizingError(Refusal.INVALID_MANIFEST, "the manifest failed validation") from error
    if manifest.schema_version != SCHEMA_VERSION:
        raise SizingError(Refusal.SCHEMA_VERSION, "unsupported manifest schema version")
    return manifest


def resolve_inputs(
    manifest: SizingRunManifest,
    source_root: Path,
    check_cancelled: Callable[[], None] | None = None,
) -> tuple[Path, ...]:
    """Resolve every input inside the approved root; refuse escapes and aliases.

    ``check_cancelled`` is consulted before each path is resolved, so a deadline
    that expires while the inventory is being walked stops the run there instead
    of after the whole path set has been inspected.
    """
    root = source_root.resolve()
    if check_cancelled is not None:
        check_cancelled()
    if not root.is_dir():
        raise SizingError(Refusal.PATH_ESCAPE, "the approved source root is not a directory")
    resolved: list[Path] = []
    seen: set[Path] = set()
    for entry in manifest.inputs:
        if check_cancelled is not None:
            check_cancelled()
        candidate = (root / entry.path).resolve()
        if candidate == root or not _contains(root, candidate):
            raise SizingError(Refusal.PATH_ESCAPE, "an input path escapes the approved source root")
        if not candidate.is_file():
            raise SizingError(Refusal.UNSUPPORTED_PATH, "an input path is not a regular file")
        if candidate in seen:
            raise SizingError(Refusal.DUPLICATE_INPUT, "two inputs resolve to the same file")
        seen.add(candidate)
        resolved.append(candidate)
    return tuple(resolved)


def ensure_owned_roots(source_root: Path, scratch_root: Path, output_dir: Path) -> Path:
    """Require an owned, disjoint report parent and return its resolved path.

    Purely a containment/overlap check on already-resolved paths, so it can run
    before the manifest is parsed: a malformed manifest must never be reachable
    before the roots are known to be safe. The report parent may be empty or not
    yet exist; the run directory itself is reserved separately and exclusively.
    """
    root = source_root.resolve()
    scratch = scratch_root.resolve()
    output = output_dir.resolve()
    for label, location in (("scratch", scratch), ("report", output)):
        if _contains(root, location) or _contains(location, root):
            raise SizingError(Refusal.ROOT_INSIDE_SOURCES, f"the {label} root must be outside the source tree")
    if _contains(scratch, output) or _contains(output, scratch):
        raise SizingError(Refusal.OVERLAPPING_ROOTS, "the scratch and report roots must not overlap")
    if output.exists() and not output.is_dir():
        raise SizingError(Refusal.OVERLAPPING_ROOTS, "the report parent is not a directory")
    return output


def reserve_run_directory(output_parent: Path, run_id: str) -> Path:
    """Atomically create this run's private directory under the approved parent.

    ``mkdir`` without ``exist_ok`` is the reservation: the filesystem itself
    decides exclusivity, so two concurrent runs can never share one directory and
    a second run cannot replace the first run's artifacts. Nothing is written
    when this raises, which is what lets the caller refuse without leaving a file
    in a directory it does not own. The parent is created only if it is missing,
    so a caller-owned non-empty parent keeps its unrelated contents.
    """
    output_parent.mkdir(parents=True, exist_ok=True)
    run_directory = output_parent / run_id
    try:
        run_directory.mkdir()
    except FileExistsError as occupied:
        raise SizingError(
            Refusal.RUN_DIRECTORY_OCCUPIED, "the run directory already exists"
        ) from occupied
    return run_directory


def _run_identifier(manifest: SizingRunManifest) -> str:
    """A safe, stable-once relative name for one run's private directory.

    Only a slug of the artifact id and a random suffix reach the filesystem: the
    id is operator-supplied text, and the suffix makes two runs of one candidate
    distinct without exposing a host path.
    """
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", manifest.artifact_id).strip("-.")[:48] or "run"
    return f"{slug}-{secrets.token_hex(6)}"


def _digest(
    path: Path,
    limit: int,
    check_cancelled: Callable[[], None] | None = None,
) -> str:
    """Hash one input in bounded chunks, charging the bound and the hook per chunk.

    ``limit`` is the approved byte count for this member. It is charged **before**
    every block is folded, so a source that grows after it was measured can never
    be read past its approved size: the first block that would cross ``limit`` is
    refused as a size disagreement instead of being hashed. ``check_cancelled``
    runs before each chunk, which is what lets an installed wall deadline stop a
    hash that is itself outliving the run.
    """
    digest = hashlib.sha256()
    read = 0
    with path.open("rb") as stream:
        while True:
            if check_cancelled is not None:
                check_cancelled()
            block = stream.read(HASH_CHUNK_BYTES)
            if not block:
                break
            projected = read + len(block)
            if projected > limit:
                raise SizingError(
                    Refusal.SIZE_MISMATCH, "an input grew past its approved size during the run"
                )
            digest.update(block)
            read = projected
    return digest.hexdigest()


def verify_inputs(
    manifest: SizingRunManifest,
    paths: Sequence[Path],
    check_cancelled: Callable[[], None] | None = None,
) -> None:
    """Compare size and digest to the manifest before any preparation starts.

    ``check_cancelled`` is the run's cooperative deadline. It is consulted before
    each path is inspected and before every hash chunk, so a deadline that
    expires while the inventory is being verified stops the run here rather than
    only once preparation begins.
    """
    for entry, path in zip(manifest.inputs, paths, strict=True):
        if check_cancelled is not None:
            check_cancelled()
        size = path.stat().st_size
        if size != entry.compressed_bytes:
            raise SizingError(Refusal.SIZE_MISMATCH, "an input size disagrees with the manifest")
        if check_cancelled is not None:
            check_cancelled()
        if size > manifest.max_member_bytes:
            raise SizingError(Refusal.SIZE_MISMATCH, "an input exceeds the declared member bound")
        limit = min(entry.compressed_bytes, manifest.max_member_bytes)
        if _digest(path, limit, check_cancelled) != entry.sha256:
            raise SizingError(Refusal.DIGEST_MISMATCH, "an input digest disagrees with the manifest")


# --- Evidence ----------------------------------------------------------------


def _atomic_write(
    payload: Mapping[str, object],
    output: Path,
    filename: str = EVIDENCE_FILENAME,
) -> str:
    """Write one sanitized document atomically and return its file SHA-256.

    ``report_sha256`` is the digest of the document *without* that field, so a
    verifier hashes the file, removes the field, and compares — it never has to
    guess at serialization details.
    """
    output.mkdir(parents=True, exist_ok=True)
    body = json.dumps(payload, indent=2, sort_keys=True)
    digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
    document = dict(payload)
    document["report_sha256"] = digest
    final_text = json.dumps(document, indent=2, sort_keys=True)
    target = output / filename
    staged = output / f".{filename}.partial"
    try:
        staged.write_text(final_text, encoding="utf-8")
        staged.replace(target)
    finally:
        staged.unlink(missing_ok=True)
    return digest


def evidence_digest(document: Mapping[str, object]) -> str:
    """Recompute the digest a verifier compares against ``report_sha256``."""
    body = dict(document)
    body.pop("report_sha256", None)
    return hashlib.sha256(json.dumps(body, indent=2, sort_keys=True).encode("utf-8")).hexdigest()


def _candidate(manifest: SizingRunManifest) -> dict[str, str]:
    return {
        "artifact_id": manifest.artifact_id,
        "worker_image_digest": manifest.worker_image_digest,
        "wheel_sha256": manifest.wheel_sha256,
    }


def _ordered_digest(manifest: SizingRunManifest) -> str:
    """The **authorization** digest: ordered size, SHA-256 and path.

    It names the approved locations as well as the contents, so it is the value an
    approval signs. It is deliberately not the same value as the ordered-contents
    digest below, which covers only the bytes the worker stages.
    """
    digest = hashlib.sha256()
    for entry in manifest.inputs:
        digest.update(f"{entry.compressed_bytes}:{entry.sha256}:{entry.path}\n".encode())
    return digest.hexdigest()


def ordered_contents_digest(entries: Sequence[ManifestInput]) -> str:
    """The ordered-contents digest: ``size:sha256`` per position, no path.

    The adapter computes the same value over the staged bytes (``_inventory_digest``
    via ``content_digest``), so the two sides can be compared position by position
    without conflating the approved locations with the prepared contents.
    """
    digest = hashlib.sha256()
    for entry in entries:
        digest.update(f"{entry.compressed_bytes}:{entry.sha256}\n".encode())
    return digest.hexdigest()


def expected_members(manifest: SizingRunManifest) -> tuple[ExpectedMember, ...]:
    """The manifest's per-position expectations, in manifest order."""
    return tuple(
        ExpectedMember(compressed_bytes=entry.compressed_bytes, sha256=entry.sha256)
        for entry in manifest.inputs
    )


def _started_evidence(manifest: SizingRunManifest) -> dict[str, object]:
    """The pre-run document: proof a run began, never approval and never a result.

    It is written atomically **before** preparation starts and replaced atomically
    on completion, so a hard kill can only ever leave this document behind. It
    deliberately carries no ``exit_code`` field: the process that would have
    written one is gone, and the runner's own status is the truth.
    """
    return {
        "schema_version": SCHEMA_VERSION,
        "state": "started",
        "sanitized": True,
        "approved": False,
        "refusal": None,
        "error": None,
        "stop_reason": None,
        "candidate": _candidate(manifest),
        "inventory_sha256": _ordered_digest(manifest),
        "adapter": None,
    }


def _refused_evidence(manifest: SizingRunManifest | None, error: SizingError) -> dict[str, object]:
    return {
        "schema_version": SCHEMA_VERSION,
        "state": "refused",
        "sanitized": True,
        "approved": False,
        "exit_code": EXIT_REFUSED,
        "refusal": error.refusal.value,
        "error": error.detail,
        "candidate": _candidate(manifest) if manifest is not None else None,
        "inventory_sha256": _ordered_digest(manifest) if manifest is not None else None,
        "adapter": None,
    }


def _run_evidence(
    manifest: SizingRunManifest,
    report: CapacityReport,
    stop_reason: StopReason | None,
    elapsed: float,
) -> dict[str, object]:
    complete = report.state is CapacityState.COMPLETE
    return {
        "schema_version": SCHEMA_VERSION,
        "state": report.state.value,
        "sanitized": True,
        "approved": False,
        "exit_code": EXIT_COMPLETE if complete else EXIT_STOPPED,
        "refusal": None,
        "error": report.error_code,
        "stop_reason": None if stop_reason is None else stop_reason.value,
        "candidate": _candidate(manifest),
        "inventory_sha256": _ordered_digest(manifest),
        "elapsed_seconds": round(elapsed, 6),
        "adapter": report.as_report(),
    }


# --- Entry point -------------------------------------------------------------


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--source-root", required=True, type=Path)
    parser.add_argument("--scratch-root", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    # A real run fails closed unless the approved envelope states every bound; a
    # synthetic proof run passes this flag off because its container supplies them.
    parser.add_argument("--envelope-bound", action="store_true")
    return parser


def _is_disk_exhaustion(error: BaseException) -> bool:
    """True when a failure is the bounded scratch mount running out.

    A full tmpfs surfaces either as an ``OSError``/``ENOSPC`` or, through the
    parquet writer, as a wrapped error whose only signal is the runtime's own
    ``[Errno 28] No space left on device`` text. The whole ``__cause__`` chain is
    examined first; the message match is deliberately narrow to that marker.
    """
    seen: set[int] = set()
    current: BaseException | None = error
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if isinstance(current, OSError) and current.errno == errno.ENOSPC:
            return True
        if "[Errno 28] No space left on device" in str(current):
            return True
        current = current.__cause__ or current.__context__
    return False


def _bounded_cancellation(
    manifest: SizingRunManifest,
    requested: Callable[[], None] | None,
    started: float,
) -> Callable[[], None]:
    """Compose the caller's stop hook with the manifest's own wall deadline.

    The approved ``max_elapsed_seconds`` is the run's cooperative ceiling: the
    same hook the adapter consults during staging and at the production callback
    now also raises ``CapacityCancelled`` once the deadline has passed, so a run
    that outlives its approved wall bound stops as a cooperative stop (exit
    ``1``, ``stop_reason: cancelled``) instead of running on. The hard outer
    ``timeout`` in the container recipe is derived from this same number.
    """
    deadline = started + manifest.max_elapsed_seconds

    def bounded() -> None:
        if time.perf_counter() >= deadline:
            raise CapacityCancelled(
                f"the approved wall deadline of {manifest.max_elapsed_seconds:g}s elapsed"
            )
        if requested is not None:
            requested()

    return bounded


def outer_hard_timeout(manifest: SizingRunManifest) -> str:
    """The container's ``timeout --signal=KILL`` value, derived from the approval.

    The hard kill sits **outside** the cooperative deadline: the tool notices a
    passed ``max_elapsed_seconds`` first and stops cleanly, and this bounded
    grace only catches a run that ignored its own hook. It is derived from the
    same approved number, never hand-written, so the operator never types a wall
    limit that disagrees with the manifest.
    """
    return f"{math.ceil(manifest.max_elapsed_seconds + HARD_TIMEOUT_GRACE_SECONDS)}s"


def _envelope_problems(manifest: SizingRunManifest) -> list[str]:
    """Every reason the approved envelope cannot bound a real run.

    The wall deadline is the bound the manifest itself carries and the tool can
    enforce, so a real run must state it: a manifest without a positive
    ``max_elapsed_seconds`` is refused before any preparation starts. The
    compressed ceiling is deliberately *not* checked here — ``ManagedBatchSettings``
    already declares it ``gt=0``, so a non-positive value can never reach this
    point and a branch for it would be dead code. CPU, memory-plus-swap and the
    scratch quota are outer container flags, which the documented recipe requires.
    """
    missing: list[str] = []
    if not manifest.max_elapsed_seconds > 0:
        missing.append("wall_deadline")
    return missing


def main(
    argv: Sequence[str] | None = None,
    *,
    invoke: Callable[..., CapacityReport] = prepare_capacity,
    check_cancelled: Callable[[], None] | None = None,
) -> int:
    """Run one bounded sizing attempt and return its process exit code.

    The started document is written before preparation, so a hard kill that
    runs no Python code leaves a truthful, non-approval artefact behind; the
    final document replaces it whenever this function returns. The manifest's
    ``max_elapsed_seconds`` is enforced cooperatively through the same hook the
    adapter already consults, in preflight and in the production callback.
    """
    arguments = _parser().parse_args(argv)
    manifest: SizingRunManifest | None = None
    output: Path | None = None
    started = time.perf_counter()
    # Roots first: containment and overlap are checked on resolved paths before
    # the manifest is even read, so a malformed manifest cannot reach a check
    # that would then write refusal evidence into a caller-owned directory.
    try:
        output_parent = ensure_owned_roots(
            arguments.source_root, arguments.scratch_root, arguments.output_dir
        )
    except SizingError as refusal:
        logger.error("sizing run cannot establish a report root: %s", refusal.refusal.value)
        return EXIT_REFUSED
    try:
        manifest = load_manifest(arguments.manifest)
        run_id = _run_identifier(manifest)
        output = reserve_run_directory(output_parent, run_id)
        # The cooperative deadline exists from the moment the manifest is
        # accepted, so it bounds path checks, the whole input verification and
        # the envelope checks -- not only the preparation that follows them.
        guarded = _bounded_cancellation(manifest, check_cancelled, started)
        paths = resolve_inputs(manifest, arguments.source_root, guarded)
        verify_inputs(manifest, paths, guarded)
        if arguments.envelope_bound:
            guarded()
            missing = _envelope_problems(manifest)
            if missing:
                raise SizingError(
                    Refusal.ENVELOPE_INCOMPLETE,
                    "the approved envelope is missing: " + ", ".join(missing),
                )
    except CapacityCancelled as stopped:
        # An early cancellation owns its private directory but nothing has been
        # prepared, so it records a typed stopped document and never a refusal.
        # The deadline only exists once the manifest is accepted, so both are set.
        logger.info("sizing run cancelled during preflight: %s", stopped)
        if manifest is not None and output is not None:
            _atomic_write(_runner_evidence(manifest, StopReason.CANCELLED, started), output)
        return EXIT_STOPPED
    except SizingError as refusal:
        logger.warning("sizing run refused: %s", refusal.refusal.value)
        if output is None or refusal.refusal is Refusal.RUN_DIRECTORY_OCCUPIED:
            # Ownership was never established: a parse-stage refusal or an
            # occupied run name owns no directory, so nothing may be written and
            # the log line plus the exit status are the whole record.
            if refusal.refusal is Refusal.RUN_DIRECTORY_OCCUPIED:
                logger.error("sizing run could not reserve its own evidence directory")
            return EXIT_REFUSED
        _atomic_write(_refused_evidence(manifest, refusal), output)
        return EXIT_REFUSED

    _atomic_write(_started_evidence(manifest), output, STARTED_EVIDENCE_FILENAME)
    try:
        # Preflight consults the same hook the staging loop and the production
        # callback do, so a run already past its wall bound never starts work.
        guarded()
        report = invoke(
            paths,
            settings=manifest.settings,
            scratch_parent=arguments.scratch_root,
            expected=expected_members(manifest),
            check_cancelled=guarded,
        )
    except CapacityCancelled as stopped:
        logger.info("sizing run cancelled: %s", stopped)
        _atomic_write(_runner_evidence(manifest, StopReason.CANCELLED, started), output)
        (output / STARTED_EVIDENCE_FILENAME).unlink(missing_ok=True)
        return EXIT_STOPPED
    except (KeyboardInterrupt, SystemExit):
        raise
    except BaseException as stopped:  # noqa: BLE001 - an in-process stop is not an error
        # The bounded scratch mount is an outer bound: a full disk surfaces here
        # as whatever the runtime raises, so it is named as a resource stop rather
        # than lumped in with an unexplained in-process failure.
        reason = StopReason.RESOURCE_EXHAUSTED if _is_disk_exhaustion(stopped) else StopReason.RUNNER_STOP
        logger.warning("sizing run stopped in process: %s", type(stopped).__name__)
        _atomic_write(_runner_evidence(manifest, reason, started), output)
        (output / STARTED_EVIDENCE_FILENAME).unlink(missing_ok=True)
        return EXIT_STOPPED

    # The manifest binds the result: a complete run whose staged contents do not
    # reproduce the approved ordered-contents digest is not a complete run. This
    # is a separate value from the path-aware authorization digest.
    contents_match = report.content_digest == ordered_contents_digest(manifest.inputs)
    if not contents_match:
        logger.warning("sizing run refused: staged contents disagree with the manifest")
    # Complete preparation, reconciled inventory and a successful cleanup are all
    # required: a surviving scratch child is not a pass, even after preparation.
    cleanup_ok = report.cleanup is CleanupState.COMPLETE
    if not cleanup_ok:
        logger.warning("sizing run stopped: the preparation scratch child survived")
    complete = (
        report.state is CapacityState.COMPLETE and contents_match and cleanup_ok
    )
    if complete:
        stop_reason: StopReason | None = None
    elif not cleanup_ok:
        stop_reason = StopReason.CLEANUP_FAILED
    elif report.stop is CapacityStop.CANCELLED:
        stop_reason = StopReason.CANCELLED
    elif not contents_match:
        stop_reason = StopReason.CONTENTS_MISMATCH
    else:
        stop_reason = StopReason.PRODUCTION_REFUSAL
    _atomic_write(_run_evidence(manifest, report, stop_reason, time.perf_counter() - started), output)
    # The final document supersedes the started one: a complete run's report
    # directory holds exactly one evidence file again.
    (output / STARTED_EVIDENCE_FILENAME).unlink(missing_ok=True)
    logger.info("sizing run finished: state=%s", report.state.value)
    return EXIT_COMPLETE if complete else EXIT_STOPPED


def _runner_evidence(
    manifest: SizingRunManifest,
    reason: StopReason,
    started: float,
) -> dict[str, object]:
    return {
        "schema_version": SCHEMA_VERSION,
        "state": "stopped",
        "sanitized": True,
        "approved": False,
        "exit_code": EXIT_STOPPED,
        "refusal": None,
        "error": None,
        "stop_reason": reason.value,
        "candidate": _candidate(manifest),
        "inventory_sha256": _ordered_digest(manifest),
        "elapsed_seconds": round(time.perf_counter() - started, 6),
        "adapter": None,
    }


if __name__ == "__main__":  # pragma: no cover - operator entry point
    raise SystemExit(main())


__all__ = [
    "EVIDENCE_FILENAME",
    "EXIT_COMPLETE",
    "EXIT_REFUSED",
    "EXIT_STOPPED",
    "SCHEMA_VERSION",
    "STARTED_EVIDENCE_FILENAME",
    "ManifestInput",
    "Refusal",
    "SizingError",
    "SizingRunManifest",
    "StopReason",
    "ensure_owned_roots",
    "load_manifest",
    "main",
    "resolve_inputs",
    "verify_inputs",
]
