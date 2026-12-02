# B1: what the statement log actually contains

Written 2026-11-30 after Task 3 of the T2.4 closing window. Read-only: one parse of
`.ai/tmp/t24-evidence/B1/db.log` plus the run's own evidence files. No stack was
started and no production code was changed. Parser: `.ai/tmp/t24-evidence/t24-timing/b1_statements.py`.

## Verdict

**B1's "48.8 s of server statement time" is the server time of the run's last
131 s, not of the run.** The full-run client/server split **cannot be obtained
from this evidence**, and the 110 ROLLBACKs / 31.1 s pair is not in the artefact.

## 1. The log is truncated by Docker's log driver

| fact | value |
|---|---|
| log driver of this daemon | `local` (default `max-size` 20 MB, `max-file` 5 → 100 MB total) |
| `B1/db.log` size | 107,687,233 B (= 102.7 MiB, i.e. the rotated tail) |
| first line of the file | a **mid-JSON continuation** of a `Parameters:` body — the head was discarded |
| records' time span | 09:51:59.012 → 09:54:09.965 UTC = **130.95 s** |
| B1 run | started 09:21:59Z, `T_e2e` 1,790.985 s, finished 09:58:24Z |

So `db.log` retains **7.3 % of the run**, and it is its fastest tail.

## 2. Consequences for the two published numbers

| claim | what the artefact supports |
|---|---|
| "2,712 statements logged" | 2,702 duration records — but for **131 s**, not 1,791 s |
| "48.8 s total server statement time" | 48.812 s **inside that 131 s window** = 37 % of the window, not 2.7 % of the run |
| "893 writes" (client) | the log holds **13** `INSERT INTO aggregated_data` executes (1 bind + 1 execute per flush, extended protocol) |

Per-statement shape in the retained window: the publication INSERT is
`execute … jsonb_to_recordset($2::JSONB) … ON CONFLICT` at **mean 188.7 ms**
(7 executes, p50 175.6, p90 331.7, max 340.1 ms server-side; 300 ms if the bind
is added). 893 flushes × 189 ms ≈ **169 s**, and that is a **lower bound**: the
retained window is the part of the run in which the worker sustained ≈9,450
rows/s against a run average of 3,972 rows/s. Stated as a bound, not as the split.

## 3. The ROLLBACKs are the API's read sessions, not the writer's

| pid | records | span | statements |
|---|---|---|---|
| 250 | 2,273 | 09:51:59–09:52:10 | worker publication connection: 13 INSERT, 137 `UPDATE ingestion_batches` (renewals) |
| 1135 | 276 | 09:52:01–09:54:09 | dashboard reads: 7 × `SELECT count(*)` at 2.1–3.3 s + 18 `ROLLBACK` |
| 100 | 102 | 09:51:59–09:52:54 | auth/API requests: 16 `BEGIN`, 11 `ROLLBACK`, `SELECT … users` |
| 3180 | 51 | 09:52:11–09:54:09 | API requests: 11 `BEGIN`, 11 `ROLLBACK` |

* `ROLLBACK`: **40 records, Σ 0.071 s, mean 1.78 ms, max 47.59 ms**, pids 100/1135/3180 — **zero on the worker's connection**.
* `BEGIN`/`ROLLBACK` pair around one or two SELECTs per HTTP request: this is the
  app's per-request session teardown, i.e. **read-only transactions being
  discarded**, not failed writes and not an artefact of the psql client
  container (`bench/db.py` never appears in the log: it is a separate container
  and its statements were issued outside the run).
* The earlier "110 ROLLBACKs / 31.1 s" is arithmetically impossible: it implies
  283 ms per ROLLBACK against a measured max of 47.6 ms, and 110 > the 40 in the
  whole retained window. It is a parsing artefact of the pre-fix reader:
  PostgreSQL logs **one duration record per protocol phase** (`parse`, `bind`,
  `execute`) and wraps a long statement over several physical lines, so a
  prefix-less multi-line parse both misses records and mis-attributes the
  `Parameters:` bodies. The parser must be anchored on
  `^db-1  \| <ts> UTC \[<pid>\] <LEVEL>:  duration: …` and ignore every
  continuation line.

## 4. What a valid split needs (for the next instrumented run)

1. `pg_stat_statements` exported in `fingerprint.json` (`track = all`) — the only
   whole-run server-side total that survives log rotation. Arm I already turns it
   on; `pg_snapshot.py` must select it, and B1's `pg-after.json` does not carry it.
2. Or `db` logging to `log_destination = csvlog` into a named volume, which no
   driver rotates; or `logging.options.max-size` raised above the run's volume
   (B1 produced ≈0.82 MB/s, so a 2,100 s run needs >1.7 GB).
3. And a check: `count(execute … INSERT INTO aggregated_data) == flush_count`
   (893), which would have failed closed on B1 instead of producing a ratio.
