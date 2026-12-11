"""Live joint upload acceptance scenarios (task 372).

The instrument for task 282's verification step 2 ("upload valid payloads below
and above the multipart rollover threshold on both the legacy and managed routes
and confirm successful processing") and its pass criterion 5 ("the independent
spool stays within the declared spool_parser_slots for the whole run, measured
rather than asserted"). It is **not** the acceptance: task 282 runs the joint
gate and owns the verdict.

How it reaches the application
------------------------------
Every request in this module travels through the real nginx ingress over TLS.
The client is built on ``MKOBI_ACCEPTANCE_EDGE_BASE_URL`` (in-network
``https://nginx``, the same path the task 367 ``edge-tls`` scenario uses) and its
handshake is verified against ``MKOBI_ACCEPTANCE_EDGE_CERT_PATH`` - the
certificate this run minted under ``docker/secrets/acceptance-tls``. There is no
in-process ASGI transport, no direct service-port shortcut and no disabled
certificate check: a test in this module also greps the module source to prove
neither substitute exists here.

Two staging configurations
--------------------------
The scenarios are split by ``MKOBI_ACCEPTANCE_STAGE_MODE``, which the acceptance
lane writes per scenario. The same module proves different criteria in each run:

* **live** (default host-backed staging, no artificial bound): everything that
  must complete successfully - both routes below and above the rollover
  (criterion 2), the real worker lifecycle and persisted results (criterion 3),
  parser-slot saturation, the measured peak and the retryable 503 (criteria
  4-6), the clean-baseline counter guard (criterion 7), and slot/temp release
  (criterion 8). The spool is a separate 256 MiB tmpfs, so saturation does not
  depend on the staging bound.
* **constrained** (task 370's bounded ``tmpfs``): only where an upload must be
  refused - the known-size and streamed seams (criterion 9), the absence of
  rows/members/partials after each refusal (criterion 10), recovery once
  capacity returns (criterion 11), and the shared-filesystem identity
  (criterion 12). A refused upload never reaches the worker, so the managed
  worker's intermediate budget is irrelevant to these tests.

The split is not a weakening. ``managed_batch.max_intermediate_bytes`` (128 MiB)
plus the reserve cannot fit a small bound by construction (the worker reserves
that cap above the reserve), so a *successful* managed upload cannot run on the
bounded volume. No criterion asks it to: the refusal criteria never reach the
worker. The rejected alternative was to raise the bound until the worker fits
(~512 MiB of VM RAM on a 3.83 GiB VM), which would distort the measured
constrained volume rather than the production budget. The two configurations
are selected by scenario name (``joint-ingestion`` = live,
``joint-ingestion-constrained`` = constrained) and by the explicit node ids the
dispatcher passes; nothing is selected by a hidden flag.

The multipart rollover threshold
--------------------------------
Starlette's ``MultiPartParser`` keeps a file part in memory and spills it to a
real spool file once the part grows past its in-memory threshold. This tree pins
Starlette 1.3.1, whose ``MultiPartParser.spool_max_size`` is ``1024 * 1024``
bytes (1 MiB) and whose ``CPython`` ``SpooledTemporaryFile`` rolls over when the
bytes written exceed that value. The module therefore imports
``MultiPartParser.spool_max_size`` at runtime - it never hardcodes a number - and
derives two payload sizes from it: ``BELOW_BYTES`` (half the threshold, stays in
memory) and ``ABOVE_BYTES`` (twice the threshold, spooled to disk). The value the
run observed is logged and asserted.

The two routes
--------------
* Legacy: ``POST /api/v1/upload/{dashboard_id}`` (``upload.py::
  upload_file_endpoint``) with ``MultipartSpoolSlotRoute``.
* Managed: ``POST /api/v1/dashboards/{dashboard_id}/ingestion-batches``,
  ``PUT .../ingestion-batches/{batch_id}/members/{member_id}`` and
  ``POST .../ingestion-batches/{batch_id}/finalize``
  (``ingestion_batches.py::create_batch`` / ``upload_member`` / ``finalize``).

Legacy uploads are only accepted on an unbound dashboard (a package-bound one is
refused by ``ManagedDashboardGuard.legacy_upload``), so the legacy dashboards get
their throwaway graph through the API. Managed uploads need the trusted
``theiss`` package, applied through the API.

Clean baseline for occupancy
----------------------------
``multipart_spool.{slots,in_use,refusals,peak_in_use}`` on ``/health/detailed``
is process-lifetime state (task 368), so a leftover high-water mark or a restart
would invalidate a naive peak. The mechanism is stated, not assumed: the
successful lifecycle uploads run first (through the ``accepted`` fixture), the
first occupancy read is recorded as an **offset**, every later read is checked
non-decreasing, and the module's own ledger (the slot refusals it saw and the
maximum concurrency it held) is compared with the deltas. A decrease in
``refusals``/``peak_in_use`` - or a reset in the reconciler's process-lifetime
``sweep_count``/``capacity.refusal_count`` - fails the run as an application
restart. No test here assumes an empty history.

The two constrained-storage decision seams
------------------------------------------
* Known size: ``upload.py::_preflight_staging_capacity`` (legacy) and
  ``ingestion_batch_service.py::_preflight_member_capacity`` (managed) decide
  before any partial exists. ``tests/test_constrained_volume_acceptance.py``
  already covers the legacy known-size refusal live; this module does not repeat
  it, and instead adds the managed known-size refusal so the absence of a
  ``ingestion_batch_members`` state and a retained partial is evidenced for the
  managed route too.
* Streamed: ``upload.py::_write_admitted_block`` decides while the body is
  written into the bounded volume one capacity block at a time. It is produced by
  giving the volume just enough headroom for the up-front preflight to pass and
  then letting two concurrent real uploads contend for it, which is the
  concurrent-writer interleaving the unlocked preflight's own contract
  anticipates. A genuinely length-less multipart **part** is not producible over
  the live path: nginx buffers the request and the parser always reports the
  length it consumed, so the streamed discriminator here is the *seam*, recorded
  by the refused block size (``CAPACITY_BLOCK_SIZE``) rather than a missing
  ``Content-Length``. The two requests are sent with ``httpx`` ``content=`` async
  generators (no ``Content-Length``, chunked) so the client side is streamed as
  well.

Limits
------
In the constrained configuration the volume is this run's declared ``tmpfs`` at
``UPLOAD__TEMP_DIR`` (``/app/data/tmp_uploads``). The acceptance lane fills it
with its non-preflighting ``ENOSPC`` probe before this module starts; the module
frees that procedure scratch (never app data and never another module's filler).
Only files under ``.acceptance/`` are ever freed by this module. In the live
configuration the same path is a directory on the unbounded host-backed staging
volume, there is no lane probe, and no bound is asserted.

Run it through the production acceptance lane:

    # live: success, worker lifecycle, saturation, release
    .\\Makefile.ps1 test-acceptance --scenario joint-ingestion
    # constrained: known-size/streamed refusal, side effects, recovery, identity
    .\\Makefile.ps1 test-acceptance --scenario joint-ingestion-constrained
    # a module-path run defaults to live (the failure scenarios need the scenario)
    .\\Makefile.ps1 test-acceptance tests/test_live_joint_upload_acceptance.py
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import re
import ssl
import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import UUID

import asyncpg
import httpx
import pytest
from starlette.formparsers import MultiPartParser

logger = logging.getLogger(__name__)

# Environment the acceptance lane supplies. The edge URL and certificate are the
# additive runner keys this task registers; the bound/reserve/mechanism and probe
# record are the task 370 run facts.
EDGE_URL_ENV = "MKOBI_ACCEPTANCE_EDGE_BASE_URL"
EDGE_CERT_ENV = "MKOBI_ACCEPTANCE_EDGE_CERT_PATH"
STAGE_MODE_ENV = "MKOBI_ACCEPTANCE_STAGE_MODE"
STAGING_PATH_ENV = "MKOBI_ACCEPTANCE_STAGING_PATH"
BOUND_ENV = "MKOBI_ACCEPTANCE_STAGING_BOUND_BYTES"
RESERVE_ENV = "MKOBI_ACCEPTANCE_STAGING_RESERVE_BYTES"
MECHANISM_ENV = "MKOBI_ACCEPTANCE_STAGING_MECHANISM"
PROBE_FILE_ENV = "MKOBI_ACCEPTANCE_ENOSPC_PROBE_FILE"

#: The bucket ``UPLOAD__TEMP_DIR`` names; the admission check measures this path.
STAGING_BUCKET = "/app/data/tmp_uploads"

#: Scratch the lane and this module own on the staging volume. Only these bytes
#: are ever freed here; the app's ``users/`` and ``batches/`` trees are not.
ACCEPTANCE_DIR = ".acceptance"

#: Root-level app accounting files, excluded from the "retained partial" view.
ACCOUNTING_FILES = frozenset({
    ".staging_volume.lock",
    ".staged_bytes",
    ".staged_bytes.tmp",
})

#: One capacity admission block, matching ``upload.py::CAPACITY_BLOCK_SIZE``. A
#: streamed refusal names a required count at most one block plus one read chunk.
CAPACITY_BLOCK_SIZE = 1024 * 1024

#: A block write admits ``CAPACITY_BLOCK_SIZE`` plus the last 8 KiB read that
#: crossed the threshold; the mid-write refusal must stay inside this bound.
MAX_BLOCK_BYTES = CAPACITY_BLOCK_SIZE + 8192

#: The parser's actual in-memory threshold. Imported from the shipped parser so
#: the payload sizes are derived from it, never guessed.
SPOOL_THRESHOLD = int(MultiPartParser.spool_max_size)
BELOW_BYTES = SPOOL_THRESHOLD // 2
ABOVE_BYTES = SPOOL_THRESHOLD * 2

#: Payload a burst admission carries. Large enough that the parser and handler
#: keep a slot busy long enough for concurrent admissions to overlap.
BURST_BYTES = 256 * 1024

#: The values are process-lifetime; a decrease means a restart reset them.
_REQUIRED_RE = re.compile(r"required (\d+) bytes")

#: The lane configuration this process was started in. ``live`` is the default
#: host-backed staging (success criteria); ``constrained`` is the bounded task
#: 370 volume (refusal criteria). The lane writes it per scenario.
STAGE_MODE = os.environ.get(STAGE_MODE_ENV)
LIVE = STAGE_MODE == "live"
CONSTRAINED = STAGE_MODE == "constrained"

pytestmark = pytest.mark.skipif(
    STAGE_MODE is None,
    reason=(
        "the edge/TLS ingress, the acceptance administrator and the selected "
        "staging configuration exist only in the production acceptance lane "
        "(`Makefile.ps1 test-acceptance`)"
    ),
)

#: Selection markers naming the configuration each group needs. Both are stated
#: in the docstring and in the scenario help so a reader knows which run proves
#: which criterion; they are not hidden flags.
LIVE_ONLY = pytest.mark.skipif(
    not LIVE,
    reason="needs the live (default host-backed) staging configuration",
)
CONSTRAINED_ONLY = pytest.mark.skipif(
    not CONSTRAINED,
    reason="needs the constrained (bounded tmpfs) staging configuration",
)


# --- filesystem, probe and database helpers ---------------------------------


def _filesystem_bytes(path: Path) -> tuple[int, int]:
    """Return ``(total, available)`` in bytes for the filesystem holding ``path``.

    This is the same measurement ``staging_capacity.available_bytes()`` makes
    (``statvfs`` ``f_bavail``), read from this process instead of the app's.
    """
    stats = os.statvfs(path)
    fragment = stats.f_frsize or stats.f_bsize
    return stats.f_blocks * fragment, stats.f_bavail * fragment


def _staging_files(root: Path) -> dict[str, int]:
    """Snapshot the app-owned files under ``root`` (relative path to size)."""
    snapshot: dict[str, int] = {}
    for directory, _dirnames, filenames in os.walk(root):
        for name in filenames:
            path = Path(directory) / name
            relative = path.relative_to(root)
            if relative.parts[0] == ACCEPTANCE_DIR:
                continue
            if len(relative.parts) == 1 and name in ACCOUNTING_FILES:
                continue
            try:
                snapshot[relative.as_posix()] = path.stat().st_size
            except OSError:
                continue
    return snapshot


def _retained_partials(root: Path) -> list[str]:
    """Return in-flight staging names: ``.partial`` files and ``upload_`` files."""
    found: list[str] = []
    for directory, _dirnames, filenames in os.walk(root):
        for name in filenames:
            relative = (Path(directory) / name).relative_to(root)
            if relative.parts[0] == ACCEPTANCE_DIR:
                continue
            if name.endswith(".partial") or name.startswith("upload_"):
                found.append(relative.as_posix())
    return sorted(found)


def _write_filler(path: Path, target_size: int) -> int:
    """Write exactly ``target_size`` zero bytes to ``path`` and return the size."""
    path.parent.mkdir(parents=True, exist_ok=True)
    block = b"\0" * (1024 * 1024)
    written = 0
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        while written < target_size:
            size = min(len(block), target_size - written)
            written += os.write(descriptor, block[:size])
        os.fsync(descriptor)
    finally:
        os.close(descriptor)
    return written


def _resize_filler(path: Path, target_size: int) -> None:
    """Grow or shrink ``path`` to ``target_size`` by real writes/truncation."""
    current = path.stat().st_size if path.exists() else 0
    if target_size <= 0:
        path.unlink(missing_ok=True)
        return
    if target_size <= current:
        os.truncate(path, target_size)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    block = b"\0" * (1024 * 1024)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT, 0o600)
    try:
        os.lseek(descriptor, 0, os.SEEK_END)
        remaining = target_size - current
        while remaining > 0:
            size = min(len(block), remaining)
            os.write(descriptor, block[:size])
            remaining -= size
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _read_probe(path: Path) -> dict:
    """Read the lane's in-app verification and refusal record (task 370)."""
    if not path.is_file():
        pytest.fail(
            f"the acceptance lane did not record its in-app probe at {path}; "
            "run the module through `Makefile.ps1 test-acceptance`"
        )
    return json.loads(path.read_text(encoding="utf-8"))


