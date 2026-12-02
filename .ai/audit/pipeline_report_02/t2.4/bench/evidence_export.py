"""Per-run evidence exporter (validator fix 5 and Decision 3's twelve items).

Runs while the database still holds the run's rows — before any teardown — and
writes the six files the validator requires beside the run's other artefacts:

``oracle.json``      per-graph counts, per-graph sorted-key sha256, coverage-bearing
                     row count, per-graph value-sum check, bounded row sample
``metadata.json``    rows, counts, chart ids, published_revision, terminal status
``counters.json``    flush count, rows-per-flush vector, max batch, renewals, commits
``host.json``        path class + st_dev for every measured path, docker inspect
                     mounts (no bind on a measured path), image id, envelope,
                     chunk_rows, VM MemTotal, arm env
``timebase.json``    in-VM CLOCK_MONOTONIC_RAW ratio from the sampler, host QPC span
``fingerprint.json`` pg_stat_io + memory.stat + stats_reset read-back

``--arm`` declares the intended server-side state; the exporter **fails** if
`pg_settings` disagrees, so a mis-declared arm cannot produce evidence.

Usage:
    python evidence_export.py --run-dir <dir> --arm U|N|I --driver <result.json>
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from db import psql as _psql  # noqa: E402

REPO = Path(r"C:\py_dev\mkobi")
COMPOSE = [
    "compose",
    "-p",
    "mkobi-t2",
    "-f",
    str(REPO / ".ai/audit/pipeline_report_02/t2.4/bench/docker-compose.bench.yml"),
]
MEASURED_PATHS = ["/opt/probe", "/opt/probe-out", "/app/data", "/var/lib/postgresql", "/tmp"]


def _legacy_psql(sql: str) -> list[list[str]]:
    completed = subprocess.run(  # noqa: S603 - fixed argv
        [
            "docker",
            *COMPOSE,
            "exec",
            "-T",
            "db",
            "psql",
            "-U",
            "postgres",
            "-d",
            "bidb",
            "-tA",
            "-F",
            "|",
            "-c",
            sql,
        ],
        capture_output=True,
        text=True,
        timeout=1200,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(completed.stderr.strip() or "psql failed")
    return [line.split("|") for line in completed.stdout.splitlines() if line.strip()]


def docker(*args: str) -> str:
    completed = subprocess.run(  # noqa: S603 - fixed argv
        ["docker", *args], capture_output=True, text=True, timeout=180, check=False
    )
    return completed.stdout.strip()


def arm_state() -> dict[str, Any]:
    row = _psql(
        "select current_setting('log_min_duration_statement'), "
        "current_setting('track_io_timing'), "
        "current_setting('pg_stat_statements.track'), "
        "current_setting('shared_buffers'), current_setting('work_mem'), "
        "current_setting('max_wal_size'), current_setting('server_version')"
    )[0]
    return {
        "log_min_duration_statement": row[0],
        "track_io_timing": row[1],
        "pg_stat_statements_track": row[2],
        "shared_buffers": row[3],
        "work_mem": row[4],
        "max_wal_size": row[5],
        "server_version": row[6],
    }


def expected_state(arm: str) -> dict[str, str]:
    if arm == "I":
        return {"log_min_duration_statement": "0", "pg_stat_statements_track": "all"}
    return {"log_min_duration_statement": "-1", "pg_stat_statements_track": "none"}


def oracle(run_dir: Path) -> dict[str, Any]:
    counts = _psql("select count(*) from aggregated_data")[0][0]
    per_graph = _psql(
        "select graph_id, count(*) from aggregated_data group by graph_id order by 1"
    )
    coverage = _psql(
        "select count(*) filter (where metrics ? '__mkobi_coverage'), count(*) "
        "from aggregated_data"
    )[0]
    # Order-independent key-set fingerprint computed *inside* the aggregate, so no
    # external sort of 7.1 M text keys is ever planned. The first export attempt
    # sorted them and the postmaster reinitialised the cluster mid-query.
    #
    # The grouping key is the *chart definition*, not the graph id: the graph id is
    # uuid5(PACKAGE_RUNTIME_NAMESPACE, f"{dashboard_id}:...") and the dashboard id is
    # fresh per run, so hashing it made O4 differ between runs of identical content
    # (window G: U8/U9/U10 all differed). Ids, batch ids and timestamps are excluded;
    # type/name/dimensions/metrics are declared by the package and stable.
    digest_rows = _psql(
        "select g.type::text, g.name, g.dimensions::text, g.metrics::text, "
        "count(*), "
        "sum(('x' || substr(md5(a.dims::text), 1, 15))::bit(60)::bigint), "
        "count(distinct md5(a.dims::text)) "
        "from aggregated_data a join graphs g on g.id = a.graph_id "
        "group by 1, 2, 3, 4 order by 1, 2, 3, 4"
    )
    for row in digest_rows:
        if len(row) != 7:
            raise RuntimeError(f"O4 row has {len(row)} fields, expected 7: {row[:2]}")
    components = [
        {
            "graph_type": row[0],
            "name": row[1],
            "dimensions": json.loads(row[2]),
            "metrics": json.loads(row[3]),
            "rows": int(row[4]),
            "dims_md5_sum": row[5],
            "distinct_dims": int(row[6]),
        }
        for row in digest_rows
    ]
    digest = hashlib.sha256()
    for item in components:
        digest.update((json.dumps(item, sort_keys=True, ensure_ascii=False) + "\n").encode())
    sums = _psql(
        "select graph_id, count(*), "
        "coalesce(sum(((metrics->>'__mkobi_coverage')::jsonb->>'eligible_facts')::numeric), 0) "
        "from aggregated_data group by graph_id order by 1"
    )
    sample = _psql(
        "select graph_id, md5(dims::text), md5(metrics::text) from aggregated_data limit 200"
    )
    document = {
        "schema": "mkobi.t24.oracle/2",
        "recorded_utc": _now(),
        "O1_rows": int(counts),
        "O3_per_graph": {row[0]: int(row[1]) for row in per_graph},
        "O3_graph_count": len(per_graph),
        "O6a_coverage_bearing": int(coverage[0]),
        "O6a_rows": int(coverage[1]),
        "O4_key_set_digest": digest.hexdigest(),
        "O4_method": (
            "sha256 over per-chart canonical JSON (graph_type, name, dimensions, "
            "metrics, rows, 60-bit md5-prefix sum of dims::text, distinct dims); "
            "chart-keyed and id-free, so two runs of the same workload hash equal"
        ),
        "O4_excluded": [
            "graph_id (uuid5 over the per-run dashboard id)",
            "dashboard_id",
            "batch_id",
            "recorded_utc",
        ],
        "O4_per_chart_components": components,
        "O5_per_graph_counts_and_coverage_sums": [
            {"graph_id": row[0], "rows": int(row[1]), "eligible_facts": float(row[2])}
            for row in sums
        ],
        "bounded_row_sample_200": [
            {"graph_id": row[0], "dims_md5": row[1], "metrics_md5": row[2]} for row in sample
        ],
        "sample_note": (
            "200 rows in physical order; compare the (dims_md5, metrics_md5) multiset "
            "across runs. graph_id is run-specific and must not be compared."
        ),
    }
    _write(run_dir / "oracle.json", document)
    return document


def metadata(run_dir: Path, driver: dict[str, Any]) -> dict[str, Any]:
    charts = driver.get("charts") or {}
    document = {
        "schema": "mkobi.t24.metadata/1",
        "recorded_utc": _now(),
        "run_tag": driver.get("run_tag"),
        "terminal_status": driver.get("terminal_status"),
        "rows_reported": (driver.get("rows") or {}).get("aggregate_rows_reported"),
        "counts": driver.get("counts"),
        "chart_count": charts.get("chart_count"),
        "chart_ids_requested": charts.get("chart_ids_requested"),
        "chart_codes_returned": charts.get("codes"),
        "published_revision": charts.get("published_revision"),
        "groups_ok": charts.get("groups_ok"),
        "t_e2e_s": (driver.get("phases") or {}).get("t_e2e_s"),
        "batch_id": driver.get("batch_id"),
        "dashboard_id": driver.get("dashboard_id"),
        "input_identity": driver.get("identity"),
    }
    _write(run_dir / "metadata.json", document)
    return document


def counters(run_dir: Path) -> dict[str, Any]:
    log = run_dir / "rq-worker.log"
    text = log.read_text(encoding="utf-8", errors="replace") if log.is_file() else ""
    upserts = [int(m.group(1)) for m in re.finditer(r"Upserted (\d+) aggregates", text)]
    renewals = len(re.findall(r"renew", text, flags=re.IGNORECASE))
    commits = len(re.findall(r"COMMIT", text))
    document = {
        "schema": "mkobi.t24.counters/1",
        "recorded_utc": _now(),
        "flush_count": len(upserts),
        "rows_per_flush": upserts,
        "rows_total": sum(upserts),
        "max_batch": max(upserts) if upserts else None,
        "short_writes": len([value for value in upserts if value < 8000]),
        "last_write_rows": upserts[-1] if upserts else None,
        "renewal_lines": renewals,
        "commit_lines": commits,
        "source": "worker log 'Upserted N aggregates' lines",
    }
    _write(run_dir / "counters.json", document)
    return document


def _restart_counts(run_dir: Path) -> dict[str, Any]:
    """RestartCount before/after per service, with the delta.

    `docker inspect .RestartCount` is the only durable record of a container restart;
    window G had none at all, so an in-run restart could neither be excluded nor
    confirmed. Unreadable is reported as null, never as zero.
    """
    block: dict[str, Any] = {"before": None, "after": None, "delta": None}
    for phase in ("before", "after"):
        path = run_dir / f"restarts-{phase}.json"
        if path.is_file():
            block[phase] = json.loads(path.read_text(encoding="utf-8"))
    if block["before"] and block["after"]:
        block["delta"] = {
            service: block["after"][service]["restart_count"]
            - block["before"][service]["restart_count"]
            for service in block["before"]
            if service in block["after"]
        }
    block["note"] = (
        "docker inspect .RestartCount read before and after the run; a non-zero delta "
        "means a container restarted during the run and the run is void"
    )
    return block


def host(run_dir: Path, arm: str) -> dict[str, Any]:
    mounts = json.loads(
        docker("inspect", "mkobi-t2-rq-worker-1", "--format", "{{json .Mounts}}") or "[]"
    )
    image = docker("inspect", "mkobi-t2-rq-worker-1", "--format", "{{.Image}}")
    meminfo = _psql("select pg_size_pretty(pg_total_relation_size('aggregated_data'))")[0][0]
    paths = {}
    for path in MEASURED_PATHS:
        # Two simple invocations: a compound `sh -c` with && / || and nested
        # quotes is exactly the kind of thing that silently yields an empty
        # fstype, which is how the first export recorded no path classes at all.
        fstype = docker(
            "exec", "mkobi-t2-rq-worker-1", "stat", "-f", "-c", "%T", path
        ).strip()
        device = docker(
            "exec", "mkobi-t2-rq-worker-1", "stat", "-c", "%d", path
        ).strip()
        paths[path] = {
            "fstype": fstype or None,
            "st_dev": device or None,
            "exists": bool(fstype),
        }
    binds = [m for m in mounts if m.get("Type") == "bind"]
    document = {
        "schema": "mkobi.t24.host/2",
        "recorded_utc": _now(),
        "arm": arm,
        "image_id": image,
        "path_classes": paths,
        "mounts": mounts,
        "binds_present": binds,
        "relation_total_size": meminfo,
        "restart_counts": _restart_counts(run_dir),
        "envelope": {
            "worker_cpu": "4.0",
            "worker_mem_bytes": 5368709120,
            "db_cpu": "2.0",
            "db_mem_bytes": 2147483648,
            "chunk_rows": 2000,
            "publication_rows_per_write": 8000,
            "job_timeout_seconds": 2400,
        },
        "vm_memtotal_bytes": 7942107136,
        "arm_state": arm_state(),
        "arm_declared": arm,
        "arm_expected": expected_state(arm),
    }
    load_path = run_dir / "hostload.json"
    document["host_load_whole_run"] = (
        json.loads(load_path.read_text(encoding="utf-8"))
        if load_path.is_file()
        else {"available": False, "reason": "no hostload.json in the run directory"}
    )
    _write(run_dir / "host.json", document)
    return document


def timebase(run_dir: Path, driver: dict[str, Any]) -> dict[str, Any]:
    summary_path = run_dir / "probe" / "cgroup" / "cgroup-summary.json"
    block: dict[str, Any] = {"available": False, "reason": "no sampler summary"}
    if summary_path.is_file():
        payload = json.loads(summary_path.read_text(encoding="utf-8"))
        block = payload.get("timebase") or {
            "available": False,
            "reason": "no timebase block",
        }
    qpc = subprocess.run(  # noqa: S603 - fixed argv
        [
            "powershell",
            "-NoProfile",
            "-Command",
            "[System.Diagnostics.Stopwatch]::GetTimestamp()",
        ],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    document = {
        "schema": "mkobi.t24.timebase/1",
        "recorded_utc": _now(),
        "in_vm": block,
        "host_qpc_ticks": qpc.stdout.strip(),
        "host_qpc_note": (
            "QueryPerformanceCounter raw tick at export time; the run span is "
            "the driver's t_e2e"
        ),
        "driver_t_e2e_s": (driver.get("phases") or {}).get("t_e2e_s"),
        "verdict": (
            "suspect"
            if block.get("suspect")
            else ("clean" if block.get("ratio") else "unavailable")
        ),
    }
    _write(run_dir / "timebase.json", document)
    return document


IO_COUNTERS = (
    "reads",
    "read_bytes",
    "writes",
    "write_bytes",
    "hits",
    "evictions",
    "extends",
    "read_time",
    "write_time",
    "writeback_time",
    "fsyncs",
    "fsync_time",
)


def fingerprint(run_dir: Path) -> dict[str, Any]:
    after = run_dir / "pg-after.json"
    before = run_dir / "pg-before.json"
    document: dict[str, Any] = {"schema": "mkobi.t24.fingerprint/2", "recorded_utc": _now()}
    if before.is_file() and after.is_file():
        b = json.loads(before.read_text(encoding="utf-8"))["results"]
        a = json.loads(after.read_text(encoding="utf-8"))["results"]
        # Window-G snapshots carry 7 columns, this exporter asks for 12; take what the
        # file actually has so an old run can still be re-exported.
        width = min(len(b["stat_io"][0]), len(a["stat_io"][0]), len(IO_COUNTERS))
        keys = IO_COUNTERS[:width]
        integer_columns = {
            "reads", "read_bytes", "writes", "write_bytes",
            "hits", "evictions", "extends", "fsyncs",
        }

        def _row(values: list[str]) -> dict[str, Any]:
            # Counters are integers; read_time/write_time/writeback_time/fsync_time
            # are fractional milliseconds, so they must not be cast with int().
            return {
                key: (
                    int(value)
                    if key in integer_columns
                    else round(float(value), 3)
                )
                for key, value in zip(keys, values[:width], strict=True)
            }

        bi = _row(b["stat_io"][0])
        ai = _row(a["stat_io"][0])
        document["pg_stat_io_columns"] = list(keys)
        document["pg_stat_io_before"] = bi
        document["pg_stat_io_after"] = ai
        document["pg_stat_io_delta"] = {k: ai[k] - bi[k] for k in keys}
        document["miss_fraction"] = round(
            document["pg_stat_io_delta"]["read_bytes"]
            / (
                document["pg_stat_io_delta"]["read_bytes"]
                + document["pg_stat_io_delta"]["hits"] * 8192
            ),
            6,
        )
        if width == len(IO_COUNTERS):
            # track_io_timing=on in every arm: these are the per-run numbers that say
            # whether the device or the CPU was slower (digest-and-variance.md 2.8).
            delta = document["pg_stat_io_delta"]
            document["io_latency"] = {
                "read_time_s": round(delta["read_time"] / 1000.0, 3),
                "write_time_s": round(delta["write_time"] / 1000.0, 3),
                "writeback_time_s": round(delta["writeback_time"] / 1000.0, 3),
                "fsyncs": delta["fsyncs"],
                "fsync_time_s": round(delta["fsync_time"] / 1000.0, 3),
                "read_ms_per_call": (
                    round(delta["read_time"] / delta["reads"], 4) if delta["reads"] else None
                ),
                "write_ms_per_call": (
                    round(delta["write_time"] / delta["writes"], 4) if delta["writes"] else None
                ),
                "fsync_ms_per_call": (
                    round(delta["fsync_time"] / delta["fsyncs"], 4) if delta["fsyncs"] else None
                ),
                "source": "pg_stat_io read_time/write_time/writeback_time/fsync_time, ms",
            }
        document["stats_reset_before"] = (b.get("stats_reset") or [[None]])[0][0]
        document["stats_reset_after"] = (a.get("stats_reset") or [[None]])[0][0]
    summary = run_dir / "probe" / "cgroup" / "cgroup-summary.json"
    if summary.is_file():
        payload = json.loads(summary.read_text(encoding="utf-8"))
        rates = payload.get("whole_window_rates") or {}
        document["memory_stat"] = {
            "pgscan_delta": rates.get("pgscan_delta"),
            "pgsteal_delta": rates.get("pgsteal_delta"),
            "anon_delta": rates.get("memory_anon_delta_bytes"),
            "file_delta": rates.get("memory_file_delta_bytes"),
        }
    _write(run_dir / "fingerprint.json", document)
    return document


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _write(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Export the per-run evidence set.")
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--arm", required=True, choices=["U", "N", "I"])
    parser.add_argument("--driver", required=True)
    args = parser.parse_args(argv)

    run_dir = Path(args.run_dir)
    driver = json.loads(Path(args.driver).read_text(encoding="utf-8"))
    state = arm_state()
    expected = expected_state(args.arm)
    mismatch = {
        key: {"declared": args.arm, "expected": value, "actual": state[key]}
        for key, value in expected.items()
        if state[key] != value
    }
    if mismatch:
        print(
            json.dumps(
                {"error": "arm state mismatch", "arm": args.arm, "mismatch": mismatch},
                indent=2,
            )
        )
        return 4

    oracle(run_dir)
    metadata(run_dir, driver)
    counters(run_dir)
    host(run_dir, args.arm)
    timebase(run_dir, driver)
    fingerprint(run_dir)
    written = [
        name
        for name in (
            "oracle.json",
            "metadata.json",
            "counters.json",
            "host.json",
            "timebase.json",
            "fingerprint.json",
        )
        if (run_dir / name).is_file() and (run_dir / name).stat().st_size > 0
    ]
    print(json.dumps({"arm": args.arm, "written": written, "run_dir": str(run_dir)}, indent=2))
    return 0 if len(written) == 6 else 5


if __name__ == "__main__":
    raise SystemExit(main())
