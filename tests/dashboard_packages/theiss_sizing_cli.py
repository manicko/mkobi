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
import os
import re
import secrets
import time
from collections.abc import Callable, Mapping, Sequence
from enum import StrEnum
from pathlib import Path
from typing import cast

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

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
# A pullable pinned image reference: a registry/repository name at a digest.
# The name may carry a registry port, a repository path and a namespace, but
# never a mutable tag -- the reference is pinned by the digest alone.
PINNED_IMAGE_PATTERN = re.compile(
    r"^[a-z0-9][a-z0-9._-]*(?::[0-9]+)?(?:/[a-z0-9][a-z0-9._-]*)*@sha256:[0-9a-f]{64}$"
)

EXIT_COMPLETE = 0
EXIT_STOPPED = 1
EXIT_REFUSED = 2

HASH_CHUNK_BYTES = 1 << 20
# The manifest's own member position bound: one place, shared by the model and
# the private inventory generator.
MAX_MANIFEST_INPUTS = 64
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
    # The container is not bounded by one approved limit.
    ENVELOPE_UNKNOWN = "envelope_unknown"
    # The container's observed limit is looser than the approved one.
    ENVELOPE_BOUND_EXCEEDED = "envelope_bound_exceeded"
    # The observed scratch mount is not the quota-bounded kind the recipe requires.
    ENVELOPE_SCRATCH_BACKING = "envelope_scratch_backing"


class InventoryRefusal(StrEnum):
    """Stable refusal types of the private inventory generator.

    These are separate from ``Refusal`` because the generator runs **before** an
    approved manifest exists: it describes the ordered inputs of a draft, so it
    must not reuse the vocabulary of a preflight against an approved manifest.
    The detail never names a host path either way.
    """

    # A bound is absent, non-positive or not finite; there is no unlimited default.
    INVALID_BOUND = "invalid_bound"
    # The inventory is empty or names an entry that cannot be an inventory member.
    INVALID_MANIFEST = "invalid_manifest"
    # A relative path is not a regular file beneath the owned root.
    UNSUPPORTED_PATH = "unsupported_path"
    # A relative path is absolute, dotted, backslashed, or a link out of the root.
    PATH_ESCAPE = "path_escape"
    # Two positions resolve to the same file.
    DUPLICATE_INPUT = "duplicate_input"
    # One member is larger than the generator's per-member ceiling.
    MEMBER_CEILING = "member_ceiling"
    # The inventory is larger than the generator's total ceiling.
    TOTAL_CEILING = "total_ceiling"
    # One member is larger than the production per-member compressed charge.
    PRODUCTION_MEMBER_CEILING = "production_member_ceiling"
    # The inventory is larger than the production total compressed charge.
    PRODUCTION_TOTAL_CEILING = "production_total_ceiling"
    # The cooperative deadline elapsed before the inventory was described.
    DEADLINE = "deadline"
    # The private draft destination is inside the source tree.
    ROOT_INSIDE_SOURCES = "root_inside_sources"
    # The draft destination already exists; a new draft never replaces one.
    DRAFT_OCCUPIED = "draft_occupied"
    # The draft does not reproduce its own recorded digests.
    DRAFT_REPLACED = "draft_replaced"
    # The manifest's effort could not verify the bytes the draft names.
    DRAFT_ENVELOPE = "draft_envelope"


class SizingError(RuntimeError):
    """A preflight or inventory generation refused the run before preparation.

    ``refusal`` is either a manifest preflight ``Refusal`` or an
    ``InventoryRefusal`` from the private inventory generator; both are stable
    enum members, and neither detail ever names a host path.
    """

    def __init__(self, refusal: Refusal | InventoryRefusal, detail: str) -> None:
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


class ContainerEnvelope(BaseModel):
    """The approved outer bounds a real run's container must supply.

    Docker semantics were measured on this host (engine 29.9.2): ``--cpus`` is
    the fractional CPU quota; ``--memory`` is the hard memory cap; and
    ``--memory-swap`` is the memory **plus** swap total, so the container's
    actual swap allowance is ``--memory-swap - --memory``. ``--memory-swap``
    equal to ``--memory`` therefore means ``memory.swap.max == 0`` (swap off),
    which is what ``swap_bytes: 0`` records. The dedicated scratch tmpfs
    (``--tmpfs /scratch:size=``) is the disk quota. ``swap_bytes`` is the swap
    allowance, never the ``--memory-swap`` total, so the observed cgroup value is
    compared directly.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    worker_image_digest: str = Field(pattern=IMAGE_DIGEST_PATTERN)
    # The pullable ``name@sha256:<64>`` reference. Optional so an already
    # approved manifest that states only the digest still parses, but a real run
    # (``--envelope-bound``) requires it: a bare digest can only resolve an image
    # already present locally and cannot be pulled.
    worker_image: str | None = None
    cpu_quota: float = Field(gt=0)
    memory_bytes: int = Field(gt=0)
    # The swap allowance, i.e. --memory-swap minus --memory; 0 means swap is off.
    swap_bytes: int = Field(ge=0)
    scratch_bytes: int = Field(gt=0)

    @field_validator("cpu_quota")
    @classmethod
    def finite_cpu(cls, value: float) -> float:
        if value != value or value in (float("inf"), float("-inf")):
            raise ValueError("cpu_quota must be finite")
        return value

    @field_validator("worker_image")
    @classmethod
    def pinned_reference(cls, value: str | None) -> str | None:
        """A reference is ``name@sha256:<64>``; a tag is mutable and never pinned."""
        if value is None:
            return None
        match = PINNED_IMAGE_PATTERN.match(value)
        if match is None:
            raise ValueError("worker_image must be name@sha256:<64>")
        return value

    @property
    def image_digest(self) -> str | None:
        """The digest portion of ``worker_image``, or ``None`` when unstated."""
        if self.worker_image is None:
            return None
        return "sha256:" + self.worker_image.rsplit("@sha256:", 1)[1]

    @model_validator(mode="after")
    def reference_names_the_same_digest(self) -> ContainerEnvelope:
        """An image reference may not point at bytes other than the approved digest."""
        digest = self.image_digest
        if digest is not None and digest != self.worker_image_digest:
            raise ValueError("worker_image must carry the approved worker_image_digest")
        return self

    @property
    def memory_swap_total(self) -> int:
        """The ``--memory-swap`` value that realises this allowance."""
        return self.memory_bytes + self.swap_bytes


class ScratchBacking(StrEnum):
    """What kind of storage a scratch mount is backed by."""

    # A RAM-backed ``--tmpfs``: the measurement includes the scratch pages in RAM.
    TMPFS = "tmpfs"
    # A disk-backed volume or overlay: the scratch does not compete for memory.
    DISK = "disk"


class ObservedEnvelope(BaseModel):
    """What the running container actually reports for each approved bound.

    Every field is the *observed* value, independent of the manifest. ``None``
    means the bound could not be observed at all, which is an unknown envelope and
    never a pass. ``scratch_backing`` records whether the scratch mount is
    memory-backed, because a memory-backed scratch inflates the measured RSS.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    cpu_quota: float | None = None
    memory_bytes: int | None = None
    swap_bytes: int | None = None
    scratch_bytes: int | None = None
    scratch_backing: ScratchBacking


class CgroupCounter(StrEnum):
    """A cgroup v2 counter the sizing evidence reads after the run."""

    MEMORY_PEAK = "memory.peak"
    SWAP_PEAK = "memory.swap.peak"