async def _db_connect() -> asyncpg.Connection:
    """Open a short connection to the production acceptance database."""
    return await asyncpg.connect(
        host=os.environ.get("DATABASE__HOST", "db"),
        port=int(os.environ.get("DATABASE__PORT", "5432")),
        user=os.environ.get("DATABASE__USER", "mkobi_app"),
        password=os.environ.get("DATABASE__PASSWORD", ""),
        database="bidb",
    )


async def _legacy_counts(dashboard_id: UUID) -> tuple[int, int, int]:
    """Count ``(completed logs, batch members, aggregate rows)`` for a dashboard."""
    connection = await _db_connect()
    try:
        logs = await connection.fetchval(
            "SELECT count(*) FROM processing_logs "
            "WHERE dashboard_id = $1 AND status = 'completed'",
            dashboard_id,
        )
        members = await connection.fetchval(
            "SELECT count(*) FROM ingestion_batch_members m "
            "JOIN ingestion_batches b ON m.batch_id = b.id "
            "WHERE b.dashboard_id = $1",
            dashboard_id,
        )
        aggregates = await connection.fetchval(
            "SELECT count(*) FROM aggregated_data WHERE dashboard_id = $1",
            dashboard_id,
        )
    finally:
        await connection.close()
    return int(logs or 0), int(members or 0), int(aggregates or 0)


async def _member_states(dashboard_id: UUID) -> list[str]:
    """Return every managed member status for a dashboard, ordered."""
    connection = await _db_connect()
    try:
        rows = await connection.fetch(
            "SELECT m.status FROM ingestion_batch_members m "
            "JOIN ingestion_batches b ON m.batch_id = b.id "
            "WHERE b.dashboard_id = $1 ORDER BY m.ordinal",
            dashboard_id,
        )
    finally:
        await connection.close()
    return [str(row["status"]) for row in rows]


async def _accepted_policy(dashboard_id: UUID) -> dict[str, Any]:
    """Return the frozen managed workload policy for a dashboard, or an empty dict."""
    connection = await _db_connect()
    try:
        value = await connection.fetchval(
            "SELECT accepted_execution_policy FROM ingestion_batches "
            "WHERE dashboard_id = $1 ORDER BY created_at DESC LIMIT 1",
            dashboard_id,
        )
    finally:
        await connection.close()
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return {}
    return dict(value) if isinstance(value, dict) else {}


# --- payload builders --------------------------------------------------------


