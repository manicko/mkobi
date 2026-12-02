# 203 — Does a 16,000-row managed write beat 8,000 on retained data?

Owner of the decision: Codex. Executor: DeepSeek V4.1 Flash. Milestone P12. Research only: no
production, test, schema, migration, dependency, configuration or documentation file was changed, and no
reference system was touched. Deliverable of task 203 (archived byte-identically with this report) as
`.ai/tasks/done/203-test-larger-managed-writes-on-retained-data_DONE.yaml`. Audit:
`.ai/tmp/203-audit/audit-203.md`. Pre-registration: `.ai/tmp/203/preregistration.md`.

> **Verdict in one paragraph.** Doubling the managed write ceiling from **8,000 to 16,000 rows** on the
> retained path does exactly what it promises to the round trips — **75 → 39 storage statements** and
> **669 → 633 lease statements** — and buys nothing measurable. **Temporary bytes are byte-identical**
> (584,526,604 B in all four arms: the same two sub-threshold tail statements are the only ones that do
> not spill), **WAL is within ~1.5 %** (arm means 2.9774 → 2.9833 GB, **+0.20 %**), and **arm-mean server
> execute is 1.80 % higher at 16,000, so the pre-registered change is −1.80 % (it needs ≥ +5 %)**. The two
> pair deltas **disagree in sign** — `S_P1 = −13.04 s`, `S_P2 = +7.05 s` — against a `V` of **22.41 s**
> dominated by one slow 16,000 sample; both pre-registered clauses therefore fail and the credible-signal
> boolean is false.
> **Keep the 8,000-row ceiling.** The conditional gates (baseline, fresh-insert regression, failure
> settlement) were **not triggered** and were not run, so a real-worker terminal-`failed` settlement
> after a successful candidate flush remains untested by 203 and 200's `preparing` boundary stands.

---

## 0. What was asked, and what this closes

Task 200 measured the retained path once per ceiling and reported an **18.03 s reversal against the
smaller write** — the 4,000-row arm was slower (A_ret 127.577 s vs B_ret 145.604 s) — of which **9.33 s
sat in the reader residual** and the WAL difference (+25.7 %) could not be separated from one extra
checkpoint. It recorded that reversal as **suggestive, not established**, and named the next unit: *a
paired, reversed retained-table test at 16,000 rows with `wal_records`/`wal_fpi`/`wal_buffers_full` and
the checkpoint count inside each window* (200 §9, §12). Task 203 is that unit and nothing else: four
retained publications, one fixed artifact, the same host, the same decision rule fixed before the first
campaign container (one disclosed identity-only container preceded it; see
`.ai/tmp/203/preregistration.md` §Disclosure).

## 1. Identity

