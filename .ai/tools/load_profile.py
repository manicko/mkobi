"""Sanitized, production-shaped load profile for the running local stack.

The profile drives the five request shapes PERF-209 names -- layout metadata,
legacy upload status, aggregate reads, single-worker upload bursts and managed
staging -- against a base URL the caller supplies, and reports the capacity and
latency evidence the remediation plan needs:

* p50/p95 latency per route template and status (client-measured here)
* returned rows parsed from the served aggregate response bodies
* scanned rows and connection high-water sampled from PostgreSQL
* queue depth and oldest-job wait read from the Redis-backed RQ queue
* storage headroom for the staging path
* refusal counts (429/503/413) observed in the run
* resident memory from ``docker stats`` when a container is named

Every value is either measured from a real source or printed as
``unavailable: <reason>``. Nothing is estimated, interpolated or invented.
Identifiers are synthetic by default and are never printed; a caller-supplied
bearer token is read from an environment variable and never echoed. Query
parameters, credentials and response bodies never reach the report.

Run it from an environment that carries the application dependencies (the
pinned test tooling image mounts this directory read-only at ``/app/.ai``):

    # 1. start the local stack in another shell
    .\\Makefile.ps1 up

    # 2. point the profile at it (the token stays in the environment)
    $env:MKOBI_PROFILE_TOKEN = '<editor-bearer-token>'
    docker compose -p mkobi-test-<name> -f docker/docker-compose.test.yml \\
      run --rm --no-deps test-app python /app/.ai/tools/load_profile.py \\
      --base-url http://host.docker.internal:8000 \\
      --database-url "$env:MKOBI_PROFILE_DATABASE_URL" \\
      --redis-url "$env:MKOBI_PROFILE_REDIS_URL"

The same script runs on a host Python environment that has ``httpx``,
``asyncpg`` and ``redis`` installed. Re-run it to reproduce the numbers; the
header records the run date and revision so two reports are comparable.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import shutil
import subprocess
import sys
import time
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, UTC
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID, uuid4

_REPO_ROOT = Path(__file__).resolve().parents[2]

# The synthetic upload body: no user data, deterministic content.
_SYNTHETIC_CSV = b"dimension,measure\nsynthetic-a,1\nsynthetic-b,2\n" * 64
_SYNTHETIC_FILE_NAME = "synthetic-profile.csv"
_REFUSAL_STATUSES = (429, 503, 413)
_CONNECTION_SAMPLE_SECONDS = 0.2
_STATS_SETTLE_SECONDS = 0.5


@dataclass(frozen=True)
class WorkloadStep:
    """One named request shape and the router template it must hit."""

    name: str
    method: str
    template: str
    path: str
    burst: bool = False


@dataclass(frozen=True)
class HttpSample:
    """One request outcome, keyed by template and status."""

    method: str
    template: str
    status: int | None
    duration_ms: float | None
    unavailable: str | None = None


@dataclass
class AggregateBodyStats:
    """Rows the served aggregate responses actually returned."""

    returned_rows: int = 0
    total_rows: int = 0
    responses: int = 0


@dataclass
class PostgresEvidence:
    """The PostgreSQL half of the evidence, or the reason it is absent."""

    connections_high_water: int | None = None
    scanned_rows: int | None = None
    queries: int | None = None
    unavailable: dict[str, str] = field(default_factory=dict)


@dataclass
class MetricLine:
    """A rendered metric line and its sanitized JSON value."""

    label: str
    rendered: str
    value: object


def _write(text: str) -> None:
    sys.stdout.write(text + "\n")


def _percentile(values: Sequence[float], fraction: float) -> float:
    """Linear-interpolated percentile over a finite sample set."""
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    rank = (len(ordered) - 1) * fraction
    low = math.floor(rank)
    high = math.ceil(rank)
    if low == high:
        return ordered[low]
    return ordered[low] + (ordered[high] - ordered[low]) * (rank - low)


def _revision(explicit: str | None) -> str:
    """The reported revision: the caller's value, the environment, else HEAD."""
    if explicit:
        return explicit
    from_environment = os.environ.get("MKOBI_PROFILE_REVISION", "")
    if from_environment:
        return from_environment
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=_REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    revision = result.stdout.strip()
    return revision if result.returncode == 0 and revision else "unknown"