def _legacy_csv(target_bytes: int) -> bytes:
    """Build a valid ``category,sales`` CSV at least ``target_bytes`` long.

    The ``sales`` value varies per row so the frame carries no duplicate-row
    warning; the three categories still aggregate to a small, checkable result.
    """
    body = bytearray(b"category,sales\n")
    categories = (b"A", b"B", b"C")
    index = 0
    while len(body) < target_bytes:
        category = categories[index % len(categories)]
        value = f"{index + 1}.{(index % 97) + 1:02d}".encode()
        body.extend(category + b"," + value + b"\n")
        index += 1
    return bytes(body)


_THEISS_HEADER = (
    "Competitor;researchDate;targetAudience;articleLevel4Name_clean;"
    "advertiserName_clean;brandName_clean;RtgPerSum;StandRtgPerSum;"
    "SalesRtgPerSum;StandSalesRtgPerSum;adStandardDuration;adTypeName;"
    "adDistributionTypeName;adPrimeTimeStatusName;adPositionTypeName;"
    "tvCompanyName;QuantitySum\n"
)


def _theiss_row(index: int) -> bytes:
    """One Theiss record with a distinct supplied rating per row."""
    return (
        f"yes;2026-01-01;Aud1;Cat1;Adv1;Brand1;1,{index % 9};1,0;"
        f"2,{index % 9};2,0;30;Type1;Dist1;Prime;Pos1;Channel1;10\n"
    ).encode()


def _theiss_csv(target_bytes: int) -> bytes:
    """Build a valid semicolon/float-comma Theiss CSV at least ``target_bytes``."""
    body = bytearray(_THEISS_HEADER.encode("utf-8"))
    index = 0
    while len(body) < target_bytes:
        body.extend(_theiss_row(index))
        index += 1
    return bytes(body)


def _multipart_body(
    payload: bytes, filename: str, boundary: str
) -> tuple[bytes, bytes]:
    """Return the multipart head and tail that frame ``payload`` as one file part."""
    head = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        "Content-Type: text/csv\r\n\r\n"
    ).encode("ascii")
    tail = f"\r\n--{boundary}--\r\n".encode("ascii")
    return head, tail


def _chunked_body(
    payload: bytes, filename: str, boundary: str, chunk: int = 64 * 1024
) -> AsyncIterator[bytes]:
    """Yield a multipart body as an async generator, so ``httpx`` sends it chunked."""
    head, tail = _multipart_body(payload, filename, boundary)
    return _stream(head, payload, tail, chunk)


async def _stream(
    head: bytes, payload: bytes, tail: bytes, chunk: int
) -> AsyncIterator[bytes]:
    """Yield the framed body in bounded chunks with no ``Content-Length``."""
    yield head
    for start in range(0, len(payload), chunk):
        yield payload[start : start + chunk]
    yield tail


# --- lane state --------------------------------------------------------------


@dataclass
class LaneState:
    """The run's recorded lane facts plus the verified edge client."""

    staging: Path
    bound_bytes: int
    reserve_bytes: int
    mechanism: str
    probe: dict
    edge_url: str
    cert_path: Path
    client: httpx.AsyncClient
    token: str
    username: str


@dataclass
class LegacyRun:
    """One legacy upload and its terminal lifecycle outcome."""

    label: str
    dashboard_id: UUID
    graph_id: UUID
    payload_bytes: int
    response_status: int
    response_text: str
    task_id: UUID | None = None
    final_status: str = ""
    final_message: str = ""


@dataclass
class ManagedRun:
    """One managed batch upload and its terminal lifecycle outcome."""

    label: str
    dashboard_id: UUID
    batch_id: UUID | None
    payload_bytes: int
    response_status: int
    response_text: str
    final_status: str = ""
    member_states: tuple[dict[str, Any], ...] = ()


@dataclass
class AcceptedSet:
    """The four accepted-upload combinations and the rollover arithmetic."""

    legacy_below: LegacyRun
    legacy_above: LegacyRun
    managed_below: ManagedRun
    managed_above: ManagedRun
    spool_threshold: int = SPOOL_THRESHOLD
    below_bytes: int = BELOW_BYTES
    above_bytes: int = ABOVE_BYTES


@dataclass
class OccupancyRead:
    """One ``multipart_spool``/``capacity`` read plus the process-lifetime gates."""

    slots: int
    in_use: int
    refusals: int
    peak_in_use: int
    sweep_count: int
    capacity_refusals: int
    observed_free_bytes: int | None


@dataclass
class SaturationResult:
    """The burst-loop transcript and the run's own ledger."""

    baseline: OccupancyRead
    baseline_drained: bool
    reads: list[OccupancyRead] = field(default_factory=list)
    final: OccupancyRead | None = None
    attempts: int = 0
    requests_per_attempt: int = 0
    module_slot_refusals: int = 0
    module_max_concurrency: int = 0
    slot_problems: list[dict[str, Any]] = field(default_factory=list)
    drain_read: OccupancyRead | None = None
    dashboard_id: UUID | None = None


@dataclass
class RefusalOutcome:
    """One constrained-storage refusal with the seam and byte arithmetic."""

    label: str
    status_code: int
    problem: dict[str, Any]
    retry_after: str | None
    required_bytes: int | None
    available_before_reserve: int | None
    seam: str
    dashboard_id: UUID


@dataclass
class StreamedResult:
    """The streamed-seam refusal, the concurrent winner and the module filler."""

    target: RefusalOutcome | None
    competitor: RefusalOutcome | None
    success_label: str
    refused_label: str
    success_status: int
    refused_status: int
    filler: Path
    attempts: int
    target_bytes: int
    refused_payload_bytes: int
    headroom: int


@dataclass
class ManagedRefusalResult:
    """The managed known-size refusal and its pre-partial seam."""

    outcome: RefusalOutcome
    member_response_status: int
    batch_status: str
    member_states: tuple[str, ...]
    partial_paths: list[str]
    payload_bytes: int
    dashboard_id: UUID


# --- edge client and lifecycle helpers ---------------------------------------


def _auth(state: LaneState) -> dict[str, str]:
    return {"Authorization": f"Bearer {state.token}"}


async def _read_occupancy(state: LaneState) -> OccupancyRead:
    """Read the published parser-slot and capacity record from the edge."""
    response = await state.client.get("/health/detailed", headers=_auth(state))
    assert response.status_code == 200, response.text
    component = response.json()["components"]["stale_processing_reconciler"]
    spool = component["multipart_spool"]
    capacity = component["capacity"]
    return OccupancyRead(
        slots=int(spool["slots"]),
        in_use=int(spool["in_use"]),
        refusals=int(spool["refusals"]),
        peak_in_use=int(spool["peak_in_use"]),
        sweep_count=int(component.get("sweep_count") or 0),
        capacity_refusals=int(capacity.get("refusal_count") or 0),
        observed_free_bytes=capacity.get("observed_free_bytes"),
    )


def _assert_continuous(reads: list[OccupancyRead]) -> None:
    """Fail the run when any process-lifetime counter moved backwards."""
    for previous, current in zip(reads, reads[1:], strict=False):
        for name in ("refusals", "peak_in_use", "sweep_count", "capacity_refusals"):
            before = getattr(previous, name)
            after = getattr(current, name)
            assert after >= before, (
                "an application restart invalidated the whole-run counters: "
                f"{name} went {before} -> {after}"
            )
        assert current.in_use <= current.slots, (
            f"in_use {current.in_use} exceeded slots {current.slots}"
        )


async def _wait_for_in_use(
    state: LaneState, target: int, *, timeout: float = 30.0
) -> OccupancyRead:
    """Poll the record on a bounded loop until ``in_use`` reaches ``target``."""
    deadline = time.monotonic() + timeout
    last = await _read_occupancy(state)
    while time.monotonic() < deadline:
        if last.in_use == target:
            return last
        await asyncio.sleep(0.1)
        last = await _read_occupancy(state)
    pytest.fail(
        f"in_use did not return to {target} within {timeout}s; "
        f"observed in_use={last.in_use} peak_in_use={last.peak_in_use} "
        f"refusals={last.refusals}"
    )