| Item | Value |
| --- | --- |
| Revision | `b0d71cb80f91c7883cb079e5eca64266f2e5f2a6` (`feat/react`). `git diff --stat 3859bcad..HEAD -- src alembic alembic.ini` is **empty**, so the measured source is task 200's measured source |
| Image | `mkobi/203-probe:b0d71cb8` = `sha256:721e491af0a699bef4709f296e9ab36e225fc2fef9c343419df561037dec07a9`, `FROM mkobi/codex-review:182` (`sha256:66bed9e11b42…`, Python 3.12.15) + `COPY` of `git archive HEAD src alembic alembic.ini` |
| Source identity (CRLF/LF trap) | `git archive` emits **CRLF** on this checkout; the working tree is **LF**. Seven modules hashed **inside the image**: `ingestion_batch_worker.py bc09234a…`, `package_batch.py 07812735…`, `manager.py 6f3a04b2…`, `ingestion_batch_repo.py d3643901…`, `ingestion_batch_service.py 89fdfbf1…`, `theiss/preprocessing.py a3b1e605…`, `theiss/metrics.json f6c47923…` — equal to task 200's recorded CRLF hashes. The working-tree LF bytes (`548b25ac…` for the worker) are **not** the measured bytes |
| Pinned artifact | `.ai/tmp/203/artifact-fixed/` — `prepared_sha256 73ad64438a4a6b79ea3cf0bc79b06cfce0318c1303fa8237d5a4a1921d0defed`, **585** manifest-listed parts / **114,771,399 B**, **571,683** aggregate rows, 11 graphs, 2 members, generation 1, 122 incoming dates. Every part's SHA-256 and size re-verified before and after the campaign |
| 187 inputs | `data_table_20261023-114606_18.csv.gz` 10,079,750 B `5bf0f7c377767c1d…`; `…_19.csv.gz` 9,470,501 B `38add8e083eb27e6…` |
| Database | `postgres@sha256:3725f4e2499eef5134592b3b4ab79a543ed7f8e533b05b5b637af926630f6650` = **PostgreSQL 18.6**, `--cpus 2 --memory 2g --memory-swap 2g`, container `mkobi-203-db`, label `mkobi.task=203` |
| DB settings (measured) | `shared_buffers=128 MB`, **`work_mem=4 MB`**, `temp_buffers=8 MB`, `maintenance_work_mem=64 MB`, `effective_cache_size=4 GB`, `fsync=on`, `synchronous_commit=on`, `full_page_writes=on`, `wal_level=replica`, `wal_compression=off`, `max_wal_size=1 GB`, `min_wal_size=80 MB`, `checkpoint_timeout=300 s`, `checkpoint_completion_target=0.9`, `max_parallel_workers_per_gather=2`, `jit=on`, `autovacuum=on`, `track_counts=on`, `stats_fetch_consistency=cache`, **`log_checkpoints=on`**; diagnostic-only additions `log_min_duration_statement=0`, `log_temp_files=0`, `log_parameter_max_length=0`, `log_line_prefix='%m [%p] '` |
| Schema | Alembic head `000000000005`, recreated per arm. Seven aggregate indexes **after the measured publication (two publications in the recreated database)**, from `receipts/arm-a1.json` `environment`: `aggregated_data_pkey` 25,706,496 B, `dashboard_graph` 8,413,184, `dashboard_graph_audience` 8,609,792, `dashboard_id` 7,987,200, `dims_gin` 33,300,480, `graph_id` 8,216,576, `uq_aggregated_data_dashboard_graph_dims` **347,308,032 B (331.2 MiB)**; `aggregated_data` heap 1,774,755,840 B. After a **single** publication the same indexes were 12,861,440 / 3,842,048 / 4,202,496 / 3,727,360 / 19,374,080 / 3,751,936 / 329,121,792 B (`receipts/dry-run-2.json`), so the difference is the extra publication, not a schema difference |
| Client | project image, **`--cpus 4 --memory 5g --memory-swap 5g`**, loopback-only database, no broker in the measured path. The **probe process sets `POLARS_MAX_THREADS=1`** (inherited from the 200 harness), and it **governs the parquet decode in the measured reader** (`pl.scan_parquet`, `data/processing/package_batch.py:935`, called from the worker's `store_prepared` reader path) — identically in every arm. **Preparation/merge is not in the measured path** in 203 because the artifact is replayed, never prepared |
| Limits | B07 unchanged: 35 members, 16 MiB compressed/member, 384 MiB total compressed, 256 MiB expanded/member, 5 GiB total expanded, 2 GiB intermediate, 20 M aggregate rows, 2400 s job timeout; `chunk_rows=2000`, `execution_lease=120 s`, `heartbeat=20 s`, `statement_timeout=30 s`, `lock_timeout=5 s`, pool `10/20` |
| Write bound | `StorageManager.ROWS_PER_STATEMENT = 65535 // 4 = **16,383**`; the harness asserts `ceiling < 16,383` itself, because the import-time guard cannot see a runtime assignment |
| Broker | owned `redis:7.4-alpine`, upload rate limiter only, outside every measured interval |

## 2. Method — the fixed artifact, the retained recipe, one variable

**Fixed input.** One preparation, captured by task 200 and replayed: every arm re-homes the same 585
parquet parts into its own execution namespace (`generations/<gen>/<token>/`), rewriting only
`reference`/`generation`/`token` and each graph's UUID for the new dashboard. Every dims/metrics value
is untouched byte for byte, and `rehome` verifies each copied part's SHA-256.

**Retained recipe per arm** (D2): recreate `bidb_test_203probe` and apply Alembic head → build one
dashboard and apply the Theiss package → **one unmeasured publication of the pinned artifact at the
stock 8,000 ceiling** (revision 1) → upload a **new** batch of the same two members through the real
service → real `claim_execution` + `start_member` + `record_prepared_member` against the re-homed
artifact → real `publish_prepared` that stops at `await_confirmation` (stored `warning_revision` read) →
real `repo.confirm_load` (generation 2, new `job_id`) → re-claim → **the single measured publication at
the arm ceiling**. The seed is *logically* identical in every arm, not physically: new dashboard and
graph UUIDs, new relfilenodes, different page fill and LSN by construction.

**One process per arm.** Each arm is its own `docker run --rm … --spec <arm>`, so
`PUBLICATION_ROWS_PER_WRITE` cannot leak between arms and the RSS peak is per arm. Strict order
`a1 → b1 → b2 → a2`, no overlap, one load-generating step at a time. **"All arms" means these four
measured arms**, which share the byte-identical artifact. The failure gate, had it been triggered, would
have run through the production `run_ingestion_batch`, which always re-prepares, so its prepared bytes
would *not* have been byte-identical; AC1's "identical prepared artifact … in all arms" is therefore read
as the four measured arms, and the reading is disclosed rather than implied (D1, audit M2).

**The only experimental variable** is `mkobi.workers.ingestion_batch_worker.PUBLICATION_ROWS_PER_WRITE`
(read once at the top of `store_prepared`), set to the arm ceiling in the probe process. No production
file is edited.

**Instrumentation boundaries (D4), identical in every arm.** One inclusive interval: entry to
`publish_prepared` → after the last flush/`complete_publication`, one transaction, one COMMIT. Disjoint
parts: Σ flush (wrapped `StorageManager.save_aggregates`, inclusive), Σ reader/row construction (the
per-chunk await in `store_prepared`: thread handoff + parquet decode + `aggregate_record`/coverage +
the JSON-safe projection inside the reader thread), Σ lease renewals, Σ other statements, and the
residual (`wall − named`). **The graph-ownership SELECT runs inside `save_aggregates`, so it is inside
`flush_s`**; the harness records it as `flush_internal_statement_s` for corroboration only and never
adds it again. The reader boundary is a thin `asyncio.to_thread` proxy bound to the worker module; the
per-chunk `next_chunk` duration is recorded separately.

**Counters.** Autocommit admin connection, `SELECT pg_stat_force_next_flush()`, 1.6 s settle, read at
start+1.6 s and end+1.6 s. `pg_stat_database` temp, `pg_stat_user_tables` tuple deltas, all of
`pg_stat_wal` (`wal_records`, `wal_fpi`, `wal_bytes`, `wal_buffers_full`, `stats_reset`),
`pg_current_wal_lsn()` before/after, all of `pg_stat_checkpointer` (six counters plus `stats_reset`).

**Comparable retained starting state.** The database is recreated per arm, so the pre-window counters are
identical in all four arms by construction and by measurement: `temp_files = 74`, `temp_bytes =
1,346,652,940 B` immediately before each measured window. That state decomposes exactly from the log:
the seed publication's own spill **584,526,604 B in 73 files** (the same per-statement pattern as any
8,000-row publication of this artifact) plus the seed's `verify()` payload query **762,126,336 B in 1
file** — 73 + 1 = 74 files and 584,526,604 + 762,126,336 = 1,346,652,940 B. On the other side of the
window the arm's `verify()` queries spill the same order of magnitude again (762,216,448–762,241,024 B in
three files, 18 s after every window end), and never enter the window. Consequently the measured `temp_bytes`
delta of 584,526,604 B is exclusively the measured publication's own spill, which the per-statement
attribution confirms independently (`temp_bytes_logged` equals the delta to the byte in every arm).