def _base_origin(base_url: str) -> str:
    """Return the scheme and authority only; credentials and paths are refused."""
    parts = urlsplit(base_url)
    if parts.username or parts.password:
        raise SystemExit("--base-url must not carry credentials")
    if not parts.scheme or not parts.netloc:
        raise SystemExit("--base-url must be an absolute http(s) URL")
    return f"{parts.scheme}://{parts.netloc}"


def _build_steps(args: argparse.Namespace) -> list[WorkloadStep]:
    """Assemble the production-shaped workload from the caller's identifiers."""
    dashboard = args.dashboard_id
    graph_suffix = f"&graph_id={args.graph_id}" if args.graph_id else ""
    return [
        WorkloadStep(
            name="layout_metadata",
            method="GET",
            template="/api/v1/layouts",
            path="/api/v1/layouts?skip=0&limit=100",
        ),
        WorkloadStep(
            name="legacy_status",
            method="GET",
            template="/api/v1/upload/status/{task_id}",
            path=f"/api/v1/upload/status/{args.task_id}",
        ),
        WorkloadStep(
            name="aggregate_reads",
            method="GET",
            template="/api/v1/data/aggregated",
            path=f"/api/v1/data/aggregated?dashboard_id={dashboard}{graph_suffix}",
        ),
        WorkloadStep(
            name="managed_staging",
            method="GET",
            template=(
                "/api/v1/dashboards/{dashboard_id}/ingestion-batches/capabilities"
            ),
            path=(f"/api/v1/dashboards/{dashboard}/ingestion-batches/capabilities"),
        ),
        WorkloadStep(
            name="single_worker_upload_bursts",
            method="POST",
            template="/api/v1/upload/{dashboard_id}",
            path=f"/api/v1/upload/{dashboard}",
            burst=True,
        ),
    ]


def _request_body(step: WorkloadStep) -> dict[str, Any]:
    """The per-step request body; the upload burst sends a synthetic CSV."""
    if step.burst:
        return {"files": {"file": (_SYNTHETIC_FILE_NAME, _SYNTHETIC_CSV, "text/csv")}}
    return {}


def _count_aggregate_rows(response: Any, stats: AggregateBodyStats) -> None:
    """Sum the served row counts; response content never leaves this function."""
    try:
        payload = response.json()
    except ValueError:
        return
    if not isinstance(payload, dict):
        return
    returned = payload.get("returned_rows")
    total = payload.get("total_rows")
    graphs = payload.get("graphs")
    if isinstance(graphs, list):
        if not isinstance(returned, int):
            returned = sum(
                graph.get("returned_rows", 0)
                for graph in graphs
                if isinstance(graph, dict)
            )
        if not isinstance(total, int):
            total = sum(
                graph.get("total_rows", 0)
                for graph in graphs
                if isinstance(graph, dict)
            )
    if not isinstance(returned, int) or not isinstance(total, int):
        return
    stats.returned_rows += returned
    stats.total_rows += total
    stats.responses += 1


async def _send(
    client: Any,
    step: WorkloadStep,
    headers: dict[str, str],
    on_response: Callable[[Any], None] | None = None,
) -> HttpSample:
    """Send one request and return its status and duration, never its body."""
    started_at = time.perf_counter()
    try:
        response = await client.request(
            step.method, step.path, headers=headers, **_request_body(step)
        )
    except Exception as error:  # noqa: BLE001 - the class name is the evidence
        return HttpSample(
            method=step.method,
            template=step.template,
            status=None,
            duration_ms=None,
            unavailable=type(error).__name__,
        )
    duration_ms = (time.perf_counter() - started_at) * 1000.0
    if on_response is not None and response.status_code == 200:
        on_response(response)
    return HttpSample(
        method=step.method,
        template=step.template,
        status=response.status_code,
        duration_ms=duration_ms,
    )