async def _create_plain_dashboard(state: LaneState, label: str) -> tuple[UUID, UUID]:
    """Create an unbound dashboard and its throwaway graph through the API."""
    created = await state.client.post(
        "/api/v1/dashboards/",
        headers=_auth(state),
        json={"name": f"joint-{label}-{uuid.uuid4().hex[:10]}"},
    )
    assert created.status_code == 201, created.text
    dashboard_id = UUID(created.json()["id"])
    graph = await state.client.post(
        f"/api/v1/dashboards/{dashboard_id}/graphs",
        headers=_auth(state),
        json={
            "name": f"joint-graph-{label}",
            "type": "table",
            "dashboard_id": str(dashboard_id),
            "config": {},
            "dimensions": ["category"],
            "metrics": ["sales"],
        },
    )
    assert graph.status_code == 201, graph.text
    return dashboard_id, UUID(graph.json()["id"])


async def _apply_theiss(state: LaneState, label: str) -> UUID:
    """Apply the trusted ``theiss`` package and return the managed dashboard id."""
    applied = await state.client.post(
        "/api/v1/dashboards/packages/theiss/apply",
        headers=_auth(state),
        json={"name": f"joint-managed-{label}-{uuid.uuid4().hex[:10]}"},
    )
    assert applied.status_code == 200, applied.text
    return UUID(applied.json()["dashboard_id"])


async def _upload_legacy(
    state: LaneState, dashboard_id: UUID, payload: bytes, *, chunked: bool = False
) -> httpx.Response:
    """POST one legacy upload through the edge (multipart ``files`` or chunked)."""
    url = f"/api/v1/upload/{dashboard_id}"
    if not chunked:
        return await state.client.post(
            url,
            headers=_auth(state),
            files={"file": ("live.csv", payload, "text/csv")},
        )
    boundary = f"mkobi-{uuid.uuid4().hex}"
    headers = _auth(state)
    headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
    return await state.client.post(
        url,
        headers=headers,
        content=_chunked_body(payload, "live.csv", boundary),
    )


async def _wait_legacy_terminal(state: LaneState, task_id: UUID) -> dict[str, Any]:
    """Poll the legacy status surface until a terminal state, bounded."""
    deadline = time.monotonic() + 180.0
    last: dict[str, Any] = {}
    while time.monotonic() < deadline:
        response = await state.client.get(
            f"/api/v1/upload/status/{task_id}", headers=_auth(state)
        )
        if response.status_code == 200:
            last = response.json()
            if last.get("status") in ("completed", "failed"):
                return last
        await asyncio.sleep(0.5)
    pytest.fail(f"legacy task {task_id} did not reach a terminal state: {last}")


async def _wait_batch_terminal(
    state: LaneState, dashboard_id: UUID, batch_id: UUID
) -> dict[str, Any]:
    """Poll the managed batch status surface until a terminal state, bounded."""
    deadline = time.monotonic() + 240.0
    last: dict[str, Any] = {}
    while time.monotonic() < deadline:
        response = await state.client.get(
            f"/api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}",
            headers=_auth(state),
        )
        if response.status_code == 200:
            last = response.json()
            status = last.get("status")
            if status == "awaiting_confirmation":
                pytest.fail(
                    "a fresh managed dashboard unexpectedly required overlap "
                    f"confirmation: {last}"
                )
            if status in ("completed", "failed", "cancelled", "expired"):
                return last
        await asyncio.sleep(1.0)
    pytest.fail(f"managed batch {batch_id} did not reach a terminal state: {last}")


async def _run_legacy(state: LaneState, label: str, payload: bytes) -> LegacyRun:
    """Create the dashboard/graph, upload, and follow the worker to terminal."""
    dashboard_id, graph_id = await _create_plain_dashboard(state, label)
    response = await _upload_legacy(state, dashboard_id, payload)
    run = LegacyRun(
        label=label,
        dashboard_id=dashboard_id,
        graph_id=graph_id,
        payload_bytes=len(payload),
        response_status=response.status_code,
        response_text=response.text,
    )
    if response.status_code != 201:
        return run
    run.task_id = UUID(response.json()["task_id"])
    terminal = await _wait_legacy_terminal(state, run.task_id)
    run.final_status = str(terminal.get("status"))
    run.final_message = str(terminal.get("message") or "")
    return run


async def _run_managed(state: LaneState, label: str, payload: bytes) -> ManagedRun:
    """Apply the package, create a batch, upload the member, finalize, poll."""
    dashboard_id = await _apply_theiss(state, label)
    created = await state.client.post(
        f"/api/v1/dashboards/{dashboard_id}/ingestion-batches",
        headers=_auth(state),
        json={"members": [{"filename": "member.csv", "extension": "csv"}]},
    )
    assert created.status_code == 201, created.text
    batch = created.json()
    batch_id = UUID(batch["id"])
    member_id = UUID(batch["members"][0]["id"])
    uploaded = await state.client.put(
        f"/api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}"
        f"/members/{member_id}",
        headers=_auth(state),
        files={"file": ("member.csv", payload, "text/csv")},
    )
    run = ManagedRun(
        label=label,
        dashboard_id=dashboard_id,
        batch_id=batch_id,
        payload_bytes=len(payload),
        response_status=uploaded.status_code,
        response_text=uploaded.text,
    )
    if uploaded.status_code != 200:
        return run
    finalized = await state.client.post(
        f"/api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}/finalize",
        headers=_auth(state),
    )
    assert finalized.status_code == 202, finalized.text
    terminal = await _wait_batch_terminal(state, dashboard_id, batch_id)
    run.final_status = str(terminal.get("status"))
    run.member_states = tuple(terminal.get("members") or ())
    return run


# --- fixtures ----------------------------------------------------------------


def _free_lane_probe(staging: Path) -> list[str]:
    """Free the lane's non-preflighting probe scratch so uploads can be admitted.

    The acceptance lane fills the bounded volume to ``ENOSPC`` before this
    module starts (task 370's in-app probe). That is the procedure's own scratch
    under ``.acceptance/``, not app data; the module frees it exactly as task
    370's recovery phase does, and never touches ``users/`` or ``batches/``.
    """
    freed: list[str] = []
    acceptance = staging / ACCEPTANCE_DIR
    for name in ("app-enospc-probe.bin", "module-enospc-probe.bin"):
        path = acceptance / name
        if path.is_file():
            path.unlink()
            freed.append(name)
    return freed


@pytest.fixture(scope="module")
async def state() -> AsyncIterator[LaneState]:
    """Build the verified edge client, log in, and adapt to the stage mode.

    ``live`` is the default host-backed staging: the lane did not run its
    non-preflighting probe, so there is nothing to free and no artificial bound
    to compare. ``constrained`` is the task 370 bounded ``tmpfs``: the probe is
    freed and the filesystem total is asserted against the declared bound.
    """
    staging = Path(os.environ.get(STAGING_PATH_ENV, STAGING_BUCKET))
    probe_path = Path(
        os.environ.get(PROBE_FILE_ENV, "/run/acceptance/staging-probe.json")
    )
    edge_url = os.environ.get(EDGE_URL_ENV, "https://nginx")
    cert_path = Path(os.environ.get(EDGE_CERT_ENV, "/run/acceptance/tls/cert.pem"))
    assert cert_path.is_file(), (
        f"the run certificate is not mounted at {cert_path}; the edge handshake "
        "cannot be verified"
    )
    username = os.environ.get("ADMIN_USERNAME", "")
    password = os.environ.get("ADMIN_PASSWORD", "")
    if not username or not password:
        pytest.fail("the acceptance administrator credentials are not set")

    client = httpx.AsyncClient(
        base_url=edge_url,
        verify=ssl.create_default_context(cafile=str(cert_path)),
        timeout=120.0,
    )
    login = await client.post(
        "/api/v1/auth/login", json={"email": username, "password": password}
    )
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]

    bound = int(os.environ[BOUND_ENV]) if os.environ.get(BOUND_ENV) else 0
    reserve = int(os.environ[RESERVE_ENV]) if os.environ.get(RESERVE_ENV) else 0
    freed = _free_lane_probe(staging) if CONSTRAINED else []
    total, available = _filesystem_bytes(staging)
    logger.info(
        "lane state: mode=%s staging=%s total=%d bound=%d reserve=%d free=%d "
        "freed=%s mechanism=%s edge=%s cert=%s",
        STAGE_MODE,
        staging,
        total,
        bound,
        reserve,
        available,
        freed,
        os.environ.get(MECHANISM_ENV, ""),
        edge_url,
        cert_path,
    )
    probe: dict[str, Any] = {}
    if CONSTRAINED:
        assert total == bound, (
            f"the staging filesystem total {total} must equal the declared bound "
            f"{bound}"
        )
        assert available > reserve + ABOVE_BYTES, (
            "the constrained phases need headroom above the reserve after the "
            f"lane probe is freed: free={available} reserve={reserve}"
        )
        probe = _read_probe(probe_path)
    else:
        # The live configuration runs on the unbounded host-backed staging; its
        # total is the host filesystem, not the lane's artificial bound.
        assert total > 0 and available > reserve, (
            f"the live staging filesystem is unusable: total={total} free={available}"
        )

    lane = LaneState(
        staging=staging,
        bound_bytes=bound if CONSTRAINED else total,
        reserve_bytes=reserve,
        mechanism=os.environ.get(MECHANISM_ENV, ""),
        probe=probe,
        edge_url=edge_url,
        cert_path=cert_path,
        client=client,
        token=token,
        username=username,
    )
    try:
        yield lane
    finally:
        await client.aclose()