class UnavailableReason(StrEnum):
    """Why a cgroup counter carries no value; absence is typed, never a number."""

    # cgroup v1 (or no ``/proc/self/cgroup``): the single ``0::`` hierarchy the
    # reader needs does not exist, so no file can be addressed at all.
    CGROUP_V1 = "cgroup_v1"
    # The hierarchy exists but this counter's file is absent (kernel or engine
    # without the counter).
    FILE_MISSING = "file_missing"
    # The file exists but is not an unsigned integer (e.g. ``max``).
    UNPARSEABLE = "unparseable"


class CgroupPeak(BaseModel):
    """One post-run cgroup counter: its value, or why there is none.

    ``value_bytes`` is the peak the kernel charged to **this container's own**
    cgroup while the run was in progress; it is a different quantity from the
    worker process's RSS peak and from the scratch tree's high-water, because a
    memory-backed (tmpfs) scratch is charged here and not to the process. It is
    never an approved bound (``memory.max``), so it is recorded beside the caps,
    not in their place, and it never approves a run.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    counter: CgroupCounter
    value_bytes: int | None = None
    unavailable: UnavailableReason | None = None

    @model_validator(mode="after")
    def exactly_one_of_value_or_absence(self) -> CgroupPeak:
        """A counter is either measured or typed as absent -- never both, never neither."""
        absent = self.unavailable is not None
        if absent == (self.value_bytes is not None):
            raise ValueError(
                "a cgroup counter states exactly one of value or unavailable"
            )
        if self.value_bytes is not None and self.value_bytes < 0:
            raise ValueError("a cgroup counter value cannot be negative")
        return self

    @classmethod
    def measured(cls, counter: CgroupCounter, value: int) -> CgroupPeak:
        return cls(counter=counter, value_bytes=value)

    @classmethod
    def absent(cls, counter: CgroupCounter, reason: UnavailableReason) -> CgroupPeak:
        return cls(counter=counter, unavailable=reason)


class CgroupHighWater(BaseModel):
    """The container's own memory high-water, read after the run.

    The read happens at completion, i.e. **after** preparation, while the caps in
    ``ObservedEnvelope`` were read **before** any source byte was hashed. Both
    peaks are recorded independently: ``memory_peak`` is the container's
    whole-usage charge (anonymous plus tmpfs scratch pages), ``swap_peak`` is what
    spilled out of it. A counter the kernel does not publish is typed as
    unavailable instead of being reported as ``0``.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    memory_peak: CgroupPeak
    swap_peak: CgroupPeak


class SizingRunManifest(BaseModel):
    """The closed versioned manifest a sizing run is authorized by."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: int = Field(default=SCHEMA_VERSION, ge=1)
    artifact_id: str = Field(min_length=1, max_length=200)
    worker_image_digest: str = Field(pattern=IMAGE_DIGEST_PATTERN)
    wheel_sha256: str = Field(pattern=DIGEST_PATTERN)
    inputs: tuple[ManifestInput, ...] = Field(
        min_length=1, max_length=MAX_MANIFEST_INPUTS
    )
    settings: ManagedBatchSettings
    max_elapsed_seconds: float = Field(gt=0)
    max_member_bytes: int = Field(gt=0)
    # The outer container bounds a real run must state; a synthetic proof run
    # leaves it off and is explicitly not a real run.
    envelope: ContainerEnvelope | None = None

    @field_validator("max_elapsed_seconds")
    @classmethod
    def finite_elapsed(cls, value: float) -> float:
        if value != value or value in (float("inf"), float("-inf")):
            raise ValueError("max_elapsed_seconds must be finite")
        return value

    @field_validator("inputs")
    @classmethod
    def unique_inputs(
        cls, value: tuple[ManifestInput, ...]
    ) -> tuple[ManifestInput, ...]:
        paths = [entry.path for entry in value]
        if len(set(paths)) != len(paths):
            raise ValueError("manifest input paths must be unique")
        return value

    @model_validator(mode="after")
    def envelope_names_the_candidate(self) -> SizingRunManifest:
        """The envelope must run the same image the candidate names."""
        if (
            self.envelope is not None
            and self.envelope.worker_image_digest != self.worker_image_digest
        ):
            raise ValueError("the envelope must name the manifest's worker image")
        return self


# --- Preflight ---------------------------------------------------------------


def load_manifest(path: Path) -> SizingRunManifest:
    """Parse the closed manifest; any extra field or bound is a refusal."""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise SizingError(
            Refusal.INVALID_MANIFEST, "the manifest is not readable JSON"
        ) from error
    try:
        manifest: SizingRunManifest = SizingRunManifest.model_validate(payload)
    except ValidationError as error:
        raise SizingError(
            Refusal.INVALID_MANIFEST, "the manifest failed validation"
        ) from error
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
        raise SizingError(
            Refusal.PATH_ESCAPE, "the approved source root is not a directory"
        )
    resolved: list[Path] = []
    seen: set[Path] = set()
    for entry in manifest.inputs:
        if check_cancelled is not None:
            check_cancelled()
        candidate = (root / entry.path).resolve()
        if candidate == root or not _contains(root, candidate):
            raise SizingError(
                Refusal.PATH_ESCAPE, "an input path escapes the approved source root"
            )
        if not candidate.is_file():
            raise SizingError(
                Refusal.UNSUPPORTED_PATH, "an input path is not a regular file"
            )
        if candidate in seen:
            raise SizingError(
                Refusal.DUPLICATE_INPUT, "two inputs resolve to the same file"
            )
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
            raise SizingError(
                Refusal.ROOT_INSIDE_SOURCES,
                f"the {label} root must be outside the source tree",
            )
    if _contains(scratch, output) or _contains(output, scratch):
        raise SizingError(
            Refusal.OVERLAPPING_ROOTS, "the scratch and report roots must not overlap"
        )
    if output.exists() and not output.is_dir():
        raise SizingError(
            Refusal.OVERLAPPING_ROOTS, "the report parent is not a directory"
        )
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
    slug = (
        re.sub(r"[^A-Za-z0-9._-]+", "-", manifest.artifact_id).strip("-.")[:48] or "run"
    )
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
                    Refusal.SIZE_MISMATCH,
                    "an input grew past its approved size during the run",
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
            raise SizingError(
                Refusal.SIZE_MISMATCH, "an input size disagrees with the manifest"
            )
        if check_cancelled is not None:
            check_cancelled()
        if size > manifest.max_member_bytes:
            raise SizingError(
                Refusal.SIZE_MISMATCH, "an input exceeds the declared member bound"
            )
        limit = min(entry.compressed_bytes, manifest.max_member_bytes)
        if _digest(path, limit, check_cancelled) != entry.sha256:
            raise SizingError(
                Refusal.DIGEST_MISMATCH, "an input digest disagrees with the manifest"
            )


# --- The private inventory generator -----------------------------------------
#
# The generator describes the **ordered input portion** of a sizing manifest
# before any approved candidate exists. It is deliberately narrow: it takes the
# caller's explicit ordered relative paths, holds them to the same containment
# rules ``resolve_inputs`` applies to an approved manifest, hashes them with the
# same bounded stream logic, and emits the existing ``ManifestInput`` shape plus
# the two ordered digests. Candidate identity, final settings and approval stay
# with the manifest assembly -- ``build_manifest`` only fills the fields the
# caller already owns.


def _bound(value: int | float, name: str) -> float:
    """Refuse an absent, non-positive or non-finite bound before any file is read.

    There is no ``None``-means-unlimited default: a bound the operator did not
    state is not a bound, so it is refused rather than widened.
    """
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise SizingError(
            InventoryRefusal.INVALID_BOUND, f"{name} must be a number, not a default"
        )
    if value != value or value == float("inf") or value == float("-inf"):
        raise SizingError(InventoryRefusal.INVALID_BOUND, f"{name} must be finite")
    if value <= 0:
        raise SizingError(InventoryRefusal.INVALID_BOUND, f"{name} must be positive")
    return value


def _bounds(
    max_member_bytes: int, max_total_bytes: int, max_elapsed_seconds: float
) -> InventoryBounds:
    """Build the bounds, refusing a bad one with this module's own typed error.

    The model is closed and validates again; this step exists so a ``0``, a
    negative or a non-finite value surfaces as ``InventoryRefusal.INVALID_BOUND``
    rather than as a bare Pydantic error the command would not classify.
    """
    _bound(max_member_bytes, "max_member_bytes")
    _bound(max_total_bytes, "max_total_bytes")
    _bound(max_elapsed_seconds, "max_elapsed_seconds")
    return InventoryBounds(
        max_member_bytes=int(max_member_bytes),
        max_total_bytes=int(max_total_bytes),
        max_elapsed_seconds=float(max_elapsed_seconds),
    )


class InventoryBounds(BaseModel):
    """The private draft's own finite ceilings and cooperative deadline.

    A private draft is produced before approval, so it cannot inherit the
    approved manifest's bounds; it carries its own. Every bound is required and
    must be finite and positive: a missing bound is a refusal, never "unlimited".
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    max_member_bytes: int = Field(gt=0)
    max_total_bytes: int = Field(gt=0)
    max_elapsed_seconds: float = Field(gt=0)

    @field_validator("max_elapsed_seconds")
    @classmethod
    def finite_deadline(cls, value: float) -> float:
        if value != value or value in (float("inf"), float("-inf")):
            raise ValueError("max_elapsed_seconds must be finite")
        return value

    def charged(self) -> InventoryBounds:
        """Recharge every bound, including one smuggled past model construction."""
        _bound(self.max_member_bytes, "max_member_bytes")
        _bound(self.max_total_bytes, "max_total_bytes")
        _bound(self.max_elapsed_seconds, "max_elapsed_seconds")
        return self


