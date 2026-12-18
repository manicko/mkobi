"""Constrained-volume acceptance procedure (task 370, managed lifecycle).

The reusable demonstration that the staging area can be a genuinely
size-bounded filesystem shared by ``app`` and ``rq-worker``, and that both
refusals are real:

* the filesystem's own ``ENOSPC`` for a writer that does **not** preflight
  against the reserve. The acceptance lane produces it inside the ``app``
  container (the measured mechanism) and records it in
  ``MKOBI_ACCEPTANCE_ENOSPC_PROBE_FILE``; this process then reproduces the
  refusal with its own direct write at the same shared path;
* the application's ``503 UPLOAD_STORAGE_UNAVAILABLE`` + ``Retry-After``
  refusal of a managed member upload. With a positive reserve this necessarily
  happens **before** the filesystem can return ``ENOSPC``
  (``ingestion_batch_service.py::_preflight_member_capacity``), so it is
  asserted as its own outcome and never as "an upload yields ENOSPC".

``tests/test_staging_capacity.py`` replaces ``shutil.disk_usage`` with a fixed
value, so it proves byte arithmetic only; it cannot stand in for either
refusal (audit F1b). This module is the real refusal: the bounded filesystem is
a size-capped ``tmpfs`` named volume, declared ``external: true`` under a
worktree-derived name, mounted at ``UPLOAD__TEMP_DIR``
(``/app/data/tmp_uploads``) as a nested mount under ``app_data:/app/data`` in
``app``, ``rq-worker`` and this runner.

Run it through the production acceptance lane, which provisions the volume,
verifies both services, probes the refusal inside ``app`` and removes the
volume again:

    .\\Makefile.ps1 test-acceptance tests/test_constrained_volume_acceptance.py

Outside that lane the module skips: the bounded filesystem, the in-app probe
record and the administrator credentials exist only in the acceptance
environment. The procedure is documented in ``docs/11-guides/docker.md``.
"""

from __future__ import annotations

import errno
import json
import logging
import os
import uuid
from dataclasses import dataclass
from pathlib import Path

import asyncpg
import httpx
import pytest

logger = logging.getLogger(__name__)

#: Environment the acceptance lane supplies to this runner. The bound, reserve
#: and mechanism are the run's recorded decision, never a constant invented
#: here; the lane writes them into its generated env file.
STAGING_PATH_ENV = "MKOBI_ACCEPTANCE_STAGING_PATH"
BOUND_ENV = "MKOBI_ACCEPTANCE_STAGING_BOUND_BYTES"
RESERVE_ENV = "MKOBI_ACCEPTANCE_STAGING_RESERVE_BYTES"
MECHANISM_ENV = "MKOBI_ACCEPTANCE_STAGING_MECHANISM"
PROBE_FILE_ENV = "MKOBI_ACCEPTANCE_ENOSPC_PROBE_FILE"
APP_URL_ENV = "MKOBI_ACCEPTANCE_APP_BASE_URL"

#: The bucket ``UPLOAD__TEMP_DIR`` names in the base compose file. ``staging_
#: capacity.available_bytes()`` measures this path, so the bound lives here and
#: never at the data volume root.
STAGING_BUCKET = "/app/data/tmp_uploads"

#: The private directory this module (and the lane's in-app probe) use for its
#: own files. It is outside the app's counted and swept namespaces: the
#: accounting walk counts a root ``*.csv*``, ``batches/**`` and
#: ``users/<uuid>/*.csv*`` only, and the sweep unlinks ``*.csv*`` only.
ACCEPTANCE_DIR = ".acceptance"

#: Root-level accounting files the application owns on the staging volume. They
#: are not upload artefacts and are excluded from the "retained partial"
#: snapshot.
ACCOUNTING_FILES = frozenset({
    ".staging_volume.lock",
    ".staged_bytes",
    ".staged_bytes.tmp",
})

#: One capacity admission block, matching ``_MEMBER_CAPACITY_BLOCK_SIZE``.
BLOCK_SIZE = 1024 * 1024