**Initial checkpoint and WAL position.** The cluster persisted across the four arms, so the starting
position was not identical: the completed-checkpoint counter at each measured window start was
**8 / 20 / 33 / 45** (A1/B1/B2/A2) and the starting LSN was `1/2B8F9468`, `2/B4BA4000`, `4/47232AF8`,
`5/CEC06000`. A physically identical checkpoint/WAL starting position is not achievable without recreating
the cluster (a container restart), which would change more of the environment than it equalizes. The
comparable quantities are therefore the checkpoint **events inside** each window (5 starts and 5
completions in every arm) and the per-arm deltas, not the absolute counters.

**Log attribution.** `log_min_duration_statement=0` makes every statement appear as
`duration: … ms  execute …: SQL`; the analysis selects `execute` lines whose SQL starts
`INSERT INTO aggregated_data`, inside `[started_at, ended_at]` from the arm's own receipt.
`log_temp_files=0` emits one `temporary file: … size N` line immediately **before** the statement's
duration line, which is what makes per-statement spill attribution exact (0 unmatched files in all four
arms). Checkpoint events come from the log slice (`checkpoint starting:` / `checkpoint complete: wrote
N buffers (P%)`), and the view is corroboration (D6).

**Explicitly not run.** No `full` preparation (the harness has no such path, so the pinned artifact
cannot be overwritten); no fresh-insert A/B (D9); no failure gate (D10); no stock retained-import
baseline (D8); no 35-member replay; no extra arm, substitute arm or reordering; no A/A control at the
same ceiling.

## 3. Samples

| arm | ceiling | measured window (UTC) | wall s |
| --- | ---: | --- | ---: |
| A1 | 8,000 | 20:06:49.899 – 20:09:05.573 | 134.077 |
| B1 | 16,000 | 20:12:51.986 – 20:15:20.701 | 147.116 |
| B2 | 16,000 | 20:19:14.942 – 20:21:21.247 | 124.706 |
| A2 | 8,000 | 20:25:03.096 – 20:27:16.454 | 131.760 |

Every arm published the same 571,683 rows through one transaction; each is a real `ON CONFLICT DO
UPDATE` against keys the seed had already published (revision 1 → measured revision 2).

## 4. Gates and equivalence

### 4.1 D11 gate table (every gate, every arm)

| gate | A1 | B1 | B2 | A2 |
| --- | --- | --- | --- | --- |
| published rows = 571,683 | ✓ | ✓ | ✓ | ✓ |
| `n_tup_ins = 0` | ✓ | ✓ | ✓ | ✓ |
| `n_tup_upd = 571,683` | ✓ | ✓ | ✓ | ✓ |
| payload digest `bea291b6…` | ✓ | ✓ | ✓ | ✓ |
| options 136 rows / `88862632…` | ✓ | ✓ | ✓ | ✓ |
| `published_revision = 2` | ✓ | ✓ | ✓ | ✓ |
| batch `completed` | ✓ | ✓ | ✓ | ✓ |
| both members `completed` | ✓ | ✓ | ✓ | ✓ |
| per-flush invariants ok | ✓ | ✓ | ✓ | ✓ |
| statements = 75 / 39 (mechanical) | ✓ 75 | ✓ 39 | ✓ 39 | ✓ 75 |
| artifact re-verified in process | ✓ | ✓ | ✓ | ✓ |
| residual ≥ −0.05 s and named ≤ wall + 0.05 | ✓ | ✓ | ✓ | ✓ |
| WAL non-zero, no `stats_reset` moved | ✓ | ✓ | ✓ | ✓ |
| seed: revision 1, batch completed, `bea291b6…` | ✓ | ✓ | ✓ | ✓ |
| arm-mean host load within 2× the campaign median | ✓ | ✓ | ✓ | ✓ |

No arm was labelled invalid; no arm was replaced or reordered; the schedule is closed.

### 4.2 Per-arm recorded quantities