def _relative_parts(relative: str) -> tuple[str, ...]:
    """The path's parts, refusing anything that is not a plain relative POSIX path."""
    if not relative:
        raise SizingError(InventoryRefusal.UNSUPPORTED_PATH, "an input path is empty")
    if relative.startswith(("/", "\\")) or ":" in relative or "\\" in relative:
        raise SizingError(
            InventoryRefusal.PATH_ESCAPE, "an input path is not a relative POSIX path"
        )
    parts = relative.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise SizingError(
            InventoryRefusal.PATH_ESCAPE,
            "an input path contains '.', '..' or an empty part",
        )
    return tuple(parts)


def resolve_relative_inputs(
    source_root: Path,
    relative: Sequence[str],
    check_cancelled: Callable[[], None] | None = None,
) -> tuple[Path, ...]:
    """Resolve the caller's ordered relative paths inside the owned root.

    The containment predicate and the escape rules are the ones an approved
    manifest already goes through: the root is resolved once, every candidate is
    resolved (so a symlink is judged by where it points, not by its text), a
    candidate that is the root or outside it is an escape, and two positions that
    resolve to one file are a duplicate. No path is ever expanded as a pattern.
    """
    root = source_root.resolve()
    if check_cancelled is not None:
        check_cancelled()
    if not root.is_dir():
        raise SizingError(
            InventoryRefusal.PATH_ESCAPE, "the owned source root is not a directory"
        )
    resolved: list[Path] = []
    seen: set[Path] = set()
    for relative_entry in relative:
        if check_cancelled is not None:
            check_cancelled()
        candidate = (root / "/".join(_relative_parts(relative_entry))).resolve()
        if candidate == root or not _contains(root, candidate):
            raise SizingError(
                InventoryRefusal.PATH_ESCAPE,
                "an input path escapes the owned source root",
            )
        if not candidate.is_file():
            raise SizingError(
                InventoryRefusal.UNSUPPORTED_PATH, "an input path is not a regular file"
            )
        if candidate in seen:
            raise SizingError(
                InventoryRefusal.DUPLICATE_INPUT, "two inputs resolve to the same file"
            )
        seen.add(candidate)
        resolved.append(candidate)
    return tuple(resolved)


def effective_ceilings(
    bounds: InventoryBounds, settings: ManagedBatchSettings | None
) -> tuple[int, int]:
    """The member and total bytes a draft will actually hold itself to.

    The private ceiling the operator stated and, when settings were supplied, the
    production compressed charge: the tighter of each pair wins. A draft that
    recorded the looser number would overstate what it verified.
    """
    member = int(bounds.max_member_bytes)
    total = int(bounds.max_total_bytes)
    if settings is not None:
        member = min(member, settings.max_member_compressed_bytes)
        total = min(total, settings.max_total_compressed_bytes)
    return member, total


def describe_inputs(
    paths: Sequence[Path],
    relative: Sequence[str],
    bounds: InventoryBounds,
    settings: ManagedBatchSettings | None,
    check_cancelled: Callable[[], None] | None = None,
) -> tuple[ManifestInput, ...]:
    """Measure each resolved member into the existing ``ManifestInput`` shape.

    Every size is charged against the private member ceiling **and**, when the
    caller supplied settings, against the production compressed charge -- so a
    draft cannot name bytes the production stage would later refuse. The total is
    charged as it is accumulated. Hashing reuses ``_digest`` with the member's
    ceiling, which stops at the first block that would cross it.
    """
    bounds.charged()
    if check_cancelled is not None:
        check_cancelled()
    member_ceiling, _ = effective_ceilings(bounds, settings)
    entries: list[ManifestInput] = []
    total = 0
    for path, relative_entry in zip(paths, relative, strict=True):
        try:
            size = path.stat().st_size
        except OSError as unreadable:
            raise SizingError(
                InventoryRefusal.UNSUPPORTED_PATH, "an input path is not readable"
            ) from unreadable
        if size > bounds.max_member_bytes:
            raise SizingError(
                InventoryRefusal.MEMBER_CEILING,
                "an input exceeds the draft member ceiling",
            )
        if settings is not None and size > settings.max_member_compressed_bytes:
            raise SizingError(
                InventoryRefusal.PRODUCTION_MEMBER_CEILING,
                "an input exceeds the production member charge",
            )
        if total + size > bounds.max_total_bytes:
            raise SizingError(
                InventoryRefusal.TOTAL_CEILING,
                "the inventory exceeds the draft total ceiling",
            )
        if settings is not None and total + size > settings.max_total_compressed_bytes:
            raise SizingError(
                InventoryRefusal.PRODUCTION_TOTAL_CEILING,
                "the inventory exceeds the production total charge",
            )
        # The hash is charged before every block, so a source that grows after it
        # was measured can never be read past the bound it was checked against.
        sha256 = _digest(path, min(size, member_ceiling), check_cancelled)
        entries.append(
            ManifestInput(path=relative_entry, compressed_bytes=size, sha256=sha256)
        )
        total += size
    return tuple(entries)