#: CSV bytes libmagic detects as ``text/csv`` in the container image.
CSV_PAYLOAD = (
    b"category,region,sales,profit\n"
    b"A,North,100.50,25.25\n"
    b"B,South,200.75,50.00\n"
    b"C,East,150.00,37.50\n"
)

_ACCEPTANCE_BOUND = os.environ.get(BOUND_ENV)

pytestmark = pytest.mark.skipif(
    not _ACCEPTANCE_BOUND,
    reason=(
        "the bounded staging volume is provisioned and verified only by the "
        "production acceptance lane (`Makefile.ps1 test-acceptance`)"
    ),
)


@dataclass
class VolumeState:
    """The run's recorded bounded-volume facts plus the session it reuses."""

    staging: Path
    bound_bytes: int
    reserve_bytes: int
    mechanism: str
    probe: dict
    client: httpx.AsyncClient | None = None
    token: str = ""
    dashboard_id: uuid.UUID | None = None


def _filesystem_bytes(path: Path) -> tuple[int, int]:
    """Return ``(total, available)`` in bytes for the filesystem holding ``path``.

    This is the same measurement ``staging_capacity.available_bytes()`` makes
    (``statvfs`` ``f_bavail``), read from this process instead of the app's.
    """
    stats = os.statvfs(path)
    fragment = stats.f_frsize or stats.f_bsize
    return stats.f_blocks * fragment, stats.f_bavail * fragment


def _staging_files(root: Path) -> dict[str, int]:
    """Snapshot the app-owned files under ``root`` (relative path to size).

    The module's own ``.acceptance/`` files and the application's root-level
    accounting files are excluded: they are the harness's and the app's, not an
    upload's retained partial.
    """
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


def _leave_free(path: Path, free_bytes: int) -> int:
    """Truncate ``path`` until at least ``free_bytes`` are available; return it.

    Only the module's own probe file is ever truncated: the bound is freed by
    shrinking a file this procedure created, never by touching the app's data.
    """
    _total, available = _filesystem_bytes(path.parent)
    if available < free_bytes:
        size = path.stat().st_size
        os.truncate(path, max(0, size - (free_bytes - available)))
    _total, available = _filesystem_bytes(path.parent)
    return available


def _write_until_enospc(path: Path, limit: int) -> tuple[int, int]:
    """Write ``BLOCK_SIZE`` blocks directly until the filesystem refuses.

    No preflight, no reserve, no ``staging_capacity`` import: this is the
    writer the filesystem refuses. Returns ``(bytes_written, errno)``.
    """
    block = b"\0" * BLOCK_SIZE
    written = 0
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        while written <= limit:
            written += os.write(descriptor, block)
    except OSError as error:
        return written, int(error.errno or 0)
    finally:
        os.close(descriptor)
    return written, 0


def _read_probe(path: Path) -> dict:
    """Read the lane's in-app verification and refusal record."""
    if not path.is_file():
        pytest.fail(
            f"the acceptance lane did not record its in-app probe at {path}; "
            "run the module through `Makefile.ps1 test-acceptance`"
        )
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def state() -> VolumeState:
    """Parse the lane's recorded facts and the shared bounded filesystem."""
    staging = Path(os.environ.get(STAGING_PATH_ENV, STAGING_BUCKET))
    probe_path = Path(
        os.environ.get(PROBE_FILE_ENV, "/run/acceptance/staging-probe.json")
    )
    return VolumeState(
        staging=staging,
        bound_bytes=int(os.environ[BOUND_ENV]),
        reserve_bytes=int(os.environ[RESERVE_ENV]),
        mechanism=os.environ.get(MECHANISM_ENV, ""),
        probe=_read_probe(probe_path),
    )