async def _measure_http(
    args: argparse.Namespace,
    steps: Sequence[WorkloadStep],
    body_stats: AggregateBodyStats,
) -> list[HttpSample]:
    """Run the workload and collect one sample per request."""
    try:
        import httpx
    except ImportError:
        return [
            HttpSample(
                method=step.method,
                template=step.template,
                status=None,
                duration_ms=None,
                unavailable="httpx not installed",
            )
            for step in steps
            for _ in range(args.burst_count if step.burst else args.samples)
        ]

    headers: dict[str, str] = {}
    token = os.environ.get(args.token_env, "")
    if token:
        headers["Authorization"] = f"Bearer {token}"

    timeout = httpx.Timeout(args.timeout)
    limits = httpx.Limits(max_connections=max(args.burst_concurrency, 4))
    samples: list[HttpSample] = []

    async with httpx.AsyncClient(
        base_url=args.base_url, timeout=timeout, limits=limits, headers=headers
    ) as client:
        for step in steps:
            on_response = (
                (lambda response: _count_aggregate_rows(response, body_stats))
                if step.name == "aggregate_reads"
                else None
            )
            if step.burst:
                samples.extend(await _burst(client, step, headers, on_response, args))
                continue
            for _ in range(args.samples):
                samples.append(await _send(client, step, headers, on_response))

    return samples


async def _burst(
    client: Any,
    step: WorkloadStep,
    headers: dict[str, str],
    on_response: Callable[[Any], None] | None,
    args: argparse.Namespace,
) -> list[HttpSample]:
    """Submit the upload burst with a bounded number of concurrent requests."""
    semaphore = asyncio.Semaphore(args.burst_concurrency)

    async def one() -> HttpSample:
        async with semaphore:
            return await _send(client, step, headers, on_response)

    return list(await asyncio.gather(*(one() for _ in range(args.burst_count))))


class _PostgresProbe:
    """Sample PostgreSQL counters before, during and after the workload."""

    def __init__(self, connection: Any, has_stat_statements: bool) -> None:
        self._connection = connection
        self._has_stat_statements = has_stat_statements
        self._stop = asyncio.Event()
        self._sampler: asyncio.Task[None] | None = None
        self._connection_samples: list[int] = []

    @classmethod
    async def open(cls, dsn: str | None) -> tuple[_PostgresProbe | None, str | None]:
        """Connect, or return the reason the probe is unavailable."""
        if not dsn:
            return None, "no --database-url / MKOBI_PROFILE_DATABASE_URL supplied"
        try:
            import asyncpg
        except ImportError:
            return None, "asyncpg is not installed in this environment"
        try:
            connection = await asyncpg.connect(dsn)
        except Exception as error:  # noqa: BLE001 - the class name is the evidence
            return None, f"could not connect: {type(error).__name__}"
        has_stat_statements = bool(
            await connection.fetchval(
                "SELECT 1 FROM pg_extension WHERE extname = 'pg_stat_statements'"
            )
        )
        return cls(connection, has_stat_statements), None

    async def snapshot(self) -> tuple[int, int | None, int | None]:
        """Read one ``(connections, scanned_rows, queries)`` snapshot."""
        return (
            await self._connection_count(),
            await self._scanned_rows(),
            await self._query_count(),
        )

    async def start(self) -> None:
        """Begin sampling connection counts in the background."""
        self._sampler = asyncio.create_task(self._sample_connections())

    async def _sample_connections(self) -> None:
        while not self._stop.is_set():
            self._connection_samples.append(await self._connection_count())
            try:
                await asyncio.wait_for(self._stop.wait(), _CONNECTION_SAMPLE_SECONDS)
            except TimeoutError:
                continue

    async def _connection_count(self) -> int:
        count = await self._connection.fetchval(
            "SELECT count(*)::int FROM pg_stat_activity "
            "WHERE datname = current_database()"
        )
        # The probe's own backend is not application demand.
        return max(int(count) - 1, 0)

    async def _scanned_rows(self) -> int | None:
        try:
            value = await self._connection.fetchval(
                "SELECT (coalesce(sum(seq_tup_read), 0) "
                "+ coalesce(sum(idx_tup_fetch), 0))::bigint "
                "FROM pg_stat_user_tables"
            )
        except Exception:  # noqa: BLE001 - report an unavailable counter
            return None
        return int(value) if value is not None else None

    async def _query_count(self) -> int | None:
        if not self._has_stat_statements:
            return None
        try:
            value = await self._connection.fetchval(
                "SELECT coalesce(sum(calls), 0)::bigint FROM pg_stat_statements "
                "WHERE dbid = (SELECT oid FROM pg_database "
                "WHERE datname = current_database())"
            )
        except Exception:  # noqa: BLE001 - report an unavailable counter
            return None
        return int(value) if value is not None else None

    async def close(
        self,
        completed_requests: int,
        before: tuple[int, int | None, int | None],
    ) -> PostgresEvidence:
        """Stop sampling, read the closing snapshot and compute the deltas."""
        before_connections, before_scanned, before_queries = before
        self._stop.set()
        if self._sampler is not None:
            await self._sampler
        await asyncio.sleep(_STATS_SETTLE_SECONDS)
        scanned_after = await self._scanned_rows()
        queries_after = await self._query_count()
        closing_connections = await self._connection_count()

        evidence = PostgresEvidence()
        evidence.connections_high_water = max([
            *self._connection_samples,
            before_connections,
            closing_connections,
        ])
        if before_scanned is None or scanned_after is None:
            evidence.unavailable["scanned_rows"] = (
                "pg_stat_user_tables counters could not be read"
            )
        else:
            evidence.scanned_rows = max(scanned_after - before_scanned, 0)
        if before_queries is None or queries_after is None:
            evidence.unavailable["queries_per_request"] = (
                "pg_stat_statements is not installed"
            )
        elif completed_requests <= 0:
            evidence.unavailable["queries_per_request"] = (
                "no request completed to divide by"
            )
        else:
            evidence.queries = queries_after - before_queries
        await self._connection.close()
        return evidence