| | A1 (8,000) | B1 (16,000) | B2 (16,000) | A2 (8,000) |
| --- | ---: | ---: | ---: | ---: |
| **wall s** | **134.077** | **147.116** | **124.706** | **131.760** |
| Σ flush | 67.891 | 78.182 | 64.494 | 67.553 |
| Σ reader/row construction | 59.236 | 61.575 | 53.229 | 57.227 |
| Σ lease | 1.328 | 1.650 | 1.535 | 1.364 |
| Σ other statements | 0.832 | 0.739 | 0.775 | 0.705 |
| flush-internal (inside flush) | 0.056 | 0.032 | 0.030 | 0.053 |
| **residual** | **4.791** | **4.970** | **4.673** | **4.910** |
| residual share | 3.57 % | 3.38 % | 3.75 % | 3.73 % |
| reader share of wall | 44.18 % | 41.86 % | 42.68 % | 43.43 % |
| statements (expected) | 75 (75) | 39 (39) | 39 (39) | 75 (75) |
| rows / statement | 7,622.4 | 14,658.5 | 14,658.5 | 7,622.4 |
| slowest flush (rows) | 1.402 s (8,000) | 4.479 s (16,000) | 2.253 s (16,000) | 1.327 s (8,000) |
| flush median | 0.914 | 2.053 | 1.784 | 0.917 |
| lease calls | 669 | 633 | 633 | 669 |
| tuple deltas (`ins` / `upd` / `hot_upd`) | 0 / 571,683 / **166** | 0 / 571,683 / **166** | 0 / 571,683 / **166** | 0 / 571,683 / **166** |
| pre-window temp state (seed spill + seed verify) | 1,346,652,940 / 74 | 1,346,652,940 / 74 | 1,346,652,940 / 74 | 1,346,652,940 / 74 |
| `checkpoint_num_done` at window start | 8 | 20 | 33 | 45 |
| starting LSN | `1/2B8F9468` | `2/B4BA4000` | `4/47232AF8` | `5/CEC06000` |
| temp bytes / files | 584,526,604 / 73 | 584,526,604 / 37 | 584,526,604 / 37 | 584,526,604 / 73 |
| bytes / temp file | 8,007,214 | 15,798,016 | 15,798,016 | 8,007,214 |
| `wal_bytes` | 2,983,410,696 | 2,994,777,438 | 2,971,762,587 | 2,971,397,501 |
| `wal_records` | 6,030,306 | 6,028,756 | 6,028,194 | 6,028,563 |
| `wal_fpi` | 210,760 | 212,517 | 209,412 | 209,203 |
| `wal_buffers_full` | 187,851 | 198,410 | 199,841 | 180,856 |
| WAL B / row | 5,218.6 | 5,238.5 | 5,198.3 | 5,197.6 |
| checkpointer request/done (view) | 5 / 5 | 5 / 5 | 5 / 5 | 5 / 5 |
| checkpoint starts / completes (log) | 5 / 5 | 5 / 5 | 5 / 5 | 5 / 5 |
| checkpoint buffers written (view) | 13,475 | 18,879 | 13,997 | 12,830 |
| largest single checkpoint (buffers, % shared_buffers) | 4,449 (27.2 %) | **9,388 (57.3 %)** | 5,143 (31.4 %) | 4,061 (24.8 %) |
| server execute Σ | 39.319 | 44.553 | 35.734 | 39.546 |
| server bind Σ | 8.127 | 11.861 | 8.958 | 7.659 |
| execute median per statement | 505.5 ms | 1,158.6 ms | 955.5 ms | 537.3 ms |
| RSS start / after / peak (KiB) | 214,444 / 198,892 / **239,464** | 216,840 / 257,220 / **320,376** | 217,096 / 247,644 / **309,816** | 215,312 / 199,372 / **239,088** |
| process CPU s | 65.76 | 68.67 | 60.23 | 64.43 |
| host load mean / p90 / max (16 CPUs) | 0.1813 / 0.243 / 0.336 | 0.1810 / 0.241 / 0.407 | 0.1805 / 0.241 / 0.617 | 0.1804 / 0.241 / 0.405 |

`wal_buffers_full` is a cluster-wide counter and the cluster holds one database, so it is the
publication's own; `temp_bytes`/`temp_files` and the tuple counters are read for the test database only.

### 4.3 AC1 — the same keys, updated, not inserted

| evidence | value (identical in all four arms) |
| --- | --- |
| rows | 571,683 |
| payload digest `md5(string_agg(md5(dims‖metrics), '' ORDER BY chart, dims))` | `bea291b6254b77f322de00a2f78b365a` |
| Σ `octet_length(dims::text)` / `octet_length(metrics::text)` | 157,860,310 / 319,418,379 |
| per-chart rows | 45,788 × 6, 47,142, 47,745, 52,362, 65,961, **83,745** (sum 571,683) |
| coverage | 571,683 rows with `__mkobi_coverage`; 571,683 with both `SalesRtgPerSum`/`StandSalesRtgPerSum`; 0 null `SalesRtgPerSum`; 32,253 zero `RtgPerSum` |
| options | 136 rows, digest `8886263235064693d3325eb489e928c7` |
| tuple deltas | `n_tup_ins 0`, `n_tup_upd 571,683`, **`n_tup_hot_upd 166`** (the measured value; the earlier text of this table wrongly said 0) |
| revision | `published_revision 2`, `status compatible`, `confirmed_revision 1` |

**Key projection, stated exactly.** Dashboard and graph UUIDs differ per arm by construction; the four
dashboards were `1f48daca…`, `3f65713a…`, `34e8cfd0…`, `6253730b…` and each batch was claimed at
generation 2. The stable identity is therefore `(graphs.name, dims::text)`, which is exactly what the
digest covers: `md5(dims::text ‖ '|' ‖ metrics::text)` per row, ordered by `(chart, dims)`. Byte-equal
digests and byte-equal dims/metrics lengths across four different dashboards are the proof that the
fixture updated the same keys; `n_tup_ins = 0` is the proof that nothing was inserted. The conflict
target is the expression unique index on `(dashboard_id, graph_id, ((dims)::text))`.

**Seed comparability.** In every arm the unmeasured seed published 571,683 rows at `published_revision
1`, batch `completed`, digest `bea291b6…`, and the measured arm then confirmed generation 2
(`warning_revision 1`, `confirmed: true`). The seed is one code path at the stock 8,000 ceiling in every
arm.

**Comparable retained starting state, measured.** Immediately before each measured window the counters
were identical in all four arms — `temp_files = 74`, `temp_bytes = 1,346,652,940 B` — and that state is
fully accounted for by the seed: the seed publication's own spill (584,526,604 B in 73 files) plus the
seed `verify()` query (762,126,336 B in one file), 73 + 1 = 74 and 584,526,604 + 762,126,336 =
1,346,652,940. Because the measured window's own logged spill equals its `pg_stat_database` delta to the
byte in every arm (`temp_bytes_logged` = 584,526,604, 73/37 files), no part of the measured delta comes
from the seed, the verification queries, autovacuum or anything else. The measured `n_tup_hot_upd` delta
is **166** in every arm; the report records the value and does not attribute a mechanism to it.

