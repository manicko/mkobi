#!/usr/bin/env python3
"""Task 184 — measured decomposition of one managed publication loop.

Reproduces the *current* managed publication path through the real worker and the
real storage writer on an owned, disposable PostgreSQL 18 database, and records
where the wall time of one publication goes.

What this measures
------------------
The probe never re-implements a worker or storage algorithm. It runs the real
``run_ingestion_batch`` (claim -> real ``prepare_batch`` in a thread -> real
``publish_prepared``) and only wraps existing call sites to time them:

* ``package_batch.aggregate_record`` / ``_stored_coverage`` — reader-thread row
  materialisation, including the coverage Pydantic models and ``model_dump``.
* ``package_batch.metrics_definition`` — the packaged-JSON read inside
  ``_pairing``, called once per stored row from ``_stored_coverage``.
* ``iter_prepared_graph_chunks`` — the ``to_thread`` chunk wait, split into
  parquet/decode (residual) and row materialisation.
* ``StorageManager.save_aggregates`` / ``_validate_aggregates`` /
  ``_validate_graphs_exist`` / ``_write_set_based``.
* worker ``renew_publication`` (inside and outside ``store_prepared``),
  ``rebuild_options``, ``store_prepared``, ``publish_prepared``.
* SQLAlchemy engine events for every statement's client-observed elapsed time;
  ``Session`` commit events for the final commit.
* PostgreSQL ``pg_stat_database`` / ``pg_stat_wal`` / ``pg_stat_io`` /
  ``pg_stat_user_tables`` / index-size deltas, a WAL LSN delta, and — when a
  server log dump is supplied — per-statement server execution and bind time
  parsed from ``log_min_duration_statement=0``.

Nested measurements are reported inclusive and exclusive. The disjoint
top-level accounting has an explicit residual, so nothing is double counted.

Workload
--------
Deterministic synthetic Theiss-shaped source rows (no provider values or
hard-coded production categories). One synthetic group is the production base
grain; ``--groups`` groups produce ~12.75 aggregate rows each. The
extra-dimension split probabilities reproduce the measured fan-out ratios of the
retained full-data fixture (six base-grain charts 1.00x, position 1.014x,
duration 1.085x, ad_type 1.28x, distribution 1.46x, prime 1.91x). Every row
carries the real ``__mkobi_coverage`` object (four measures and both duration
pairs), real observed zeros, and real missing measures.

Each measured repetition:
  * drops and recreates a ``bidb_test_*`` database and applies the Alembic head;
  * optionally publishes a small warmup twice and clears it;
  * optionally grows the retained table with disjoint ballast rows;
  * uploads one deterministic ``.csv.gz`` member through the real service;
  * runs ``run_ingestion_batch`` and profiles the publication transaction;
  * verifies persisted rows, per-graph counts, a content digest and a bounded
    row/value sample against the exact bind payload.

Run (inside the project's own application image; Linux + libmagic required):

    /app/.venv/bin/python reproduce.py \
      --db-host mkobi-184-db --db-port 5432 --db-name bidb_test_184probe \
      --db-password ... --admin-password ... \
      --redis-host mkobi-184-redis --redis-port 6379 \
      --groups 23750 --reps 3 --out /probe/raw --db-log /probe/db.log

See ``.ai/research/184-managed-publication-profile.md`` for the exact container
commands, the environment envelope and the interpretation limits.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import functools
import gzip
import hashlib
import io
import json
import math
import os
import re
import statistics
import sys
import threading
import time
from collections import Counter, defaultdict
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

# ---------------------------------------------------------------------------
# Bootstrap: the config singleton is built from the environment, so every
# database/redis/staging variable must exist before any mkobi import.
# ---------------------------------------------------------------------------


def _bootstrap_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--db-host", default=os.environ.get("PROBE_DB_HOST", "127.0.0.1"))
    parser.add_argument("--db-port", default=os.environ.get("PROBE_DB_PORT", "5432"))
    parser.add_argument("--db-name", default=os.environ.get("PROBE_DB_NAME", "bidb_test_184probe"))
    parser.add_argument("--db-user", default=os.environ.get("PROBE_DB_USER", "mkobi_app"))
    parser.add_argument("--db-password", default=os.environ.get("PROBE_DB_PASSWORD"))
    parser.add_argument("--admin-user", default=os.environ.get("PROBE_ADMIN_USER", "postgres"))
    parser.add_argument("--admin-password", default=os.environ.get("PROBE_ADMIN_PASSWORD"))
    parser.add_argument("--redis-host", default=os.environ.get("PROBE_REDIS_HOST"))
    parser.add_argument("--redis-port", default=os.environ.get("PROBE_REDIS_PORT", "6379"))
    parser.add_argument("--staging", default=os.environ.get("PROBE_STAGING"))
    parser.add_argument("--app-root", default=os.environ.get("PROBE_APP_ROOT"))
    return parser


_BOOT, _ = _bootstrap_parser().parse_known_args()
if (not _BOOT.db_password or not _BOOT.admin_password) and not (
    {"-h", "--help"} & set(sys.argv[1:])
):
    sys.exit(
        "--db-password and --admin-password (or PROBE_DB_PASSWORD / "
        "PROBE_ADMIN_PASSWORD) are required"
    )

_APP_ROOT = Path(_BOOT.app_root) if _BOOT.app_root else Path(__file__).resolve().parents[3]
os.environ.update(
    {
        "ENV": "test",
        "DATABASE__HOST": str(_BOOT.db_host),
        "DATABASE__PORT": str(_BOOT.db_port),
        "DATABASE__USER": str(_BOOT.db_user),
        "DATABASE__PASSWORD": str(_BOOT.db_password),
        "DATABASE__DBNAME": str(_BOOT.db_name),
        "DATABASE__TEST_DBNAME": str(_BOOT.db_name),
        "DATABASE__ADMIN_USER": str(_BOOT.admin_user),
        "DATABASE__ADMIN_PASSWORD": str(_BOOT.admin_password),
        "JWT__SECRET_KEY": "task-184-probe-secret-key-0123456789abcdef",
        "ADMIN_USERNAME": "task-184-admin@example.invalid",
        "ADMIN_PASSWORD": "task-184-admin-password",
        "LOGGING__LEVEL": "WARNING",
        # One Polars thread makes the reduction's float summation order, and so
        # the persisted metric bytes, identical across repetitions. This affects
        # only the preparation phase (outside the measured publication), never
        # the measured read/materialise/write path.
        "POLARS_MAX_THREADS": "1",
        # B07 approved envelope; the publication path is unchanged by these bounds.
        "MANAGED_BATCH__MAX_MEMBERS": "35",
        "MANAGED_BATCH__MAX_MEMBER_COMPRESSED_BYTES": "16777216",
        "MANAGED_BATCH__MAX_TOTAL_COMPRESSED_BYTES": "402653184",
        "MANAGED_BATCH__MAX_MEMBER_EXPANDED_BYTES": "268435456",
        "MANAGED_BATCH__MAX_TOTAL_EXPANDED_BYTES": "5368709120",
        "MANAGED_BATCH__MAX_INTERMEDIATE_BYTES": "2147483648",
        "MANAGED_BATCH__MAX_AGGREGATE_ROWS": "20000000",
        "MANAGED_BATCH__JOB_TIMEOUT_SECONDS": "2400",
    }
)
if _BOOT.redis_host:
    os.environ["REDIS__HOST"] = str(_BOOT.redis_host)
    os.environ["REDIS__PORT"] = str(_BOOT.redis_port)
if _BOOT.staging:
    os.environ["UPLOAD__TEMP_DIR"] = str(_BOOT.staging)
sys.path.insert(0, str(_APP_ROOT / "src"))

import asyncpg  # noqa: E402
from sqlalchemy import event, func, select, text  # noqa: E402
from sqlalchemy.ext.asyncio import (  # noqa: E402
    AsyncSession,
    create_async_engine,
)
from sqlalchemy.orm import Session as OrmSession  # noqa: E402

from mkobi.config import clear_config_cache, get_config  # noqa: E402
from mkobi.data.processing import package_batch  # noqa: E402
from mkobi.data.storage import manager as storage_manager  # noqa: E402
from mkobi.dashboard_packages.theiss.preprocessing import metrics_definition  # noqa: E402
from mkobi.db.models.aggregated_data import AggregatedData  # noqa: E402
from mkobi.db.models.user import User  # noqa: E402
from mkobi.db.repositories.aggregated_data_repo import AggregatedDataRepository  # noqa: E402
from mkobi.db.repositories.dashboard_filter_values_repo import (  # noqa: E402
    DashboardFilterValuesRepository,
)
from mkobi.db.repositories.ingestion_batch_repo import IngestionBatchRepository  # noqa: E402
from mkobi.db.session import get_async_engine, get_async_sessionlocal  # noqa: E402
from mkobi.db.starter import DatabaseStarter, DatabaseStarterConfig  # noqa: E402
from mkobi.models.dashboard_package import DashboardPackageApplyRequest  # noqa: E402
from mkobi.models.enums import FileExtensionEnum, UserRole  # noqa: E402
from mkobi.models.ingestion_batch import BatchCreateRequest, BatchInput  # noqa: E402
from mkobi.services.dashboard_package_service import DashboardPackageService  # noqa: E402
from mkobi.services.ingestion_batch_service import IngestionBatchService  # noqa: E402
from mkobi.services.managed_dashboard_guard import ManagedDashboardGuard  # noqa: E402
from mkobi.workers import ingestion_batch_worker as worker  # noqa: E402

# ---------------------------------------------------------------------------
# Deterministic synthetic workload (production-shaped, provider-neutral)
# ---------------------------------------------------------------------------

DATE_START = date(2023, 1, 1)
DATE_COUNT = 1094
AUDIENCES = ("Adults", "18-34", "18+", "Women", "Men", "Kids", "Other")
CATEGORIES = ("Cat Alpha", "Cat Beta", "Cat Gamma", "Cat Delta", "Cat Epsilon", "Cat Zeta")
AD_TYPES = ("Spot", "Sponsorship", "Promo", "Bumper", "Teaser", "Ident")
DISTRIBUTIONS = ("Network", "Regional")
POSITIONS = ("First", "Middle", "Last", "Isolated", "Pod", "Break")
DURATIONS = ("5", "10", "15", "20", "30", "60")
FACTS_PATTERN = (3, 4, 4, 4, 5, 4, 3, 4)
BALLAST_BRAND_PREFIX = "Ballast Brand"


def _num(value: int, scale: int = 1000, decimals: int = 3) -> str:
    whole, fraction = divmod(value % (scale * 10**decimals), 10**decimals)
    return f"{whole},{fraction:0{decimals}d}"


def iter_source_rows(groups: int, offset: int = 0) -> list[dict[str, str]]:
    """Facts grouped by the chart base grain, with extended-dimension variants.

    ``channel`` stays a function of ``source_channel`` (split on " ("), so it
    never splits a group; prime/distribution/ad_type/duration/position split a
    deterministic fraction of groups at the last fact.
    """
    rows: list[dict[str, str]] = []
    for group in range(offset, offset + groups):
        day = DATE_START + timedelta(days=group % DATE_COUNT)
        channel = group % 33
        audience = AUDIENCES[group % len(AUDIENCES)]
        category = CATEGORIES[group % len(CATEGORIES)]
        advertiser = f"Advertiser {group % 1200:04d} Holdings"
        brand = f"Brand {group % 400:04d}"
        variant = (" (Network)", " (Internet)")[(group * 31) % 100 < 54]
        second_distribution = (group * 41) % 100 < 46
        second_ad_type = (group * 43) % 100 < 28
        second_duration = (group * 47) % 1000 < 85
        second_position = (group * 53) % 1000 < 14
        second_prime = (group * 59) % 100 < 91
        k = FACTS_PATTERN[group % len(FACTS_PATTERN)]
        for fact in range(k):
            last = fact == k - 1
            distribution = (
                DISTRIBUTIONS[1] if (last and second_distribution) else DISTRIBUTIONS[0]
            )
            ad_type = AD_TYPES[(group + (1 if last and second_ad_type else 0)) % len(AD_TYPES)]
            duration = DURATIONS[(group + (1 if last and second_duration else 0)) % len(DURATIONS)]
            position = POSITIONS[(group + (1 if last and second_position else 0)) % len(POSITIONS)]
            prime = "Prime Time" if (last and second_prime) else "N/A"
            seed = group * 11 + fact
            tvr = "0,000" if seed % 23 == 0 else _num(seed * 7919 + 101)
            sales = "" if seed % 417 == 0 else _num(seed * 104729 + 311, scale=10000)
            rows.append(
                {
                    "Competitor": "yes",
                    "researchDate": day.isoformat(),
                    "targetAudience": audience,
                    "articleLevel4Name_clean": category,
                    "advertiserName_clean": advertiser,
                    "brandName_clean": brand,
                    "RtgPerSum": tvr,
                    "StandRtgPerSum": _num(seed * 3571 + 7),
                    "SalesRtgPerSum": sales,
                    "StandSalesRtgPerSum": _num(seed * 1543 + 13, scale=10000),
                    "adStandardDuration": duration,
                    "adTypeName": ad_type,
                    "adDistributionTypeName": distribution,
                    "adPrimeTimeStatusName": prime,
                    "adPositionTypeName": position,
                    "tvCompanyName": f"TV Channel {channel:02d}{variant}",
                    "QuantitySum": _num(seed * 3 + 1, scale=10, decimals=1),
                }
            )
    return rows


def encoded_csv(rows: list[dict[str, str]]) -> bytes:
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(
        buffer, fieldnames=list(rows[0]), delimiter=";", lineterminator="\n"
    )
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8")


def ballast_records(dashboard_id: UUID, graph_ids: list[UUID], count: int):
    """Yield disjoint production-shaped retained rows (ballast only)."""
    base = date(2010, 1, 1)
    for index in range(count):
        graph = graph_ids[index % len(graph_ids)]
        dims: dict[str, Any] = {
            "date": (base + timedelta(days=index % 1826)).isoformat(),
            "audience": AUDIENCES[index % 7],
            "category": CATEGORIES[index % 6],
            "advertiser": f"Ballast Advertiser {index % 5000:05d}",
            "brand": f"{BALLAST_BRAND_PREFIX} {index % 4000:05d}",
            "source_channel": f"Ballast Channel {index % 200:03d} (Cable)",
        }
        if index % 3:
            dims["duration_seconds"] = DURATIONS[index % 6]
        value = 1000.0 + (index % 9973) / 7.0
        metrics = {
            "RtgPerSum": value,
            "StandRtgPerSum": value / 2.0,
            "SalesRtgPerSum": value * 3.0,
            "StandSalesRtgPerSum": value * 1.5,
            "__mkobi_coverage": {
                "eligible_facts": 1 + index % 5,
                "measures": {
                    name: {"observed": 1 + index % 5}
                    for name in (
                        "RtgPerSum",
                        "StandRtgPerSum",
                        "SalesRtgPerSum",
                        "StandSalesRtgPerSum",
                    )
                },
                "pairs": {
                    "RtgPerSum__StandRtgPerSum": {
                        "joint_observed": 1 + index % 5,
                        "raw_sum": value,
                        "standard_sum": value / 2.0,
                    },
                    "SalesRtgPerSum__StandSalesRtgPerSum": {
                        "joint_observed": 1 + index % 5,
                        "raw_sum": value * 3.0,
                        "standard_sum": value * 1.5,
                    },
                },
            },
        }
        yield (
            str(dashboard_id),
            str(graph),
            json.dumps(dims, sort_keys=True),
            json.dumps(metrics, sort_keys=True),
        )


# ---------------------------------------------------------------------------
# Recorder
# ---------------------------------------------------------------------------


def _pct(values: list[float], fraction: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    position = min(len(ordered) - 1, max(0, int(round(fraction * (len(ordered) - 1)))))
    return ordered[position]


class Recorder:
    """Wall/CPU buckets, a statement ledger and payload capture for one run."""

    _READER = threading.local()
    SAMPLE_LIMIT = 400

    def __init__(self) -> None:
        self.enabled = False
        self.mode = "full"
        self.in_publication = False
        self.in_store = False
        self.origin = 0.0
        self.publish_start = 0.0
        self.publish_end = 0.0
        self.publish_cpu = 0.0
        self.store_start = 0.0
        self.store_end = 0.0
        self.admin_conn = None
        self.sampler_conn: asyncpg.Connection | None = None
        self.publication_pid: int | None = None
        self.db_window: dict[str, str] = {}
        self.snapshot_before: dict[str, Any] | None = None
        self.writes: list[dict[str, Any]] = []
        self.chunks: list[dict[str, Any]] = []
        self.statements: list[dict[str, Any]] = []
        self.waits: list[dict[str, Any]] = []
        self.buckets: dict[str, list[float]] = defaultdict(list)
        self.buckets_cpu: dict[str, list[float]] = defaultdict(list)
        self.sent_sample: list[dict[str, Any]] = []
        self.chunk_bytes = 0

    def start(self, mode: str) -> None:
        self.enabled = True
        self.mode = mode
        self.origin = time.perf_counter()
        self.publish_start = self.publish_end = 0.0
        self.store_start = self.store_end = 0.0
        self.publish_cpu = 0.0
        self.writes.clear()
        self.chunks.clear()
        self.statements.clear()
        self.waits.clear()
        self.buckets.clear()
        self.buckets_cpu.clear()
        self.sent_sample.clear()
        self.db_window.clear()

    def stop(self) -> None:
        self.enabled = False

    def mark(self, label: str, wall: float, cpu: float = 0.0) -> None:
        self.buckets[label].append(wall)
        self.buckets_cpu[label].append(cpu)

    def summary(self) -> dict[str, Any]:
        buckets: dict[str, Any] = {}
        for label, values in self.buckets.items():
            buckets[label] = {
                "calls": len(values),
                "wall_s": round(sum(values), 6),
                "wall_ms_median": round(1000 * statistics.median(values), 3),
                "wall_ms_p95": round(1000 * _pct(values, 0.95), 3),
                "wall_ms_max": round(1000 * max(values), 3),
                "thread_cpu_s": round(sum(self.buckets_cpu.get(label, [])), 6),
            }
        window = None
        if self.writes:
            first = min(write["start"] for write in self.writes)
            last = max(write["end"] for write in self.writes)
            window = {
                "first_write_offset_s": round(first - (self.publish_start - self.origin), 6),
                "last_write_end_offset_s": round(last - (self.publish_start - self.origin), 6),
                "first_to_last_write_s": round(last - first, 6),
            }
        return {
            "buckets": buckets,
            "publish_wall_s": round(self.publish_end - self.publish_start, 6),
            "store_wall_s": round(self.store_end - self.store_start, 6),
            "process_cpu_s": round(self.publish_cpu, 6),
            "publish_start_offset_s": round(self.publish_start - self.origin, 6),
            "store_start_offset_s": round(self.store_start - self.origin, 6),
            "write_window": window,
        }


REC = Recorder()


# ---------------------------------------------------------------------------
# Instrumentation
# ---------------------------------------------------------------------------


def _timing_sync(label: str, original):
    @functools.wraps(original)
    def wrapper(*args, **kwargs):
        if not REC.enabled:
            return original(*args, **kwargs)
        started, cpu = time.perf_counter(), time.thread_time()
        try:
            return original(*args, **kwargs)
        finally:
            REC.mark(label, time.perf_counter() - started, time.thread_time() - cpu)

    return wrapper


def _timing_async(label: str, original):
    @functools.wraps(original)
    async def wrapper(*args, **kwargs):
        if not REC.enabled:
            return await original(*args, **kwargs)
        started, cpu = time.perf_counter(), time.thread_time()
        try:
            return await original(*args, **kwargs)
        finally:
            REC.mark(label, time.perf_counter() - started, time.thread_time() - cpu)

    return wrapper


def _timing_async_publication(label: str, original):
    @functools.wraps(original)
    async def wrapper(*args, **kwargs):
        if not REC.enabled or not REC.in_publication:
            return await original(*args, **kwargs)
        started, cpu = time.perf_counter(), time.thread_time()
        try:
            return await original(*args, **kwargs)
        finally:
            REC.mark(label, time.perf_counter() - started, time.thread_time() - cpu)

    return wrapper


async def _wait_sampler(conn: asyncpg.Connection, pid: int, stop: asyncio.Event) -> None:
    """Bounded read-only sampling of the publication backend, by its own PID."""
    while not stop.is_set():
        try:
            row = await conn.fetchrow(
                "SELECT state, wait_event_type, wait_event,"
                " (SELECT count(*) FROM pg_locks WHERE pid = $1 AND NOT granted) AS ungranted"
                " FROM pg_stat_activity WHERE pid = $1",
                pid,
            )
            REC.waits.append(dict(row) if row else {"missing": True})
        except Exception as exc:  # sampling must never fail the measurement
            REC.waits.append({"error": str(exc)})
        try:
            await asyncio.wait_for(stop.wait(), 0.1)
        except TimeoutError:
            pass


def _classify(statement: str) -> str:
    head = " ".join(statement.split())
    lower = head.lower()
    if "insert into aggregated_data" in lower:
        return "agg_upsert"
    if "insert into dashboard_filter_values" in lower:
        return "option_values_insert"
    if "delete from dashboard_filter_values" in lower:
        return "option_values_delete"
    if lower.startswith("select distinct") and "aggregated_data" in lower:
        return "option_distinct_select"
    if lower.startswith("update ingestion_batches"):
        return "lease_renew_update" if "lease_deadline=least(" in lower.replace(" ", "") or "lease_deadline = least(" in head else "batch_state_update"
    if "select graphs.id" in lower:
        return "graph_ownership_select"
    if "from ingestion_batches" in lower:
        return "batch_read_select"
    if "pg_advisory" in lower:
        return "dashboard_lock"
    if "from users" in lower:
        return "authorize_select"
    if "from dashboard_filters" in lower:
        return "dashboard_filter_select"
    if "from filters" in lower:
        return "filter_select"
    if "from layouts" in lower:
        return "layout_select"
    if "from processing_configs" in lower:
        return "processing_select"
    if "from dashboards" in lower:
        return "dashboard_select"
    if "from dashboard_filter_values" in lower:
        return "option_values_select"
    if "from graphs" in lower:
        return "graph_select"
    if "set_config" in lower:
        return "session_config"
    if lower.startswith(("begin", "rollback", "commit", "savepoint")):
        return "transaction_control"
    return "other"


def attach_listeners(sync_engine) -> None:
    def before_execute(conn, cursor, statement, parameters, context, executemany):
        if not REC.enabled:
            return
        conn.info["_stmt_t0"] = time.perf_counter()

    def after_execute(conn, cursor, statement, parameters, context, executemany):
        if not REC.enabled:
            return
        started = conn.info.pop("_stmt_t0", None)
        if started is None:
            return
        wall = time.perf_counter() - started
        category = _classify(statement)
        REC.statements.append(
            {
                "category": category,
                "client_s": round(wall, 6),
                "at": round(started - REC.origin, 6),
                "in_publication": REC.in_publication,
                "statement": " ".join(statement.split())[:160],
            }
        )

    event.listen(sync_engine, "before_cursor_execute", before_execute)
    event.listen(sync_engine, "after_cursor_execute", after_execute)

    @event.listens_for(OrmSession, "before_commit")
    def _before_commit(session):  # pragma: no cover - trivial
        if REC.enabled:
            session.info["_commit_t0"] = time.perf_counter()

    @event.listens_for(OrmSession, "after_commit")
    def _after_commit(session):  # pragma: no cover - trivial
        if not REC.enabled or not REC.in_publication:
            return
        started = session.info.pop("_commit_t0", None)
        if started is not None:
            REC.mark("20_commit", time.perf_counter() - started)


def install_instrumentation(mode: str) -> None:
    assert mode in ("full", "coarse")

    original_publish = worker.publish_prepared

    @functools.wraps(original_publish)
    async def publish_prepared(*args, **kwargs):
        if not REC.enabled:
            return await original_publish(*args, **kwargs)
        REC.in_publication = True
        REC.publish_start = time.perf_counter()
        thread_cpu = time.thread_time()
        process_cpu = time.process_time()
        if REC.admin_conn is not None:
            REC.db_window["start"] = str(
                await REC.admin_conn.scalar(text("SELECT clock_timestamp()"))
            )
            REC.snapshot_before = await snapshot(REC.admin_conn)
        try:
            return await original_publish(*args, **kwargs)
        finally:
            REC.publish_end = time.perf_counter()
            REC.publish_cpu = time.process_time() - process_cpu
            REC.mark(
                "01_publish_prepared",
                REC.publish_end - REC.publish_start,
                time.thread_time() - thread_cpu,
            )
            if REC.admin_conn is not None:
                REC.db_window["end"] = str(
                    await REC.admin_conn.scalar(text("SELECT clock_timestamp()"))
                )
            REC.in_publication = False

    worker.publish_prepared = publish_prepared

    original_store = worker.store_prepared

    @functools.wraps(original_store)
    async def store_prepared(*args, **kwargs):
        if not REC.enabled or not REC.in_publication:
            return await original_store(*args, **kwargs)
        db = args[4] if len(args) > 4 else kwargs.get("db")
        REC.in_store = True
        REC.store_start = time.perf_counter()
        started, cpu = REC.store_start, time.thread_time()
        sampler_stop = asyncio.Event()
        sampler = None
        try:
            if db is not None:
                REC.publication_pid = int(await db.scalar(text("SELECT pg_backend_pid()")))
                if REC.sampler_conn is not None:
                    sampler = asyncio.create_task(
                        _wait_sampler(REC.sampler_conn, REC.publication_pid, sampler_stop)
                    )
            return await original_store(*args, **kwargs)
        finally:
            sampler_stop.set()
            if sampler is not None:
                await asyncio.gather(sampler, return_exceptions=True)
            REC.store_end = time.perf_counter()
            REC.mark("02_store_prepared", REC.store_end - started, time.thread_time() - cpu)
            REC.in_store = False

    worker.store_prepared = store_prepared

    original_renew = worker.renew_publication

    @functools.wraps(original_renew)
    async def renew_publication(*args, **kwargs):
        if not REC.enabled:
            return await original_renew(*args, **kwargs)
        label = "lease_renew_store" if REC.in_store else "lease_renew_outer"
        started, cpu = time.perf_counter(), time.thread_time()
        try:
            return await original_renew(*args, **kwargs)
        finally:
            REC.mark(label, time.perf_counter() - started, time.thread_time() - cpu)

    worker.renew_publication = renew_publication
    worker.rebuild_options = _timing_async_publication(
        "03_rebuild_options", worker.rebuild_options
    )
    worker.stop_heartbeat = _timing_async_publication(
        "heartbeat_join", worker.stop_heartbeat
    )

    original_save = worker.StorageManager.save_aggregates

    @functools.wraps(original_save)
    async def save_aggregates(store, dashboard_id, aggregates, clear_old=False):
        if not REC.enabled or not REC.in_publication:
            return await original_save(store, dashboard_id, aggregates, clear_old)
        started, cpu = time.perf_counter(), time.thread_time()
        try:
            return await original_save(store, dashboard_id, aggregates, clear_old)
        finally:
            wall = time.perf_counter() - started
            REC.mark("04_save_aggregates", wall, time.thread_time() - cpu)
            REC.writes.append(
                {
                    "rows": len(aggregates),
                    "wall_s": round(wall, 6),
                    "start": round(started - REC.origin, 6),
                    "end": round(time.perf_counter() - REC.origin, 6),
                }
            )
            if REC.mode == "full" and len(REC.sent_sample) < REC.SAMPLE_LIMIT:
                stride = max(1, len(aggregates) // 4)
                for item in aggregates[::stride][:4]:
                    REC.sent_sample.append(
                        {
                            "graph_id": str(item["graph_id"]),
                            "dims": dict(item["dims"]),
                            "metrics": item["metrics"],
                        }
                    )

    worker.StorageManager.save_aggregates = save_aggregates
    worker.StorageManager._validate_aggregates = _timing_sync(
        "05_validate_python", worker.StorageManager._validate_aggregates
    )
    worker.StorageManager._validate_graphs_exist = _timing_async(
        "06_graph_ownership_select", worker.StorageManager._validate_graphs_exist
    )
    worker.StorageManager._write_set_based = _timing_async(
        "07_write_set_based", worker.StorageManager._write_set_based
    )
    DashboardFilterValuesRepository.save_filter_values = _timing_async_publication(
        "option_values_write", DashboardFilterValuesRepository.save_filter_values
    )

    for name, label in (
        ("enter_publication", "enter_publication"),
        ("complete_publication", "complete_publication"),
        ("get", "batch_read"),
    ):
        original = getattr(IngestionBatchRepository, name)
        setattr(
            IngestionBatchRepository, name, _timing_async_publication(label, original)
        )
    AggregatedDataRepository.represented_dates_for_graph = _timing_async_publication(
        "overlap_select", AggregatedDataRepository.represented_dates_for_graph
    )
    IngestionBatchService.managed_target = _timing_async_publication(
        "managed_target", IngestionBatchService.managed_target
    )
    ManagedDashboardGuard.lock_dashboard = _timing_async_publication(
        "dashboard_lock_select", ManagedDashboardGuard.lock_dashboard
    )
    ManagedDashboardGuard.authorize = _timing_async_publication(
        "authorize", ManagedDashboardGuard.authorize
    )
    IngestionBatchService._verify_runtime = _timing_async_publication(
        "verify_runtime", IngestionBatchService._verify_runtime
    )

    if mode == "full":
        package_batch.aggregate_record = _timing_sync(
            "10_row_materialization", package_batch.aggregate_record
        )
        package_batch._stored_coverage = _timing_sync(
            "11_coverage_build", package_batch._stored_coverage
        )

        def timed_metrics_definition():
            if not REC.enabled or not getattr(Recorder._READER, "active", False):
                return metrics_definition()
            started, cpu = time.perf_counter(), time.thread_time()
            try:
                return metrics_definition()
            finally:
                REC.mark(
                    "12_metrics_definition",
                    time.perf_counter() - started,
                    time.thread_time() - cpu,
                )

        package_batch.metrics_definition = timed_metrics_definition

    original_chunks = worker.iter_prepared_graph_chunks

    def timed_chunks(*args, **kwargs):
        generator = original_chunks(*args, **kwargs)
        try:
            while True:
                if not REC.enabled or not REC.in_publication:
                    yield from generator
                    return
                Recorder._READER.active = mode == "full"
                started, cpu = time.perf_counter(), time.thread_time()
                try:
                    item = next(generator)
                except StopIteration:
                    return
                finally:
                    Recorder._READER.active = False
                wall = time.perf_counter() - started
                thread_cpu = time.thread_time() - cpu
                REC.mark("08_chunk_wait", wall, thread_cpu)
                REC.chunks.append(
                    {
                        "rows": len(item.records),
                        "wall_s": round(wall, 6),
                        "thread_cpu_s": round(thread_cpu, 6),
                    }
                )
                yield item
        finally:
            generator.close()

    worker.iter_prepared_graph_chunks = timed_chunks


# ---------------------------------------------------------------------------
# Snapshots and verification
# ---------------------------------------------------------------------------

_SNAPSHOT_SQL = {
    "database": (
        "SELECT blks_read, blks_hit, temp_bytes, tup_inserted, tup_updated,"
        " xact_commit, xact_rollback FROM pg_stat_database"
        " WHERE datname = current_database()"
    ),
    "wal": "SELECT * FROM pg_stat_wal",
    "io": "SELECT * FROM pg_stat_io",
    "table": (
        "SELECT n_live_tup, n_dead_tup, n_tup_ins, n_tup_upd,"
        " pg_total_relation_size(relid) AS total_bytes,"
        " pg_relation_size(relid) AS heap_bytes,"
        " pg_indexes_size(relid) AS index_bytes"
        " FROM pg_stat_user_tables WHERE relname = 'aggregated_data'"
    ),
    "indexes": (
        "SELECT indexrelname, pg_relation_size(indexrelid) AS bytes"
        " FROM pg_stat_user_indexes WHERE relname = 'aggregated_data' ORDER BY 1"
    ),
}


def _jsonable(value):
    from decimal import Decimal

    if isinstance(value, dict):
        return {key: _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    return value


async def snapshot(conn) -> dict[str, Any]:
    result: dict[str, Any] = {
        name: [_jsonable(dict(row)) for row in (await conn.execute(text(sql))).mappings().all()]
        for name, sql in _SNAPSHOT_SQL.items()
    }
    result["lsn"] = str(
        await conn.scalar(text("SELECT CAST(pg_current_wal_lsn() AS text)"))
    )
    return result


def _numeric_delta(before: dict | None, after: dict | None) -> dict[str, float]:
    if not before or not after:
        return {}
    out: dict[str, float] = {}
    for key, old in before.items():
        if not isinstance(old, (int, float)) or isinstance(old, bool):
            continue
        new = after.get(key) or 0
        value = float(new) - float(old)
        if value:
            out[key] = round(value, 4)
    return out


_IO_COUNTERS = (
    "reads",
    "read_bytes",
    "read_time",
    "writes",
    "write_bytes",
    "write_time",
    "writebacks",
    "writeback_time",
    "extends",
    "extend_bytes",
    "extend_time",
    "hits",
    "evictions",
    "reuses",
    "fsyncs",
    "fsync_time",
)


def _io_delta(before: list[dict], after: list[dict]) -> list[dict[str, Any]]:
    """Key the pg_stat_io rows: the view has no stable row order."""
    if not before or not after:
        return []
    keyed = {(row["backend_type"], row["object"], row["context"]): row for row in before}
    result = []
    for row in after:
        key = (row["backend_type"], row["object"], row["context"])
        old = keyed.get(key)
        if old is None:
            continue
        delta: dict[str, Any] = {
            "backend_type": key[0],
            "object": key[1],
            "context": key[2],
        }
        for name in _IO_COUNTERS:
            value = (row.get(name) or 0) - (old.get(name) or 0)
            if value:
                delta[name] = round(float(value), 3)
        if len(delta) > 3:
            result.append(delta)
    return sorted(
        result,
        key=lambda row: -(row.get("write_bytes", 0) + row.get("read_bytes", 0)),
    )


async def measure_deltas(conn, before: dict, after: dict) -> dict[str, Any]:
    def lsn_number(value: str) -> int:
        high, low = value.split("/")
        return int(high, 16) * 2**32 + int(low, 16)

    wal = lsn_number(after["lsn"]) - lsn_number(before["lsn"])
    return {
        "wal_bytes": wal,
        "database": _numeric_delta(
            before["database"][0] if before["database"] else None,
            after["database"][0] if after["database"] else None,
        ),
        "table": _numeric_delta(
            before["table"][0] if before["table"] else None,
            after["table"][0] if after["table"] else None,
        ),
        "table_after": after["table"][0] if after["table"] else None,
        "indexes_after": after["indexes"],
        "io_delta": _io_delta(before["io"], after["io"]),
    }


VERIFIED_ROWS = "dims->>'brand' NOT LIKE 'Ballast Brand%'"

VALUE_FIELDS_SQL = r"""
    coalesce(round((metrics->>'RtgPerSum')::numeric, 6)::text, 'n') || '|' ||
    coalesce(round((metrics->>'StandRtgPerSum')::numeric, 6)::text, 'n') || '|' ||
    coalesce(round((metrics->>'SalesRtgPerSum')::numeric, 6)::text, 'n') || '|' ||
    coalesce(round((metrics->>'StandSalesRtgPerSum')::numeric, 6)::text, 'n') || '|' ||
    coalesce(metrics->'__mkobi_coverage'->>'eligible_facts', 'n') || '|' ||
    coalesce(metrics->'__mkobi_coverage'->'measures'->'RtgPerSum'->>'observed', 'n') || '|' ||
    coalesce(metrics->'__mkobi_coverage'->'measures'->'StandRtgPerSum'->>'observed', 'n') || '|' ||
    coalesce(metrics->'__mkobi_coverage'->'measures'->'SalesRtgPerSum'->>'observed', 'n') || '|' ||
    coalesce(metrics->'__mkobi_coverage'->'measures'->'StandSalesRtgPerSum'->>'observed', 'n') || '|' ||
    coalesce(metrics->'__mkobi_coverage'->'pairs'->'RtgPerSum__StandRtgPerSum'->>'joint_observed', 'n') || '|' ||
    coalesce(round((metrics->'__mkobi_coverage'->'pairs'->'RtgPerSum__StandRtgPerSum'->>'raw_sum')::numeric, 6)::text, 'n') || '|' ||
    coalesce(round((metrics->'__mkobi_coverage'->'pairs'->'RtgPerSum__StandRtgPerSum'->>'standard_sum')::numeric, 6)::text, 'n') || '|' ||
    coalesce(metrics->'__mkobi_coverage'->'pairs'->'SalesRtgPerSum__StandSalesRtgPerSum'->>'joint_observed', 'n') || '|' ||
    coalesce(round((metrics->'__mkobi_coverage'->'pairs'->'SalesRtgPerSum__StandSalesRtgPerSum'->>'raw_sum')::numeric, 6)::text, 'n') || '|' ||
    coalesce(round((metrics->'__mkobi_coverage'->'pairs'->'SalesRtgPerSum__StandSalesRtgPerSum'->>'standard_sum')::numeric, 6)::text, 'n')
