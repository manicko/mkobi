"""Database-side snapshot for one baseline arm (T2.2 §A.5 items 4 and 6).

Runs one `psql -tA -c` per query against the disposable bench database and writes
a single JSON document. Used at three boundaries per arm:

* ``before`` — retained rows at start, sizes, and the cumulative counters that
  the deltas are taken from;
* ``after``  — the same, so the deltas are arithmetic rather than inference;
* ``census`` — the payload-width facts (``pg_column_size``) that only exist while
  the 7.1 M rows are live.

The caller computes deltas; this tool is deliberately stateless, so a missed
boundary is visibly missing rather than silently defaulted.

Usage:

    python pg_snapshot.py --phase before --out <dir>/pg-before.json
    python pg_snapshot.py --phase after  --out <dir>/pg-after.json

Exit codes: 0 snapshot written, 2 a query failed (the message is in the output).
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from datetime import UTC, datetime
from pathlib import Path

from db import psql as _psql  # noqa: E402

COMPOSE = [
    "compose",
    "-p",
    "mkobi-t2",
    "-f",
    ".ai/audit/pipeline_report_02/t2.4/bench/docker-compose.bench.yml",
]

#: One row of key=value pairs per query; `psql -tA -F '|'` keeps it parseable.
QUERIES: dict[str, str] = {
    "relation": (
        "select pg_relation_size('aggregated_data'), "
        "pg_indexes_size('aggregated_data'), "
        "pg_total_relation_size('aggregated_data'), "
        "(select relpages from pg_class where relname='aggregated_data'), "
        "(select reltuples::bigint from pg_class where relname='aggregated_data')"
    ),
    "rows": "select count(*) from aggregated_data",
    "coverage": (
        "select count(*) filter (where metrics ? '__mkobi_coverage'), count(*) "
        "from aggregated_data"
    ),
    "per_graph": (
        "select graph_id, count(*) from aggregated_data group by graph_id order by 2 desc"
    ),
    "stat_io": (
        "select coalesce(sum(reads),0), coalesce(sum(read_bytes),0), "
        "coalesce(sum(writes),0), coalesce(sum(write_bytes),0), "
        "coalesce(sum(hits),0), coalesce(sum(evictions),0), coalesce(sum(extends),0), "
        # Latency columns: only meaningful with track_io_timing=on, which the bench
        # sets for every arm. They separate "the device got slower" from "the CPU
        # got slower" -- the measurement window G lacked (see digest-and-variance.md
        # section 2.8). read_time/write_time/writeback_time/fsync_time are ms.
        "coalesce(sum(read_time),0), coalesce(sum(write_time),0), "
        "coalesce(sum(writeback_time),0), coalesce(sum(fsyncs),0), "
        "coalesce(sum(fsync_time),0) "
        "from pg_stat_io"
    ),
    # Version-proof: PG18 dropped the wal_write*/wal_sync* columns, so the whole
    # row is exported as JSON rather than named column by column.
    "stat_wal": "select to_jsonb(w)::text from pg_stat_wal w",
    "checkpointer": (
        "select num_timed, num_requested, num_done, buffers_written, "
        "write_time, sync_time from pg_stat_checkpointer"
    ),
    "database": (
        "select blks_read, blks_hit, xact_commit, tup_returned, tup_fetched "
        "from pg_stat_database where datname='bidb'"
    ),
    "user_tables": (
        "select n_tup_ins, n_tup_upd, n_tup_del, n_dead_tup, n_live_tup, "
        "autovacuum_count, autoanalyze_count from pg_stat_user_tables "
        "where relname='aggregated_data'"
    ),
    "user_indexes": (
        "select to_jsonb(i)::text from pg_stat_user_indexes i "
        "where relname='aggregated_data' order by indexrelname"
    ),
    "aggregate_rows": (
        "select (select count(*) from aggregated_data), "
        "(select count(*) from dashboards)"
    ),
    "arm_state": (
        "select current_setting('log_min_duration_statement'), "
        "current_setting('track_io_timing'), "
        "current_setting('pg_stat_statements.track'), "
        "current_setting('shared_preload_libraries'), "
        "current_setting('server_version'), "
        "current_setting('shared_buffers'), "
        "current_setting('work_mem'), "
        "current_setting('max_wal_size')"
    ),
    "stats_reset": (
        "select coalesce(stats_reset::text, 'never') from pg_stat_database "
        "where datname='bidb'"
    ),
    "settings": (
        "select current_setting('shared_buffers'), current_setting('work_mem'), "
        "current_setting('max_wal_size'), "
        "current_setting('log_min_duration_statement'), "
        "current_setting('server_version')"
    ),
    "payload_width": (
        "select count(*), avg(pg_column_size(dims))::int, max(pg_column_size(dims)), "
        "avg(pg_column_size(metrics))::int, max(pg_column_size(metrics)), "
        "avg(pg_column_size(metrics - '__mkobi_coverage'))::int "
        "from aggregated_data"
    ),
}


def _legacy_psql(sql: str) -> list[list[str]]:
    completed = subprocess.run(  # noqa: S603 - fixed argv, read-only query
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
        timeout=600,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(completed.stderr.strip() or "psql failed")
    rows = [
        line.split("|") for line in completed.stdout.splitlines() if line.strip() != ""
    ]
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Snapshot the bench database.")
    parser.add_argument("--phase", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)

    document: dict[str, object] = {
        "schema": "mkobi.t24.pg_snapshot/1",
        "phase": args.phase,
        "recorded_utc": datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "results": {},
        "errors": {},
    }
    for name, sql in QUERIES.items():
        try:
            document["results"][name] = _psql(sql)  # type: ignore[index]
        except Exception as exc:  # noqa: BLE001 - reported, never hidden
            document["errors"][name] = repr(exc)  # type: ignore[index]

    path = Path(args.out)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, indent=2, default=str), encoding="utf-8")
    print(f"{path} rows={document['results'].get('rows')} errors={list(document['errors'])}")  # type: ignore[union-attr]
    return 0 if not document["errors"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