async def _redis_metrics(
    args: argparse.Namespace,
) -> tuple[MetricLine, MetricLine]:
    """Read queue depth and oldest-job wait from the Redis-backed RQ queue."""
    missing_url = "no --redis-url / MKOBI_PROFILE_REDIS_URL supplied"
    if not args.redis_url:
        return (
            MetricLine(
                "queue_depth",
                f"unavailable: {missing_url}",
                {"unavailable": missing_url},
            ),
            MetricLine(
                "queue_wait_s",
                f"unavailable: {missing_url}",
                {"unavailable": missing_url},
            ),
        )
    try:
        from redis.asyncio import Redis
    except ImportError:
        reason = "redis is not installed in this environment"
        return (
            MetricLine(
                "queue_depth", f"unavailable: {reason}", {"unavailable": reason}
            ),
            MetricLine(
                "queue_wait_s", f"unavailable: {reason}", {"unavailable": reason}
            ),
        )

    client = Redis.from_url(args.redis_url, decode_responses=True)
    try:
        key = f"rq:queue:{args.queue_name}"
        depth = int(await client.llen(key))
        depth_line = MetricLine("queue_depth", str(depth), {"value": depth})
        wait_line = await _queue_wait(client, key, depth)
        return depth_line, wait_line
    except Exception as error:  # noqa: BLE001 - the class name is the evidence
        reason = f"redis read failed ({type(error).__name__})"
        return (
            MetricLine(
                "queue_depth", f"unavailable: {reason}", {"unavailable": reason}
            ),
            MetricLine(
                "queue_wait_s", f"unavailable: {reason}", {"unavailable": reason}
            ),
        )
    finally:
        await client.aclose()


async def _queue_wait(client: Any, key: str, depth: int) -> MetricLine:
    """Age of the oldest queued job, or the reason it cannot be read."""
    if depth == 0:
        return MetricLine("queue_wait_s", "0.000 (queue empty)", {"value": 0.0})
    job_id = await client.lindex(key, -1)
    if not job_id:
        reason = "the oldest queue entry carries no job id"
        return MetricLine(
            "queue_wait_s", f"unavailable: {reason}", {"unavailable": reason}
        )
    enqueued_at = await client.hget(f"rq:job:{job_id}", "enqueued_at")
    if not enqueued_at:
        reason = "the oldest job carries no enqueued_at timestamp"
        return MetricLine(
            "queue_wait_s", f"unavailable: {reason}", {"unavailable": reason}
        )
    try:
        stamp = datetime.fromisoformat(str(enqueued_at).replace("Z", "+00:00"))
    except ValueError:
        reason = "the oldest job's enqueued_at is not an ISO timestamp"
        return MetricLine(
            "queue_wait_s", f"unavailable: {reason}", {"unavailable": reason}
        )
    wait_seconds = max((datetime.now(UTC) - stamp).total_seconds(), 0.0)
    return MetricLine(
        "queue_wait_s", f"{wait_seconds:.3f}", {"value": round(wait_seconds, 3)}
    )