**One receipt artefact, not a gate.** The seed is unmeasured by D2, so the ledger is inactive during it;
`probe203.py` nevertheless computed `flush_invariants` for the seed record, which therefore reports
`0 statements / ok=false` in every arm receipt. It is inapplicable, no gate and no rule input reads it,
and the raw receipts are left unedited. `receipts/analysis.json` labels the seed
`publication_measured: false`.

## 5. Decomposition

Per arm the parts are disjoint and close to the wall:

| | A1 | B1 | B2 | A2 |
| --- | ---: | ---: | ---: | ---: |
| flush + reader + lease + other | 129.287 | 142.146 | 120.033 | 126.850 |
| residual | 4.791 | 4.970 | 4.673 | 4.910 |
| wall | 134.077 | 147.116 | 124.706 | 131.760 |
| closure error | 0.000 | 0.000 | 0.000 | 0.000 |

**Pairs, `Δ = 16,000 − 8,000`** (so a negative Δ is a 16,000 advantage; this is the opposite sign of the
pre-registered `S`):

| pair | Δwall | Δflush | Δreader | Δlease | Δother | Δresidual | Δserver execute | Δserver bind | parts sum | closure |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| P1 = B1 − A1 | **+13.039** | +10.290 | +2.340 | +0.323 | −0.093 | +0.179 | +5.234 | +3.734 | +13.039 | 0.000 |
| P2 = B2 − A2 | **−7.054** | −3.059 | −3.998 | +0.171 | +0.069 | −0.237 | −3.812 | +1.298 | −7.054 | 0.000 |

The two pairs do not agree on the sign, and inside each pair the movement is carried by different parts:
P1 pays **+10.29 s of flush** and **+5.23 s of server execute**, P2 saves 3.06 s of flush and 4.00 s of
reader. The lease term moves by +0.17 to +0.32 s *despite* 36 fewer lease statements, which is host noise
on a ~1.3 s term, not a ceiling effect. `Δother` is small and changes sign.

**The reader/row-construction term** is 44.2 / 41.9 / 42.7 / 43.4 % of the wall and is the largest single
part in every arm; **it did not fall with fewer statements** (arm means 58.23 s at 8,000 vs 57.40 s at
16,000, a 0.83 s difference inside a 2.3–22.4 s spread). **The residual** (3.4–3.8 % of the wall) contains
the event-loop dict projection, the buffer hand-off and asyncio scheduling; it is reported, not
distributed.

## 6. Temp and server execute — a threshold that 16,000 does not cross

The temp mechanism is now measured per statement, not inferred. `log_temp_files=0` produced one record
per spilling statement, and attribution to the next `INSERT` execute of the same pid matched **every**
record (0 unmatched in all four arms):

| | A1 | B1 | B2 | A2 |
| --- | ---: | ---: | ---: | ---: |
| statements that spilled | 73 of 75 | 37 of 39 | 37 of 39 | 73 of 75 |
| statements that did not spill (rows) | **1,961; 3,745** | **1,961; 3,745** | **1,961; 3,745** | **1,961; 3,745** |
| spilling rows | 565,977 | 565,977 | 565,977 | 565,977 |
| spill bytes | 584,526,604 | 584,526,604 | 584,526,604 | 584,526,604 |
| bytes per spilling row | 1,032.774 | 1,032.774 | 1,032.774 | 1,032.774 |
| bytes per spilling statement | 8,007,214 | 15,798,016 | 15,798,016 | 8,007,214 |
| implied tuplestore threshold (rows at 4 MB) | 4,061 | 4,061 | 4,061 | 4,061 |

**So the identical 584,526,604 B is explained, and it is not a coincidence.** The only statements under
the ~4 MB `work_mem` threshold are the two tails of 1,961 and 3,745 rows (the threshold estimate of
4,061 rows is consistent with 4,362 spilling and 3,745 not). Both ceilings keep exactly those two tails,
so the spilling row count is identical (565,977) and the spill is identical by construction; only the
*file count* halves and the *file size* doubles. Task 200's 4,000-row arm showed the opposite move
(584,526,604 → 342,876,204 B, −41.34 %, 73 → 82 files) because 66 of its 148 half-size statements fell
under the threshold. **Upward from 8,000 there is no threshold to cross**, so the earlier 41 % saving
does not generalise in either direction — it was a property of crossing 4 MB, not of write size.

Server execute follows the same shape: per-row execute is **68.98 µs at 8,000** and **70.22 µs at 16,000**
(arm means 39.432 s vs 40.143 s over 571,683 rows), and per-statement execute doubles with statement size
(0.526 s → 1.029 s). **Fewer round trips therefore buy nothing measured:** the fixed per-statement cost
that 200 priced at ≈17.4 ms (bind + encoding + lease) is not visible as a saving, because the statement
is bound with 1.55–2× more parameters and the larger bind/execute dominate. The measured change is
**1.80 % more server execute at 16,000** — the pre-registered change `100 × (E_8000 − E_16000)/E_8000` is
**−1.80 %** and clause (b) needs ≥ +5 % — not a saving.

## 7. WAL and checkpoints — the 200 confounder is now matched

| | A1 | B1 | B2 | A2 |
| --- | ---: | ---: | ---: | ---: |
| `wal_bytes` | 2,983,410,696 | 2,994,777,438 | 2,971,762,587 | 2,971,397,501 |
| `wal_records` | 6,030,306 | 6,028,756 | 6,028,194 | 6,028,563 |
| `wal_fpi` | 210,760 | 212,517 | 209,412 | 209,203 |
| `wal_buffers_full` | 187,851 | 198,410 | 199,841 | 180,856 |
| WAL B/row | 5,218.6 | 5,238.5 | 5,198.3 | 5,197.6 |
| checkpoints started / completed inside the window (log) | 5 / 5 | 5 / 5 | 5 / 5 | 5 / 5 |
| `num_requested` / `num_done` (view) | 5 / 5 | 5 / 5 | 5 / 5 | 5 / 5 |
| checkpoint buffers written (view) | 13,475 | 18,879 | 13,997 | 12,830 |
| largest checkpoint completed inside the window | 4,449 (27.2 %) | **9,388 (57.3 %)** | 5,143 (31.4 %) | 4,061 (24.8 %) |