def _draft_document(payload: Mapping[str, object]) -> str:
    """Serialize one document exactly as ``_atomic_write`` folds it."""
    return json.dumps(payload, indent=2, sort_keys=True)


def _ordered_inputs_digest(entries: Sequence[ManifestInput]) -> str:
    """The authorization digest of a draft: ordered size, SHA-256 and path.

    It folds the same representation as ``_ordered_digest`` over an approved
    manifest, so an approval that signs the draft signs the same value.
    """
    digest = hashlib.sha256()
    for entry in entries:
        digest.update(
            f"{entry.compressed_bytes}:{entry.sha256}:{entry.path}\n".encode()
        )
    return digest.hexdigest()


class InventoryDraft(BaseModel):
    """The private draft: the ordered inputs, their digests, and the effort.

    ``entries`` are ``ManifestInput`` values, so a draft that parses is already a
    valid portion of ``SizingRunManifest``. The document is self-verifying:
    ``inputs_sha256`` folds the entries and ``report_sha256`` folds the whole
    document, so a draft edited by hand is refused by ``build_manifest`` rather
    than silently accepted. ``member_count`` and ``total_compressed_bytes`` are
    the only member facts that ever leave the private tree.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: int = Field(default=SCHEMA_VERSION, ge=1)
    state: str = Field(default="draft", min_length=1)
    approved: bool = False
    sanitized: bool = True
    entries: tuple[ManifestInput, ...] = Field(
        min_length=1, max_length=MAX_MANIFEST_INPUTS
    )
    ordered_contents_sha256: str = Field(pattern=DIGEST_PATTERN)
    ordered_inputs_sha256: str = Field(pattern=DIGEST_PATTERN)
    member_count: int = Field(gt=0)
    total_compressed_bytes: int = Field(gt=0)
    max_member_bytes: int = Field(gt=0)
    max_total_bytes: int = Field(gt=0)
    max_elapsed_seconds: float = Field(gt=0)
    elapsed_seconds: float = Field(ge=0)
    production_member_bytes: int | None = Field(default=None, gt=0)
    production_total_bytes: int | None = Field(default=None, gt=0)
    report_sha256: str = Field(pattern=DIGEST_PATTERN)

    @field_validator("approved")
    @classmethod
    def never_approved(cls, value: bool) -> bool:
        """A draft is an input inventory, never an approval."""
        if value:
            raise ValueError("a private draft is never approved")
        return value

    @field_validator("max_elapsed_seconds")
    @classmethod
    def finite_deadline(cls, value: float) -> float:
        if value != value or value in (float("inf"), float("-inf")):
            raise ValueError("max_elapsed_seconds must be finite")
        return value

    @model_validator(mode="after")
    def counts_and_digests_agree_with_the_entries(self) -> InventoryDraft:
        """The document's own claims must fold from its ordered entries."""
        if self.member_count != len(self.entries):
            raise ValueError("member_count must equal the entry count")
        if self.total_compressed_bytes != sum(
            entry.compressed_bytes for entry in self.entries
        ):
            raise ValueError("total_compressed_bytes must equal the entry total")
        if self.ordered_contents_sha256 != ordered_contents_digest(self.entries):
            raise ValueError("ordered_contents_sha256 must fold from the entries")
        if self.ordered_inputs_sha256 != _ordered_inputs_digest(self.entries):
            raise ValueError("ordered_inputs_sha256 must fold from the entries")
        if self.report_sha256 != self.folded_digest():
            raise ValueError("report_sha256 must fold from the document")
        return self

    def payload(self) -> dict[str, object]:
        """The document without its own digest, in ``_atomic_write`` form."""
        body = self.model_dump(mode="json", exclude={"report_sha256"})
        return cast(dict[str, object], body)

    def folded_digest(self) -> str:
        """The digest a verifier recomputes over the document body."""
        return hashlib.sha256(
            _draft_document(self.payload()).encode("utf-8")
        ).hexdigest()

    def document(self) -> dict[str, object]:
        """The complete document, including its own digest."""
        return dict(self.payload()) | {"report_sha256": self.folded_digest()}

    def shared_brief(self) -> dict[str, object]:
        """Counts and digests only: the copy that may leave the private tree.

        It deliberately omits every entry path, the candidate identity and every
        production setting, because those belong to the private draft and the
        approval respectively. ``max_elapsed_seconds`` is a published bound, not a
        path, so a reader can tell how much time the draft was allowed.
        """
        return {
            "schema_version": self.schema_version,
            "sanitized": True,
            "approved": False,
            "member_count": self.member_count,
            "total_compressed_bytes": self.total_compressed_bytes,
            "max_elapsed_seconds": self.max_elapsed_seconds,
            "ordered_contents_sha256": self.ordered_contents_sha256,
            "ordered_inputs_sha256": self.ordered_inputs_sha256,
            "draft_sha256": self.report_sha256,
        }


INVENTORY_DRAFT_FILENAME = "sizing-inventory-draft.json"
INVENTORY_BRIEF_FILENAME = "sizing-inventory-brief.json"
# The complete key set of the shared brief; a test asserts the brief is exactly
# this and nothing more, so a path or a setting cannot be added unnoticed.
INVENTORY_BRIEF_KEYS = (
    "approved",
    "draft_sha256",
    "max_elapsed_seconds",
    "member_count",
    "ordered_contents_sha256",
    "ordered_inputs_sha256",
    "sanitized",
    "schema_version",
    "total_compressed_bytes",
)


def _elapsed_deadline(started: float, max_elapsed_seconds: float) -> Callable[[], None]:
    """A hook that raises ``CapacityCancelled`` once the draft's deadline passed."""
    deadline = started + max_elapsed_seconds

    def bounded() -> None:
        if time.perf_counter() >= deadline:
            raise CapacityCancelled(
                f"the draft deadline of {max_elapsed_seconds:g}s elapsed"
            )

    return bounded


def _composed(
    requested: Callable[[], None] | None, elapsed: Callable[[], None]
) -> Callable[[], None]:
    """The caller's own stop hook plus the draft's deadline, both consulted."""

    def bounded() -> None:
        elapsed()
        if requested is not None:
            requested()

    return bounded