def _parse_memory(raw: str) -> float | None:
    """Convert a ``docker stats`` usage string to mebibytes."""
    usage = raw.split("/", 1)[0].strip()
    units = (
        ("GiB", 1024.0),
        ("MiB", 1.0),
        ("KiB", 1.0 / 1024.0),
        ("B", 1.0 / (1024.0 * 1024.0)),
    )
    for suffix, factor in units:
        if usage.endswith(suffix):
            try:
                return float(usage[: -len(suffix)].strip()) * factor
            except ValueError:
                return None
    return None


async def _resident_memory(container: str | None) -> MetricLine:
    """Resident memory from ``docker stats``; a container name is required."""
    if not container:
        reason = "resident memory is a container metric; pass --container <name>"
        return MetricLine(
            "resident_memory_mib", f"unavailable: {reason}", {"unavailable": reason}
        )
    try:
        result = await asyncio.to_thread(
            subprocess.run,
            [
                "docker",
                "stats",
                "--no-stream",
                "--format",
                "{{.MemUsage}}",
                container,
            ],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        reason = "the docker CLI is not reachable here"
        return MetricLine(
            "resident_memory_mib", f"unavailable: {reason}", {"unavailable": reason}
        )
    if result.returncode != 0:
        reason = "docker stats refused the container name"
        return MetricLine(
            "resident_memory_mib", f"unavailable: {reason}", {"unavailable": reason}
        )
    mebibytes = _parse_memory(result.stdout.strip())
    if mebibytes is None:
        reason = "docker stats returned an unparsed usage value"
        return MetricLine(
            "resident_memory_mib", f"unavailable: {reason}", {"unavailable": reason}
        )
    return MetricLine(
        "resident_memory_mib", f"{mebibytes:.1f}", {"value": round(mebibytes, 1)}
    )


def _storage_headroom(path: str) -> MetricLine:
    """Free and total space for the staging path."""
    try:
        usage = shutil.disk_usage(path)
    except OSError as error:
        reason = f"storage path is not readable ({type(error).__name__})"
        return MetricLine(
            "storage_headroom_gib", f"unavailable: {reason}", {"unavailable": reason}
        )
    free = usage.free / (1024.0**3)
    total = usage.total / (1024.0**3)
    return MetricLine(
        "storage_headroom_gib",
        f"{free:.1f} free of {total:.1f}",
        {"free_gib": round(free, 1), "total_gib": round(total, 1)},
    )


def _latency_lines(samples: Sequence[HttpSample]) -> list[MetricLine]:
    """One p50/p95 line per route template and status."""
    grouped: dict[tuple[str, str, int], list[float]] = {}
    failures: Counter[str] = Counter()
    for sample in samples:
        if sample.status is None:
            failures[f"{sample.method} {sample.template} ({sample.unavailable})"] += 1
            continue
        grouped.setdefault((sample.method, sample.template, sample.status), []).append(
            sample.duration_ms or 0.0
        )

    lines: list[MetricLine] = []
    for (method, template, status), durations in sorted(grouped.items()):
        p50 = _percentile(durations, 0.50)
        p95 = _percentile(durations, 0.95)
        lines.append(
            MetricLine(
                f"latency {method} {template} status={status}",
                f"n={len(durations)} p50={p50:.1f}ms p95={p95:.1f}ms",
                {
                    "method": method,
                    "route": template,
                    "status": status,
                    "samples": len(durations),
                    "p50_ms": round(p50, 1),
                    "p95_ms": round(p95, 1),
                },
            )
        )
    for label, count in sorted(failures.items()):
        reason = f"{count} request(s) did not produce a response"
        lines.append(
            MetricLine(
                f"latency {label}", f"unavailable: {reason}", {"unavailable": reason}
            )
        )
    return lines


def _postgres_lines(
    probe_reason: str | None, postgres: PostgresEvidence, completed_requests: int
) -> list[MetricLine]:
    """Render the PostgreSQL-derived lines from the probe's evidence."""
    if probe_reason is not None:
        return [
            MetricLine(
                label, f"unavailable: {probe_reason}", {"unavailable": probe_reason}
            )
            for label in (
                "postgres_connections_high_water",
                "scanned_rows",
                "queries_per_request",
            )
        ]

    if postgres.connections_high_water is None:
        high_water_line = MetricLine(
            "postgres_connections_high_water",
            "unavailable: the probe did not return a connection sample",
            {"unavailable": "the probe did not return a connection sample"},
        )
    else:
        high_water_line = MetricLine(
            "postgres_connections_high_water",
            str(postgres.connections_high_water),
            {"value": postgres.connections_high_water},
        )
    lines = [high_water_line]
    scanned_reason = postgres.unavailable.get("scanned_rows")
    if scanned_reason is not None:
        lines.append(
            MetricLine(
                "scanned_rows",
                f"unavailable: {scanned_reason}",
                {"unavailable": scanned_reason},
            )
        )
    else:
        lines.append(
            MetricLine(
                "scanned_rows",
                str(postgres.scanned_rows),
                {"value": postgres.scanned_rows},
            )
        )
    queries_reason = postgres.unavailable.get("queries_per_request")
    if queries_reason is not None:
        lines.append(
            MetricLine(
                "queries_per_request",
                f"unavailable: {queries_reason}",
                {"unavailable": queries_reason},
            )
        )
    else:
        per_request = round((postgres.queries or 0) / completed_requests, 2)
        lines.append(
            MetricLine(
                "queries_per_request",
                str(per_request),
                {"value": per_request, "queries_total": postgres.queries},
            )
        )
    return lines


async def _collect(
    args: argparse.Namespace,
) -> tuple[list[MetricLine], dict[str, object]]:
    """Run the workload and every reachable metric source."""
    steps = _build_steps(args)
    body_stats = AggregateBodyStats()

    probe, probe_reason = await _PostgresProbe.open(args.database_url)
    before: tuple[int, int | None, int | None] | None = None
    if probe is not None:
        before = await probe.snapshot()
        await probe.start()

    samples: list[HttpSample] = []
    postgres = PostgresEvidence()
    try:
        samples = await _measure_http(args, steps, body_stats)
    finally:
        completed = sum(1 for sample in samples if sample.status is not None)
        if probe is not None and before is not None:
            try:
                postgres = await probe.close(completed, before)
            except Exception as error:  # noqa: BLE001 - report, never fabricate
                reason = f"postgres probe failed ({type(error).__name__})"
                postgres = PostgresEvidence(
                    unavailable={
                        "scanned_rows": reason,
                        "queries_per_request": reason,
                    }
                )
                probe_reason = reason

    lines = _latency_lines(samples)
    status_counts = Counter(
        sample.status for sample in samples if sample.status is not None
    )
    refusals = {
        str(status): status_counts.get(status, 0) for status in _REFUSAL_STATUSES
    }
    lines.append(
        MetricLine(
            "refusals",
            " ".join(f"{status}={count}" for status, count in refusals.items()),
            {"by_status": refusals},
        )
    )
    lines.append(
        MetricLine(
            "requests",
            f"attempted={len(samples)} answered={completed}",
            {"attempted": len(samples), "answered": completed},
        )
    )
    lines.append(
        MetricLine(
            "workload",
            (
                f"sequential_samples={args.samples} "
                f"upload_burst={args.burst_count} "
                f"burst_concurrency={args.burst_concurrency}"
            ),
            {
                "sequential_samples": args.samples,
                "upload_burst": args.burst_count,
                "burst_concurrency": args.burst_concurrency,
            },
        )
    )

    if body_stats.responses == 0:
        reason = "no aggregate read returned a served body"
        lines.append(
            MetricLine(
                "returned_rows", f"unavailable: {reason}", {"unavailable": reason}
            )
        )
        lines.append(
            MetricLine("total_rows", f"unavailable: {reason}", {"unavailable": reason})
        )
    else:
        lines.append(
            MetricLine(
                "returned_rows",
                str(body_stats.returned_rows),
                {"value": body_stats.returned_rows},
            )
        )
        lines.append(
            MetricLine(
                "total_rows",
                str(body_stats.total_rows),
                {"value": body_stats.total_rows},
            )
        )

    lines.extend(_postgres_lines(probe_reason, postgres, completed))
    depth_line, wait_line = await _redis_metrics(args)
    lines.append(depth_line)
    lines.append(wait_line)
    lines.append(await _resident_memory(args.container))
    lines.append(_storage_headroom(args.storage_path))

    return lines, {line.label: line.value for line in lines}


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Run the sanitized production-shaped load profile and print "
            "measured capacity evidence."
        )
    )
    parser.add_argument("--base-url", required=True, help="Stack root URL.")
    parser.add_argument("--revision", default=None, help="Revision label.")
    parser.add_argument(
        "--samples", type=int, default=20, help="Sequential samples per shape."
    )
    parser.add_argument("--burst-count", type=int, default=8, help="Upload burst size.")
    parser.add_argument(
        "--burst-concurrency", type=int, default=4, help="Concurrent uploads."
    )
    parser.add_argument(
        "--timeout", type=float, default=60.0, help="Per-request seconds."
    )
    parser.add_argument(
        "--token-env",
        default="MKOBI_PROFILE_TOKEN",
        help="Environment variable holding the bearer token (never printed).",
    )
    parser.add_argument(
        "--dashboard-id", type=UUID, default=uuid4(), help="Target dashboard."
    )
    parser.add_argument(
        "--graph-id", type=UUID, default=None, help="Optional aggregate graph."
    )
    parser.add_argument(
        "--task-id", type=UUID, default=uuid4(), help="Synthetic upload task."
    )
    parser.add_argument(
        "--database-url",
        default=os.environ.get("MKOBI_PROFILE_DATABASE_URL"),
        help="PostgreSQL DSN for the server-side counters.",
    )
    parser.add_argument(
        "--redis-url",
        default=os.environ.get("MKOBI_PROFILE_REDIS_URL"),
        help="Redis URL for the RQ queue counters.",
    )
    parser.add_argument("--queue-name", default="default", help="RQ queue name.")
    parser.add_argument(
        "--container",
        default=os.environ.get("MKOBI_PROFILE_CONTAINER"),
        help="Application container name for docker stats.",
    )
    parser.add_argument(
        "--storage-path",
        default=".",
        help="Path whose filesystem headroom is reported.",
    )
    parser.add_argument("--output", type=Path, default=None, help="JSON report path.")
    parser.add_argument(
        "--identifiers-supplied",
        action="store_true",
        help="Mark that a caller supplied identifiers (their values stay unprinted).",
    )
    args = parser.parse_args(argv)
    if args.samples < 1 or args.burst_count < 1 or args.burst_concurrency < 1:
        parser.error(
            "--samples, --burst-count and --burst-concurrency must be positive"
        )
    return args