@pytest.fixture(scope="module")
async def accepted(state: LaneState) -> AcceptedSet:
    """Run the four accepted uploads through their real terminal lifecycles."""
    legacy_below = await _run_legacy(state, "legacy-below", _legacy_csv(BELOW_BYTES))
    legacy_above = await _run_legacy(state, "legacy-above", _legacy_csv(ABOVE_BYTES))
    managed_below = await _run_managed(state, "managed-below", _theiss_csv(BELOW_BYTES))
    managed_above = await _run_managed(state, "managed-above", _theiss_csv(ABOVE_BYTES))
    logger.info(
        "accepted uploads: legacy_below=%s/%s legacy_above=%s/%s "
        "managed_below=%s/%s managed_above=%s/%s threshold=%d below=%d above=%d",
        legacy_below.response_status,
        legacy_below.final_status,
        legacy_above.response_status,
        legacy_above.final_status,
        managed_below.response_status,
        managed_below.final_status,
        managed_above.response_status,
        managed_above.final_status,
        SPOOL_THRESHOLD,
        BELOW_BYTES,
        ABOVE_BYTES,
    )
    return AcceptedSet(
        legacy_below=legacy_below,
        legacy_above=legacy_above,
        managed_below=managed_below,
        managed_above=managed_above,
    )


@pytest.fixture(scope="module")
async def saturation(state: LaneState, accepted: AcceptedSet) -> SaturationResult:
    """Saturate parser slots with real concurrent uploads, driven by the record."""
    result = SaturationResult(
        baseline=await _read_occupancy(state), baseline_drained=False
    )
    if result.baseline.in_use != 0:
        drained = await _wait_for_in_use(state, 0, timeout=30.0)
        result.baseline_drained = True
        result.baseline = drained
    result.reads.append(result.baseline)
    result.module_max_concurrency = result.baseline.peak_in_use
    slots = result.baseline.slots
    per_attempt = slots + 1
    result.requests_per_attempt = per_attempt
    dashboard_id, _graph_id = await _create_plain_dashboard(state, "burst")
    result.dashboard_id = dashboard_id
    payload = _legacy_csv(BURST_BYTES)

    for attempt in range(1, 9):
        result.attempts = attempt
        tasks = [
            asyncio.create_task(_upload_legacy(state, dashboard_id, payload))
            for _ in range(per_attempt)
        ]
        responses = await asyncio.gather(*tasks, return_exceptions=True)
        for response in responses:
            if isinstance(response, BaseException):
                pytest.fail(f"a concurrent burst upload raised: {response!r}")
            assert response.status_code in (201, 503), response.text
            if response.status_code == 503:
                problem = response.json()
                if "multipart parser slot" in str(problem.get("detail", "")):
                    result.module_slot_refusals += 1
                    result.slot_problems.append(problem)
        result.module_max_concurrency = max(
            result.module_max_concurrency, min(per_attempt, slots)
        )
        current = await _read_occupancy(state)
        result.reads.append(current)
        _assert_continuous(result.reads)
        logger.info(
            "burst attempt=%d requests=%d in_use=%d peak=%d refusals=%d "
            "module_slot_refusals=%d slots=%d",
            attempt,
            per_attempt,
            current.in_use,
            current.peak_in_use,
            current.refusals,
            result.module_slot_refusals,
            current.slots,
        )
        if current.peak_in_use >= current.slots and result.module_slot_refusals >= 1:
            result.final = current
            break
    if result.final is None:
        result.final = result.reads[-1]

    # Let every accepted burst admission drain before the release phase reads.
    result.drain_read = await _wait_for_in_use(
        state, result.baseline.in_use, timeout=60.0
    )
    result.reads.append(result.drain_read)
    _assert_continuous(result.reads)
    return result


def _parse_refusal(response: httpx.Response, label: str, seam: str) -> dict[str, Any]:
    """Extract the required-byte discriminator from one capacity refusal."""
    assert response.status_code == 503, response.text
    assert response.headers.get("content-type", "").startswith(
        "application/problem+json"
    )
    problem = response.json()
    assert problem["code"] == "UPLOAD_STORAGE_UNAVAILABLE", problem
    assert problem["type"].endswith("/upload_storage_unavailable"), problem
    text = str(problem.get("detail", ""))
    assert "byte reserve" in text, text
    required = _REQUIRED_RE.search(text)
    return {
        "label": label,
        "seam": seam,
        "status": response.status_code,
        "problem": problem,
        "retry_after": response.headers.get("retry-after"),
        "required": int(required.group(1)) if required else None,
    }


def _headroom_for(staging: Path, reserve: int) -> int:
    _total, available = _filesystem_bytes(staging)
    return available - reserve


def _set_headroom(staging: Path, reserve: int, filler: Path, target: int) -> int:
    """Adjust ``filler`` so the free-above-reserve headroom lands on ``target``."""
    headroom = _headroom_for(staging, reserve)
    current = filler.stat().st_size if filler.exists() else 0
    desired = current + (headroom - target)
    if desired < 0:
        pytest.fail(
            "the module cannot free enough of its own filler to reach the "
            f"required headroom: headroom={headroom} target={target} "
            f"filler={current}"
        )
    _resize_filler(filler, desired)
    return _headroom_for(staging, reserve)