def generate_inventory(
    source_root: Path,
    relative: Sequence[str],
    *,
    max_member_bytes: int,
    max_total_bytes: int,
    max_elapsed_seconds: float,
    check_cancelled: Callable[[], None] | None = None,
    manifest: SizingRunManifest | ManagedBatchSettings | None = None,
) -> InventoryDraft:
    """Describe the caller's ordered inventory as a private draft.

    ``relative`` is the caller's explicit order and is never re-sorted, expanded
    or discovered. ``manifest`` is optional and supplies the production charges
    only: its settings are enforced, so the draft cannot name a member the
    production stage would refuse. A caller that has only its settings yet -- the
    usual case before an approved candidate exists -- may pass those instead.
    Identity, settings and approval are never produced here.

    Raises ``SizingError`` with an ``InventoryRefusal`` for every refusal, and
    never writes a source byte, decompresses a stream, or creates a file.
    """
    started = time.perf_counter()
    bounds = _bounds(max_member_bytes, max_total_bytes, max_elapsed_seconds).charged()
    if not len(relative):
        raise SizingError(
            InventoryRefusal.INVALID_MANIFEST,
            "an inventory must name at least one member",
        )
    if len(relative) > MAX_MANIFEST_INPUTS:
        raise SizingError(
            InventoryRefusal.INVALID_MANIFEST,
            f"an inventory has at most {MAX_MANIFEST_INPUTS} members",
        )
    ordered = tuple(str(entry) for entry in relative)
    charges = _production_settings(manifest)
    elapsed = _elapsed_deadline(started, bounds.max_elapsed_seconds)
    guarded = _composed(check_cancelled, elapsed)
    try:
        guarded()
        paths = resolve_relative_inputs(source_root, ordered, guarded)
        entries = describe_inputs(paths, ordered, bounds, charges, guarded)
        elapsed()
    except CapacityCancelled as expired:
        raise SizingError(
            InventoryRefusal.DEADLINE, "the draft deadline elapsed"
        ) from expired
    effective_member, effective_total = effective_ceilings(bounds, charges)
    body: dict[str, object] = {
        "schema_version": SCHEMA_VERSION,
        "state": "draft",
        "approved": False,
        "sanitized": True,
        "entries": [entry.model_dump(mode="json") for entry in entries],
        "ordered_contents_sha256": ordered_contents_digest(entries),
        "ordered_inputs_sha256": _ordered_inputs_digest(entries),
        "member_count": len(entries),
        "total_compressed_bytes": sum(entry.compressed_bytes for entry in entries),
        "max_member_bytes": effective_member,
        "max_total_bytes": effective_total,
        "max_elapsed_seconds": float(bounds.max_elapsed_seconds),
        "elapsed_seconds": round(time.perf_counter() - started, 6),
        "production_member_bytes": (
            None if charges is None else charges.max_member_compressed_bytes
        ),
        "production_total_bytes": (
            None if charges is None else charges.max_total_compressed_bytes
        ),
    }
    body["report_sha256"] = hashlib.sha256(
        _draft_document(body).encode("utf-8")
    ).hexdigest()
    try:
        draft: InventoryDraft = InventoryDraft.model_validate(body)
    except ValidationError as invalid:
        raise SizingError(
            InventoryRefusal.INVALID_MANIFEST, "the generated draft failed validation"
        ) from invalid
    return draft


def _production_settings(
    manifest: SizingRunManifest | ManagedBatchSettings | None,
) -> ManagedBatchSettings | None:
    """The production charges to enforce, whether a manifest or settings were given."""
    if manifest is None:
        return None
    return manifest.settings if isinstance(manifest, SizingRunManifest) else manifest


def _owned_directory(destination: Path, source_root: Path) -> Path:
    """The resolved parent of ``destination``, refused inside the source tree.

    The destination is resolved *before* anything is created, so a symlinked
    ancestor cannot redirect the write into the very tree the draft describes.
    A missing ancestor is not created: the caller states an owned directory.
    """
    root = source_root.resolve()
    parent = destination.parent.resolve()
    if parent == root or _contains(root, parent) or _contains(parent, root):
        raise SizingError(
            InventoryRefusal.ROOT_INSIDE_SOURCES,
            "the draft destination must be outside the owned source root",
        )
    return parent


def write_private_draft(
    destination: Path, draft: InventoryDraft, *, source_root: Path
) -> Path:
    """Write the private draft to a caller-owned path, never replacing one.

    ``open("x")`` is the reservation: the filesystem decides, so a second draft
    for the same destination is refused instead of overwriting the first one's
    evidence. The document is written, flushed and only then left in place; a
    failed write leaves no partial file behind. ``source_root`` is the tree the
    draft's paths are relative to, so the destination can be held outside it.
    """
    parent = _owned_directory(destination, source_root)
    parent.mkdir(parents=True, exist_ok=True)
    target = parent / destination.name
    try:
        with target.open("x", encoding="utf-8") as stream:
            stream.write(_draft_document(draft.document()) + "\n")
    except FileExistsError as occupied:
        raise SizingError(
            InventoryRefusal.DRAFT_OCCUPIED,
            "the private draft destination already exists",
        ) from occupied
    return target


def build_manifest(
    draft: InventoryDraft,
    draft_path: Path,
    assembly: Mapping[str, object] | SizingRunManifest,
) -> SizingRunManifest:
    """Fill the approved manifest's input portion from a verified private draft.

    This is the seam to the existing assembly: the caller supplies its own
    identity and settings (as a parsed ``SizingRunManifest`` or the raw document
    it would write), and only ``inputs`` comes from the draft. The draft must
    reproduce its own recorded digests -- an edited document is not a draft --
    and the caller's effort must be able to verify the drafted bytes, so a
    deadline or a ceiling too tight for the inventory is refused, never approved.
    ``draft_path`` is the document the caller read, so the reading is named.
    """
    if draft.report_sha256 != draft.folded_digest():
        logger.warning("a private draft does not reproduce its own digest")
        raise SizingError(
            InventoryRefusal.DRAFT_REPLACED, "the private draft was modified"
        )
    document: dict[str, object] = (
        assembly.model_dump(mode="json")
        if isinstance(assembly, SizingRunManifest)
        else dict(assembly)
    )
    document["inputs"] = [entry.model_dump(mode="json") for entry in draft.entries]
    # A non-finite effort is an unusable approval, not a malformed document, so it
    # is named as such before the model re-states it as a shape error.
    deadline = document.get("max_elapsed_seconds")
    if not isinstance(deadline, (int, float)) or not math.isfinite(float(deadline)):
        raise SizingError(
            InventoryRefusal.DRAFT_ENVELOPE, "the approved deadline must be finite"
        )
    try:
        manifest: SizingRunManifest = SizingRunManifest.model_validate(document)
    except ValidationError as invalid:
        raise SizingError(
            InventoryRefusal.INVALID_MANIFEST,
            "the assembled manifest failed validation",
        ) from invalid
    if manifest.schema_version != SCHEMA_VERSION:
        raise SizingError(Refusal.SCHEMA_VERSION, "unsupported manifest schema version")
    logger.info("assembled manifest from the private draft at %s", draft_path.name)
    _verify_draft_effort(draft, manifest)
    return manifest


def _verify_draft_effort(draft: InventoryDraft, manifest: SizingRunManifest) -> None:
    """Refuse an effort that could not verify the bytes the draft describes."""
    if manifest.max_elapsed_seconds < draft.elapsed_seconds:
        raise SizingError(
            InventoryRefusal.DRAFT_ENVELOPE,
            "the approved deadline is shorter than the inventory draft took",
        )
    if manifest.max_member_bytes < max(
        entry.compressed_bytes for entry in draft.entries
    ):
        raise SizingError(
            InventoryRefusal.DRAFT_ENVELOPE,
            "the approved member ceiling is below a drafted member",
        )
    if any(
        entry.compressed_bytes > manifest.settings.max_member_compressed_bytes
        for entry in draft.entries
    ):
        raise SizingError(
            InventoryRefusal.DRAFT_ENVELOPE,
            "a drafted member exceeds the approved production member charge",
        )
    if sum(entry.compressed_bytes for entry in draft.entries) > (
        manifest.settings.max_total_compressed_bytes
    ):
        raise SizingError(
            InventoryRefusal.DRAFT_ENVELOPE,
            "the drafted inventory exceeds the approved production total charge",
        )


# --- The inventory command ----------------------------------------------------