"""


def _same_metrics(left, right, rel: float = 1e-9) -> bool:
    """Structural equality with a float tolerance (float sums are not associative)."""
    if isinstance(left, dict) and isinstance(right, dict):
        return left.keys() == right.keys() and all(
            _same_metrics(left[key], right[key], rel) for key in left
        )
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(
            _same_metrics(a, b, rel) for a, b in zip(left, right)
        )
    if isinstance(left, bool) or isinstance(right, bool):
        return left is right
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return math.isclose(float(left), float(right), rel_tol=rel, abs_tol=1e-9)
    return left == right


async def verify_dashboard(
    maker,
    dashboard_id: UUID,
    chart_graphs: list[tuple[str, UUID]],
    result: dict[str, Any],
) -> dict[str, Any]:
    async with maker() as db:
        total = await db.scalar(
            select(func.count()).select_from(AggregatedData).where(
                AggregatedData.dashboard_id == dashboard_id,
                text(VERIFIED_ROWS),
            )
        )
        digest = (
            await db.execute(
                text(
                    "SELECT count(*), md5(string_agg(h, '' ORDER BY h)) FROM ("
                    f" SELECT md5(dims::text || '|' || ({VALUE_FIELDS_SQL})) AS h"
                    " FROM aggregated_data"
                    " WHERE dashboard_id = :dashboard AND dims->>'brand' NOT LIKE 'Ballast Brand%'"
                    ") s"
                ),
                {"dashboard": str(dashboard_id)},
            )
        ).one()
        identity_digest = (
            await db.execute(
                text(
                    "SELECT md5(string_agg(h, '' ORDER BY h)) FROM ("
                    " SELECT md5(dims::text) AS h FROM aggregated_data"
                    " WHERE dashboard_id = :dashboard AND dims->>'brand' NOT LIKE 'Ballast Brand%'"
                    ") s"
                ),
                {"dashboard": str(dashboard_id)},
            )
        ).scalar_one()
        measure_sums = (
            await db.execute(
                text(
                    "SELECT sum((metrics->>'RtgPerSum')::numeric) AS tvr,"
                    " sum((metrics->>'StandRtgPerSum')::numeric) AS std,"
                    " sum((metrics->>'SalesRtgPerSum')::numeric) AS sales,"
                    " sum((metrics->>'StandSalesRtgPerSum')::numeric) AS std_sales"
                    " FROM aggregated_data"
                    " WHERE dashboard_id = :dashboard AND dims->>'brand' NOT LIKE 'Ballast Brand%'"
                ),
                {"dashboard": str(dashboard_id)},
            )
        ).mappings().one()
        per_graph = []
        for chart_id, graph_id in chart_graphs:
            row = (
                await db.execute(
                    text(
                        "SELECT count(*), md5(string_agg(h, '' ORDER BY h)) FROM ("
                        f" SELECT md5(dims::text || '|' || ({VALUE_FIELDS_SQL})) AS h"
                        " FROM aggregated_data WHERE dashboard_id = :dashboard"
                        " AND graph_id = :graph AND dims->>'brand' NOT LIKE 'Ballast Brand%'"
                        ") s"
                    ),
                    {"dashboard": str(dashboard_id), "graph": graph_id},
                )
            ).one()
            identity = (
                await db.execute(
                    text(
                        "SELECT md5(string_agg(h, '' ORDER BY h)) FROM ("
                        " SELECT md5(dims::text) AS h FROM aggregated_data"
                        " WHERE dashboard_id = :dashboard AND graph_id = :graph"
                        " AND dims->>'brand' NOT LIKE 'Ballast Brand%'"
                        ") s"
                    ),
                    {"dashboard": str(dashboard_id), "graph": graph_id},
                )
            ).scalar_one()
            per_graph.append(
                {
                    "chart_id": chart_id,
                    "rows": row[0],
                    "digest": row[1],
                    "identity_digest": identity,
                }
            )
        coverage = (
            await db.execute(
                text(
                    "SELECT count(*) AS rows,"
                    " count(*) FILTER (WHERE metrics->>'RtgPerSum' IS NULL) AS tvr_null,"
                    " count(*) FILTER (WHERE metrics->>'SalesRtgPerSum' IS NULL) AS sales_null,"
                    " count(*) FILTER (WHERE (metrics->>'RtgPerSum')::numeric = 0) AS tvr_zero,"
                    " count(*) FILTER (WHERE metrics ? '__mkobi_coverage') AS coverage_rows,"
                    " count(*) FILTER (WHERE metrics->'__mkobi_coverage'->'pairs' ?"
                    "  'RtgPerSum__StandRtgPerSum') AS pair_rows"
                    " FROM aggregated_data"
                    " WHERE dashboard_id = :dashboard AND dims->>'brand' NOT LIKE 'Ballast Brand%'"
                ),
                {"dashboard": str(dashboard_id)},
            )
        ).mappings().one()
        sizes = (
            await db.execute(
                text(
                    "SELECT avg(octet_length(dims::text))::int AS dims_bytes,"
                    " avg(octet_length(metrics::text))::int AS metrics_bytes,"
                    " avg((SELECT count(*) FROM jsonb_object_keys(dims)))::numeric(4,2) AS dim_keys"
                    " FROM aggregated_data"
                    " WHERE dashboard_id = :dashboard AND dims->>'brand' NOT LIKE 'Ballast Brand%'"
                ),
                {"dashboard": str(dashboard_id)},
            )
        ).mappings().one()

        examples = (
            await db.execute(
                text(
                    "SELECT dims, metrics FROM aggregated_data"
                    " WHERE dashboard_id = :dashboard AND graph_id = :graph"
                    " ORDER BY dims::text LIMIT 3"
                ),
                {"dashboard": str(dashboard_id), "graph": chart_graphs[0][1]},
            )
        ).all()

        sample_equal = 0
        sample_checked = 0
        for sent in result.get("sent_sample", []):
            dims = storage_manager._canonicalize_dims(sent["dims"])
            row = (
                await db.execute(
                    select(AggregatedData.metrics).where(
                        AggregatedData.dashboard_id == dashboard_id,
                        AggregatedData.graph_id == UUID(sent["graph_id"]),
                        AggregatedData.dims == dims,
                    )
                )
            ).scalar_one_or_none()
            sample_checked += 1
            if row is not None and _same_metrics(row, sent["metrics"]):
                sample_equal += 1

    return {
        "persisted_rows": total,
        "rows_sent": sum(write["rows"] for write in result.get("writes", [])),
        "content_digest": digest[1],
        "content_count": digest[0],
        "identity_digest": identity_digest,
        "measure_sums": dict(_jsonable(dict(measure_sums))),
        "per_graph": per_graph,
        "coverage": dict(_jsonable(dict(coverage))),
        "sizes": dict(_jsonable(dict(sizes))),
        "sent_sample_checked": sample_checked,
        "sent_sample_equal": sample_equal,
        "examples": [{"dims": dict(d), "metrics": dict(m)} for d, m in examples],
    }


# ---------------------------------------------------------------------------
# Ballast (retained-table scale evidence)
# ---------------------------------------------------------------------------


def _admin_test_url(config) -> str:
    """Admin credentials, but connected to the probe database, not ``postgres``."""
    url = str(config.test_admin_database_url)
    return url.rsplit("/", 1)[0] + "/" + str(config.database.test_dbname)


def _admin_test_dsn(config) -> str:
    return _admin_test_url(config).replace("postgresql+asyncpg://", "postgresql://")


async def load_ballast(config, dashboard_id: UUID, graph_ids: list[UUID], count: int) -> dict[str, Any]:
    if count <= 0:
        return {"rows": 0}
    conn = await asyncpg.connect(_admin_test_dsn(config))
    started = time.perf_counter()
    try:
        definitions = [
            row["pg_get_indexdef"]
            for row in await conn.fetch(
                "SELECT pg_get_indexdef(indexrelid) AS pg_get_indexdef FROM pg_index"
                " WHERE indrelid = 'aggregated_data'::regclass AND indisprimary = false"
            )
        ]
        for definition in definitions:
            name = re.search(r"INDEX (\S+)", definition).group(1)
            await conn.execute(f'DROP INDEX IF EXISTS "{name}"')
        batch: list[tuple[str, str, str, str]] = []
        for record in ballast_records(dashboard_id, graph_ids, count):
            batch.append(record)
            if len(batch) == 20_000:
                await conn.copy_records_to_table(
                    "aggregated_data",
                    records=batch,
                    columns=["dashboard_id", "graph_id", "dims", "metrics"],
                )
                batch = []
        if batch:
            await conn.copy_records_to_table(
                "aggregated_data",
                records=batch,
                columns=["dashboard_id", "graph_id", "dims", "metrics"],
            )
        for definition in definitions:
            await conn.execute(definition)
        await conn.execute("ANALYZE aggregated_data")
        await conn.execute("CHECKPOINT")
    finally:
        await conn.close()
    return {
        "rows": count,
        "load_seconds": round(time.perf_counter() - started, 2),
        "index_definitions": len(definitions),
    }


# ---------------------------------------------------------------------------
# Server log parsing
# ---------------------------------------------------------------------------

_LOG_LINE = re.compile(
    r"^(?P<ts>\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{3}) UTC \[(?P<pid>\d+)\] "
    r"LOG:\s+duration: (?P<ms>[\d.]+) ms\s+(?P<kind>bind|execute|parse)\s+\S+:\s*(?P<sql>.*)$"
)


def parse_server_log(path: Path, start: str, end: str) -> dict[str, Any]:
    start_dt = datetime.fromisoformat(start).astimezone(UTC).replace(tzinfo=None)
    end_dt = datetime.fromisoformat(end).astimezone(UTC).replace(tzinfo=None)
    entries: list[tuple[datetime, int, str, float, str]] = []
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            match = _LOG_LINE.match(line)
            if not match:
                continue
            stamp = datetime.strptime(match.group("ts"), "%Y-%m-%d %H:%M:%S.%f")
            if stamp < start_dt or stamp > end_dt:
                continue
            entries.append(
                (
                    stamp,
                    int(match.group("pid")),
                    match.group("kind"),
                    float(match.group("ms")),
                    match.group("sql"),
                )
            )
    if not entries:
        return {"available": False, "reason": "no server log lines in the publication window"}
    publication_pids = {
        pid
        for _stamp, pid, kind, _ms, sql in entries
        if kind == "execute" and "insert into aggregated_data" in sql.lower()
    }
    if not publication_pids:
        return {"available": False, "reason": "no aggregate upsert in the window"}
    totals: dict[str, dict[str, float]] = defaultdict(
        lambda: {"executes": 0, "bind_calls": 0, "execute_ms": 0.0, "bind_ms": 0.0}
    )
    for _stamp, pid, kind, ms, sql in entries:
        if pid not in publication_pids:
            continue
        category = _classify(sql)
        if kind == "execute":
            totals[category]["executes"] += 1
            totals[category]["execute_ms"] += ms
        elif kind == "bind":
            totals[category]["bind_calls"] += 1
            totals[category]["bind_ms"] += ms
    return {
        "available": True,
        "pids": sorted(publication_pids),
        "categories": {
            name: {
                "executes": int(value["executes"]),
                "bind_calls": int(value["bind_calls"]),
                "execute_s": round(value["execute_ms"] / 1000.0, 4),
                "bind_s": round(value["bind_ms"] / 1000.0, 4),
            }
            for name, value in totals.items()
        },
    }


# ---------------------------------------------------------------------------
# Campaign
# ---------------------------------------------------------------------------


async def environment_snapshot(conn) -> dict[str, Any]:
    settings = {
        row[0]: row[1]
        for row in (
            await conn.execute(
                text(
                    "SELECT name, setting FROM pg_settings WHERE name IN ("
                    "'server_version','shared_buffers','work_mem','maintenance_work_mem',"
                    "'max_wal_size','fsync','synchronous_commit','full_page_writes',"
                    "'wal_level','autovacuum','checkpoint_timeout','effective_cache_size',"
                    "'max_parallel_workers_per_gather','log_min_duration_statement',"
                    "'log_parameter_max_length')"
                )
            )
        ).all()
    }
    return {"settings": settings}


def source_identity() -> dict[str, Any]:
    import mkobi

    tracked = [
        "workers/ingestion_batch_worker.py",
        "data/processing/package_batch.py",
        "data/storage/manager.py",
        "db/repositories/ingestion_batch_repo.py",
        "dashboard_packages/theiss/preprocessing.py",
        "dashboard_packages/theiss/metrics.json",
        "services/ingestion_batch_service.py",
    ]
    base = Path(mkobi.__path__[0])
    return {
        "mkobi_path": list(mkobi.__path__),
        "python": sys.version.split()[0],
        "platform": sys.platform,
        "modules": {
            relative: (
                hashlib.sha256((base / relative).read_bytes()).hexdigest()
                if (base / relative).exists()
                else None
            )
            for relative in tracked
        },
    }


async def publish_once(
    config,
    maker,
    ingest: IngestionBatchService,
    dashboard_id: UUID,
    rows: list[dict[str, str]],
    member_name: str,
    *,
    measure: bool,
    mode: str,
    admin_conn,
) -> dict[str, Any]:
    async with maker() as db:
        created = await ingest.create(
            dashboard_id,
            BatchCreateRequest(
                members=(
                    BatchInput(filename=member_name, extension=FileExtensionEnum.CSV_GZ),
                )
            ),
            db,
        )
    payload = gzip.compress(encoded_csv(rows), compresslevel=6)
    member_id = created.members[0].id

    async def chunked():
        for offset in range(0, len(payload), 8192):
            yield payload[offset : offset + 8192]

    async with maker() as db:
        await ingest.upload_member(
            dashboard_id, created.id, member_id, chunked(), "application/gzip", db
        )
        queued = await ingest.finalize(dashboard_id, created.id, db)

    result: dict[str, Any] = {
        "batch_id": str(created.id),
        "generation": queued.generation,
        "csv_gz_bytes": len(payload),
        "facts": len(rows),
    }
    if measure:
        REC.start(mode)
    try:
        started = time.perf_counter()
        cpu_started = time.process_time()
        await worker.run_ingestion_batch(
            queued.id, queued.generation, maker=maker, config=config
        )
        result["worker_wall_s"] = round(time.perf_counter() - started, 4)
        result["worker_process_cpu_s"] = round(time.process_time() - cpu_started, 4)
    finally:
        if measure:
            REC.stop()
    async with maker() as db:
        status = await ingest.status(dashboard_id, created.id, db)
    result["status"] = str(status.status)
    result["error"] = status.error.model_dump() if status.error else None
    if status.result:
        result["counts"] = status.result.counts.model_dump()
    if measure:
        await asyncio.sleep(0.25)  # let per-backend statistics flush at session close
        snapshot_after = await snapshot(admin_conn)
        result["recorder"] = REC.summary()
        result["writes"] = list(REC.writes)
        result["chunks"] = list(REC.chunks)
        result["statements"] = list(REC.statements)
        result["waits"] = list(REC.waits)
        result["publication_pid"] = REC.publication_pid
        result["db_window"] = dict(REC.db_window)
        result["sent_sample"] = list(REC.sent_sample)
        result["deltas"] = await measure_deltas(
            admin_conn, REC.snapshot_before, snapshot_after
        )
    return result


def summarise(runs: list[dict[str, Any]]) -> dict[str, Any]:
    if not runs:
        return {}
    publications = [run["recorder"]["publish_wall_s"] for run in runs]
    stores = [run["recorder"]["store_wall_s"] for run in runs]
    write_medians = [
        statistics.median([write["wall_s"] for write in run["writes"]])
        for run in runs
        if run["writes"]
    ]
    bucket_totals: dict[str, list[float]] = defaultdict(list)
    for run in runs:
        for label, value in run["recorder"]["buckets"].items():
            bucket_totals[label].append(value["wall_s"])
    digests = {run["verify"]["content_digest"] for run in runs}
    identity = {run["verify"]["identity_digest"] for run in runs}
    row_counts = {run["verify"]["persisted_rows"] for run in runs}
    per_graph = {json.dumps(run["verify"]["per_graph"], sort_keys=True) for run in runs}
    sums = [run["verify"]["measure_sums"] for run in runs]
    sums_equal = all(_same_metrics(sums[0], other) for other in sums)
    return {
        "publication_samples_s": [round(value, 4) for value in publications],
        "publication_median_s": round(statistics.median(publications), 4),
        "store_samples_s": [round(value, 4) for value in stores],
        "store_median_s": round(statistics.median(stores), 4),
        "write_median_ms": [round(1000 * value, 2) for value in write_medians],
        "write_median_of_medians_ms": round(1000 * statistics.median(write_medians), 2)
        if write_medians
        else None,
        "buckets": {
            label: {
                "median_s": round(statistics.median(values), 4),
                "samples_s": [round(value, 4) for value in values],
            }
            for label, values in bucket_totals.items()
        },
        "persisted_rows_equal": len(row_counts) == 1,
        "persisted_rows": sorted(row_counts),
        "content_digest_equal": len(digests) == 1,
        "content_digests": sorted(digests),
        "identity_digest_equal": len(identity) == 1,
        "identity_digests": sorted(identity),
        "measure_sums_equal_rel_1e-9": sums_equal,
        "per_graph_equal": len(per_graph) == 1,
        "rows_sent_equal_persisted": all(
            run["verify"]["rows_sent"] == run["verify"]["persisted_rows"] for run in runs
        ),
        "sent_sample_equal": all(
            run["verify"]["sent_sample_checked"] == run["verify"]["sent_sample_equal"]
            for run in runs
        ),
    }


def accounting(run: dict[str, Any]) -> dict[str, Any]:
    """Disjoint accounting of the publication interval, plus nested inclusive values."""

    def total(label: str) -> float:
        return run["recorder"]["buckets"].get(label, {}).get("wall_s", 0.0)

    publish = run["recorder"]["publish_wall_s"]
    store = run["recorder"]["store_wall_s"]
    chunk = total("08_chunk_wait")
    materialize = total("10_row_materialization")
    coverage = total("11_coverage_build")
    metrics = total("12_metrics_definition")
    save = total("04_save_aggregates")
    validate = total("05_validate_python")
    graph_select = total("06_graph_ownership_select")
    write = total("07_write_set_based")
    lease_store = total("lease_renew_store")
    lease_outer = total("lease_renew_outer")
    statements = [
        statement
        for statement in run["statements"]
        if statement["in_publication"]
    ]
    execute_client = {
        "agg_upsert": sum(
            s["client_s"] for s in statements if s["category"] == "agg_upsert"
        )
    }
    by_category: dict[str, dict[str, float]] = defaultdict(
        lambda: {"calls": 0, "client_s": 0.0}
    )
    for statement in statements:
        by_category[statement["category"]]["calls"] += 1
        by_category[statement["category"]]["client_s"] += statement["client_s"]
    server = run.get("server_log", {})
    server_agg = None
    if server.get("available"):
        server_agg = server["categories"].get("agg_upsert")
    components = {
        "managed_target": total("managed_target"),
        "heartbeat_join": total("heartbeat_join"),
        "batch_read": total("batch_read"),
        "overlap_select": total("overlap_select"),
        "enter_publication": total("enter_publication"),
        "store_prepared": store,
        "rebuild_options": total("03_rebuild_options"),
        "complete_publication": total("complete_publication"),
        "lease_renew_outer": lease_outer,
        "commit": total("20_commit"),
    }
    residual = publish - sum(components.values())
    store_components = {
        "chunk_wait": chunk,
        "save_aggregates": save,
        "lease_renew_store": lease_store,
    }
    store_residual = store - sum(store_components.values())
    save_components = {
        "validate_python": validate,
        "graph_ownership_select": graph_select,
        "write_set_based": write,
    }
    save_residual = save - sum(save_components.values())
    write_residual = write - execute_client["agg_upsert"]
    materialize_exclusive = materialize - coverage
    coverage_exclusive = coverage - metrics
    parquet_read = chunk - materialize
    driver_residual = None
    if server_agg is not None:
        driver_residual = (
            execute_client["agg_upsert"]
            - server_agg["execute_s"]
            - server_agg["bind_s"]
        )
    return {
        "publication_wall_s": publish,
        "process_cpu_s": run["recorder"]["process_cpu_s"],
        "top_level": components,
        "top_level_residual_s": round(residual, 6),
        "store_internal": store_components,
        "store_buffer_residual_s": round(store_residual, 6),
        "save_internal": save_components,
        "save_residual_s": round(save_residual, 6),
        "write_document_build_residual_s": round(write_residual, 6),
        "write_set_based_s": write,
        "db_execute_client_s": execute_client["agg_upsert"],
        "db_execute_by_category": {
            name: {
                "calls": int(value["calls"]),
                "client_s": round(value["client_s"], 6),
            }
            for name, value in sorted(by_category.items())
        },
        "db_execute_server_s": server_agg["execute_s"] if server_agg else None,
        "db_bind_server_s": server_agg["bind_s"] if server_agg else None,
        "driver_transport_residual_s": round(driver_residual, 6)
        if driver_residual is not None
        else None,
        "row_materialization_inclusive_s": materialize,
        "row_materialization_exclusive_s": round(materialize_exclusive, 6),
        "coverage_inclusive_s": coverage,
        "coverage_exclusive_s": round(coverage_exclusive, 6),
        "metrics_definition_s": metrics,
        "parquet_read_s": round(parquet_read, 6),
        "executed_statements": len(statements),
        "write_calls": len(run["writes"]),
        "write_rows": sum(write_["rows"] for write_ in run["writes"]),
    }


async def run_campaign(args) -> dict[str, Any]:
    clear_config_cache()
    config = get_config()
    staging = Path(os.environ["UPLOAD__TEMP_DIR"])
    staging.mkdir(parents=True, exist_ok=True)

    engine = await get_async_engine()
    maker = await get_async_sessionlocal()
    attach_listeners(engine.sync_engine)
    install_instrumentation(args.mode)

    admin_engine = None
    admin_conn = None

    async def open_admin() -> None:
        nonlocal admin_engine, admin_conn
        admin_engine = create_async_engine(
            _admin_test_url(config), isolation_level="AUTOCOMMIT"
        )
        admin_conn = await admin_engine.connect()
        REC.admin_conn = admin_conn
        REC.sampler_conn = await asyncpg.connect(_admin_test_dsn(config))

    async def close_admin() -> None:
        nonlocal admin_engine, admin_conn
        if REC.sampler_conn is not None:
            await REC.sampler_conn.close()
            REC.sampler_conn = None
        if admin_conn is not None:
            await admin_conn.close()
            admin_conn = None
        if admin_engine is not None:
            await admin_engine.dispose()
            admin_engine = None
        REC.admin_conn = None

    runs: list[dict[str, Any]] = []
    try:
        for rep in range(1, args.reps + 1):
            await close_admin()
            await engine.dispose()
            starter = DatabaseStarter(
                DatabaseStarterConfig(
                    main_database_url=config.DATABASE_URL,
                    test_database_url=config.test_database_url,
                    test_admin_database_url=config.test_admin_database_url,
                    recreate_test_db=True,
                    alembic_ini_path=str(_APP_ROOT / "alembic.ini"),
                )
            )
            await starter.recreate_test_database()
            await open_admin()

            actor = uuid4()
            async with maker() as db:
                db.add(
                    User(
                        id=actor,
                        email=f"{actor}@task184.example.invalid",
                        password_hash="unused",
                        role=UserRole.ADMIN,
                    )
                )
                await db.commit()
            package = DashboardPackageService(ManagedDashboardGuard(actor_user_id=actor))
            async with maker() as db:
                applied = await package.apply(
                    "theiss", DashboardPackageApplyRequest(), db
                )
                await db.commit()
            dashboard_id = applied.dashboard_id
            graph_ids = list(applied.binding.runtime_ids.graphs.values())
            ingest = IngestionBatchService(
                ManagedDashboardGuard(actor_user_id=actor), config=config
            )

            warmup = None
            if args.warmup:
                await publish_once(
                    config,
                    maker,
                    ingest,
                    dashboard_id,
                    iter_source_rows(args.warmup_groups, offset=0),
                    "warmup-a.csv.gz",
                    measure=False,
                    mode=args.mode,
                    admin_conn=admin_conn,
                )

                await publish_once(
                    config,
                    maker,
                    ingest,
                    dashboard_id,
                    iter_source_rows(args.warmup_groups, offset=5_000),
                    "warmup-b.csv.gz",
                    measure=False,
                    mode=args.mode,
                    admin_conn=admin_conn,
                )
                async with maker() as db:
                    await ingest.clear(dashboard_id, db)
                warmup = {"groups": args.warmup_groups, "cleared": True}

            if args.retained:
                warmup = warmup or {}
                warmup["ballast"] = await load_ballast(
                    config, dashboard_id, graph_ids, args.retained
                )

            rows = iter_source_rows(args.groups, offset=0)
            result = await publish_once(
                config,
                maker,
                ingest,
                dashboard_id,
                rows,
                "measured.csv.gz",
                measure=True,
                mode=args.mode,
                admin_conn=admin_conn,
            )
            result["rep"] = rep
            result["mode"] = args.mode
            result["groups"] = args.groups
            result["retained"] = args.retained
            result["warmup"] = warmup
            result["verify"] = await verify_dashboard(
                maker,
                dashboard_id,
                list(applied.binding.runtime_ids.graphs.items()),
                result,
            )
            result["environment"] = await environment_snapshot(admin_conn)
            result["accounting"] = accounting(result)
            runs.append(result)
            print(
                f"[rep {rep}] status={result['status']} "
                f"rows={result['verify']['persisted_rows']} "
                f"publish={result['recorder']['publish_wall_s']}s "
                f"store={result['recorder']['store_wall_s']}s "
                f"digest={str(result['verify']['content_digest'])[:12]}",
                flush=True,
            )
            if "COMPLETED" not in result["status"].upper():
                print(f"[rep {rep}] WORKER DID NOT COMPLETE: {result['error']}", flush=True)
    finally:
        await close_admin()
        await engine.dispose()

    return {
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "source_identity": source_identity(),
        "workload": {
            "groups": args.groups,
            "facts": runs[0]["facts"] if runs else None,
            "csv_gz_bytes": runs[0]["csv_gz_bytes"] if runs else None,
            "warmup": runs[0]["warmup"] if runs else None,
            "retained": args.retained,
        },
        "runs": runs,
        "summary": summarise(runs),
    }


def main() -> None:
    parser = _bootstrap_parser()
    parser.add_argument("-h", "--help", action="help")
    parser.add_argument("--groups", type=int, default=23_750)
    parser.add_argument("--warmup-groups", type=int, default=200)
    parser.add_argument("--warmup", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--reps", type=int, default=3)
    parser.add_argument("--retained", type=int, default=0)
    parser.add_argument("--mode", choices=("full", "coarse"), default="full")
    parser.add_argument("--out", type=Path, default=Path(".ai/tmp/184-publication-profile/raw"))
    parser.add_argument("--db-log", type=Path, default=None)
    parser.add_argument(
        "--parse-only",
        type=Path,
        default=None,
        help="attach a server log to an already written raw JSON instead of running",
    )
    args = parser.parse_args()

    if args.parse_only is not None:
        payload = json.loads(args.parse_only.read_text(encoding="utf-8"))
        if not args.db_log:
            sys.exit("--parse-only requires --db-log")
        for run in payload["runs"]:
            window = run.get("db_window") or {}
            if window.get("start") and window.get("end"):
                run["server_log"] = parse_server_log(
                    args.db_log, window["start"], window["end"]
                )
                run["accounting"] = accounting(run)
        payload["summary"] = summarise(payload["runs"])
        text_payload = json.dumps(payload, indent=2)
        args.parse_only.write_text(text_payload, encoding="utf-8")
        print(json.dumps(payload["summary"], indent=2))
        print(f"\nupdated: {args.parse_only}")
        return

    payload = asyncio.run(run_campaign(args))
    if args.db_log and args.db_log.exists():
        for run in payload["runs"]:
            window = run.get("db_window") or {}
            if window.get("start") and window.get("end"):
                run["server_log"] = parse_server_log(
                    args.db_log, window["start"], window["end"]
                )
                run["accounting"] = accounting(run)
        payload["summary"] = summarise(payload["runs"])

    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    target = out / f"run-{stamp}-{args.mode}.json"
    text_payload = json.dumps(payload, indent=2)
    target.write_text(text_payload, encoding="utf-8")
    (out / "latest.json").write_text(text_payload, encoding="utf-8")
    print(json.dumps(payload["summary"], indent=2))
    print(f"\nraw evidence: {target}")


if __name__ == "__main__":
    main()