async def _ensure_session(state: VolumeState) -> tuple[httpx.AsyncClient, uuid.UUID]:
    """Log in as the acceptance administrator and create one throwaway dashboard.

    Both are made through the application's own API: the bounded volume is the
    subject under test, not the database. The dashboard is created through the
    trusted package apply contract.
    """
    if state.client is not None and state.dashboard_id is not None:
        return state.client, state.dashboard_id

    base_url = os.environ.get(APP_URL_ENV, "http://app:8000")
    username = os.environ.get("ADMIN_USERNAME", "")
    password = os.environ.get("ADMIN_PASSWORD", "")
    if not username or not password:
        pytest.fail("the acceptance administrator credentials are not set")

    client = httpx.AsyncClient(base_url=base_url, timeout=30.0)
    login = await client.post(
        "/api/v1/auth/login", json={"email": username, "password": password}
    )
    assert login.status_code == 200, login.text
    state.token = login.json()["access_token"]

    created = await client.post(
        "/api/v1/dashboards/packages/theiss/apply",
        headers={"Authorization": f"Bearer {state.token}"},
        json={"name": f"constrained-volume-{uuid.uuid4().hex[:12]}"},
    )
    assert created.status_code == 200, created.text

    state.client = client
    state.dashboard_id = uuid.UUID(created.json()["dashboard_id"])
    return client, state.dashboard_id


async def _start_batch(
    state: VolumeState, client: httpx.AsyncClient, dashboard_id: uuid.UUID
) -> tuple[uuid.UUID, uuid.UUID]:
    """Create one managed batch with one member to upload."""
    created = await client.post(
        f"/api/v1/dashboards/{dashboard_id}/ingestion-batches",
        headers={"Authorization": f"Bearer {state.token}"},
        json={"members": [{"filename": "constrained.csv", "extension": "csv"}]},
    )
    assert created.status_code == 201, created.text
    batch = created.json()
    return uuid.UUID(batch["id"]), uuid.UUID(batch["members"][0]["id"])


async def _put_member(
    state: VolumeState,
    client: httpx.AsyncClient,
    dashboard_id: uuid.UUID,
    batch_id: uuid.UUID,
    member_id: uuid.UUID,
) -> httpx.Response:
    """PUT the same CSV through the managed member upload route."""
    return await client.put(
        f"/api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}"
        f"/members/{member_id}",
        headers={"Authorization": f"Bearer {state.token}"},
        files={"file": ("constrained.csv", CSV_PAYLOAD, "text/csv")},
    )


async def _row_counts(dashboard_id: uuid.UUID) -> tuple[int, int]:
    """Count ``(processing_logs, ingestion_batch_members)`` for one dashboard.

    A refused member must leave no accepted aggregate and no retained member
    beyond the declared member the batch already admitted. The counts are read
    from the database the ``app`` service is writing to, so the answer is the
    application's own record and not the module's guess.
    """
    connection = await asyncpg.connect(
        host=os.environ.get("DATABASE__HOST", "db"),
        port=int(os.environ.get("DATABASE__PORT", "5432")),
        user=os.environ.get("DATABASE__USER", "mkobi_app"),
        password=os.environ.get("DATABASE__PASSWORD", ""),
        database="bidb",
    )
    try:
        logs = await connection.fetchval(
            "SELECT count(*) FROM processing_logs WHERE dashboard_id = $1",
            dashboard_id,
        )
        members = await connection.fetchval(
            "SELECT count(*) FROM ingestion_batch_members m "
            "JOIN ingestion_batches b ON m.batch_id = b.id "
            "WHERE b.dashboard_id = $1",
            dashboard_id,
        )
    finally:
        await connection.close()
    return int(logs or 0), int(members or 0)


async def _member_states(dashboard_id: uuid.UUID) -> list[str]:
    """Return every managed member status for a dashboard, ordered."""
    connection = await asyncpg.connect(
        host=os.environ.get("DATABASE__HOST", "db"),
        port=int(os.environ.get("DATABASE__PORT", "5432")),
        user=os.environ.get("DATABASE__USER", "mkobi_app"),
        password=os.environ.get("DATABASE__PASSWORD", ""),
        database="bidb",
    )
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


