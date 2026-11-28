#!/usr/bin/env python3
"""Task 176 — minimal, clone-runnable publication benchmark.

Reproduces the production publication write path of a managed import on an
owned, disposable PostgreSQL 18 instance and prints the compact evidence the
durable report cites.

What is measured
----------------
One atomic transaction per run, exactly like ``publish_prepared``: N bounded
8 000-row writes followed by a single COMMIT, under the durability settings
production uses (``fsync=on``, ``synchronous_commit=on`` — asserted, never
relaxed). Each run starts from a fresh database with a freshly built index set,
so no run inherits another run's heap, cache, dead tuples or query history.
``EXPLAIN (ANALYZE)`` is never used: modifying statements are not executed for
measurement, so there is no EXPLAIN side effect to isolate.

Arms (each rep is an independent run in a new database; the payload bytes are
identical for every arm):

  upsert_unnest              the shipped statement (production shape)
  upsert_values_prototype    same rows as one ``VALUES`` list (prototype only)
  copy_staging_prototype     COPY -> temp staging -> INSERT..SELECT ON CONFLICT
  insert_plain_control       no conflict clause (upper bound, not a candidate)
  upsert_conflicts_control   every payload written twice in the transaction

Index decomposition (production statement only, same rows, exact insert and
conflict counts reported per run):

  no_gin / no_audience / only_unique / no_indexes   (baseline: ``upsert_unnest``
  which carries all seven indexes, ``pkey`` included)

Retained-size sensitivity: the same two arms after ``--retained`` rows are
pre-loaded (indexes built after the load, then ANALYZE).

Per run the script records: wall seconds for the transaction, every per-write
sample, rows sent, rows persisted (exact ``count(*)``), conflicts
(``rows sent - rows persisted``), WAL and I/O deltas from ``pg_stat_database``
and ``pg_stat_io``, a bounded ``pg_stat_activity``/``pg_locks``/
``pg_blocking_pids`` sample of the writing backend (mapped by its own PID), and
a full row-by-row equality check of the persisted values against the sent
payload, including JSON-null coverage.

Owned resource contract
-----------------------
* Container name prefix ``mkobi-176-``, label ``mkobi.task=176``; the script
  refuses to start if the chosen name already exists. It never reuses or removes
  a container it did not create in this invocation.
* Only loopback is published, on a Docker-assigned port. CPU/memory are pinned
  (``--cpus 2 --memory 4g --memory-swap 4g``) and recorded.
* Teardown removes that container and its anonymous volumes; ``--keep`` skips
  it. The exact verification commands are printed afterwards.

Run
---
    uv run --with asyncpg python .ai/research/176-managed-import-performance/reproduce.py

    # smaller campaign
    uv run --with asyncpg python .../reproduce.py --reps 1 --writes 4 --retained 0

Raw JSON (all samples) is written to
``.ai/tmp/176-managed-import-performance/`` (git-ignored) and a compact summary
is printed. Docker is required; the image is pulled only when absent.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import random
import statistics
import subprocess
import sys
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

try:
    import asyncpg
except ModuleNotFoundError:  # pragma: no cover - guidance only
    sys.exit("asyncpg is required: uv run --with asyncpg python reproduce.py")

REPO_ROOT = Path(__file__).resolve().parents[3]
OUT_DIR = REPO_ROOT / ".ai" / "tmp" / "176-managed-import-performance"
IMAGE = "postgres:18-bookworm"
PASSWORD = "bench176"
OWNER_LABEL = "mkobi.task=176"
NAME_PREFIX = "mkobi-176-"

WRITE = 8000          # PUBLICATION_ROWS_PER_WRITE (ingestion_batch_worker.py:71)
GRAPHS = 11           # Theiss dashboard graph count
DASHBOARD = uuid.UUID("00000000-0000-4000-8000-000000000176")
GRAPH_IDS = [uuid.UUID(f"00000000-0000-4000-8000-{i:012d}") for i in range(1, GRAPHS + 1)]

# ---------------------------------------------------------------------------
# Schema identity
# ---------------------------------------------------------------------------
# Copied from alembic/versions/000000000000_initial_schema.py:205-228, revision
# 000000000003 and src/mkobi/db/models/aggregated_data.py:49-72. ``verify_schema``
# asserts the resulting pg_indexes definitions and the repository source agree,
# so the benchmark cannot silently drift from the deployed schema.
TABLE_DDL = """
CREATE TABLE dashboards (id UUID PRIMARY KEY);
CREATE TABLE graphs (
    id UUID PRIMARY KEY,
    dashboard_id UUID NOT NULL REFERENCES dashboards(id) ON DELETE CASCADE
);
CREATE TABLE aggregated_data (
    id BIGSERIAL PRIMARY KEY,
    dashboard_id UUID NOT NULL REFERENCES dashboards(id) ON DELETE CASCADE,
    graph_id UUID NOT NULL REFERENCES graphs(id) ON DELETE CASCADE,
    dims JSONB NOT NULL,
    metrics JSONB NOT NULL
);
"""

INDEX_DDL: dict[str, str] = {
    "idx_aggregated_data_dashboard_id": (
        "CREATE INDEX idx_aggregated_data_dashboard_id ON aggregated_data (dashboard_id)"
    ),
    "idx_aggregated_data_graph_id": (
        "CREATE INDEX idx_aggregated_data_graph_id ON aggregated_data (graph_id)"
    ),
    "idx_aggregated_data_dashboard_graph": (
        "CREATE INDEX idx_aggregated_data_dashboard_graph"
        " ON aggregated_data (dashboard_id, graph_id)"
    ),
    "idx_aggregated_data_dims_gin": (
        "CREATE INDEX idx_aggregated_data_dims_gin ON aggregated_data USING GIN (dims)"
    ),
    "idx_aggregated_data_dashboard_graph_audience": (
        "CREATE INDEX idx_aggregated_data_dashboard_graph_audience"
        " ON aggregated_data (dashboard_id, graph_id, ((dims ->> 'audience'::text)))"
    ),
    "uq_aggregated_data_dashboard_graph_dims": (
        "CREATE UNIQUE INDEX uq_aggregated_data_dashboard_graph_dims"
        " ON aggregated_data (dashboard_id, graph_id, ((dims)::text))"
    ),
}
ALL_INDEXES = list(INDEX_DDL)
INDEX_VARIANTS: dict[str, list[str]] = {
    "index_no_gin": [n for n in ALL_INDEXES if n != "idx_aggregated_data_dims_gin"],
    "index_no_audience": [
        n for n in ALL_INDEXES if n != "idx_aggregated_data_dashboard_graph_audience"
    ],
    "index_only_unique": ["uq_aggregated_data_dashboard_graph_dims"],
}

MIGRATION_FILES = (
    "alembic/versions/000000000000_initial_schema.py",
    "alembic/versions/000000000003_add_aggregate_audience_index.py",
    "src/mkobi/db/models/aggregated_data.py",
)

# ---------------------------------------------------------------------------
# Statements
# ---------------------------------------------------------------------------
# Exact shape emitted by StorageManager._write_set_based
# (src/mkobi/data/storage/manager.py:580-615).
UPSERT_UNNEST = """
INSERT INTO aggregated_data (dashboard_id, graph_id, dims, metrics)
SELECT * FROM unnest($1::uuid[], $2::uuid[], $3::jsonb[], $4::jsonb[])
ON CONFLICT (dashboard_id, graph_id, ((dims)::text))
DO UPDATE SET metrics = excluded.metrics
"""
INSERT_UNNEST = """
INSERT INTO aggregated_data (dashboard_id, graph_id, dims, metrics)
SELECT * FROM unnest($1::uuid[], $2::uuid[], $3::jsonb[], $4::jsonb[])
"""
STAGING_DDL = """
CREATE TEMP TABLE u176_stage (
    dashboard_id UUID, graph_id UUID, dims JSONB, metrics JSONB
) ON COMMIT DROP
"""
STAGING_UNLOGGED_DDL = """
CREATE UNLOGGED TABLE IF NOT EXISTS u176_stage_unlogged (
    dashboard_id UUID, graph_id UUID, dims JSONB, metrics JSONB
)
"""
STAGING_MOVE = """
INSERT INTO aggregated_data (dashboard_id, graph_id, dims, metrics)
SELECT dashboard_id, graph_id, dims, metrics FROM u176_stage
ON CONFLICT (dashboard_id, graph_id, ((dims)::text))
DO UPDATE SET metrics = excluded.metrics
"""
STAGING_MOVE_UNLOGGED = STAGING_MOVE.replace("u176_stage", "u176_stage_unlogged")
# Bind-parameter form of the same rows: one JSONB document instead of four
# arrays or inlined literals. Every client value stays a bind parameter.
RECORDSET_UPSERT = """
INSERT INTO aggregated_data (dashboard_id, graph_id, dims, metrics)
SELECT $1::uuid, r.graph_id, r.dims, r.metrics
FROM jsonb_to_recordset($2::jsonb) AS r(graph_id uuid, dims jsonb, metrics jsonb)
ON CONFLICT (dashboard_id, graph_id, ((dims)::text))
DO UPDATE SET metrics = excluded.metrics
"""

MEASURES = ["RtgPerSum", "StandRtgPerSum", "SalesRtgPerSum", "StandSalesRtgPerSum"]


# ---------------------------------------------------------------------------
# Deterministic payload
# ---------------------------------------------------------------------------
def make_dims(write_index: int, row: int) -> dict[str, Any]:
    """Theiss-shaped dims with a unique ``(dashboard, graph, dims)`` key.

    Scalars are already in the form ``_canonicalize_dims`` stores (text scalars,
    real ``null`` for a missing value), so the bytes PostgreSQL indexes are the
    bytes written. ``category`` carries the unique read-back marker.
    """
    day = write_index * WRITE + row
    return {
        "ad_type": f"type{day % 97}",
        "advertiser": f"adv{day % 120000:06d}",
        "audience": None if day % 10 == 0 else f"aud{day % 40}",
        "brand": f"brand{day % 400:04d}",
        "category": f"cat{day:07d}",
        "channel": f"channel{day % 120:04d}",
        "date": f"2024-{(day % 12) + 1:02d}-{(day % 28) + 1:02d}",
        "distribution": f"dist{day % 5}",
        "duration_seconds": str(15 * (1 + day % 4)),
        "iso_week": str((day % 52) + 1),
        "placements": str(day % 7),
        "position": f"pos{day % 4}",
        "prime_status": "Prime" if day % 2 else "Unknown",
        "source_channel": f"src{day % 300:04d}",
        "week_start": f"2024-{(day % 12) + 1:02d}-01",
        "year": str(2024 + day % 2),
    }


def make_metrics(rng: random.Random) -> dict[str, Any]:
    values: dict[str, Any] = {name: round(rng.random() * 1000, 6) for name in MEASURES}
    values["__mkobi_coverage"] = {
        "eligible_facts": rng.randint(1, 5),
        "measures": {name: {"observed": rng.randint(1, 5)} for name in MEASURES},
        "pairs": {},
    }
    return values


def build_payload(write_index: int) -> list[tuple[uuid.UUID, dict, dict]]:
    """The 8 000 rows of one write — identical for every arm and every rep."""
    rows = []
    for row in range(WRITE):
        graph = GRAPH_IDS[(write_index * WRITE + row) % len(GRAPH_IDS)]
        rows.append(
            (
                graph,
                make_dims(write_index, row),
                make_metrics(random.Random(176_000 + write_index * WRITE + row)),
            )
        )
    return rows


def arrays(rows: list[tuple[uuid.UUID, dict, dict]]) -> tuple[list, list, list, list]:
    return (
        [DASHBOARD] * len(rows),
        [graph for graph, _, _ in rows],
        [json.dumps(dims, sort_keys=True) for _, dims, _ in rows],
        [json.dumps(metrics, sort_keys=True) for _, _, metrics in rows],
    )


def values_sql(rows: list[tuple[uuid.UUID, dict, dict]]) -> str:
    tuples = []
    for graph, dims, metrics in rows:
        d = json.dumps(dims, sort_keys=True).replace("'", "''")
        m = json.dumps(metrics, sort_keys=True).replace("'", "''")
        tuples.append(f"('{DASHBOARD}'::uuid, '{graph}'::uuid, '{d}'::jsonb, '{m}'::jsonb)")
    return (
        "INSERT INTO aggregated_data (dashboard_id, graph_id, dims, metrics) VALUES "
        + ", ".join(tuples)
        + " ON CONFLICT (dashboard_id, graph_id, ((dims)::text))"
        " DO UPDATE SET metrics = excluded.metrics"
    )


def canonical(item: tuple[uuid.UUID, dict, dict]) -> tuple[str, str, str]:
    graph, dims, metrics = item
    return (
        str(graph),
        json.dumps(dims, sort_keys=True),
        json.dumps(metrics, sort_keys=True),
    )


def payload_digest(rows: list[tuple[uuid.UUID, dict, dict]]) -> str:
    digest = hashlib.sha256()
    for item in sorted(canonical(r) for r in rows):
        for part in item:
            digest.update(part.encode())
    return digest.hexdigest()


# ---------------------------------------------------------------------------
# Docker ownership
# ---------------------------------------------------------------------------
def docker(*args: str, check: bool = True) -> str:
    result = subprocess.run(["docker", *args], capture_output=True, text=True)
    if check and result.returncode != 0:
        raise RuntimeError(f"docker {' '.join(args)} failed: {result.stderr.strip()}")
    return result.stdout.strip()


def container_exists(name: str) -> bool:
    return bool(docker("ps", "-a", "--filter", f"name=^{name}$", "--format", "{{.Names}}"))


def start_container(name: str) -> int:
    if not name.startswith(NAME_PREFIX):
        raise SystemExit(f"refusing a container name outside {NAME_PREFIX}*: {name}")
    if container_exists(name):
        raise SystemExit(
            f"container {name} already exists; it is not mine to reuse or remove. "
            "Choose another --name, or inspect and remove it yourself."
        )
    docker(
        "run", "-d", "--name", name,
        "--label", OWNER_LABEL, "--label", "mkobi.owner=research-176",
        "--cpus", "2", "--memory", "4g", "--memory-swap", "4g",
        "-p", "127.0.0.1::5432",
        "-e", f"POSTGRES_PASSWORD={PASSWORD}",
        "-e", "POSTGRES_DB=postgres",
        IMAGE,
        # Same effective settings as the B07 dev database (report §1).
        "-c", "shared_buffers=128MB",
        "-c", "work_mem=4MB",
        "-c", "max_wal_size=1GB",
        "-c", "fsync=on",
        "-c", "synchronous_commit=on",
        "-c", "wal_level=replica",
    )
    mapping = docker("port", name, "5432/tcp")
    port = int(mapping.rsplit(":", 1)[1])
    for _ in range(180):
        ready = docker(
            "exec", name, "pg_isready", "-U", "postgres", check=False
        )
        if "accepting connections" in ready:
            time.sleep(2.0)  # let initdb finish its own checkpoint
            return port
        time.sleep(0.5)
    raise SystemExit("container did not become ready within 90 s")


def stop_container(name: str) -> None:
    docker("rm", "-f", "-v", name)


# ---------------------------------------------------------------------------
# Sampling helpers
# ---------------------------------------------------------------------------
class WaitSampler:
    """Bounded read-only sampling of the writing backend, mapped by its own PID."""

    def __init__(self, dsn: str, writer_pid: int, interval: float = 0.2) -> None:
        self.dsn = dsn
        self.writer_pid = writer_pid
        self.interval = interval
        self.samples: list[dict[str, Any]] = []
        self._stop = asyncio.Event()

    async def run(self) -> None:
        conn = await asyncpg.connect(self.dsn)
        try:
            while not self._stop.is_set():
                activity = await conn.fetchrow(
                    "SELECT state, wait_event_type, wait_event"
                    " FROM pg_stat_activity WHERE pid = $1",
                    self.writer_pid,
                )
                sample = {
                    "state": activity["state"] if activity else None,
                    "wait_event_type": activity["wait_event_type"] if activity else None,
                    "wait_event": activity["wait_event"] if activity else None,
                    "ungranted_locks": await conn.fetchval(
                        "SELECT count(*) FROM pg_locks WHERE pid = $1 AND NOT granted",
                        self.writer_pid,
                    ),
                    "cluster_ungranted_locks": await conn.fetchval(
                        "SELECT count(*) FROM pg_locks WHERE NOT granted"
                    ),
                    "blocking_pids": list(
                        await conn.fetchval("SELECT pg_blocking_pids($1)", self.writer_pid) or []
                    ),
                }
                self.samples.append(sample)
                try:
                    await asyncio.wait_for(self._stop.wait(), self.interval)
                except TimeoutError:
                    pass
        finally:
            await conn.close()

    def stop(self) -> None:
        self._stop.set()

    def summary(self) -> dict[str, Any]:
        waits: dict[str, int] = {}
        for sample in self.samples:
            key = (
                f"{sample['wait_event_type'] or 'none'}:"
                f"{sample['wait_event'] or sample['state']}"
            )
            waits[key] = waits.get(key, 0) + 1
        return {
            "samples": len(self.samples),
            "waits": dict(sorted(waits.items(), key=lambda kv: -kv[1])),
            "max_ungranted_locks": max(
                (s["ungranted_locks"] or 0 for s in self.samples), default=0
            ),
            "max_cluster_ungranted_locks": max(
                (s["cluster_ungranted_locks"] or 0 for s in self.samples), default=0
            ),
            "blocking_pids_seen": sorted(
                {pid for s in self.samples for pid in s["blocking_pids"]}
            ),
        }


IO_COLUMNS = (
    "reads", "read_bytes", "read_time", "writes", "write_bytes", "write_time",
    "writebacks", "writeback_time", "extends", "extend_time", "hits",
    "evictions", "reuses", "fsyncs", "fsync_time",
)


async def io_snapshot(conn: asyncpg.Connection) -> list[dict[str, Any]]:
    """Backend-type I/O counters; the column set is read, not assumed."""
    try:
        rows = await conn.fetch("SELECT * FROM pg_stat_io")
    except asyncpg.PostgresError as exc:  # pragma: no cover - version guard
        return [{"unavailable": str(exc).splitlines()[0]}]
    return [dict(row) for row in rows]


def io_delta(before: list[dict], after: list[dict]) -> list[dict[str, Any]]:
    if before and "unavailable" in before[0]:
        return before
    numeric = [
        column
        for column in (after[0] if after else {})
        if column not in ("backend_type", "object", "context", "stats_reset")
    ]
    keyed = {(r["backend_type"], r["object"], r["context"]): r for r in before}
    result = []
    for row in after:
        key = (row["backend_type"], row["object"], row["context"])
        old = keyed.get(key)
        if old is None:
            continue
        delta: dict[str, Any] = {
            "backend_type": key[0], "object": key[1], "context": key[2]
        }
        for column in numeric:
            value = (row.get(column) or 0) - (old.get(column) or 0)
            if value:
                number = float(value)
                delta[column] = int(number) if number.is_integer() else number
        if len(delta) > 3:
            result.append(delta)
    return sorted(
        result,
        key=lambda r: -(r.get("write_bytes", 0) + r.get("write_time", 0)),
    )[:8]


async def db_counters(conn: asyncpg.Connection, dbname: str) -> dict[str, Any]:
    row = await conn.fetchrow(
        "SELECT blks_read, blks_hit, temp_bytes, tup_inserted, tup_updated,"
        " xact_commit FROM pg_stat_database WHERE datname = $1",
        dbname,
    )
    return dict(row) if row else {}


async def wal_snapshot(conn: asyncpg.Connection) -> dict[str, Any]:
    """Cluster-level WAL counters.

    ``pg_stat_database`` has no WAL bytes column (PostgreSQL 18); WAL volume is
    only exposed cluster-wide, which is attributable here because the owned
    container runs nothing else.
    """
    row = await conn.fetchrow("SELECT * FROM pg_stat_wal")
    return dict(row) if row else {}


def counter_delta(before: dict, after: dict) -> dict[str, Any]:
    delta: dict[str, Any] = {}
    for key, old in before.items():
        if not isinstance(old, (int, float)) or isinstance(old, bool):
            continue
        new = after.get(key) or 0
        value = float(new) - float(old)
        delta[key] = int(value) if value.is_integer() else value
    return delta


async def wal_lsn(conn: asyncpg.Connection) -> str:
    return await conn.fetchval("SELECT pg_current_wal_lsn()::text")


async def wal_since(conn: asyncpg.Connection, start: str, end: str) -> int:
    value = await conn.fetchval(
        "SELECT pg_wal_lsn_diff($1::text::pg_lsn, $2::text::pg_lsn)", end, start
    )
    return int(value)


# ---------------------------------------------------------------------------
# One run
# ---------------------------------------------------------------------------
async def prepare_database(admin: asyncpg.Connection, dbname: str, db_dsn: str,
                           retained: int, indexes: list[str],
                           include_staging: bool = False) -> None:
    await admin.execute(f'DROP DATABASE IF EXISTS "{dbname}" WITH (FORCE)')  # noqa: S608
    await admin.execute(f'CREATE DATABASE "{dbname}" TEMPLATE template0')  # noqa: S608
    conn = await asyncpg.connect(db_dsn)
    try:
        await conn.execute(TABLE_DDL)
        await conn.execute("INSERT INTO dashboards VALUES ($1)", DASHBOARD)
        await conn.executemany(
            "INSERT INTO graphs VALUES ($1, $2)", [(g, DASHBOARD) for g in GRAPH_IDS]
        )
        if retained:
            await seed(conn, retained)
        for name in indexes:
            await conn.execute(INDEX_DDL[name])
        if include_staging:
            await conn.execute(STAGING_UNLOGGED_DDL)
        await conn.execute("ANALYZE aggregated_data")
        await conn.execute("CHECKPOINT")
    finally:
        await conn.close()


async def seed(conn: asyncpg.Connection, rows: int) -> None:
    """Pre-load ``rows`` retained rows with disjoint keys, before index build."""
    batch: list[tuple] = []
    for n in range(rows):
        graph = GRAPH_IDS[n % len(GRAPH_IDS)]
        dims = make_dims(10_000 + n // len(GRAPH_IDS), n % len(GRAPH_IDS))
        dims["category"] = f"seed{n:07d}"
        metrics = make_metrics(random.Random(500_000 + n))
        batch.append(
            (DASHBOARD, graph, json.dumps(dims, sort_keys=True),
             json.dumps(metrics, sort_keys=True))
        )
        if len(batch) == 4000:
            await conn.copy_records_to_table(
                "aggregated_data", records=batch,
                columns=["dashboard_id", "graph_id", "dims", "metrics"],
            )
            batch = []
    if batch:
        await conn.copy_records_to_table(
            "aggregated_data", records=batch,
            columns=["dashboard_id", "graph_id", "dims", "metrics"],
        )


async def verify_rows(conn: asyncpg.Connection, expected: list[tuple[uuid.UUID, dict, dict]],
                      retained: int) -> dict[str, Any]:
    """Exact equality of every persisted row against the sent payload."""
    table_rows = await conn.fetchval("SELECT count(*) FROM aggregated_data")
    rows = await conn.fetch(
        "SELECT graph_id, dims, metrics FROM aggregated_data"
        " WHERE dashboard_id = $1 AND dims->>'category' LIKE 'cat%'",
        DASHBOARD,
    )
    seen = sorted(
        canonical((row["graph_id"], json.loads(row["dims"]), json.loads(row["metrics"])))
        for row in rows
    )
    want = sorted(canonical(item) for item in expected)
    digest = hashlib.sha256()
    for item in seen:
        for part in item:
            digest.update(part.encode())
    mismatched = 0 if seen == want else max(len(seen), len(want)) - sum(
        1 for a, b in zip(seen, want, strict=False) if a == b
    )
    return {
        "table_rows": table_rows,
        "expected_table_rows": retained + len({canonical(i) for i in expected}),
        "payload_rows_read": len(seen),
        "mismatched_rows": mismatched,
        "null_audience_rows": await conn.fetchval(
            "SELECT count(*) FROM aggregated_data WHERE dims->>'audience' IS NULL"
        ),
        "payload_sha256": digest.hexdigest(),
        "payload_sha256_expected": payload_digest(expected),
    }


async def run_arm(
    port: int, arm: str, mode: str, rep: int, writes: int,
    retained: int, indexes: list[str],
) -> dict[str, Any]:
    base = f"postgresql://postgres:{PASSWORD}@127.0.0.1:{port}"
    dbname = f"bench_{arm}_{rep}"
    verify_retained = 0 if mode == "upsert_dead" else retained
    db_dsn = f"{base}/{dbname}"
    admin = await asyncpg.connect(base + "/postgres")
    key = f"{arm}:{rep}"
    try:
        await prepare_database(admin, dbname, db_dsn, retained, indexes,
                               include_staging=mode.startswith("copy"))
        conn = await asyncpg.connect(db_dsn)
        try:
            if mode == "upsert_dead":
                # Reproduce the state a rolled-back publication leaves behind:
                # the rows are gone (n_live_tup = 0) but the heap pages and
                # every index entry are dead until vacuum. The delete is
                # outside the timed transaction and bounded by ``retained``.
                await conn.execute("DELETE FROM aggregated_data")
                await conn.execute("CHECKPOINT")
            writer_pid = await conn.fetchval("SELECT pg_backend_pid()")
            before = await db_counters(admin, dbname)
            wal_before = await wal_snapshot(admin)
            lsn_start = await wal_lsn(admin)
            io_before = await io_snapshot(admin)
            sampler = WaitSampler(base + "/postgres", writer_pid)
            watch = asyncio.create_task(sampler.run())
            await asyncio.sleep(0.1)

            payloads = [build_payload(i) for i in range(writes)]
            samples: list[float] = []
            repeat_samples: list[float] = []
            stamp = datetime.now(UTC).isoformat()
            cpu_started = time.process_time()
            started = time.perf_counter()
            tx = conn.transaction()
            await tx.start()
            try:
                if mode == "copy":
                    await conn.execute(STAGING_DDL)
                elif mode == "copy_unlogged":
                    await conn.execute("TRUNCATE u176_stage_unlogged")
                for rows in payloads:
                    t0 = time.perf_counter()
                    if mode.startswith("copy"):
                        target = (
                            "u176_stage" if mode == "copy" else "u176_stage_unlogged"
                        )
                        records = [
                            (DASHBOARD, g, json.dumps(d, sort_keys=True),
                             json.dumps(m, sort_keys=True))
                            for g, d, m in rows
                        ]
                        await conn.copy_records_to_table(
                            target, records=records,
                            columns=["dashboard_id", "graph_id", "dims", "metrics"],
                        )
                        await conn.execute(
                            STAGING_MOVE if mode == "copy" else STAGING_MOVE_UNLOGGED
                        )
                        # Without this the staging table keeps every earlier
                        # write's rows and each move would re-upsert the whole
                        # accumulated set -- an artificial 36x amplification for
                        # 8 writes.
                        await conn.execute(f"TRUNCATE {target}")
                    elif mode == "values":
                        await conn.execute(values_sql(rows))
                    elif mode == "recordset":
                        document = json.dumps(
                            [
                                {
                                    "graph_id": str(g),
                                    "dims": d,
                                    "metrics": m,
                                }
                                for g, d, m in rows
                            ],
                            sort_keys=True,
                        )
                        await conn.execute(RECORDSET_UPSERT, DASHBOARD, document)
                    elif mode == "insert":
                        await conn.execute(INSERT_UNNEST, *arrays(rows))
                    else:
                        await conn.execute(UPSERT_UNNEST, *arrays(rows))
                    samples.append(time.perf_counter() - t0)
                    if mode == "conflicts":
                        t0 = time.perf_counter()
                        await conn.execute(UPSERT_UNNEST, *arrays(rows))
                        repeat_samples.append(time.perf_counter() - t0)
                try:
                    await conn.execute("SELECT pg_stat_force_next_flush()")
                except asyncpg.PostgresError:  # pragma: no cover - pre-16 server
                    pass
                commit_started = time.perf_counter()
                await tx.commit()
                commit_seconds = time.perf_counter() - commit_started
                total_seconds = time.perf_counter() - started
                cpu_seconds = time.process_time() - cpu_started
            except BaseException:
                await tx.rollback()
                raise
            sampler.stop()
            await asyncio.gather(watch, return_exceptions=True)
            after = await db_counters(admin, dbname)
            wal_after = await wal_snapshot(admin)
            lsn_end = await wal_lsn(admin)
            wal_bytes_lsn = await wal_since(admin, lsn_start, lsn_end)
            io_after = await io_snapshot(admin)
            expected = [row for rows in payloads for row in rows]
            verified = await verify_rows(conn, expected, verify_retained)
        finally:
            await conn.close()
    finally:
        await admin.execute(f'DROP DATABASE IF EXISTS "{dbname}" WITH (FORCE)')  # noqa: S608
        await admin.close()

    sent = len(payloads) * WRITE + len(repeat_samples) * WRITE
    inserted = verified["table_rows"] - verify_retained
    wal_delta = counter_delta(wal_before, wal_after)
    db_delta = counter_delta(before, after)
    return {
        "arm": arm,
        "mode": mode,
        "rep": rep,
        "key": key,
        "started_utc": stamp,
        "retained_rows": retained,
        "rows_deleted_before_run": retained if mode == "upsert_dead" else 0,
        "indexes": indexes,
        "writes": len(payloads),
        "rows_sent": sent,
        "rows_persisted_by_payload": inserted,
        "conflict_writes": sent - inserted,
        "total_seconds": round(total_seconds, 3),
        "commit_seconds": round(commit_seconds, 3),
        "write_seconds": [round(s, 4) for s in samples],
        "repeat_seconds": [round(s, 4) for s in repeat_samples],
        "write_median_ms": round(statistics.median(samples) * 1000, 1),
        "write_min_ms": round(min(samples) * 1000, 1),
        "write_max_ms": round(max(samples) * 1000, 1),
        "rows_per_second": round(len(payloads) * WRITE / total_seconds, 1),
        "cpu_seconds_client": round(cpu_seconds, 3),
        "wal_bytes": wal_bytes_lsn,
        "wal_bytes_per_row": round(wal_bytes_lsn / (len(payloads) * WRITE), 1),
        "wal": wal_delta,
        "lsn_start": lsn_start,
        "lsn_end": lsn_end,
        "db_counters": db_delta,
        "io_delta": io_delta(io_before, io_after),
        "waits": sampler.summary(),
        "verify": verified,
    }


# ---------------------------------------------------------------------------
# Schema / environment identity
# ---------------------------------------------------------------------------
async def verify_schema(port: int) -> dict[str, Any]:
    base = f"postgresql://postgres:{PASSWORD}@127.0.0.1:{port}"
    admin = await asyncpg.connect(base + "/postgres")
    dbname = "bench_schema"
    try:
        await admin.execute(f'DROP DATABASE IF EXISTS "{dbname}" WITH (FORCE)')  # noqa: S608
        await admin.execute(f'CREATE DATABASE "{dbname}" TEMPLATE template0')  # noqa: S608
        conn = await asyncpg.connect(f"{base}/{dbname}")
        try:
            await conn.execute(TABLE_DDL)
            for ddl in INDEX_DDL.values():
                await conn.execute(ddl)
            definitions = [
                dict(row)
                for row in await conn.fetch(
                    "SELECT indexname, indexdef FROM pg_indexes"
                    " WHERE tablename = 'aggregated_data' ORDER BY indexname"
                )
            ]
            columns = [
                dict(row)
                for row in await conn.fetch(
                    "SELECT column_name, data_type, is_nullable FROM"
                    " information_schema.columns"
                    " WHERE table_name = 'aggregated_data' ORDER BY ordinal_position"
                )
            ]
        finally:
            await conn.close()
    finally:
        await admin.execute(f'DROP DATABASE IF EXISTS "{dbname}" WITH (FORCE)')  # noqa: S608
        await admin.close()

    names = [row["indexname"] for row in definitions]
    missing = [n for n in ("aggregated_data_pkey", *ALL_INDEXES) if n not in names]
    repo_text = ""
    repo_missing: list[str] = []
    for relative in MIGRATION_FILES:
        path = REPO_ROOT / relative
        if path.exists():
            repo_text += path.read_text(encoding="utf-8")
        else:
            repo_missing.append(relative)
    not_in_repo = [n for n in ALL_INDEXES if n not in repo_text]
    digest = hashlib.sha256(
        "\n".join(sorted(row["indexdef"] for row in definitions)).encode()
    ).hexdigest()
    return {
        "indexes": definitions,
        "columns": columns,
        "missing_expected_indexes": missing,
        "index_names_absent_from_repository_source": not_in_repo,
        "repository_files_missing": repo_missing,
        "indexdef_sha256": digest,
    }


async def environment(port: int, name: str) -> dict[str, Any]:
    base = f"postgresql://postgres:{PASSWORD}@127.0.0.1:{port}"
    conn = await asyncpg.connect(base + "/postgres")
    try:
        settings = {
            row["name"]: row["setting"]
            for row in await conn.fetch(
                "SELECT name, setting FROM pg_settings WHERE name = ANY($1::text[])",
                [
                    "server_version", "shared_buffers", "work_mem", "max_wal_size",
                    "fsync", "synchronous_commit", "wal_level", "autovacuum",
                    "checkpoint_timeout", "max_parallel_workers", "max_connections",
                ],
            )
        }
        database = await conn.fetchval("SELECT current_setting('server_version')")
    finally:
        await conn.close()
    inspect = docker(
        "inspect", "-f",
        "{{.HostConfig.NanoCpus}}|{{.HostConfig.Memory}}|{{.HostConfig.MemorySwap}}",
        name,
    )
    nano_cpus, memory, swap = inspect.split("|")
    image = docker("image", "inspect", "-f", "{{.Id}}", IMAGE)
    return {
        "container": name,
        "image": IMAGE,
        "image_id": image,
        "cpus": int(nano_cpus or 0) / 1e9,
        "memory_bytes": int(memory or 0),
        "memory_swap_bytes": int(swap or 0),
        "server_version": database,
        "settings": settings,
        "durability_ok": settings.get("fsync") == "on"
        and settings.get("synchronous_commit") == "on",
        "host_platform": sys.platform,
    }


async def explain_shapes(port: int) -> dict[str, Any]:
    """Plan shape and conflict arbiter index, without executing the statement.

    ``EXPLAIN`` (not ``ANALYZE``) executes nothing, so it cannot perturb the
    workload history the way ``EXPLAIN ANALYZE`` does on modifying statements.
    """
    base = f"postgresql://postgres:{PASSWORD}@127.0.0.1:{port}"
    admin = await asyncpg.connect(base + "/postgres")
    dbname = "bench_explain_shape"
    try:
        await admin.execute(f'DROP DATABASE IF EXISTS "{dbname}" WITH (FORCE)')  # noqa: S608
        await admin.execute(f'CREATE DATABASE "{dbname}" TEMPLATE template0')  # noqa: S608
        conn = await asyncpg.connect(f"{base}/{dbname}")
        try:
            await conn.execute(TABLE_DDL)
            await conn.execute("INSERT INTO dashboards VALUES ($1)", DASHBOARD)
            await conn.executemany(
                "INSERT INTO graphs VALUES ($1, $2)", [(g, DASHBOARD) for g in GRAPH_IDS]
            )
            for ddl in INDEX_DDL.values():
                await conn.execute(ddl)
            rows = build_payload(0)
            dash, graphs, dims, metrics = arrays(rows)
            plans: dict[str, Any] = {}
            for label, sql, params in (
                ("upsert_unnest", UPSERT_UNNEST, (dash, graphs, dims, metrics)),
                ("insert_plain", INSERT_UNNEST, (dash, graphs, dims, metrics)),
            ):
                plan_rows = await conn.fetch(
                    "EXPLAIN (VERBOSE, FORMAT JSON) " + sql, *params
                )
                plan = (
                    json.loads(plan_rows[0][0])
                    if isinstance(plan_rows[0][0], str)
                    else plan_rows[0][0]
                )[0]["Plan"]
                plans[label] = {
                    "node": plan.get("Node Type"),
                    "conflict_arbiter_indexes": plan.get("Conflict Arbiter Indexes"),
                    "children": [
                        child.get("Node Type") for child in plan.get("Plans", [])
                    ],
                }
            seq = await conn.fetch(
                "EXPLAIN (VERBOSE, FORMAT JSON) " + values_sql(rows)
            )
            plan = (
                json.loads(seq[0][0]) if isinstance(seq[0][0], str) else seq[0][0]
            )[0]["Plan"]
            plans["upsert_values"] = {
                "node": plan.get("Node Type"),
                "conflict_arbiter_indexes": plan.get("Conflict Arbiter Indexes"),
                "children": [child.get("Node Type") for child in plan.get("Plans", [])],
            }
        finally:
            await conn.close()
    finally:
        await admin.execute(f'DROP DATABASE IF EXISTS "{dbname}" WITH (FORCE)')  # noqa: S608
        await admin.close()
    return plans


# ---------------------------------------------------------------------------
# Campaign
# ---------------------------------------------------------------------------
def arm_plan(retained: int) -> list[tuple[str, str, list[str], int]]:
    plan = [
        ("upsert_unnest", "upsert", ALL_INDEXES, 0),
        ("upsert_values_prototype", "values", ALL_INDEXES, 0),
        ("recordset_prototype", "recordset", ALL_INDEXES, 0),
        ("copy_staging_prototype", "copy", ALL_INDEXES, 0),
        ("copy_staging_unlogged_prototype", "copy_unlogged", ALL_INDEXES, 0),
        ("insert_plain_control", "insert", ALL_INDEXES, 0),
        ("upsert_conflicts_control", "conflicts", ALL_INDEXES, 0),
    ]
    for variant, indexes in INDEX_VARIANTS.items():
        plan.append((variant, "upsert", indexes, 0))
    # The arbiter index is required by ON CONFLICT, so the "no secondary
    # indexes" arm cannot carry the conflict clause. It is a plain INSERT so
    # the pair (insert_plain_control, index_none_insert) still prices the whole
    # index set at exact 0 conflicts.
    plan.append(("index_none_insert", "insert", [], 0))
    if retained:
        plan.append(("upsert_unnest_retained", "upsert", ALL_INDEXES, retained))
        plan.append(("recordset_prototype_retained", "recordset", ALL_INDEXES, retained))
        plan.append(("copy_staging_prototype_retained", "copy", ALL_INDEXES, retained))
        plan.append(("upsert_after_delete_dead_tuples", "upsert_dead", ALL_INDEXES, retained))
    return plan


def summarise(runs: list[dict[str, Any]]) -> dict[str, Any]:
    arms: dict[str, list[dict]] = {}
    for run in runs:
        arms.setdefault(run["arm"], []).append(run)
    table = {}
    for arm, group in arms.items():
        group.sort(key=lambda r: r["rep"])
        medians = [r["write_median_ms"] for r in group]
        totals = [r["total_seconds"] for r in group]
        per_rep = {r["rep"]: r["write_median_ms"] for r in group}
        table[arm] = {
            "reps": len(group),
            "write_median_ms_by_rep": per_rep,
            "write_median_ms": round(statistics.median(medians), 1),
            "write_median_ms_min": min(medians),
            "write_median_ms_max": max(medians),
            "total_seconds_by_rep": {r["rep"]: r["total_seconds"] for r in group},
            "total_seconds_median": round(statistics.median(totals), 2),
            "rows_per_second_median": round(
                statistics.median([r["rows_per_second"] for r in group]), 1
            ),
            "wal_bytes_per_row_median": round(
                statistics.median([r["wal_bytes_per_row"] for r in group]), 1
            ),
            "conflict_writes": sorted({r["conflict_writes"] for r in group}),
            "verified_rows_ok": all(
                r["verify"]["mismatched_rows"] == 0
                and r["verify"]["payload_rows_read"] > 0
                and r["verify"]["payload_sha256"] == r["verify"]["payload_sha256_expected"]
                for r in group
            ),
            "table_rows": sorted({r["verify"]["table_rows"] for r in group}),
            "payload_sha256": sorted({r["verify"]["payload_sha256"] for r in group}),
            "accepted_waits": {
                "max_ungranted_locks": max(r["waits"]["max_ungranted_locks"] for r in group),
                "blocking_pids_seen": sorted(
                    {p for r in group for p in r["waits"]["blocking_pids_seen"]}
                ),
            },
            "drift_last_over_first": (
                round(medians[-1] / medians[0], 2) if len(medians) > 1 and medians[0] else None
            ),
        }
    return table


def print_table(summary: dict[str, Any]) -> None:
    header = (
        f"{'arm':34} {'reps':>4} {'median ms/write':>16} {'min':>8} {'max':>8}"
        f" {'total s':>8} {'rows/s':>8} {'WAL B/row':>10} {'conflicts':>9}"
    )
    print(header)
    print("-" * len(header))
    for arm, stats in summary.items():
        print(
            f"{arm:34} {stats['reps']:>4} {stats['write_median_ms']:>16}"
            f" {stats['write_median_ms_min']:>8} {stats['write_median_ms_max']:>8}"
            f" {stats['total_seconds_median']:>8} {stats['rows_per_second_median']:>8}"
            f" {stats['wal_bytes_per_row_median']:>10}"
            f" {str(stats['conflict_writes']):>9}"
        )


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--name", default=f"{NAME_PREFIX}bench")
    parser.add_argument("--reps", type=int, default=3)
    parser.add_argument("--writes", type=int, default=8)
    parser.add_argument("--retained", type=int, default=250_000)
    parser.add_argument("--arms", default="", help="comma-separated arm substrings to run")
    parser.add_argument("--keep", action="store_true", help="leave the owned container in place")
    parser.add_argument("--out", type=Path, default=OUT_DIR)
    args = parser.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    args.out.mkdir(parents=True, exist_ok=True)

    port = start_container(args.name)
    try:
        env = await environment(port, args.name)
        if not env["durability_ok"]:
            raise SystemExit(f"durability settings are not production-equivalent: {env['settings']}")
        schema = await verify_schema(port)
        if schema["missing_expected_indexes"] or schema["index_names_absent_from_repository_source"]:
            raise SystemExit(f"schema identity check failed: {schema}")
        plans = await explain_shapes(port)
        print(json.dumps({"environment": env, "schema": schema, "plans": plans}, indent=2))

        plan = arm_plan(args.retained)
        if args.arms:
            wanted = [part.strip() for part in args.arms.split(",") if part.strip()]
            plan = [entry for entry in plan if any(w in entry[0] for w in wanted)]
            if not plan:
                raise SystemExit(f"no arm matches --arms {args.arms}")
        runs: list[dict[str, Any]] = []
        for rep in range(1, args.reps + 1):
            for arm, mode, indexes, retained in plan:
                print(f"[rep {rep}] {arm} (retained={retained})", flush=True)
                run = await run_arm(
                    port, arm, mode, rep, args.writes, retained, indexes
                )
                runs.append(run)
                verify_ok = (
                    run["verify"]["mismatched_rows"] == 0
                    and run["verify"]["payload_sha256"]
                    == run["verify"]["payload_sha256_expected"]
                )
                print(
                    f"    median {run['write_median_ms']} ms/write,"
                    f" total {run['total_seconds']} s,"
                    f" wal/row {run['wal_bytes_per_row']},"
                    f" conflicts {run['conflict_writes']},"
                    f" verify_ok={verify_ok},"
                    f" top_waits={list(run['waits']['waits'].items())[:3]}",
                    flush=True,
                )
        summary = summarise(runs)
    finally:
        if args.keep:
            print(f"container {args.name} kept on purpose (--keep)")
        else:
            stop_container(args.name)

    digest = hashlib.sha256(
        json.dumps({"runs": runs, "summary": summary}, sort_keys=True).encode()
    ).hexdigest()
    payload = {
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "environment": env,
        "schema": schema,
        "plans": plans,
        "campaign": {
            "reps": args.reps,
            "writes": args.writes,
            "retained": args.retained,
            "arms": args.arms or "all",
        },
        "runs": runs,
        "summary": summary,
        "evidence_sha256": digest,
        "notes": [
            "One atomic transaction per run: N 8000-row writes then a single COMMIT.",
            "No EXPLAIN (ANALYZE): modifying statements are never executed for measurement.",
            "Every rep is a fresh database with a freshly built index set and identical payload bytes.",
            "Conflicts are exact: rows_sent - rows_persisted_by_payload.",
            "TOTAL/DELTA counters are cluster-local to the owned container.",
        ],
    }
    out = args.out / f"bench-{datetime.now(UTC):%Y%m%dT%H%M%SZ}.json"
    out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    (args.out / "bench-latest.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print_table(summary)
    print(f"\nraw evidence: {out}")
    print(f"evidence_sha256: {digest}")
    print(
        "cleanup verification:\n"
        f"  docker ps -a --filter label={OWNER_LABEL} --format '{{{{.Names}}}}'\n"
        f"  docker ps -a --filter name={NAME_PREFIX} --format '{{{{.Names}}}}'\n"
        "  docker volume ls --filter label=mkobi.task=176"
    )


if __name__ == "__main__":
    asyncio.run(main())