def _inventory_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Describe an explicit ordered inventory as a private sizing draft."
    )
    parser.add_argument("--source-root", required=True, type=Path)
    parser.add_argument("--draft", required=True, type=Path)
    parser.add_argument("--brief", required=True, type=Path)
    parser.add_argument("--max-member-bytes", required=True, type=int)
    parser.add_argument("--max-total-bytes", required=True, type=int)
    parser.add_argument("--max-elapsed-seconds", required=True, type=float)
    # ``append`` keeps the caller's order; no argument means an empty inventory,
    # which is refused rather than read from a default or a directory listing.
    parser.add_argument("--input", action="append", default=[], dest="inputs")
    return parser


def inventory_main(argv: Sequence[str] | None = None) -> int:
    """Generate the private draft and the shared brief; return the exit code.

    Exit ``0`` -- both documents were written. Exit ``2`` -- the generator
    refused, and **neither** document exists: the draft is written first and the
    brief only after it, so the two can never disagree. No log line names a path.
    """
    arguments = _inventory_parser().parse_args(argv)
    try:
        draft = generate_inventory(
            arguments.source_root,
            arguments.inputs,
            max_member_bytes=arguments.max_member_bytes,
            max_total_bytes=arguments.max_total_bytes,
            max_elapsed_seconds=arguments.max_elapsed_seconds,
        )
        write_private_draft(arguments.draft, draft, source_root=arguments.source_root)
    except SizingError as refusal:
        logger.warning("inventory generation refused: %s", refusal.refusal.value)
        return EXIT_REFUSED
    _write_brief(arguments.brief, draft)
    logger.info(
        "inventory draft written: members=%d bytes=%d",
        draft.member_count,
        draft.total_compressed_bytes,
    )
    return EXIT_COMPLETE


def _write_brief(destination: Path, draft: InventoryDraft) -> Path:
    """Write the shared brief; it carries counts and digests only."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    target = destination.parent / destination.name
    target.write_text(_draft_document(draft.shared_brief()) + "\n", encoding="utf-8")
    return target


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
    return hashlib.sha256(
        json.dumps(body, indent=2, sort_keys=True).encode("utf-8")
    ).hexdigest()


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
        digest.update(
            f"{entry.compressed_bytes}:{entry.sha256}:{entry.path}\n".encode()
        )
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
        "envelope": None,
        # The container high-water exists only after preparation; a started
        # document is not a result and carries none.
        "cgroup": None,
        "adapter": None,
    }


def _refused_evidence(
    manifest: SizingRunManifest | None,
    error: SizingError,
    observed: ObservedEnvelope | None = None,
    cgroup: CgroupHighWater | None = None,
) -> dict[str, object]:
    approved = manifest.envelope if manifest is not None else None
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
        "envelope": (
            None
            if approved is None or observed is None
            else _envelope_evidence(approved, observed)
        ),
        # A post-run read reached this document (a late cancellation), so the
        # peak is recorded; a preflight refusal never got that far.
        "cgroup": None if cgroup is None else cgroup.model_dump(mode="json"),
        "adapter": None,
    }


def _run_evidence(
    manifest: SizingRunManifest,
    report: CapacityReport,
    stop_reason: StopReason | None,
    elapsed: float,
    observed: ObservedEnvelope | None = None,
    cgroup: CgroupHighWater | None = None,
) -> dict[str, object]:
    complete = report.state is CapacityState.COMPLETE
    approved = manifest.envelope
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
        "envelope": (
            None
            if approved is None or observed is None
            else _envelope_evidence(approved, observed)
        ),
        # Distinct from every other charge recorded here: ``adapter.resource``
        # carries the process RSS peak and the scratch tree high-water, while
        # these two are what the container cgroup itself peaked at.
        "cgroup": None if cgroup is None else cgroup.model_dump(mode="json"),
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
    dedicated scratch quota are named one by one: a real run must state each of
    them, and an absent section names every bound at once rather than stopping at
    the first.
    """
    problems: list[str] = []
    if not manifest.max_elapsed_seconds > 0:
        problems.append("wall_deadline")
    envelope = manifest.envelope
    if envelope is None:
        # Without the section, none of the outer bounds is approved at all. The
        # image is part of it, so it is named with the resource bounds.
        return problems + [
            "worker_image",
            "cpu_quota",
            "memory_bytes",
            "swap_bytes",
            "scratch_bytes",
        ]
    if envelope.worker_image_digest != manifest.worker_image_digest:
        problems.append("worker_image")
    # A bare digest cannot be pulled: a real run must name a pinned reference.
    if envelope.worker_image is None:
        problems.append("worker_image_reference")
    for name in ("cpu_quota", "memory_bytes", "scratch_bytes"):
        if not getattr(envelope, name) > 0:
            problems.append(name)
    # A zero swap allowance is the documented swap-off state, so it is complete;
    # a negative one would mean the section was built outside its own validation.
    if envelope.swap_bytes < 0:
        problems.append("swap_bytes")
    return problems


def format_cpu_quota(cpu_quota: float) -> str:
    """The ``--cpus`` argument for an approved quota (integral values stay bare)."""
    return str(int(cpu_quota)) if cpu_quota.is_integer() else f"{cpu_quota:g}"


def _observed_problems(
    envelope: ContainerEnvelope, observed: ObservedEnvelope
) -> list[tuple[Refusal, str]]:
    """Compare the observed container to the approved envelope, tightest first.

    An unobservable bound is refused as ``ENVELOPE_UNKNOWN``: a limit the tool
    cannot see is not a limit it can trust. An observable bound looser than the
    approved one is refused as ``ENVELOPE_BOUND_EXCEEDED``. A scratch mount that
    is neither the approved tmpfs nor a bounded disk volume is refused as
    ``ENVELOPE_SCRATCH_BACKING``, because a memory-backed scratch changes what the
    RSS measurement means.
    """
    pairs: tuple[tuple[str, float | int | None, float | int], ...] = (
        ("cpu_quota", observed.cpu_quota, envelope.cpu_quota),
        ("memory_bytes", observed.memory_bytes, envelope.memory_bytes),
        ("swap_bytes", observed.swap_bytes, envelope.swap_bytes),
        ("scratch_bytes", observed.scratch_bytes, envelope.scratch_bytes),
    )
    problems: list[tuple[Refusal, str]] = []
    for name, seen, approved in pairs:
        if seen is None:
            problems.append((Refusal.ENVELOPE_UNKNOWN, name))
        elif seen > approved:
            problems.append((Refusal.ENVELOPE_BOUND_EXCEEDED, name))
    if observed.scratch_backing is not ScratchBacking.TMPFS:
        problems.append((Refusal.ENVELOPE_SCRATCH_BACKING, "scratch_backing"))
    return problems


def _read_text(path: Path) -> str | None:
    """Read one small control file, or ``None`` when it is absent or unreadable."""
    try:
        return path.read_text(encoding="ascii").strip()
    except OSError:
        return None


def _cgroup_directory() -> Path | None:
    """The process's own cgroup v2 directory, or ``None`` on a cgroup v1 host."""
    listing = _read_text(Path("/proc/self/cgroup"))
    if listing is None:
        return None
    for line in listing.splitlines():
        # cgroup v2 is the single ``0::<path>`` line; v1 lines carry subsystems.
        parts = line.split(":", 2)
        if len(parts) == 3 and parts[0] == "0" and parts[1] == "":
            return Path("/sys/fs/cgroup", parts[2].lstrip("/"))
    return None