def test_the_bounded_filesystem_matches_the_declared_bound(
    state: VolumeState,
) -> None:
    """Criterion 1: the bound is the filesystem's reported total (A7).

    The mount is the bucket ``UPLOAD__TEMP_DIR``; the declared reserve is
    positive and strictly below the bound, so scarcity stays the filesystem's
    and no admission is refused on an empty volume (A4).
    """
    assert state.staging.as_posix() == STAGING_BUCKET
    assert state.mechanism in {"tmpfs", "loopback-ext4"}
    assert 0 < state.reserve_bytes < state.bound_bytes, (
        "the run must declare a positive reserve strictly below the bound: "
        f"bound={state.bound_bytes} reserve={state.reserve_bytes}"
    )

    total, available = _filesystem_bytes(state.staging)
    assert total == state.bound_bytes, (
        "the effective capacity is the filesystem-reported total, not the "
        f"declared image/volume size: total={total} bound={state.bound_bytes}"
    )
    assert 0 <= available <= total

    app = state.probe["app"]
    worker = state.probe["worker"]
    logger.info(
        "bounded staging: mechanism=%s path=%s total=%d bound=%d reserve=%d "
        "device=%d data_device=%d app_euid=%d worker_euid=%d",
        state.mechanism,
        state.staging,
        total,
        state.bound_bytes,
        state.reserve_bytes,
        app["device"],
        app["data_device"],
        app["euid"],
        worker["euid"],
    )
    assert app["total_bytes"] == state.bound_bytes
    assert worker["total_bytes"] == state.bound_bytes
    assert app["device"] == worker["device"], (
        "app and rq-worker must see the same bounded filesystem"
    )
    assert app["device"] != app["data_device"], (
        "the bound must be a nested mount at the bucket, not the app_data root"
    )
    assert app["euid"] == 100 and worker["euid"] == 100
    assert worker["shared_proof"] == "written-by-app", (
        "a file written by app on the bounded filesystem must be readable by rq-worker"
    )


def test_the_app_container_write_was_refused_with_enospc(state: VolumeState) -> None:
    """Criterion 2a: the lane's direct write inside ``app`` hit ``ENOSPC``.

    The writer is a plain ``os.write`` at the staging path: it does not
    preflight against the reserve, so the refusal is the filesystem's.
    """
    record = state.probe["enospc"]
    logger.info(
        "app-container direct write (no preflight): errno=%d (%s) written=%d "
        "free_after=%d euid=%d path=%s",
        record["errno"],
        record["errno_name"],
        record["bytes_written"],
        record["free_bytes_after"],
        record["euid"],
        record["path"],
    )
    assert record["errno"] == errno.ENOSPC, record
    assert record["errno_name"] == "ENOSPC", record
    assert 0 < record["bytes_written"] < state.bound_bytes, record
    assert record["free_bytes_after"] < state.reserve_bytes, record
    assert record["euid"] == 100, record


def test_this_process_direct_write_is_refused_with_enospc(state: VolumeState) -> None:
    """Criterion 2a: this process reproduces the same refusal itself.

    After the lane's probe the volume is at its bound. Two admission blocks are
    freed by truncating that probe file (the module's own artefact), and this
    process then writes its own file with no preflight until the filesystem
    refuses it.
    """
    app_probe = state.staging / ACCEPTANCE_DIR / "app-enospc-probe.bin"
    assert app_probe.is_file(), "the lane's in-app probe file is missing"
    _, available = _filesystem_bytes(state.staging)
    assert available < state.reserve_bytes

    freed = _leave_free(app_probe, 2 * BLOCK_SIZE)
    assert freed >= BLOCK_SIZE, (
        f"freeing two blocks from the probe must leave headroom: {freed}"
    )

    module_probe = state.staging / ACCEPTANCE_DIR / "module-enospc-probe.bin"
    written, error = _write_until_enospc(module_probe, state.bound_bytes)
    logger.info(
        "this process direct write (no preflight): written=%d errno=%d (%s) "
        "bound=%d path=%s",
        written,
        error,
        errno.errorcode.get(error, "none"),
        state.bound_bytes,
        module_probe,
    )
    assert error == errno.ENOSPC, (
        "the filesystem must refuse this non-preflighting writer with ENOSPC: "
        f"written={written} errno={error}"
    )
    assert 0 < written <= state.bound_bytes