Arm means: **≈ 2.9774 GB at 8,000** vs **≈ 2.9833 GB at 16,000**, i.e. **+5,865,914 B
(+0.20 %)**, with `wal_records` and `wal_fpi` flat (−0.02 % and +0.47 %). The log and the view agree on
**5 starts and 5 completions in every arm**; the log is authoritative for events (D6). One caveat on the
view: it credits a whole checkpoint's `write_time` at completion, so an event that started before the
window contributes its full write time inside it — which is why the summed `write=` per window
(145.9–162.3 s) can exceed the window's own wall. Counts, not summed write time, are the comparable
quantity.

**This removes the checkpoint-count confounder from the 16,000 comparison, and only from it.** In task
200, A_ret/B_ret had 4 vs 5 checkpoints inside the window and WAL +25.7 %, so that pair's extra WAL could
not be separated from full-page-write amplification. Here both of 203's ceilings produce **5/5**
checkpoints in both pairs with **flat WAL** (+0.20 %), so **the upward comparison is free of a
checkpoint-count difference**. It does **not** retroactively resolve 200's 4,000-vs-8,000 pair, which
still has its own 4-vs-5 counts and would need its own reversed retained pair (or an A/A control) to
separate.

The view's `buffers_written` is larger than the sum of the log's completed-checkpoint `wrote N buffers`
lines (e.g. 13,475 vs 10,439 in A1) because the view also counts buffers written incrementally by
checkpoints still in progress at the read and by a checkpoint running past the window, while the log
reports one final figure per **completed** event. The two agree on what matters here — the number of
events — and the log remains authoritative for events (D6).

**B1, however, is contaminated by one event.** The slow 16,000 sample (147.116 s) is the only arm whose
early checkpoint wrote **9,388 buffers = 57.3 % of `shared_buffers`**, 1.83× B2's 5,143 (31.4 %), and it is
also the arm with the largest server bind (11.861 s vs 8.958 s) and the larger execute (44.553 s vs
35.734 s). **With n = 2 this design cannot separate the ceiling from that event**, and the report does not
try: the pair that contains B1 is the pair whose delta is negative for the candidate.

## 8. Decision — the rule, field by field