def _cgroup_file(name: str) -> str | None:
    """Read one file from the process's own cgroup v2 directory."""
    directory = _cgroup_directory()
    return None if directory is None else _read_text(directory / name)


def _cgroup_peak(counter: CgroupCounter) -> CgroupPeak:
    """One counter's post-run value, with the exact reason when there is none.

    cgroup v1 has no ``memory.peak`` at all and the reader addresses only the
    single v2 hierarchy, so that case is named apart from a missing file: the
    caller must be able to tell "this kernel does not publish the counter" from
    "this container was never measured". ``max`` is not a peak either -- it is the
    uncapped sentinel the neighbouring cap files use, so it is unparseable here.
    """
    if _cgroup_directory() is None:
        return CgroupPeak.absent(counter, UnavailableReason.CGROUP_V1)
    raw = _cgroup_file(counter.value)
    if raw is None:
        return CgroupPeak.absent(counter, UnavailableReason.FILE_MISSING)
    if not raw.isdigit():
        return CgroupPeak.absent(counter, UnavailableReason.UNPARSEABLE)
    return CgroupPeak.measured(counter, int(raw))


def observe_cgroup_high_water() -> CgroupHighWater:
    """Read the owned container's memory and swap peaks **after** the run.

    This is deliberately a second host read, distinct from the pre-run
    ``observe_container`` caps: the peak only exists once preparation has run, and
    it is the value Codex reconciles against the approved ``memory_bytes`` cap. It
    never participates in ``_observed_problems``: a peak is a measurement, not a
    bound, so it can neither approve nor refuse a run.
    """
    return CgroupHighWater(
        memory_peak=_cgroup_peak(CgroupCounter.MEMORY_PEAK),
        swap_peak=_cgroup_peak(CgroupCounter.SWAP_PEAK),
    )


def _cpu_quota() -> float | None:
    """The ``cpu.max`` quota as a processor count; ``max`` (uncapped) is unknown."""
    raw = _cgroup_file("cpu.max")
    if raw is None:
        return None
    quota, _, period = raw.partition(" ")
    if quota == "max" or not period.strip().isdigit():
        return None
    try:
        return int(quota) / int(period)
    except (ValueError, ZeroDivisionError):
        return None


def _byte_cap(name: str) -> int | None:
    """A ``memory*.max`` byte cap; a missing file or ``max`` (uncapped) is unknown."""
    raw = _cgroup_file(name)
    if raw is None or raw == "max" or not raw.isdigit():
        return None
    return int(raw)


def _filesystem_kind(mount_point: Path) -> ScratchBacking | None:
    """The filesystem type mounted at ``mount_point``, or ``None`` if unreadable."""
    try:
        target = str(mount_point.resolve())
        best = ""
        kind = ""
        for line in (
            Path("/proc/self/mountinfo").read_text(encoding="utf-8").splitlines()
        ):
            fields = line.split()
            # mountinfo: id parent major:minor root mountpoint options ... - fstype ...
            separator = fields.index("-")
            entry_point = fields[4]
            if target == entry_point or target.startswith(
                entry_point.rstrip("/") + "/"
            ):
                if len(entry_point) >= len(best):
                    best, kind = entry_point, fields[separator + 1]
    except (OSError, ValueError, IndexError):
        return None
    if kind == "tmpfs":
        return ScratchBacking.TMPFS
    return ScratchBacking.DISK if kind else None


def observe_container(scratch_root: Path | None = None) -> ObservedEnvelope:
    """Read the running container's real CPU, memory, swap and scratch bounds.

    This is the single place that touches the host. cgroup v2 publishes the CPU
    quota as ``cpu.max`` (``quota period``) and the memory caps as
    ``memory.max``/``memory.swap.max``; a missing or ``max`` value is an unknown
    bound, never a pass. The scratch mount's capacity comes from ``statvfs`` and
    its backing type from ``/proc/self/mountinfo``, so a memory-backed scratch is
    recorded as ``tmpfs`` and a volume or overlay as ``disk``. Anything not
    observable returns ``None``, which the caller refuses rather than trusts.
    """
    scratch_root = scratch_root or Path("/scratch")
    scratch_bytes: int | None = None
    try:
        # ``os.statvfs`` is POSIX-only and absent from the Windows type stubs.
        stats = os.statvfs(scratch_root)  # type: ignore[attr-defined]
        scratch_bytes = stats.f_blocks * stats.f_frsize
    except OSError:
        scratch_bytes = None
    return ObservedEnvelope(
        cpu_quota=_cpu_quota(),
        memory_bytes=_byte_cap("memory.max"),
        swap_bytes=_byte_cap("memory.swap.max"),
        scratch_bytes=scratch_bytes,
        scratch_backing=_filesystem_kind(scratch_root) or ScratchBacking.DISK,
    )


def _envelope_evidence(
    envelope: ContainerEnvelope, observed: ObservedEnvelope
) -> dict[str, object]:
    """The approved and observed bounds, sanitized for the evidence document."""
    return {
        "approved": envelope.model_dump(mode="json"),
        "observed": observed.model_dump(mode="json"),
    }


def _pinned_reference(envelope: ContainerEnvelope) -> str:
    """The image token a real run passes to ``docker run``.

    ``operator_command`` requires a real run, so a missing reference is a refusal
    rather than a silent fall back to the unpullable bare digest.
    """
    if envelope.worker_image is None:
        raise SizingError(
            Refusal.ENVELOPE_INCOMPLETE, "the envelope states no pinned worker image"
        )
    return envelope.worker_image


def operator_command(
    manifest: SizingRunManifest,
    *,
    manifest_path: Path,
    work: Path,
) -> list[str]:
    """One runnable ``docker run`` argv that supplies the approved envelope.

    It mounts only the operator's four authorized locations — the read-only
    inputs, the read-only probe copy, the writable evidence directory and the
    approved manifest — turns networking off, makes the root filesystem
    read-only, and derives the hard ``timeout`` from the manifest rather than
    accepting a hand-typed value. The scratch quota, CPU quota and memory/swap
    caps all come from the approved envelope, so the command and the manifest
    cannot disagree. The scratch tmpfs is ``exec`` because the loader stages
    executable-adjacent work there, matching the documented recipe.
    """
    envelope = manifest.envelope
    if envelope is None:
        raise SizingError(
            Refusal.ENVELOPE_INCOMPLETE, "the manifest states no container envelope"
        )
    scratch = f"/scratch:size={envelope.scratch_bytes},exec"
    inner = (
        f"PATH=/app/.venv/bin:$PATH; timeout --signal=KILL {outer_hard_timeout(manifest)} "
        "python -m tests.dashboard_packages.theiss_sizing_cli "
        "--manifest /manifest.json "
        "--source-root /inputs --scratch-root /scratch --output-dir /report --envelope-bound"
    )
    return [
        "docker",
        "run",
        "--rm",
        "--network",
        "none",
        "--read-only",
        "--cpus",
        format_cpu_quota(envelope.cpu_quota),
        "--memory",
        str(envelope.memory_bytes),
        "--memory-swap",
        str(envelope.memory_swap_total),
        "--pids-limit",
        "256",
        "--ulimit",
        "nofile=4096",
        "--tmpfs",
        "/tmp:size=1g,exec",
        "--tmpfs",
        scratch,
        "-v",
        f"{work / 'inputs'}:/inputs:ro",
        "-v",
        f"{work / 'probe'}:/probe:ro",
        "-v",
        f"{work / 'evidence'}:/report",
        "-v",
        f"{manifest_path}:/manifest.json:ro",
        "-e",
        "PYTHONPATH=/probe",
        "-w",
        "/tmp",
        _pinned_reference(envelope),
        "bash",
        "-lc",
        inner,
    ]