async def test_a_managed_member_upload_is_refused_with_storage_unavailable(
    state: VolumeState,
) -> None:
    """Criterion 2b: the application refuses before the filesystem can.

    With a positive reserve a managed member upload is answered with ``503
    UPLOAD_STORAGE_UNAVAILABLE`` and ``Retry-After`` by the admission preflight,
    so the refusal is the application's and no ``ENOSPC`` occurs. No accepted
    aggregate or retained partial may remain, and the declared member stays
    undeclared.
    """
    module_probe = state.staging / ACCEPTANCE_DIR / "module-enospc-probe.bin"
    freed = _leave_free(module_probe, BLOCK_SIZE)
    assert BLOCK_SIZE <= freed < state.reserve_bytes, (
        "the volume must be below the reserve but still able to admit a "
        f"reserve refusal (not a filesystem full): free={freed} "
        f"reserve={state.reserve_bytes}"
    )

    client, dashboard_id = await _ensure_session(state)
    batch_id, member_id = await _start_batch(state, client, dashboard_id)
    before_files = _staging_files(state.staging)
    before_counts = await _row_counts(dashboard_id)
    logger.info(
        "before the managed member upload: free=%d reserve=%d staging_files=%d "
        "processing_logs=%d batch_members=%d",
        freed,
        state.reserve_bytes,
        len(before_files),
        before_counts[0],
        before_counts[1],
    )
    assert before_counts == (0, 1)

    response = await _put_member(state, client, dashboard_id, batch_id, member_id)

    logger.info(
        "managed member upload on a volume below the reserve: status=%d "
        "retry_after=%s code=%s free=%d reserve=%d detail=%s",
        response.status_code,
        response.headers.get("retry-after"),
        response.json().get("code") if response.status_code == 503 else "n/a",
        freed,
        state.reserve_bytes,
        response.json().get("detail", "")[:200],
    )
    assert response.status_code == 503, response.text
    assert response.headers.get("content-type", "").startswith(
        "application/problem+json"
    )
    problem = response.json()
    assert problem["code"] == "UPLOAD_STORAGE_UNAVAILABLE"
    assert problem["type"].endswith("/upload_storage_unavailable")
    retry_after = response.headers.get("retry-after")
    assert retry_after is not None and int(retry_after) > 0
    assert "byte reserve" in problem["detail"], problem["detail"]
    assert "out of space" not in problem["detail"], (
        "a managed member upload must be refused by the reserve preflight before "
        f"the filesystem can return ENOSPC: {problem['detail']}"
    )

    assert _staging_files(state.staging) == before_files, (
        "a refused member upload must leave no retained partial"
    )
    assert await _row_counts(dashboard_id) == before_counts, (
        "a refused member upload must leave no accepted aggregate"
    )
    assert await _member_states(dashboard_id) == ["declared"]
    _, free_after = _filesystem_bytes(state.staging)
    assert free_after < state.reserve_bytes


async def test_freeing_space_restores_uploads_without_manual_repair(
    state: VolumeState,
) -> None:
    """Criterion 2: freeing space alone restores the managed member path.

    No configuration change, no restart: deleting the module's own probe files
    returns the volume above the reserve and the same upload is accepted by the
    member preflight. The batch is not finalized on this bounded volume because
    the worker's intermediate reservation cannot fit it by construction.
    """
    acceptance_dir = state.staging / ACCEPTANCE_DIR
    for entry in acceptance_dir.glob("*"):
        entry.unlink()
    total, available = _filesystem_bytes(state.staging)
    assert available > total - BLOCK_SIZE, (
        f"freeing the probe files must return the capacity: total={total} "
        f"free={available}"
    )

    client, dashboard_id = await _ensure_session(state)
    batch_id, member_id = await _start_batch(state, client, dashboard_id)
    response = await _put_member(state, client, dashboard_id, batch_id, member_id)

    logs, members = await _row_counts(dashboard_id)
    logger.info(
        "recovery after freeing space: status=%d free=%d total=%d logs=%d members=%d",
        response.status_code,
        available,
        total,
        logs,
        members,
    )
    assert response.status_code == 200, response.text
    assert logs == 0, "an accepted member must not write a legacy processing log"
    assert members >= 1
    assert "completed" in await _member_states(dashboard_id)