@pytest.fixture(scope="module")
async def streamed(state: LaneState) -> StreamedResult:
    """Produce the streamed (mid-write) refusal on the bounded volume."""
    baseline = await _read_occupancy(state)
    if baseline.in_use != 0:
        await _wait_for_in_use(state, 0, timeout=30.0)
    target_bytes = 6 * CAPACITY_BLOCK_SIZE
    delta = 2 * CAPACITY_BLOCK_SIZE
    filler = state.staging / ACCEPTANCE_DIR / "streamed-filler.bin"
    target_id, _target_graph = await _create_plain_dashboard(state, "streamed-target")
    competitor_id, _competitor_graph = await _create_plain_dashboard(
        state, "streamed-competitor"
    )
    target_payload = _legacy_csv(target_bytes)
    competitor_payload = _legacy_csv(target_bytes)
    target_outcome: RefusalOutcome | None = None
    competitor_outcome: RefusalOutcome | None = None
    success_status = 0
    refused_status = 0
    refused_payload_bytes = 0
    success_label = ""
    refused_label = ""
    headroom = 0
    attempts = 0

    for attempts in range(1, 5):
        headroom = _set_headroom(
            state.staging,
            state.reserve_bytes,
            filler,
            target_bytes + delta,
        )
        logger.info(
            "streamed attempt=%d payload=%d headroom=%d reserve=%d max_block=%d",
            attempts,
            len(target_payload),
            headroom,
            state.reserve_bytes,
            MAX_BLOCK_BYTES,
        )
        target_task = asyncio.create_task(
            _upload_legacy(state, target_id, target_payload, chunked=True)
        )
        competitor_task = asyncio.create_task(
            _upload_legacy(state, competitor_id, competitor_payload, chunked=True)
        )
        responses = await asyncio.gather(target_task, competitor_task)
        parsed: dict[str, dict[str, Any]] = {}
        successes: list[str] = []
        for label, _dashboard_id, payload, response in (
            ("streamed-target", target_id, target_payload, responses[0]),
            ("streamed-competitor", competitor_id, competitor_payload, responses[1]),
        ):
            if response.status_code == 201:
                successes.append(label)
            elif response.status_code == 503:
                item = _parse_refusal(response, label, "_write_admitted_block")
                # Only a mid-write refusal reserves one capacity block; a
                # preflight refusal reserves the whole declared part.
                if item["required"] is not None and item["required"] < len(payload):
                    parsed[label] = item
                else:
                    logger.info(
                        "streamed retry: %s refused up front (required=%s)",
                        label,
                        item["required"],
                    )
            else:
                pytest.fail(f"unexpected streamed response: {response.text}")
        if len(successes) == 1 and len(parsed) == 1:
            refused_label = next(iter(parsed))
            success_label = successes[0]
            refused_status = 503
            success_status = 201
            refused_payload_bytes = (
                len(target_payload)
                if refused_label == "streamed-target"
                else len(competitor_payload)
            )
            if refused_label == "streamed-target":
                target_outcome = _to_outcome(parsed[refused_label], target_id)
            else:
                competitor_outcome = _to_outcome(parsed[refused_label], competitor_id)
            break
        await _drain_streamed(state, target_id, competitor_id)

    if target_outcome is None and competitor_outcome is None:
        pytest.fail(
            "no mid-write (streamed) capacity refusal occurred within 4 attempts; "
            f"headroom={headroom} payload={len(target_payload)} "
            f"reserve={state.reserve_bytes} max_block={MAX_BLOCK_BYTES}"
        )

    outcome = target_outcome or competitor_outcome
    assert outcome is not None
    accepted_id = target_id if success_label == "streamed-target" else competitor_id
    accepted_state = await _wait_log_terminal(state, accepted_id, timeout=180.0)
    await _wait_for_in_use(state, 0, timeout=60.0)
    logger.info(
        "streamed refusal: label=%s required=%d seam=%s available=%s "
        "accepted_label=%s accepted_log=%s headroom=%d attempts=%d",
        refused_label,
        outcome.required_bytes or 0,
        outcome.seam,
        outcome.available_before_reserve,
        success_label,
        accepted_state,
        headroom,
        attempts,
    )
    return StreamedResult(
        target=target_outcome,
        competitor=competitor_outcome,
        success_label=success_label,
        refused_label=refused_label,
        success_status=success_status,
        refused_status=refused_status,
        filler=filler,
        attempts=attempts,
        target_bytes=target_bytes,
        refused_payload_bytes=refused_payload_bytes,
        headroom=headroom,
    )


def _to_outcome(item: dict[str, Any], dashboard_id: UUID) -> RefusalOutcome:
    """Convert the parsed refusal record into the typed outcome."""
    return RefusalOutcome(
        label=item["label"],
        status_code=int(item["status"]),
        problem=item["problem"],
        retry_after=item["retry_after"],
        required_bytes=item["required"],
        available_before_reserve=_available_from(item["problem"]),
        seam=item["seam"],
        dashboard_id=dashboard_id,
    )


def _available_from(problem: dict[str, Any]) -> int | None:
    """Extract the ``available N bytes`` figure from a capacity refusal detail."""
    match = re.search(r"available (\d+) bytes", str(problem.get("detail", "")))
    return int(match.group(1)) if match else None


async def _wait_log_terminal(
    state: LaneState, dashboard_id: UUID, *, timeout: float = 180.0
) -> str | None:
    """Wait for a dashboard's latest legacy log to reach a terminal state."""
    deadline = time.monotonic() + timeout
    last: str | None = None
    while time.monotonic() < deadline:
        connection = await _db_connect()
        try:
            last = await connection.fetchval(
                "SELECT status FROM processing_logs WHERE dashboard_id = $1 "
                "ORDER BY started_at DESC LIMIT 1",
                dashboard_id,
            )
        finally:
            await connection.close()
        if last in ("completed", "failed"):
            return str(last)
        if last is None:
            # No processing log exists for this dashboard: the upload was
            # refused before acceptance, so there is nothing to settle.
            return None
        await asyncio.sleep(0.5)
    return last


async def _drain_streamed(
    state: LaneState, target_id: UUID, competitor_id: UUID
) -> None:
    """Settle both competing uploads before a retry so headroom is stable."""
    await _wait_for_in_use(state, 0, timeout=60.0)
    for dashboard_id in (target_id, competitor_id):
        status = await _wait_log_terminal(state, dashboard_id, timeout=120.0)
        logs, _members, _aggregates = await _legacy_counts(dashboard_id)
        logger.info(
            "streamed retry drain: dashboard=%s log_status=%s completed_logs=%d",
            dashboard_id,
            status,
            logs,
        )


@pytest.fixture(scope="module")
async def managed_refusal(
    state: LaneState, streamed: StreamedResult
) -> ManagedRefusalResult:
    """Refuse a managed member at its known-size preflight and inspect the state."""
    dashboard_id = await _apply_theiss(state, "managed-refused")
    created = await state.client.post(
        f"/api/v1/dashboards/{dashboard_id}/ingestion-batches",
        headers=_auth(state),
        json={"members": [{"filename": "member.csv", "extension": "csv"}]},
    )
    assert created.status_code == 201, created.text
    batch = created.json()
    batch_id = UUID(batch["id"])
    member_id = UUID(batch["members"][0]["id"])

    payload = _theiss_csv(4 * CAPACITY_BLOCK_SIZE)
    filler = state.staging / ACCEPTANCE_DIR / "managed-refusal-filler.bin"
    # Leave less headroom than the member needs so the preflight refuses it.
    _set_headroom(state.staging, state.reserve_bytes, filler, 1 * CAPACITY_BLOCK_SIZE)
    response = await state.client.put(
        f"/api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}"
        f"/members/{member_id}",
        headers=_auth(state),
        files={"file": ("member.csv", payload, "text/csv")},
    )
    parsed = _parse_refusal(
        response, "managed-known-size", "_preflight_member_capacity"
    )
    outcome = _to_outcome(parsed, dashboard_id)
    assert outcome.required_bytes == len(payload), (
        "the managed preflight must reserve the declared member size, proving "
        f"the known-size seam: required={outcome.required_bytes} "
        f"declared={len(payload)}"
    )

    status_response = await state.client.get(
        f"/api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}",
        headers=_auth(state),
    )
    assert status_response.status_code == 200, status_response.text
    batch_status = str(status_response.json().get("status"))
    states = tuple(await _member_states(dashboard_id))
    partials = sorted(
        path.name for path in (state.staging / "batches").rglob("*.partial")
    )
    # The module's own filler is the only byte it frees.
    filler.unlink(missing_ok=True)
    logger.info(
        "managed known-size refusal: status=%d seam=%s required=%d "
        "batch_status=%s member_states=%s partials=%s",
        outcome.status_code,
        outcome.seam,
        outcome.required_bytes,
        batch_status,
        states,
        partials,
    )
    return ManagedRefusalResult(
        outcome=outcome,
        member_response_status=response.status_code,
        batch_status=batch_status,
        member_states=states,
        partial_paths=partials,
        payload_bytes=len(payload),
        dashboard_id=dashboard_id,
    )


# --- tests -------------------------------------------------------------------


async def test_the_client_reaches_only_the_tls_edge(state: LaneState) -> None:
    """Criterion 1/13: every request goes through the real nginx/TLS ingress."""
    assert state.edge_url.startswith("https://")
    assert state.client.base_url.scheme == "https"
    assert state.client.base_url.host == "nginx"
    assert state.cert_path.is_file()
    source = Path(__file__).read_text(encoding="utf-8")
    forbidden_transport = "ASGI" + "Transport"
    forbidden_direct = "app" + ":" + "8000"
    assert forbidden_transport not in source, (
        "an in-process ASGI transport is forbidden"
    )
    assert forbidden_direct not in source, "a direct service-port bypass is forbidden"
    health = await state.client.get("/health")
    assert health.status_code == 200, health.text
    logger.info(
        "edge verification: url=%s cert=%s health=%d",
        state.edge_url,
        state.cert_path,
        health.status_code,
    )


@LIVE_ONLY
async def test_both_routes_accept_below_and_above_the_rollover(
    state: LaneState, accepted: AcceptedSet
) -> None:
    """Criterion 2: four combinations accepted, sizes derived from the parser."""
    assert accepted.spool_threshold == SPOOL_THRESHOLD
    assert accepted.below_bytes < accepted.spool_threshold <= accepted.above_bytes
    assert accepted.legacy_below.response_status == 201
    assert accepted.legacy_above.response_status == 201
    assert accepted.managed_below.response_status == 200
    assert accepted.managed_above.response_status == 200
    logger.info(
        "rollover: threshold=%d below=%d above=%d | legacy_below=%d "
        "legacy_above=%d managed_below=%d managed_above=%d",
        accepted.spool_threshold,
        accepted.below_bytes,
        accepted.above_bytes,
        accepted.legacy_below.response_status,
        accepted.legacy_above.response_status,
        accepted.managed_below.response_status,
        accepted.managed_above.response_status,
    )