def _render(
    args: argparse.Namespace,
    revision: str,
    measured_at: str,
    lines: Sequence[MetricLine],
) -> None:
    _write(f"Measured {measured_at} revision {revision}")
    _write(f"base_url: {_base_origin(args.base_url)}")
    authenticated = bool(os.environ.get(args.token_env))
    _write(
        "authentication: bearer token supplied (not shown)"
        if authenticated
        else "authentication: none supplied; protected routes report their refusal status"
    )
    _write(
        "identifiers: supplied by the caller (not shown)"
        if args.identifiers_supplied
        else "identifiers: synthetic (generated for this run, not shown)"
    )
    _write(
        "provenance: client-measured unless a line names its source; "
        "unavailable lines are not estimated"
    )
    _write("")
    for line in lines:
        _write(f"{line.label}: {line.rendered}")


async def main(argv: Sequence[str] | None = None) -> int:
    args = _parse_args(argv)
    revision = _revision(args.revision)
    measured_at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    lines, evidence = await _collect(args)
    _render(args, revision, measured_at, lines)

    if args.output is not None:
        document = {
            "label": "Measured",
            "measured_at": measured_at,
            "revision": revision,
            "base_url": _base_origin(args.base_url),
            "authenticated": bool(os.environ.get(args.token_env)),
            "identifiers": "supplied" if args.identifiers_supplied else "synthetic",
            "metrics": evidence,
        }
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(document, indent=2), encoding="utf-8")
        _write(f"report: {args.output}")

    measured = any(
        isinstance(line.value, dict) and "value" in line.value for line in lines
    )
    return 0 if measured else 2


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