def main(
    argv: Sequence[str] | None = None,
    *,
    invoke: Callable[..., CapacityReport] = prepare_capacity,
    check_cancelled: Callable[[], None] | None = None,
    observe: Callable[[Path], ObservedEnvelope] | None = None,
    observe_after: Callable[[], CgroupHighWater] | None = None,
) -> int:
    """Run one bounded sizing attempt and return its process exit code.

    The started document is written before preparation, so a hard kill that
    runs no Python code leaves a truthful, non-approval artefact behind; the
    final document replaces it whenever this function returns. The manifest's
    ``max_elapsed_seconds`` is enforced cooperatively through the same hook the
    adapter already consults, in preflight and in the production callback.

    With ``--envelope-bound`` the approved container envelope must be complete
    and the container must actually observe no looser bounds; both checks run
    before a single source byte is hashed. ``observe`` is the one pre-run read of
    the host caps, so a synthetic invocation can supply it explicitly and stays
    explicit about what it did and did not prove. ``observe_after`` is the
    separate **post-run** read of the container's own memory high-water; it is a
    measurement, never a bound, so it is recorded but never changes the exit code.
    """
    arguments = _parser().parse_args(argv)
    manifest: SizingRunManifest | None = None
    output: Path | None = None
    observed: ObservedEnvelope | None = None
    high_water: CgroupHighWater | None = None
    footer = observe_after or observe_cgroup_high_water
    started = time.perf_counter()
    # Roots first: containment and overlap are checked on resolved paths before
    # the manifest is even read, so a malformed manifest cannot reach a check
    # that would then write refusal evidence into a caller-owned directory.
    try:
        output_parent = ensure_owned_roots(
            arguments.source_root, arguments.scratch_root, arguments.output_dir
        )
    except SizingError as refusal:
        logger.error(
            "sizing run cannot establish a report root: %s", refusal.refusal.value
        )
        return EXIT_REFUSED
    try:
        manifest = load_manifest(arguments.manifest)
        run_id = _run_identifier(manifest)
        output = reserve_run_directory(output_parent, run_id)
        # The cooperative deadline exists from the moment the manifest is
        # accepted, so it bounds path checks, the whole input verification and
        # the envelope checks -- not only the preparation that follows them.
        guarded = _bounded_cancellation(manifest, check_cancelled, started)
        if arguments.envelope_bound:
            guarded()
            missing = _envelope_problems(manifest)
            if missing:
                raise SizingError(
                    Refusal.ENVELOPE_INCOMPLETE,
                    "the approved envelope is missing: " + ", ".join(missing),
                )
            # The manifest is complete, so the container must now demonstrate it.
            # This runs before any input is resolved or hashed: a container that
            # is not bounded as approved must never touch a source byte.
            assert manifest.envelope is not None
            observer = observe or observe_container
            observed = observer(arguments.scratch_root)
            problems = _observed_problems(manifest.envelope, observed)
            if problems:
                raise SizingError(
                    problems[0][0],
                    "the observed container envelope disagrees at: "
                    + ", ".join(name for _, name in problems),
                )
        paths = resolve_inputs(manifest, arguments.source_root, guarded)
        verify_inputs(manifest, paths, guarded)
    except CapacityCancelled as stopped:
        # An early cancellation owns its private directory but nothing has been
        # prepared, so it records a typed stopped document and never a refusal.
        # The deadline only exists once the manifest is accepted, so both are set.
        logger.info("sizing run cancelled during preflight: %s", stopped)
        if manifest is not None and output is not None:
            high_water = footer()
            _atomic_write(
                _runner_evidence(
                    manifest, StopReason.CANCELLED, started, observed, high_water
                ),
                output,
            )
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
        _atomic_write(_refused_evidence(manifest, refusal, observed), output)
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
        high_water = footer()
        _atomic_write(
            _runner_evidence(
                manifest, StopReason.CANCELLED, started, observed, high_water
            ),
            output,
        )
        (output / STARTED_EVIDENCE_FILENAME).unlink(missing_ok=True)
        return EXIT_STOPPED
    except (KeyboardInterrupt, SystemExit):
        raise
    except BaseException as stopped:  # noqa: BLE001 - an in-process stop is not an error
        # The bounded scratch mount is an outer bound: a full disk surfaces here
        # as whatever the runtime raises, so it is named as a resource stop rather
        # than lumped in with an unexplained in-process failure.
        reason = (
            StopReason.RESOURCE_EXHAUSTED
            if _is_disk_exhaustion(stopped)
            else StopReason.RUNNER_STOP
        )
        logger.warning("sizing run stopped in process: %s", type(stopped).__name__)
        high_water = footer()
        _atomic_write(
            _runner_evidence(manifest, reason, started, observed, high_water), output
        )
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
    complete = report.state is CapacityState.COMPLETE and contents_match and cleanup_ok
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
    # The run is over, so the container's own peak is final: this second, post-run
    # read is what Codex reconciles against the approved caps. It is recorded for
    # every outcome -- a stop used as much memory as a complete run -- and it is
    # never consulted for approval, so it cannot turn exit 1 into a pass.
    high_water = footer()
    _atomic_write(
        _run_evidence(
            manifest,
            report,
            stop_reason,
            time.perf_counter() - started,
            observed,
            high_water,
        ),
        output,
    )
    # The final document supersedes the started one: a complete run's report
    # directory holds exactly one evidence file again.
    (output / STARTED_EVIDENCE_FILENAME).unlink(missing_ok=True)
    logger.info("sizing run finished: state=%s", report.state.value)
    return EXIT_COMPLETE if complete else EXIT_STOPPED


def _runner_evidence(
    manifest: SizingRunManifest,
    reason: StopReason,
    started: float,
    observed: ObservedEnvelope | None = None,
    cgroup: CgroupHighWater | None = None,
) -> dict[str, object]:
    approved = manifest.envelope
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
        "envelope": (
            None
            if approved is None or observed is None
            else _envelope_evidence(approved, observed)
        ),
        "cgroup": None if cgroup is None else cgroup.model_dump(mode="json"),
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
    "INVENTORY_BRIEF_FILENAME",
    "INVENTORY_BRIEF_KEYS",
    "INVENTORY_DRAFT_FILENAME",
    "SCHEMA_VERSION",
    "STARTED_EVIDENCE_FILENAME",
    "CgroupCounter",
    "CgroupHighWater",
    "CgroupPeak",
    "InventoryBounds",
    "InventoryDraft",
    "InventoryRefusal",
    "ManifestInput",
    "Refusal",
    "SizingError",
    "SizingRunManifest",
    "StopReason",
    "UnavailableReason",
    "build_manifest",
    "describe_inputs",
    "effective_ceilings",
    "ensure_owned_roots",
    "generate_inventory",
    "inventory_main",
    "load_manifest",
    "main",
    "observe_cgroup_high_water",
    "resolve_inputs",
    "resolve_relative_inputs",
    "verify_inputs",
    "write_private_draft",
]