@LIVE_ONLY
async def test_accepted_uploads_reach_terminal_state_and_persist(
    state: LaneState, accepted: AcceptedSet
) -> None:
    """Criterion 3: real worker lifecycle and the expected persisted results."""
    for legacy in (accepted.legacy_below, accepted.legacy_above):
        assert legacy.final_status == "completed", legacy
        logs, members, aggregates = await _legacy_counts(legacy.dashboard_id)
        assert logs == 1, f"legacy {legacy.label} must persist exactly one row: {logs}"
        assert members == 0, f"legacy {legacy.label} must own no batch member"
        assert aggregates >= 1, (
            f"legacy {legacy.label} must persist the uploaded CSV's data"
        )
        data = await state.client.get(
            "/api/v1/data/aggregated",
            headers=_auth(state),
            params={
                "dashboard_id": str(legacy.dashboard_id),
                "graph_id": str(legacy.graph_id),
            },
        )
        assert data.status_code == 200, data.text
        body = data.json()
        assert body["total_rows"] >= 1, body
        rows = body["graphs"][0]["data"]
        assert rows, f"legacy {legacy.label} serves no dashboard rows: {body}"
        categories = {row.get("category") for row in rows}
        assert categories & {"A", "B", "C"}, rows
        assert any(key.startswith("sales_") for row in rows for key in row), rows
        logger.info(
            "legacy %s: status=%s logs=%d members=%d aggregates=%d rows=%d",
            legacy.label,
            legacy.final_status,
            logs,
            members,
            aggregates,
            body["total_rows"],
        )

    for managed in (accepted.managed_below, accepted.managed_above):
        if managed.final_status != "completed":
            policy = await _accepted_policy(managed.dashboard_id)
            member_errors = [
                member.get("error")
                for member in managed.member_states
                if isinstance(member, dict)
            ]
            pytest.fail(
                f"managed {managed.label} did not complete: "
                f"status={managed.final_status} "
                f"bound={state.bound_bytes} reserve={state.reserve_bytes} "
                f"max_intermediate_bytes={policy.get('max_intermediate_bytes')} "
                f"member_errors={member_errors}"
            )
        logs, members, aggregates = await _legacy_counts(managed.dashboard_id)
        assert logs == 0, f"managed {managed.label} must not write a legacy log"
        assert members == 1, f"managed {managed.label} must own one member"
        assert aggregates >= 1, (
            f"managed {managed.label} must persist the uploaded CSV's data"
        )
        states = await _member_states(managed.dashboard_id)
        assert states == ["completed"], states
        logger.info(
            "managed %s: status=%s logs=%d members=%d aggregates=%d member=%s",
            managed.label,
            managed.final_status,
            logs,
            members,
            aggregates,
            states,
        )


@LIVE_ONLY
async def test_parser_slots_saturate_with_real_concurrency(
    state: LaneState, saturation: SaturationResult
) -> None:
    """Criteria 4/5/7: measured peak, real concurrency, anchored counters."""
    baseline = saturation.baseline
    final = saturation.final
    assert final is not None
    assert final.peak_in_use == final.slots, (
        "the whole-run peak must reach exactly the configured slots: "
        f"peak={final.peak_in_use} slots={final.slots} attempts={saturation.attempts}"
    )
    assert final.peak_in_use <= final.slots
    for read in saturation.reads:
        assert read.in_use <= read.slots, read
        assert read.peak_in_use <= read.slots, read
    _assert_continuous(saturation.reads)
    assert saturation.module_slot_refusals >= 1
    assert final.refusals - baseline.refusals == saturation.module_slot_refusals, (
        "the refusal delta must equal the module's own ledger: "
        f"delta={final.refusals - baseline.refusals} "
        f"ledger={saturation.module_slot_refusals}"
    )
    assert final.peak_in_use == max(
        baseline.peak_in_use, saturation.module_max_concurrency
    ), (
        "the peak delta must equal the maximum concurrency the module held: "
        f"peak={final.peak_in_use} baseline={baseline.peak_in_use} "
        f"module_max={saturation.module_max_concurrency}"
    )
    logger.info(
        "saturation: slots=%d baseline_peak=%d final_peak=%d attempts=%d "
        "requests_per_attempt=%d module_refusals=%d delta_refusals=%d "
        "drained=%s",
        final.slots,
        baseline.peak_in_use,
        final.peak_in_use,
        saturation.attempts,
        saturation.requests_per_attempt,
        saturation.module_slot_refusals,
        final.refusals - baseline.refusals,
        saturation.baseline_drained,
    )


@LIVE_ONLY
async def test_excess_admission_is_refused_with_retryable_problem(
    state: LaneState, saturation: SaturationResult
) -> None:
    """Criterion 6: the slot refusal is the retryable problem, by its reason."""
    assert saturation.slot_problems, "no slot refusal was observed"
    problem = saturation.slot_problems[0]
    assert problem["code"] == "UPLOAD_STORAGE_UNAVAILABLE", problem
    assert problem["type"].endswith("/upload_storage_unavailable"), problem
    detail = str(problem.get("detail", ""))
    assert "multipart parser slot" in detail, detail
    assert "byte reserve" not in detail, detail
    # The problem object is the same code as a capacity refusal; the run's
    # capacity refusals (asserted later) carry the different byte-reserve reason.
    logger.info(
        "slot refusal: code=%s type=%s detail=%s",
        problem["code"],
        problem["type"],
        detail,
    )


@LIVE_ONLY
async def test_slots_and_resources_are_released(
    state: LaneState, saturation: SaturationResult
) -> None:
    """Criterion 8: slots drain after success, refusal and a cancelled request."""
    baseline = saturation.baseline.in_use
    assert saturation.drain_read is not None
    assert saturation.drain_read.in_use == baseline, saturation.drain_read
    assert _retained_partials(state.staging) == [], _retained_partials(state.staging)

    # Client-disconnect path: cancel a request mid-body, then prove no leak.
    held_observed = False
    upload_task = asyncio.create_task(
        _hanging_legacy_upload(state, saturation.dashboard_id)
    )
    try:
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            current = await _read_occupancy(state)
            if current.in_use > baseline:
                held_observed = True
                break
            await asyncio.sleep(0.05)
    finally:
        upload_task.cancel()
        with contextlib.suppress(asyncio.CancelledError, httpx.HTTPError):
            await upload_task
    released = await _wait_for_in_use(state, baseline, timeout=30.0)
    assert released.in_use == baseline
    assert _retained_partials(state.staging) == [], _retained_partials(state.staging)
    logger.info(
        "release: baseline=%d drained=%d disconnect_held_observed=%s "
        "disconnect_released=%d partials=%s",
        baseline,
        saturation.drain_read.in_use,
        held_observed,
        released.in_use,
        _retained_partials(state.staging),
    )


async def _hanging_legacy_upload(
    state: LaneState, dashboard_id: UUID
) -> httpx.Response:
    """Start a chunked legacy upload that never finishes; the test cancels it."""
    boundary = f"mkobi-{uuid.uuid4().hex}"
    headers = _auth(state)
    headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
    head, _tail = _multipart_body(_legacy_csv(BURST_BYTES), "hang.csv", boundary)

    async def body() -> AsyncIterator[bytes]:
        yield head
        yield b"A,1.25\n" * 4096
        await asyncio.Event().wait()

    return await state.client.post(
        f"/api/v1/upload/{dashboard_id}", headers=headers, content=body()
    )