Copied from `.ai/tmp/203/preregistration.md` §2 (D7 verbatim, written before the first campaign container;
one disclosed identity-only container preceded it — see the pre-registration's §Disclosure):

> *Credible publication signal* iff both pair deltas are positive (`S_P1 > 0` and `S_P2 > 0`) **and** at
> least one of: (a) both pair deltas exceed `V`, or (b) server execute falls by ≥ 5 % at 16,000 with the
> per-statement fixed cost accounted for.
>
> **Recommend changing the ceiling** only if the credible signal holds **and** the measured stock
> retained-import baseline (D8) puts the projected end-to-end saving at ≥ about 10 % **and** the
> equivalence gates and the fresh-insert regression (D9) and the failure gate (D10) pass.
>
> **Otherwise keep 8,000**, and state the direction the evidence points in without converting a
> two-sample range into a significance claim.

| field | value | passes? |
| --- | --- | --- |
| `S_P1 = W_A1 − W_B1` | **−13.0386 s** | — |
| `S_P2 = W_A2 − W_B2` | **+7.0535 s** | — |
| `both_pair_deltas_positive` | `false` | **fail** |
| `V_A` (range of the two 8,000 samples) | 2.3175 s | — |
| `V_B` (range of the two 16,000 samples) | 22.4096 s | — |
| `V = max(V_A, V_B)` | **22.4096 s** | — |
| `S_P1 > V` / `S_P2 > V` | `false` / `false` | **clause (a) fails** |
| arm-mean execute change `100 × (E_8000 − E_16000)/E_8000` | **−1.8023 %** | **clause (b) fails** (needs ≥ +5 %) |
| **`credible_publication_signal`** | **`false`** | — |

`V` is a spread indicator from two samples, not a confidence interval, and it is dominated by one B
sample (147.116 s vs 124.706 s). That is worth stating because of what it implies, computed but not spun:

| scenario | `S_P1` | `S_P2` | `V` | both > 0 | clause (a) | clause (b) | credible? |
| --- | ---: | ---: | ---: | --- | --- | --- | --- |
| **as measured (the rule)** | −13.039 | +7.054 | 22.410 | false | false | false | **false** |
| most favourable point (B2), `V` held at the measured 22.410 s | +9.371 | +7.054 | 22.410 | true | false | false | **false** |
| most favourable point (B2), `V` recomputed after deleting B1 (2.317 s) | +9.371 | +7.054 | 2.317 | true | true | false | **true** |
| least favourable point (B1), `V` held at the measured 22.410 s | −13.039 | −15.356 | 22.410 | false | false | false | **false** |

(The recomputed-`V` variant of the last row is also false and is in `receipts/analysis.json`.)

The first convention is the rule-faithful one: D7 defines `V` over "the two 8,000 samples and the two
16,000 samples" that were actually run, and its harness-defect rule forbids excluding a sample after the
fact. Under it, **even the most favourable 16,000 point fails both clauses**, so the verdict does not
depend on the B1 outlier. The third row is recorded because it is the reading that would flip clause (a):
it requires deleting B1 *and* redefining `V` over the remaining samples. It cannot flip clause (b)
(execute is −1.80 %), and it is not the pre-registered test. Both are reported so that neither can be
presented later as "the result".

**Outcome: keep the 8,000-row ceiling.** No implementation is recommended. No 10 % projection is
computed and no stock retained-import baseline was measured, because the pre-registered gate to measure
one (`credible signal` first) never opened. The fresh-insert regression (D9) and the failure gate (D10)
are **not triggered**.

**The conditional clause is therefore untested, and the report says so in the task's own words.** AC2
reads: *"If the candidate shows a credible signal, force failure after a successful candidate flush and
verify the original data/options/revision remain, and the normal worker records terminal failure."* The
condition did not hold, so 203 did not run it. The boundary that remains untested by 203 is precisely the
one 200 could not reach either: **a real-worker terminal-`failed` settlement after a successful candidate
flush** — reachable only through `run_ingestion_batch` with the committed lease still live, and 200's
recorded `preparing` boundary stands unchanged. That gate would also have published its own preparation,
not the pinned artifact (`run_ingestion_batch` always re-prepares), which is why it is a gate and not a
fifth arm and why AC1's "all arms" is read as the four measured arms (§2, D1/audit M2).

**What would change the answer:** (i) a higher-`n` design with an A/A control at the same ceiling and a
pre-registered materiality bound, so that a 1–3 s effect is identified rather than read off a 22 s
two-sample range; or (ii) a mechanism with a bound above the 10 % bar. The **structural levers show no
saving** — temp bytes unchanged at 584,526,604 B, per-row server execute flat at 68.98 → 70.22 µs,
per-statement execute doubling, arm-mean execute −1.80 % — and the 16,000 arm's own execute spread
(35.734–44.553 s; range 8.819 s, 24.7 % of the lower value) makes the wall uninformative rather than
neutral. The only positive movements are second-order and inseparable from host noise at n = 2 — P2's
wall (+7.054 s in the pre-registered sign), P2's 4.00 s reader term and 36 fewer statements — so no
measured quantity establishes a saving that could be projected against the 10 % bar.

## 9. Limits of this evidence

1. **n = 2 per ceiling**, and `V` is a range of two samples, not a variance estimate. `V` is dominated by
   one 16,000 sample; the honest statement is that the wall comparison is underpowered, not that the
   ceiling is neutral.
2. **Host noise is the dominant uncontrolled factor.** The resident stack (app, rq-worker, db, redis,
   frontend, qdrant, two test stacks, buildkit) stayed resident and untouched; per-arm host-load means were
   0.1804–0.1813 of 16 CPUs (p90 0.2409–0.2430, maxima 0.336–0.617). Read absolute seconds as ±25 %, as
   in 200 §10.5; treat any single-pair difference below ~13 s as uninformative.
3. **Per-arm `docker stats` sampling failed.** `run_arm.py` passed `{{.MemPercent}}`, which is not a
   `docker stats` field, so `logs/stats-<arm>-{before,after}.txt` are empty. The fixed template is
   `docker stats --no-stream --format '{{.Name}}|{{.CPUPerc}}|{{.MemUsage}}|{{.MemPerc}}'`. Per-arm load
   is carried by the probe's own `/proc/stat` series, per-arm CPU and RSS, and the cgroup figure below.
4. **DB cgroup memory is saturated, not discriminating.** Campaign-wide `memory.peak` =
   **2,148,208,640 B** against a `memory.max` of 2,147,483,648 B, with `memory.current`
   2,125,512,704–2,125,627,392 B at the two pre-teardown reads (page cache included;
   `receipts/cgroup.json`). That is a statement about the 2 GiB limit, not about the arms, and it is the
   same finding as 200 §10.6.
5. **Checkpoint write size varies by event**, and one completion inside each window belongs to a
   checkpoint started before it; summed `write=` per window is therefore not an in-window cost. Counts
   are; B1's single 9,388-buffer checkpoint cannot be separated from the ceiling with n = 2.
6. **The initial checkpoint and WAL position is not physically identical across arms.** The cluster
   persisted, so `checkpoint_num_done` at each window start was **8 / 20 / 33 / 45** and the starting LSN
   `1/2B8F9468`, `2/B4BA4000`, `4/47232AF8`, `5/CEC06000`. The comparable quantities are the checkpoint
   events inside each window (5/5 everywhere) and the per-arm deltas; a physically identical starting
   position would need the cluster recreated (container restart), which would change more of the
   environment than it equalizes. This phase difference is one candidate mechanism behind B1's 9,388-buffer
   checkpoint — and it is inseparable from the ceiling at n = 2.
7. **`n_tup_hot_upd = 166` in every arm** is recorded as measured. The 166 is ~0.03 % of the 571,683
   updated rows and no mechanism is claimed for it from these receipts.
8. **Instrumentation overhead was not calibrated in-process.** The statement ledger, the serializer
   character counter, the flush timer and the reader proxy are present in **every** arm, so the comparison
   is symmetric, but absolute seconds are inflated relative to an uninstrumented worker by an amount this
   task did not measure.
9. **One artifact, one revision, one fixture.** Theiss shape, 4 measures, 2 pairs, 11 charts, 21.6 stored
   values/row, coverage on 100 % of rows. The spill threshold (≈4,061 rows) is a property of this payload
   width and `work_mem=4MB`.
10. **The seed is logically, not physically, identical.** New dashboard/graph UUIDs, new relfilenodes,
    different page fill, different LSN per arm. The comparability property is the stock 8,000 seed and the
    byte-identical artifact.
11. **WAL counters are cluster-wide.** `pg_stat_wal` and `pg_stat_checkpointer` are cluster-level; the
    cluster holds one database, so this is the publication's own traffic, but it is not per-transaction.
12. **The pinned source directory holds 585 unmanifested extra parquet parts** (not copied into
    `artifact-fixed`, not deleted; `rehome` reads the manifest only). Their purpose is still unknown.
13. **`seed_invariants.ok = false` in every receipt is a reporting artefact** of the unmeasured seed's
    inactive ledger, not a failed gate; no gate and no rule input reads it.
14. **The failure gate and the baseline are untested**, and there is **no A/A control** at the same
    ceiling. Nothing here is a whole-import measurement, a production SLA or a general scaling law.

## 10. Reproduction, artefacts, teardown

Owned resources: network `mkobi-203-net`, containers `mkobi-203-db` (pinned digest) and `mkobi-203-redis`,
all labelled `mkobi.task=203`, plus `mkobi/203-probe:b0d71cb8`. The resident `mkobi-*`, `qdrant`,
buildkit and test stacks were never started, stopped, restarted or attached to.

```powershell
# fixture and image (stage 1)
python .ai/tmp/203/pin_artifact.py
git archive --format=tar HEAD src alembic alembic.ini | tar -x -C .ai/tmp/203/build
docker build --label mkobi.task=203 -t mkobi/203-probe:b0d71cb8 .ai/tmp/203/build
# dry check of the corrected harness, then the fixed schedule, one process per arm
python .ai/tmp/203/create_env.py
python .ai/tmp/203/run_probe.py dry receipts/dry-run-2.json dry-run-2
python .ai/tmp/203/run_arm.py a1
python .ai/tmp/203/run_arm.py b1
python .ai/tmp/203/run_arm.py b2
python .ai/tmp/203/run_arm.py a2
docker logs mkobi-203-db > .ai/tmp/203/logs/db-full.log
python .ai/tmp/203/analyse_arms.py
python .ai/tmp/203/verify_pin_after.py artifact-pin-after-campaign.json
```

Each `run_arm.py` takes one `docker stats` snapshot, launches **one** probe container
(`--spec <arm> --out /receipts/arm-<arm>.json`), snapshots again, and exports the measured window with
`docker logs --since <start> --until <end> mkobi-203-db > logs/db-<arm>.log`.

**Reproduction fidelity, stated.** The delivered `run_arm.py` contains the corrected `{{.MemPerc}}`
template; **the campaign itself ran the earlier `{{.MemPercent}}` version**, which is why the per-arm
`docker stats` files are empty. That template bug is a **reporting defect, not a harness defect that
invalidated a run** — no measured window, gate or rule input reads it — so under D7 it did **not** trigger
a schedule restart. A re-run reproduces the protocol with working stats capture and no change to any
measured quantity.

Artefacts (all under `.ai/tmp/203/`): `preregistration.md`, `probe203.py`, `run_probe.py`, `run_arm.py`,
`analyse_arms.py`, `pin_artifact.py`, `verify_pin_after.py`, `make_receipt.py`, `create_env.py`,
`teardown_203.py`, `artifact-fixed/`, `build/`, `receipts/{artifact-pin,artifact-pin-after,
artifact-pin-after-campaign,artifact-pin-after-teardown,dry-run,dry-run-2,dry-run-2-checks,campaign,
analysis,environment,stage2-state,teardown,teardown-stage1}.json`, `receipts/harness.md`,
`receipts/README.md`, `work/raw/dry-1.json`, `logs/` (build, image identity, docker stats,
`db-full.log`, four `db-<arm>.log`, four `probe-arm-<arm>.log`, per-arm `gates-<arm>.json`,
`harness.diff`, `analyse-arms.out`, `teardown.out`).

**Teardown, verified** (`receipts/teardown.json`; the stage-1 record is preserved as
`receipts/teardown-stage1.json`): `mkobi-203-db`, `mkobi-203-redis`, `mkobi-203-net`, the database
container's PGDATA volume (removed by `docker rm -f -v`) and the probe image
`mkobi/203-probe:b0d71cb8` (`sha256:721e491a…`) are gone. Filters `docker ps -a`/`network ls`/
`volume ls` by `label=mkobi.task=203` and by `name=mkobi-203` are **empty**; `docker images` has no
`203-probe` entry; the base images (`mkobi/codex-review:182`, `postgres:18`, `redis:7.4-alpine`) are kept;
no dangling volume created during the stage remains. The resident stack has the **same container ids,
start times, restart counts and status** before and after teardown (`resident_unchanged: true`), i.e. it
was never restarted by this task. The pinned artifact and the canonical 200 source were re-verified one
last time after teardown (`artifact-pin-after-teardown.json`: 585/585 parts in both trees, both
`prepared.json` byte-identical, `prepared_sha256` still `73ad6443…`).

**Archive note.** The task YAML is archived byte-identically together with this report
(`.ai/tasks/done/203-test-larger-managed-writes-on-retained-data_DONE.yaml`; the move happens
afterwards); it keeps `status: pending` and `validate_gate: pending`, which is the repository convention
for an archived research task — task 200's archived YAML is the precedent. Acceptance is Codex's and is
recorded in `.ai/plans/codex/72-managed-import-performance.md`, not in the YAML.

## 11. References

| path | what |
| --- | --- |
| `.ai/tasks/done/203-test-larger-managed-writes-on-retained-data_DONE.yaml` | the task (archived byte-identically with this report) |
| `.ai/tmp/203-audit/audit-203.md` | signed pre-execution audit (no blockers; complex/high) |
| `.ai/tmp/203/decisions.md` | Tech Lead decisions D1–D14 |
| `.ai/tmp/203/preregistration.md` | the decision rule, fixed before the first campaign container (one disclosed identity-only container preceded it) |
| `.ai/research/200-managed-publication-write-cost.md` | the prior unit (4,000 vs 8,000, fresh + one retained pair) |
| `.ai/tmp/203/receipts/*.json` | every unedited receipt named above |

Signed: **Implementor subagent (research, stage 3) — task 203, 2026-12-02.**