@CONSTRAINED_ONLY
async def test_known_size_and_streamed_rejection_are_distinct(
    state: LaneState, streamed: StreamedResult, managed_refusal: ManagedRefusalResult
) -> None:
    """Criterion 9: the two refusals are distinguished by the seam, not faked."""
    outcome = streamed.target or streamed.competitor
    assert outcome is not None
    assert outcome.seam == "_write_admitted_block"
    assert outcome.status_code == 503
    assert outcome.required_bytes is not None
    assert outcome.required_bytes <= MAX_BLOCK_BYTES, (
        "a mid-write refusal reserves one capacity block, not the declared part: "
        f"required={outcome.required_bytes} max_block={MAX_BLOCK_BYTES}"
    )
    assert outcome.required_bytes < streamed.refused_payload_bytes, (
        "the mid-write refusal must reserve less than the declared part, which "
        f"proves the block seam: required={outcome.required_bytes} "
        f"declared={streamed.refused_payload_bytes}"
    )
    assert outcome.available_before_reserve is not None
    assert outcome.available_before_reserve < (
        state.reserve_bytes + CAPACITY_BLOCK_SIZE
    ), outcome.available_before_reserve
    assert outcome.retry_after is not None and int(outcome.retry_after) > 0

    managed = managed_refusal.outcome
    assert managed.seam == "_preflight_member_capacity"
    assert managed.status_code == 503
    assert managed.required_bytes == managed_refusal.payload_bytes, (
        "the managed preflight must reserve the whole declared member, proving "
        f"the known-size seam: required={managed.required_bytes} "
        f"declared={managed_refusal.payload_bytes}"
    )
    assert managed_refusal.member_response_status == 503
    logger.info(
        "seams: streamed=%s required=%d available=%s | known-size=%s "
        "required=%d available=%s | legacy known-size covered live by "
        "tests/test_constrained_volume_acceptance.py",
        outcome.seam,
        outcome.required_bytes,
        outcome.available_before_reserve,
        managed.seam,
        managed.required_bytes,
        managed.available_before_reserve,
    )


@CONSTRAINED_ONLY
async def test_rejection_leaves_no_side_effects(
    state: LaneState, streamed: StreamedResult, managed_refusal: ManagedRefusalResult
) -> None:
    """Criterion 10: no row, member, partial or leaked reserve after a refusal."""
    outcome = streamed.target or streamed.competitor
    assert outcome is not None
    refused_dashboard = outcome.dashboard_id
    logs, members, aggregates = await _legacy_counts(refused_dashboard)
    assert logs == 0, f"a refused upload must leave no completed log: {logs}"
    assert members == 0, f"a refused legacy upload must own no batch member: {members}"
    assert aggregates == 0, f"a refused upload must publish no aggregate: {aggregates}"
    assert _retained_partials(state.staging) == [], _retained_partials(state.staging)
    _total, available = _filesystem_bytes(state.staging)
    assert available >= state.reserve_bytes, (
        f"the reserve must still be held after a refusal: {available}"
    )

    assert managed_refusal.member_states == ("declared",), (
        f"a refused managed member must stay declared: {managed_refusal.member_states}"
    )
    assert managed_refusal.partial_paths == [], managed_refusal.partial_paths
    m_logs, m_members, m_aggregates = await _legacy_counts(managed_refusal.dashboard_id)
    assert m_logs == 0
    assert m_members == 1
    assert m_aggregates == 0, (
        f"a refused managed member must publish nothing: {m_aggregates}"
    )
    current = await _read_occupancy(state)
    assert current.in_use == 0, current
    logger.info(
        "refusal side effects: legacy logs=%d members=%d aggregates=%d "
        "retained=%s available=%d reserve=%d | managed states=%s partials=%s "
        "aggregates=%d in_use=%d",
        logs,
        members,
        aggregates,
        _retained_partials(state.staging),
        available,
        state.reserve_bytes,
        managed_refusal.member_states,
        managed_refusal.partial_paths,
        m_aggregates,
        current.in_use,
    )


@CONSTRAINED_ONLY
async def test_recovery_follows_capacity_return(
    state: LaneState, streamed: StreamedResult
) -> None:
    """Criterion 11: freeing the module's own filler restores the path, no restart."""
    before = await _read_occupancy(state)
    streamed.filler.unlink(missing_ok=True)
    _total, available = _filesystem_bytes(state.staging)
    logger.info(
        "recovery: freed=%s available=%d reserve=%d",
        streamed.filler,
        available,
        state.reserve_bytes,
    )
    assert available >= state.reserve_bytes + streamed.target_bytes, (
        "freeing the module's own filler must return enough capacity: "
        f"available={available} reserve={state.reserve_bytes} "
        f"needed={streamed.target_bytes}"
    )
    recovery = await _run_legacy(state, "recovery", _legacy_csv(streamed.target_bytes))
    assert recovery.response_status == 201, recovery.response_text
    assert recovery.final_status == "completed", recovery
    logs, members, aggregates = await _legacy_counts(recovery.dashboard_id)
    assert logs == 1
    assert members == 0
    assert aggregates >= 1
    after = await _read_occupancy(state)
    _assert_continuous([before, after])
    assert after.in_use == before.in_use
    logger.info(
        "recovery: status=%s final=%s logs=%d aggregates=%d counters_continuous=%s",
        recovery.response_status,
        recovery.final_status,
        logs,
        aggregates,
        (before.refusals, before.peak_in_use, before.sweep_count),
    )


@CONSTRAINED_ONLY
async def test_constrained_mount_is_the_admission_filesystem(
    state: LaneState,
) -> None:
    """Criterion 12: the bound is at the bucket and app/worker share it."""
    assert state.staging.as_posix() == STAGING_BUCKET
    total, _available = _filesystem_bytes(state.staging)
    assert total == state.bound_bytes, (
        f"the filesystem-reported total {total} must equal the declared bound "
        f"{state.bound_bytes}"
    )
    measurement = state.staging / ACCEPTANCE_DIR / "measure.bin"
    _total, free_before = _filesystem_bytes(state.staging)
    _write_filler(measurement, CAPACITY_BLOCK_SIZE)
    _total, free_after_write = _filesystem_bytes(state.staging)
    measurement.unlink(missing_ok=True)
    _total, free_after_release = _filesystem_bytes(state.staging)
    assert free_before - free_after_write >= CAPACITY_BLOCK_SIZE // 2, (
        "a module-owned write must consume space on the measured filesystem: "
        f"before={free_before} after={free_after_write}"
    )
    assert free_after_release >= free_before - CAPACITY_BLOCK_SIZE // 2, (
        "releasing the module's own bytes must return the capacity: "
        f"before={free_before} after={free_after_release}"
    )

    # A refusal is a fresh admission decision with no app write after it, so the
    # published free reading and this process's statvfs reading of the same
    # mount can be compared directly. A fresh dashboard keeps the refusal
    # attributable to this assertion.
    dashboard_id, _graph = await _create_plain_dashboard(state, "filesystem-identity")
    payload = _legacy_csv(4 * CAPACITY_BLOCK_SIZE)
    filler = state.staging / ACCEPTANCE_DIR / "identity-filler.bin"
    _set_headroom(state.staging, state.reserve_bytes, filler, CAPACITY_BLOCK_SIZE)
    response = await _upload_legacy(state, dashboard_id, payload)
    parsed = _parse_refusal(response, "identity", "_preflight_staging_capacity")
    record = await _read_occupancy(state)
    _total, module_free = _filesystem_bytes(state.staging)
    observed = record.observed_free_bytes
    filler.unlink(missing_ok=True)
    assert observed is not None, record
    assert observed < state.reserve_bytes + int(parsed["required"]), (
        "the published reading must be the constrained filesystem's free space: "
        f"observed={observed} reserve={state.reserve_bytes} "
        f"required={parsed['required']}"
    )
    assert abs(observed - module_free) <= 2 * CAPACITY_BLOCK_SIZE, (
        "the published reading and the module's reading must track each other: "
        f"observed={observed} module={module_free}"
    )

    probe = state.probe
    assert probe["app"]["total_bytes"] == state.bound_bytes, probe["app"]
    assert probe["worker"]["total_bytes"] == state.bound_bytes, probe["worker"]
    assert probe["app"]["device"] == probe["worker"]["device"], probe
    assert probe["app"]["device"] != probe["app"]["data_device"], probe["app"]
    assert probe["worker"]["shared_proof"] == "written-by-app", probe["worker"]
    logger.info(
        "constrained mount: path=%s total=%d bound=%d observed_free=%d "
        "module_free=%d app_device=%d worker_device=%d shared=%s",
        state.staging,
        total,
        state.bound_bytes,
        observed,
        module_free,
        probe["app"]["device"],
        probe["worker"]["device"],
        probe["worker"]["shared_proof"],
    )
