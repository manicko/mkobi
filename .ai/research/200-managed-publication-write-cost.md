# 200 — Does a smaller PostgreSQL write accelerate managed publication?

Owner of the decision: Codex. Executor: DeepSeek V4.1 Flash. Milestone P11. Research only: no
production, test, schema, migration, dependency, configuration or documentation file was changed,
and no reference system was touched. Deliverable of
`.ai/tasks/todo/200-measure-managed-publication-write-cost.yaml` (the task file is untouched).

> **Revision note (post-validation).** Corrected after the independent review in
> `.ai/tmp/validate-200.md` (ACCEPT-WITH-NOTES). No campaign was re-run and no measurement was
> repeated. Changed here: **G2's option claim** is resolved from a recomputation over the stored
> artifact rather than restated (§7.2, `work/gate-g2.out`); the **verdict's primary argument is now
> the noise-immune materiality bound**, with the wall point estimate explicitly reported as *not
> identified* (§6); the **retained-table section is decomposed and no longer attributes** its 18 s
> (§3.4); §5's sign convention, §4's per-spilling-statement figure and spill mechanism, G3's unmet
> `FAILED` clause, the member-state spelling and the missing driver+transport term (§8) are fixed;
> the **next unit is now the retained-table 16,000-row test**, not the reader split (§9); and the
> Tech Lead's decision is recorded verbatim in §12. The PARK verdict, all byte-level gates, the temp
> reconciliation, the flush-tail derivation and the rollback atomicity result are unchanged.

**Verdict in one paragraph.** Replaying one fixed prepared artifact of **571,683 aggregate rows**
through the real `publish_prepared` on a disposable PostgreSQL 18.6, halving the worker's write
ceiling from **8,000 to 4,000 rows** does exactly what it promises to the spill — **584.5 MB →
342.9 MB of temporary files (−41.3 %)**, **73 → 82 temp files**, **−2.64 s of server execute
(−8.5 %)** — and buys nothing usable. **The load-bearing argument is a bound, not a point
estimate:** the only measured exchange rate is 2.64 s of server execute per 241.65 MB of spill
removed, so eliminating the *entire* 584.53 MB A-arm spill is worth **2.64–6.39 s, i.e. 2.8–6.8 % of
187's 94.011 s reference import** — below the 9.4011 s bar no matter how the wall noise falls, and
independent of every sample-inclusion choice. The wall comparison is consistent with that but does
**not** identify a sign: `S = W_A − W_B` is **+0.865 s** over all samples, **+9.101 s** without the
smoke run, **−9.556 s** without `ab-2`, **+1.877 s** without both, against a within-arm spread of
12.8–30.9 s. Clause (a) therefore fails under **every** inclusion set (max `S` = 9.101 s < the smallest
`V` = 27.681 s), and the size change is **PARKED**, on the bound and on the equivalence of outcomes. The
option gate is resolved: the option value set recomputes **exactly** from the fixed artifact under a
stable projection (`88862632…`), and the previously quoted fourteen digests were an artefact of a
query that hashed the dashboard-owned name prefix. The largest remaining measured cost is the
**client-side reader path — parquet decode + per-row record/coverage construction + buffer — at
66.4 s (8000) / 67.9 s (4000) of a ~127 s publication, 52–54 %**, unchanged by the ceiling. The
retained-table reversal (+18.03 s) is recorded as **suggestive, not established**: 8.70 s of it is
named write-path cost and **9.33 s sits in the reader residual**.

---

## 0. What was asked, and what this closes

Task 200: *"Test whether smaller PostgreSQL writes accelerate managed publication — halve the
worker's write ceiling and see whether the reduced PostgreSQL temp I/O offsets the extra flushes."*
184 recorded ~7.4 MB of temporary files per 8,000-row write and ranked per-row `metrics.json`
resolution first; 186 removed that per-row parse; 188 then measured the residual and parked the
row-construction candidate. This task asks the one lever 184 explicitly declined to recommend
(§11.3 "smaller statement batches"), fixing the decision rule **before** measuring.

Three questions had to be answered with the same instrument, on the same bytes:

1. What does halving the write actually do to temp bytes, statement counts and server execute time?
2. Does the reduced spill pay for the extra round trips in *inclusive publication wall*?
3. If nothing moves, what is the largest remaining measured cost, and what is the single next
   decision?

## 1. Identity

| Item | Value |
| --- | --- |
| Revision | pinned `3859bcad30dc8552a127d72ff8ad8572ba1ef842`, `git status --porcelain src tests docs alembic` empty at build time. `HEAD` has advanced since (now `a3755527`) through other agents' task/plan commits only: `git diff 3859bcad..HEAD` touches 6 files, **all under `.ai/`**, and `git diff 3859bcad..HEAD -- src tests docs alembic` is empty — so the measured code is also the code at `HEAD` |
| Image | `mkobi/200-probe:3859bcad` = `FROM mkobi/codex-review:182` (`sha256:66bed9e1…`, python 3.12.15) + `COPY` of `git archive HEAD src alembic alembic.ini`; image id `sha256:ed2bf1b0a78cf8ac5db2a49a2fa9fd635397aef749baab1924671d60da65cb38`, deleted after teardown (§11) |
| Image provenance check | `git archive` on this checkout emits CRLF (`core.autocrlf`), the same construction 187 used. Three unchanged-since-`29421a82` modules hash-identically to the published 187/188 image records: `package_batch.py 07812735…`, `ingestion_batch_worker.py bc09234a…`, `metrics.json f6c47923…`. The other four are HEAD's content: `manager.py 6f3a04b2…`, `ingestion_batch_repo.py d3643901…`, `ingestion_batch_service.py 89fdfbf1…`, `preprocessing.py a3b1e605…` (`git diff 29421a82..HEAD` confirms exactly which changed) |
| Input | 187's pair, unchanged bytes: `data_table_20261023-114606_18.csv.gz` **10,079,750 B** `sha256 5bf0f7c377767c1d…`, `data_table_20261023-114606_19.csv.gz` **9,470,501 B** `sha256 38add8e083eb27e6…` |
| Prepared artifact | **one** preparation, replayed: 11 graphs, 2 members, **585 parquet parts / 114,771,399 B**, counts `source 200,000 / eligible 161,684 / excluded 38,316 / aggregate 571,683`, 122 incoming dates, `prepared_sha256 73ad64438a4a6b79…` (the model JSON including its own batch/token/graph ids, kept only as a fixture checksum) |
| Database | owned `postgres@sha256:3725f4e2499eef5134592b3b4ab79a543ed7f8e533b05b5b637af926630f6650` = **PostgreSQL 18.6**, 2 CPU / 2 GiB / no swap, loopback only, container label `mkobi.task=200` |
| DB settings (measured, `pg_settings`) | `shared_buffers=128MB`, **`work_mem=4MB`**, `temp_buffers=8MB`, `maintenance_work_mem=64MB`, `effective_cache_size=4GB`, `fsync=on`, `synchronous_commit=on`, `full_page_writes=on`, `wal_level=replica`, `max_wal_size=1GB`, `max_parallel_workers_per_gather=2`, `jit=on`; diagnostic-only additions `log_min_duration_statement=0`, `log_temp_files=0`, `log_parameter_max_length=0` |
| Schema | Alembic head **`000000000005`**, recreated per arm. The seven production aggregate indexes were recorded in every run: pkey 12.3 MB, `idx_…_dashboard_graph` 3.7 MB, `idx_…_dashboard_graph_audience` 4.0 MB, `idx_…_dashboard_id` 3.6 MB, `idx_…_dims_gin` 18.5 MB, `idx_…_graph_id` 3.6 MB, `uq_aggregated_data_dashboard_graph_dims` **~314 MiB** after a fresh publication |
| Client | project image, 4 CPU / 5 GiB / no swap, `POLARS_MAX_THREADS=1` |
| Limits | B07 unchanged: 35 members, 16 MiB compressed/member, 384 MiB total compressed, 256 MiB expanded/member, 5 GiB total expanded, 2 GiB intermediate, 20 M aggregate rows, 2400 s job timeout; `chunk_rows=2000`, `execution_lease=120 s`, `heartbeat=20 s`, `db_statement_timeout=30 s`, `pool_size=10`, `max_overflow=20`. Architectural write bound: `StorageManager.ROWS_PER_STATEMENT = 65535 // 4 = 16,383`, guarded by an import-time assertion (`worker:74-77`), so 8,000 and 16,000 are both legal and 16,000 is 97.7 % of the bound |
| Broker | owned `redis:7.4-alpine`, used only for the upload rate limiter (one enqueue per batch); outside every measured interval |

## 2. Method — the fixed row set, and only one thing changed

**The prepared rows are held byte-fixed across arms.** One real preparation
(`prepare_batch` in a thread: member scan → parquet parts → global merge) produced a `PreparedBatch`
plus its 585 parquet files, which were copied out to `work/artifact/`. Every arm then:

1. recreates `bidb_test_200probe` and applies Alembic head;
2. applies the Theiss package on a fresh dashboard and uploads 187's two members through the real
   service (`create` → `upload_member` → `finalize`);
3. claims the batch with the real `repo.claim_execution`, then runs the worker's own member
   transitions (`start_member` → `record_prepared_member`) against the **re-homed** artifact: the
   same parquet files copied into `generations/<gen>/<token>/`, with each part's `reference`,
   `generation` and `token` rewritten and each graph's UUID re-derived for the new dashboard;
4. calls the real **`worker.publish_prepared`** — real advisory lock, real `managed_target`, real
   `enter_publication`, real `store_prepared` → `StorageManager.save_aggregates`, real
   `rebuild_options`, real `complete_publication`, one COMMIT.

The production ownership checks still run and must pass: `record_prepared_member` rejects a
reference outside the current execution prefix, and `iter_prepared_graph_chunks` re-checks every
part's generation/token and the staging root. Nothing mocks a storage guard and nothing
re-implements the writer.

**The only experimental variable** is `mkobi.workers.ingestion_batch_worker.PUBLICATION_ROWS_PER_WRITE`,
read once at the top of `store_prepared` (`worker:571`). Arm A leaves it at the production **8,000**;
arm B sets it to **4,000 in the probe process only** (`worker.PUBLICATION_ROWS_PER_WRITE = 4000`
before the call, no file edit, no re-deploy). `store_prepared`'s own docstring confirms the buffer
already splits a chunk larger than the ceiling, so a 4,000-row ceiling is reachable without touching
the reader.

**Fixed in every arm:** reader chunk size 2,000; one transaction per publication; the unchanged
`INSERT … jsonb_to_recordset(…) … ON CONFLICT` statement shape; the seven indexes; `work_mem=4MB`;
pool size; the B07 audit limits; the same artifact files; the same client image.

**Boundaries reused instead of re-measured** (task instruction "do not re-measure what is already
sound"):

- **187**: the input pair and its checksums, the whole-import reference (94.011 s e2e for exactly this
  pair on the accepted baseline), the image-construction method, and the resource envelope.
- **188**: the serializer boundary — the JSONB bind processor runs in `_init_compiled`, *before*
  `before_cursor_execute` — so payload encoding is inside `save_aggregates` and **outside** the
  client statement window. This report keeps that distinction instead of re-deriving it; the
  serializer hook here counts documents and characters, and does not claim to time them (§4.3
  reconciles the characters).
- **184/188**: the `pg_stat_database`/WAL counter method and the "report a residual, do not
  distribute it" discipline.

**One deviation from the worker, stated plainly.** The measured publication is the real
`publish_prepared`. The *whole-path* phase transcribes `run_ingestion_batch`'s own sequence
(claim → progress → `prepare_batch` in a thread → `publish_prepared`) because the worker's outer
handler converts every exception into a batch failure and re-raises nothing, which made a first
end-to-end attempt undiagnosable. Every step in the transcription is the production function; only
the failure-settlement wrapper is omitted. This affects no measured publication interval, and it is
the reason the rollback arm's batch status is `preparing` rather than `failed` (§7.4).

## 3. What was measured, and the samples

Publication = `publish_prepared` entry → after the last `save_aggregates`/`complete_publication`
returns, one transaction, one COMMIT. All times are wall seconds unless stated. Thirteen replay
publications (eleven fresh-table, two conflict-state), one injected-failure publication and two
whole-path publications were run serially; no two load-generating steps overlapped.

| campaign | order | start (UTC) | runs |
| --- | --- | --- | --- |
| `full-1` | — | 15:13:58 | the whole path (upload → claim → prepare → publish) |
| `arm-a-smoke` | — | 15:22:36 | A (a first smoke of the replay path) |
| `ab-1` | A then B | 15:26:24 | initial comparison |
| `ba-1` | **B then A** | 15:33:59 | reverse-order repeat |
| `abab-1` | A, B, A, B | 15:39:44–15:48:06 | interleaved repeats for spread |
| `ra-rb` | A_ret then B_ret | 15:54:39 | matched retained/conflict state |
| `full-2` | — | 16:07:41 | second whole path (independent preparation) |
| `ab-2` | A then B | 16:13:32 | repeat, first with the finalised option digest |

**Sample-set honesty (added post-review).** The pre-registration fixed "one A,B pair + a second A,B
pair + one reverse B,A". The campaign actually ran six A and five B samples: the smoke run
(`arm-a-smoke`, the single lowest A sample) and a final `ab-2` pair added after the sign flip was
already visible. The effect of that on the headline statistic is quantified in §6.2 and is the
reason the point estimate is not the load-bearing argument.

### 3.1 Per-arm table (fresh schema, medians over repeats)

Sign convention, stated once: **`S = W_A − W_B`, positive = the 4,000-row ceiling is faster.**
Medians are per-arm medians of per-run quantities (they are not additive across rows; see §8).

| | Arm A (8,000) | Arm B (4,000) | Δ |
| --- | ---: | ---: | ---: |
| samples | 6 | 5 | |
| rows published (identical, byte-verified) | 571,683 | 571,683 | 0 |
| **write statements** | **75** | **148** | ×1.97 |
| rows per write | 7,622.4 | 3,862.7 | |
| **lease statements** (publication window) | **669** | **742** | +73 |
| graph-ownership SELECTs | 76 | 149 | +73 |
| **`pg_stat_database.temp_bytes` delta** | **584,526,604 B** | **342,876,204 B** | **−241,650,400 B (−41.34 %)** |
| `temp_files` delta | 73 | 82 | +9 |
| temp bytes per write statement | 7.79 MB | 2.32 MB | |
| **inclusive publication wall** (median) | **127.52 s** | **126.66 s** | **`S` = +0.86 s (B faster)** |
| wall range over repeats | 114.91 – 145.77 (30.86) | 122.79 – 135.62 (12.83) | |
| worker process CPU (median) | 66.7 s | 68.0 s | |
| worker peak RSS (`VmHWM`, median) | 240 MiB | 240 MiB | |
| database peak (cgroup, every sample) | 2,045–2,047 MiB current / 2,048 MiB reported peak, against a 2,048 MiB cap | same | saturated |
| host load, probe VM `/proc/stat` (median of means) | 21.7 % of 16 CPUs | 23.1 % of 16 CPUs | |
| **server execute** (log, median) | **31.209 s** (25.235–39.724) | **28.566 s** (26.276–36.336) | **−2.64 s (−8.5 %)** |
| **server bind** (log, median) | **7.819 s** | **8.070 s** | +0.25 s |
| client-observed upsert window (`before→after_cursor_execute`, median) | 41.996 s | 37.572 s | −4.42 s |
| **driver + transport residual** (upsert − execute − bind, median) | **2.554 s** (2.31–3.00) | **0.981 s** (0.94–1.02) | **−1.57 s** |
| `save_aggregates` inclusive (median Σ) | 59.845 s | 56.680 s | −3.16 s |
| WAL generated | 1.652 GB | 1.652 GB | ≈0 |
| rows inserted / updated | 571,683 / 0 | 571,683 / 0 | |

Raw per-run values are in §3.2; the machine-readable source is `work/analysis.json` plus the
per-run campaign JSONs.

### 3.2 Every fresh-table sample, with its own boundaries

`wall` = publication; `flush` = Σ `save_aggregates`; `reader` = the explicit residual
(`wall − flush − lease − other statements`); `enc` = `flush − client upsert window` (document
projection + canonicalisation + `json.dumps` + validation, the 188 boundary); `driver` =
`upsert − server execute − bind`; `srvX`/`bind` are from the PostgreSQL log; `host` is the probe's
own `/proc/stat` mean.

| campaign | arm | wall | flush | reader | enc | lease | client upsert | driver | srvX | bind | temp B | host |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| ab-1 | A | 145.77 | 71.52 | 72.28 | 19.72 | 1.64 | 51.80 | 3.00 | 39.72 | 9.08 | 584,526,604 | 0.185 |
| ab-1 | B | 135.62 | 63.69 | 69.71 | 18.36 | 1.57 | 45.33 | 1.02 | 36.34 | 7.97 | 342,876,204 | 0.241 |
| ab-2 | A | 135.76 | 65.87 | 68.28 | 17.68 | 1.28 | 48.18 | 2.70 | 37.39 | 8.09 | 584,526,604 | 0.212 |
| ab-2 | B | 122.97 | 54.08 | 66.89 | 17.48 | 1.65 | 36.60 | 0.98 | 27.45 | 8.17 | 342,876,204 | 0.191 |
| abab-1 | A | 142.15 | 66.55 | 73.89 | 19.76 | 1.39 | 46.79 | 2.89 | 35.12 | 8.78 | 584,526,604 | 0.273 |
| abab-1 | B | 122.79 | 53.45 | 67.36 | 18.14 | 1.66 | 35.31 | 0.96 | 26.28 | 8.07 | 342,876,204 | 0.231 |
| abab-1 | A | 118.09 | 52.23 | 64.50 | 17.17 | 1.11 | 35.06 | 2.40 | 25.24 | 7.42 | 584,526,604 | 0.248 |
| abab-1 | B | 131.03 | 56.68 | 72.46 | 19.11 | 1.55 | 37.57 | 0.98 | 28.57 | 8.02 | 342,876,204 | 0.255 |
| arm-a-smoke | A | 114.91 | 53.82 | 59.65 | 16.62 | 1.18 | 37.20 | 2.35 | 27.30 | 7.55 | 584,526,604 | 0.178 |
| ba-1 | **B** | 126.66 | 56.98 | 67.92 | 18.80 | 1.44 | 38.17 | 0.93 | 28.91 | 8.33 | 342,876,204 | 0.217 |
| ba-1 | **A** | 119.28 | 53.65 | 63.94 | 17.27 | 1.41 | 36.37 | 2.31 | 26.54 | 7.52 | 584,526,604 | 0.222 |

### 3.3 Retained state — the same keys, republished, real conflicts

Fresh schema → one unmeasured publication of the same artifact (revision 1, 571,683 rows) → a new
batch → the real overlap flow (`await_confirmation` → `confirm_load` → generation 2) → the measured
publication. `pg_stat_user_tables` deltas prove every measured row was an update:
**`n_tup_ins = 0`, `n_tup_upd = 571,683`** in both arms; `warning_revision = 1`,
`confirmed_revision = 1`, `published_revision = 2` in both.

### 3.4 The retained reversal, decomposed — raw result first

| component | A_ret (8,000) | B_ret (4,000) | Δ (B − A) | kind |
| --- | ---: | ---: | ---: | --- |
| **publication wall** | **127.577 s** | **145.604 s** | **+18.026 s** | |
| server execute | 36.898 | 42.712 | **+5.815** | named (log) |
| server bind | 7.042 | 8.369 | **+1.328** | named (log) |
| driver + transport | 2.225 | 1.045 | −1.180 | named (derived) |
| encoding + validation (inclusive) | 16.746 | 18.766 | **+2.020** | named (188 boundary) |
| └ `save_aggregates` inclusive | 62.911 | 70.893 | **+7.982** | = the four rows above |
| lease renewals | 1.146 | 1.888 | +0.742 | named |
| other statements | 0.936 | 0.907 | −0.028 | named |
| **reader residual** | **62.585** | **71.916** | **+9.331** | **unexplained** |
| rows inserted / updated | 0 / 571,683 | 0 / 571,683 | — | real conflicts |
| temp bytes / files | 584,526,604 / 73 | 342,876,204 / 82 | −241,650,400 | |
| WAL | 2,387,245,166 B | 3,001,776,456 B | **+614,531,290 (+25.7 %)** | see below |
| checkpoints **started** inside the window | 4 | 5 | +1 | measured in `work/db.log` |
| host load mean | 0.276 | 0.253 | | |

The identity closes exactly: `+7.982 (flush) + 0.742 (lease) − 0.028 (other) + 9.331 (reader) =
+18.027 ≈ +18.026`, and inside the flush `+5.815 + 1.328 − 1.180 + 2.020 = +7.983`.

**What this table does and does not support.** The *named* cost of writing the same 571,683 rows in
148 statements instead of 75 — conflict check, index probes, document build, lease renewals — is
**+8.70 s**. The remaining **+9.33 s sits in the reader residual**, which §8 reports as
ceiling-independent on a fresh table. Two readings are therefore possible and this design cannot
separate them:

1. the residual here is **harness drift** (the same component that moved +1.53 s between fresh
   arms, and −6.5 s…+7.9 s between adjacent fresh pairs), i.e. an 18 s difference smaller than the
   fresh design's own 30.86 s spread, carried by two single samples under unequal host load; or
2. the reader is **not** write-independent on the retained path — plausible a priori (slower
   server-side statements could throttle the `to_thread` reader through the shared client process),
   and a genuine new finding if true.

This report claims neither. What it records is: **the tested direction is not neutral on a retained
table — the only outlier in the direction of the hypothesis is B_ret's 42.71 s of server execute,
above every fresh B sample (max 36.34) — but it is n = 1 per arm and it is not attributable with
this instrument.** The WAL difference is likewise **consistent with, but not evidence for,** an
index/conflict-WAL mechanism: exactly one extra `max_wal_size=1 GB`-triggered checkpoint starts
inside B_ret's window (5 vs 4), each checkpoint resets the full-page-write horizon on a 314 MiB
unique index and a 19 MB GIN index, and `wal_fpi`/`wal_records`/`wal_buffers_full` were **not
captured**, so a checkpoint-triggered fpw amplification cannot be distinguished from per-statement
conflict WAL. **A write-speed result measured on an empty table does not transfer**, and the transfer
this direction gets is suggestive rather than established.

*What would identify it:* a paired, reversed retained-table test with (i) the full §3.2/§3.4
decomposition per run, (ii) `pg_stat_wal.wal_records`, `wal_fpi`, `wal_buffers_full`, and (iii) the
checkpoint count inside each window. That is the recorded next unit (§12).

## 4. Temp bytes and server time

### 4.1 Two views agree to the byte

Pre-registered query, read on an autocommit admin connection connected to the *test* database,
immediately before and after each publication, with `SELECT pg_stat_force_next_flush();` and a
1.6 s settle before each read:

```sql
SELECT datname, temp_files, temp_bytes FROM pg_stat_database
WHERE datname = current_database();
```

For every arm the delta equals **exactly** the sum of the individual `log_temp_files=0` records in
the same window, attributed at the **pid of the publication backend** (73 files / 584,526,604 B in
A; 82 files / 342,876,204 B in B; 2 files / 16,217,920 B in the rollback arm; the log records sum to
8,053,336 + 8,164,584 for the rollback). The `before` reading on a fresh schema is `0`, so the delta
is the publication's own spill. The counters window `[start + 1.6 s, end + 1.6 s]` and the log
window `[start, end]` are offset in **opposite** directions, so exact equality across 13 runs and
26 tails is itself evidence that both tails are clean; the campaign log contains **no autovacuum**
statement at all.

The 250 ms settle written in the pre-registration was a draft value; the harness uses 1.6 s because
`PGSTAT_MIN_INTERVAL` is one second. The executed version is the safer one. A dated note is recorded
**here** rather than edited into `preregistration.md`, so the pre-registration remains an unedited
record of what was fixed before the runs.

### 4.2 The mechanism: a threshold crossing, not a per-row saving

| | A (8,000) | B (4,000) |
| --- | ---: | ---: |
| statements that spilled | 73 of 75 | 82 of 148 |
| bytes per spilling statement | 8,007,214 B | **4,181,417 B** |
| bytes per spilling *row* | ≈1.05 kB | ≈1.08 kB |
| bytes per write statement (all) | 7.79 MB | 2.32 MB |

Per *spilling* statement the spill is proportional to its rows (≈1.05 kB/row in both arms), so
halving the batch does **not** reduce spill per row. The 41 % comes entirely from **66 of the 148
half-size statements falling under the ~4 MB `work_mem` tuplestore threshold**, plus, in arm A,
exactly the two sub-threshold tails (1,961 and 3,745 rows — which is why 73 files for 75 writes).
**This is a fixture-specific threshold-crossing, not a scaling law:** a package ~5 % wider per row,
or a `chunk_rows` change that shifts the tails, would put the same 4,000-row statements back over
the threshold and the entire saving would vanish. `work_mem` is a task constraint and was not
touched, so statement size was the only lever available — which is exactly why the byte saving must
not be reported as a general property of smaller writes.

### 4.3 The wire document is 1.30× the persisted payload (reconciled)

The serializer hook counts characters of the document the dialect hands to the bind processor
(188's boundary), and the report previously printed that total next to a byte total without
reconciliation. Recomputed from the fixed artifact (`work/gate-g4-encoding.out`):

| quantity | value |
| --- | ---: |
| persisted payload (`dims` 157,860,310 + `metrics` 319,418,379 + scaffold 42,876,225 + brackets 1,143,218) | **521,298,132 B** |
| serializer characters (observed, every run) | **676,265,552** |
| non-ASCII code points in `dims` values (from the artifact) | **38,741,818** |
| `4 × non-ASCII` (a `\uXXXX` escape is 6 chunks vs 2 UTF-8 bytes) | 154,967,272 |
| excess over the persisted bytes | 154,967,420 |
| **unreconciled remainder** | **148 characters (0.00002 %)** |

The fixture is a Russian-language package (`category` 14.69 M, `source_channel` 11.43 M, `brand`
5.36 M, `advertiser` 4.97 M non-ASCII code points), and the dialect's `json.dumps` escapes them.
So the number is **serializer characters, 1.30× the persisted bytes**, and the reconciliation is
quantitative rather than assumed. It also names a lever outside this task's scope: the wire document
is 155 MB larger than it needs to be for an ASCII-or-UTF-8-preserving serializer (`ensure_ascii=False`
would send 521 MB instead of 676 MB, −22.9 %, with byte-identical `jsonb` storage). Bind is 6.1 % of
the publication (§8), so the ceiling on that lever is small; it is recorded, not proposed.

## 5. The trade-off, written so anyone can recompute it

Halving the ceiling is **not** "smaller writes": it is *the same bytes in twice as many round trips*.
The per-pair decomposition below is **exact** (each row's components sum to that row's wall, so no
median-of-a-summary artefact enters). All deltas are `B − A`, so **negative = B faster**.

| pair | Δwall | Δflush | Δexec | Δbind | Δdriver | Δenc | Δlease | Δother | Δreader |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| ab-1 A→B | −10.158 | −7.834 | −3.388 | −1.108 | −1.981 | −1.357 | −0.064 | +0.313 | −2.572 |
| ab-2 A→B | −12.785 | −11.786 | −9.939 | +0.083 | −1.726 | −0.204 | +0.374 | +0.023 | −1.396 |
| abab-1 A→B | −19.365 | −13.105 | −8.844 | −0.713 | −1.922 | −1.627 | +0.261 | +0.003 | −6.524 |
| abab-1 B→A | **+4.692** | +1.219 | **+1.041** | +0.648 | −1.435 | +0.964 | +0.550 | +0.066 | +2.857 |
| abab-1 A→B | **+12.932** | +4.450 | **+3.331** | +0.603 | −1.419 | +1.936 | +0.448 | +0.078 | **+7.956** |
| ba-1 B→A | **+7.372** | +3.334 | **+2.364** | +0.810 | −1.372 | +1.531 | +0.033 | +0.023 | +3.982 |
| **ra-rb A→B (retained)** | **+18.026** | +7.982 | +5.815 | +1.328 | −1.180 | +2.020 | +0.742 | −0.028 | **+9.331** |

All deltas are **`B − A`**, so negative = B (4,000) faster; the two reverse-order runs are negated
from the order they ran in so the sign means the same thing in every row. The four adjacent `A→B`
pairs are −10.2, −12.8, −19.4 and **+12.9 s**; the two reverse-order pairs put B **slower** by 4.7 and
7.4 s. The *only* stable structure in the table is that **Δreader and Δexec have the same sign in all
six pairs** — when the host is quiet both fall, when it is busy both rise — which is the signature of
a shared, uncontrolled factor rather than of the ceiling.

Two aggregations, side by side, because they disagree about the wall and agree about the write:

| aggregation | Δwall | Δexec | Δreader |
| --- | ---: | ---: | ---: |
| median of arm medians (`W_B − W_A` = −`S`, §6.3) | **−0.865** | −2.643 | +1.526 |
| mean of the six adjacent pairs above | **−2.885** | **−2.572** | **+0.717** |

The server-execute rate used in §6.2 (−2.64 s per 241.65 MB) is therefore **corroborated by both
aggregations** (−2.643 and −2.572), while the *net wall* effect changes sign with the aggregation
(−0.9 s vs −2.9 s) and is never large. That is the identification problem in one line.

Fitted per-component rates across the two arms (`n` = write statements, `R` = 571,683 rows):

| component | model | fitted from the medians |
| --- | --- | --- |
| server execute | `E(n) ≈ e_row · R` (no measurable per-statement term at this size) | `e_row` 54.6 µs (A) → 50.0 µs (B) ⇒ **−2.64 s** |
| server bind | `B(n) ≈ b_fixed · n + b_row · R` | `b_fixed ≈ 3.4 ms`, `b_row ≈ 13.2 µs` ⇒ **+0.25 s** for +73 statements |
| encoding (doc build + `json.dumps`, 188 boundary) | `C(n) ≈ c_fixed · n + c_row · R` | `c_fixed ≈ 12 ms`, `c_row ≈ 29 µs` ⇒ **+0.88 s** |
| driver + transport | falls with statement size (not explained, §8) | measured **−1.57 s** A→B, mechanism unidentified |
| lease renewals | `ρ · n` | `ρ ≈ 2.0 ms` client ⇒ **+0.24 s** (measured +0.24 s) |
| reader path (parquet + records + buffer) | modelled as independent of `n` | **unchanged on a fresh table** (66.4 vs 67.9 s); **not** unchanged on the retained table (§3.4) |

**Net for the fresh table:** the ceiling removes ~2.64 s of spill-driven server execute and gives
back ~1.3 s in fixed per-statement cost (bind +0.25, encoding +0.88, lease +0.24), i.e. a predicted
advantage of ≈1.3 s, of which 1.57 s more may be recovered or lost in the driver residual. Observed
`S` is +0.865 s with a sign that depends on which samples are in the set (§6.2). Recompute rule:
`ΔW = −(temp saving in seconds) + n_extra × (c_fixed + b_fixed + ρ)`, with
`n_extra = R(1/4000 − 1/8000) = 73`; the second term is `73 × 17.4 ms = 1.27 s`.

## 6. The pre-registered rule, and the verdict

### 6.1 The rule

Copied verbatim from `.ai/tmp/200-evidence/preregistration.md` (written before any container was
started) and from the task:

```
PROPOSE  iff  (a) S > V in BOTH orderings (A→B then B→A), i.e. the saving repeats and is
                   larger than the within-arm spread;
          AND (b) S >= 0.10 × W_import = 9.4011 s;
          AND the equivalence and rollback gates pass.
PARK     iff  S <= 0 in either ordering, or S <= V in either ordering, or S < 9.4011 s.
INCONCLUSIVE  iff a required gate cannot be run, or the arms are not the same work …
```

### 6.2 Clause (b) is refuted by a bound, not by a point estimate

The measured exchange rate is unambiguous in the direction that matters: removing 241,650,400 B of
spill moved server execute from 31.2086 s to 28.5661 s, i.e. **10.935 ms of server execute per MB of
spill**, and that figure is **corroborated by the independent aggregation** in §5 (mean of the six
adjacent pairs: −2.572 s, i.e. 10.643 ms/MB; median of arm medians: −2.643 s).

| quantity | value |
| --- | ---: |
| spill removed by the ceiling | 241,650,400 B |
| server execute saved | 2.643 s |
| **upper bound: eliminate the *entire* 584.53 MB A-arm spill** (linear at that rate) | **6.39 s** |
| lower bound: what halving actually achieved (the B arm still spills 342.9 MB) | 2.64 s |
| as a share of 187's 94.011 s reference import | **2.81 % – 6.80 %** |
| as a share of the A-arm publication (127.52 s) | 2.1 % – 5.0 % |
| pre-registered bar | **9.4011 s (10 %)** |

Even the *impossible* case — no spill at all, no extra statements, no extra encoding, no extra
leases — stays **below the bar by 3.0 s**, and that statement uses no wall measurement, no median of
wall samples, and no sample-inclusion choice. What it does assume is that the spill exchange rate
holds when extrapolated from the half that was removed to the whole; at the corroborated rate
(10.6–10.9 ms/MB) that assumption changes the bound by ±0.2 s. This is the primary reason the lever
is parked: **the implementable change cannot reach the bar even if its spill benefit were total and
free.**

### 6.3 Clause (a) fails under every inclusion set, and `S`'s sign is not identified

| inclusion set | n A / n B | `W_A` | `W_B` | `S` | `V` | (a) `S > V`? |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| all samples (as reported) | 6 / 5 | 127.520 | 126.655 | **+0.865** | 30.862 | **no** |
| without the smoke run | 5 / 5 | 135.756 | 126.655 | **+9.101** | 27.681 | **no** |
| without `ab-2` | 5 / 4 | 119.284 | 128.840 | **−9.556** | 30.862 | **no** |
| without both | 4 / 4 | 130.717 | 128.840 | **+1.877** | 27.681 | **no** |

The sign of `S` is **undetermined by this dataset**: it moves from −9.6 s to +9.1 s on defensible
choices about which runs to include, against a design spread of 12.8–30.9 s (and the mean-of-pairs
aggregation in §5 puts it at −2.9 s). The largest possible `S` (9.101 s) is still smaller than the
smallest `V` in the table (27.681 s), so **clause (a) fails in every inclusion set** and the PARK does
not depend on the inclusion choice. What must not be said is that the wall "shows no signal": the
design is underpowered for a 1–3 s effect and has no A/A control, so the wall result is
*uninformative about the sign*, not *evidence of no effect*. The evidence of no usable effect is the
bound in §6.2, plus the equivalence of every publishable outcome (§7).

### 6.4 Whole-import projection — labelled as a projection

`S / W_import` over all samples is **0.92 %**, and it stays a **projection** against 187's 94.011 s
measurement on another revision and host. For completeness the current revision's own whole path is
reported separately and is *not* used for the threshold:

| whole path, current revision | full-1 | full-2 |
| --- | ---: | ---: |
| upload (2 members, service API) | 1.264 s | 1.577 s |
| claim | 0.017 s | 0.023 s |
| **preparation** (`prepare_batch`, thread) | 179.541 s | 182.168 s |
| handoff | 0.028 s | 0.038 s |
| **publication** | 139.942 s | 147.594 s |
| e2e (claim → publication done) | 322.803 s | 333.056 s |

This environment is ~3.5× slower end-to-end than 187's 94.011 s, almost entirely in preparation
(182 s vs 187's whole 94 s), because `POLARS_MAX_THREADS=1` pins the merge and the host is shared.
Against this local whole path `S` would be 0.26 %. Worker peak RSS on the whole path was
**571 / 593 MiB** (the preparation holds the merge), versus ~240 MiB for a pure replay. Note for the
next task: **publication is 43 % of this whole path** (139.9 / 322.8), which is below 188's 50 %
reopen threshold.

### 6.5 Verdict

**PARK the size change.** (a) fails in every inclusion set; (b) is refuted by a bound computed from
the measured spill cost, which this lever cannot approach even if its spill benefit were total and
free; and every equivalence and rollback gate passes. The experiment is conclusive about the
*mechanism* (temp −41 %, server execute −8.5 %, per-statement cost +1.3 s, wall uninformative) and
conclusive that the whole lever is worth at most 6.4 s of server time — 6.8 % of the reference
import. There is nothing left to learn by implementing it.

## 7. Equivalence and rollback gates

### 7.1 Gates as pre-registered vs as executed

| gate | pre-registered form | executed form | why | result |
| --- | --- | --- | --- | --- |
| **G1** | `md5(string_agg(md5(graph_id‖dims‖metrics),'' ORDER BY graph_id, dims))` | `md5(string_agg(md5(dims‖metrics),'' ORDER BY chart_name, dims))` | graph UUIDs are re-derived per dashboard by design (§2 step 3), so the pre-registered form *cannot* match across arms; the chart name is the stable identity (`graphs.name`), and the row digest still covers `dims‖metrics` byte for byte | **pass** |
| **G2** | options count + value digest; revision; terminal status | as written, with the owned-name prefix stripped (below) | the pre-registered digest as literally written would have included the dashboard id, which is volatile by construction | **pass** (resolved, §7.2) |
| **G3** | 0 rows, unchanged revision, no options, batch `FAILED` | 0 rows, `published_revision` null, 0 options, batch **`preparing`** | the probe transcribes the worker without its failure-settlement wrapper (§2), so nothing writes the terminal `failed` row; atomicity is unaffected | **pass on atomicity; the `FAILED` clause is UNMET and not run** |
| **G4** | identical rows, writes, tails | identical, and the tails are independently derivable | — | **pass** |

### 7.2 G2 — resolved: the digest was the wrong instrument, the options are equal

The previously quoted single digest was **not** reproducible from the evidence package, and the
reviewer was right: `analysis.json` stores **14 distinct digests across the 15 measured runs**. That
is now explained and re-tested rather than reworded.

- **Explanation.** Thirteen of the fifteen runs were measured with the earlier query, which hashed
  `filter_name` *including* the dashboard-owned prefix `pkg.<dashboard_uuid>.`; every arm recreated
  the database with a fresh dashboard, so each of those thirteen digests is unique by construction.
  The finalised query strips the prefix with `split_part(filter_name,'.',3)`, leaving the control id
  (`audience`, `category`, `period`, `profile-year` — stable package keys, verified against
  `filters.json`). Thirteen un-normalised digests + one normalised value = the observed 14.
- **Re-test, from the artifact (`work/gate-g2.out`, script `g2-recompute.py`).** The four controls
  are read from `filters.json`; for each, the distinct values are taken from the merged parquet
  parts of the artifact every arm published (production's rule: the first chart in snapshot order
  whose dimensions hold the field, `substr(date,1,4)` for `year`); `key=value` pairs are sorted and
  joined exactly as the SQL does:

  ```text
  per_control_counts: {category: 6, period: 122, audience: 7, profile-year: 1}   rows: 136
  digest: 8886263235064693d3325eb489e928c7
  ```

  This equals the value observed in `ab-2`'s two arms (two *different* dashboards) **and** the value
  I recomputed during the campaign on `full-2`'s database (a third dashboard). So the option value
  set is a pure function of the identical published rows — which G1 already proves byte-identical —
  and the gate is now a real, reproducible check: it would fail if the option rebuild produced any
  value the rows do not contain.
- **Consequence for the conclusion: none.** Options are equal across arms under a stable projection;
  the earlier claim was unsupported as *written*, not false as *measured*, and the fix is recorded
  here rather than silently rewritten. The remaining gate evidence in one place:
  `dashboard_filter_values` = 136 rows in every arm; fresh arms `published_revision = 1`, package
  state `compatible`; retained arms `published_revision = 2`, `confirmed_revision = 1`, `warning_revision = 1`;
  batch `completed`; **member states both `completed`** in every successful arm.

### 7.3 G1 byte equality, and its sensitivity control

All **11 fresh replays (6 A + 5 B)** and **both retained arms** give payload digest
`bea291b6254b77f322de00a2f78b365a`, with `sum(octet_length(dims::text)) = 157,860,310` and
`sum(octet_length(metrics::text)) = 319,418,379` in every one; per-chart row counts identical
(45,788 × 6, 47,142, 47,745, 52,362, 65,961, 83,745); coverage counters identical (571,683 rows with
`__mkobi_coverage`, 571,683 with both pairs, 0 null `SalesRtgPerSum`, 32,253 zero `RtgPerSum`).

The gate is byte-level, and the control proves it would catch the 188-class defect: on the same
database, `'{"a":1000}'::jsonb::text` = `{"a": 1000}` vs `'{"a":1000.0}'::jsonb::text` =
`{"a": 1000.0}`; their `md5`s **differ** while `'{"a":1000}'::jsonb = '{"a":1000.0}'::jsonb` is
**true** (`work/int-float-control.out`).

Two limits, stated because they bound what the gate proves:

1. **Byte equality holds for one fixed artifact, not across preparations.** A second independent
   preparation of the same input (`full-2`) published `metrics` text of **319,407,909 B** instead of
   319,418,379 B (−10,470 B) and its own digest `666339b2…`, i.e. the last-ULP float text of the
   merge is not reproducible run to run. That is why the experiment replays one artifact, why the
   gate is stated on "the same prepared input", and why 187's A/A float tolerance (`2.84e-14`) is
   the right instrument for cross-run parity rather than byte equality.
2. **Intra-document row order is not stable across replays.** The per-document hash chain differs
   between two byte-identical publications (`89fc8bb5…` vs `f9720b44…`) while the stored rows and
   their sorted digest are identical. The gate therefore sorts by `(chart, dims)`; an
   order-sensitive concatenation would produce a false negative.

### 7.4 G3 — rollback atomicity (and the clause that did not run)

Arm A, `save_aggregates` raises on call 3 (after two successful 8,000-row flushes: 2 flushes, 2
write statements, **16,000 attempted inserts**, 2 temp files / 16,217,920 B). After the failure:
**0 rows**, 0 dims/metrics bytes, 0 option values, `published_revision` null (`status: empty`). The
`tup_ins` delta of 16,000 against 0 live rows is the positive control that the flushes executed and
the transaction rolled back.

**Disclosed deviation:** the pre-registered gate also required the batch to reach terminal
`FAILED`. It did not — the stored status is **`preparing`**, because the probe path omits the
worker's failure-settlement wrapper (§2) and the probe stops at the exception instead of writing a
terminal failure. That clause did **not run**; it is not claimed. The gate is stronger than the
pre-registered one on the thing it exists for (nothing partial is published) and weaker on one
clause it cannot reach. The members remain `prepared` in that arm for the same reason.

## 8. The largest remaining measured cost

Medians over the fresh arms. The decomposition is disjoint; the rows are medians of per-run values,
so their sum differs slightly from the median wall (0.42 s in A, 0.85 s in B) — a median-of-sums
artefact, reported rather than distributed. The exact per-pair arithmetic is in §5.

| component | A (8,000) | share | B (4,000) | share |
| --- | ---: | ---: | ---: | ---: |
| **reader path — residual: parquet scan/decode + `aggregate_record` (coverage models) + dict projection + buffer + asyncio handoff** | **66.39 s** | **52.1 %** | **67.92 s** | **53.6 %** |
| server execute (PostgreSQL) | 31.21 s | 24.5 % | 28.57 s | 22.6 % |
| encoding + validation, inclusive (doc build, `_canonicalize_dims`, `json.dumps`; 188 boundary) | 17.48 s | 13.7 % | 18.36 s | 14.5 % |
| server bind (parameter decode) | 7.82 s | 6.1 % | 8.07 s | 6.4 % |
| **driver + transport residual** (`upsert − execute − bind`) | **2.55 s** | **2.0 %** | **0.98 s** | **0.8 %** |
| lease renewals (669 / 742 statements) | 1.34 s | 1.0 % | 1.57 s | 1.2 % |
| other statements (graph ownership, options, completion, commit) | 0.31 s | 0.2 % | 0.33 s | 0.3 % |
| **sum of the rows above** | **127.10 s** | 99.7 % | **125.80 s** | 99.3 % |
| **median wall (denominator)** | **127.52 s** | | **126.66 s** | |

The reader residual is **not distributed**: no per-row wrapper was installed in this probe, on
purpose, so the A/B write comparison is not biased by reader instrumentation. It is one number that
contains parquet decode, the per-row coverage/record construction 188 measured at 43–50 µs/row in a
comparable pipeline, the per-row dict projection, the buffer, and the `to_thread` handoff. Here it is
**116 µs/row** (571,683 rows), 2.3–2.7× 188's per-row figure — consistent with this fixture's wider
payload (21.6 stored values/row vs 11.6) and with this host being ~1.7× slower per publication row
(223 µs vs ~128.5 µs). It is the largest single component and the only one the write ceiling cannot
touch **on a fresh table**.

The driver residual is new in this revision: it is a real, systematic −1.57 s A→B term that the
previous decomposition dropped, it is larger than the lease cost the trade-off model did include, and
its mechanism (smaller bind payloads per round trip vs more round trips) is not identified here.

## 9. One next decision

**Decision (recorded in §12): park the write-ceiling change permanently, and make the next unit a
paired, reversed retained-table test at 16,000 rows — not the reader split.**

- **What to measure:** the same fixed artifact, retained state (same keys republished, real
  conflicts, the production path), with **A(8,000) → B(16,000) → B(16,000) → A(8,000)** so ordering
  and drift are separable; per run the full §3.2/§3.4 decomposition, plus `wal_records`, `wal_fpi`,
  `wal_buffers_full` and the checkpoint count inside each window. 16,000 is legal and is 97.7 % of
  `ROWS_PER_STATEMENT = 16,383`, the architectural bound guarded at import (`worker:74-77`).
- **Why upward and not the reader split.** (i) It is the direction the tested hypothesis got
  backwards and the only direction with a *measured* signal to confirm or kill (5.82 s of server
  execute, 18.03 s of wall, 614 MB of WAL at one doubling) rather than a *predicted* one. (ii) The
  retained path is the production path (184: the SQL share grows with retained volume), and this
  report's own §10.2 says so and then declines to measure it next. (iii) It resolves the two
  attribution defects this experiment created (§3.4 reader residual, WAL mechanism) instead of
  adding a third unexplained residual. (iv) 188's parked row-construction candidate cannot be
  reopened on this evidence: its trigger requires publication ≥ 50 % of a whole import, and the
  measured whole path puts publication at **43 %** (139.9 / 322.8) — re-opening it now would
  re-litigate a decision without new information.
- **What would make the reader split right after all:** if the retained/upward test shows nothing,
  the reader split becomes the correct unit (it is measurable on the same artifact, and its wrapper
  costs ~0.25–0.40 s, 0.2–0.3 % of the publication), *and* 188's reopen trigger can then be
  evaluated on a retained table, which is what its own text asks for.
- **Uncertainty, stated:** the retained signal is n = 1 per arm with 9.33 s of its 18.03 s
  unexplained and one extra checkpoint inside B's window; the fresh design's own spread (30.86 s)
  is larger than the retained difference. The test may well return "nothing", and that is a
  decision-grade answer: it would say 8,000 is not demonstrably the wrong ceiling for the retained
  path either. The one thing this experiment does establish is that 4,000 is not better.

## 10. Limits of this evidence

1. **One input, one revision, one artifact.** Theiss shape, 4 measures, 2 pairs, 11 charts, all
   charts on one four-measure tuple, 21.6 stored values/row, coverage on 100 % of rows. Per-write
   fixed costs and the spill threshold are properties of *this* statement shape and payload width;
   the 41 % temp saving is a threshold crossing of *this* fixture (§4.2), not a scaling law.
2. **Fresh table for the A/B.** The 8000-vs-4000 comparison is measured on an empty table; the
   retained arm exercises the **conflict/update** path (every row updated) and not index growth.
   184's 1.5 M-ballast arm showed the SQL share grows +52 % with a retained large table; this one
   does not reproduce that scale.
3. **The retained state is one pair, one order (A then B), n = 1 per arm.** It was added after the
   fresh comparison showed a credible-looking signal, as pre-registered, but it was not reversed or
   repeated; its 18 s is smaller than the fresh design's own spread, and 9.33 s of it is unexplained
   (§3.4).
4. **The reader residual is inclusive and unexplained at the row level.** It is one number
   (`wall − Σ flush − lease − other statements`) containing parquet, construction, projection,
   buffer and handoff. No per-row instrumentation was installed, deliberately.
5. **Host noise dominates absolute seconds, and the sign of `S` is not identified** (§6.3). Other
   stacks were resident throughout (the `mkobi-*` development stack: app, rq-worker, db, redis,
   frontend; `qdrant`; two test DB stacks; and a `mkobi-codex201-review-test-*` stack that appeared
   during the campaign). The probe's 4-CPU quota is shared, which the whole-VM `/proc/stat` fraction
   (18–27 % of 16 CPUs) cannot resolve — the same effect 188 recorded as F10. Read absolute seconds
   as ±25 %, and treat any single-pair difference below ~13 s as uninformative.
6. **The database memory measurement is saturated, not discriminating.** `memory.current` and the
   cgroup peak sit at ~2,045–2,047 MiB against the 2,048 MiB cap in every measured window (page
   cache included), so "database peak" is a statement about the limit, not about the arms.
7. **WAL is one counter.** Only `pg_stat_wal.wal_bytes` was read; `wal_records`, `wal_fpi`,
   `wal_buffers_full` and the checkpoint accounting were not captured, so no WAL mechanism can be
   separated (§3.4).
8. **Instrumentation overhead was not calibrated in-process.** The per-statement ledger builds one
   small dict and one normalised string per statement (~1,000 statements/run), the serializer hook
   hashes 676 MB of document characters (~1–2 s of CPU) and a per-flush timer wraps
   `save_aggregates`. All of it is present in **both** arms, so the comparison is symmetric, but the
   absolute seconds are inflated relative to an uninstrumented worker by an amount this task did not
   measure (184 measured 11–21 % for its much heavier per-row wrappers; this is far lighter).
9. **`pg_stat_database` and `log_temp_files` are two views of one event.** Exact agreement is
   expected, not independent (§4.1), and neither identifies the executor node (184's open question).
   `work_mem` was not raised, so the spill is a property of the statement, not of a tuned budget.
10. **`S / W_import = 0.92 %` is a projection** against a 94.011 s measurement taken on another
    revision and host; the local whole path (333 s) is reported separately. Neither is a production
    claim.
11. **The full-path phase is a transcription, not `run_ingestion_batch` itself** (§2), which is why
    G3's terminal-status clause is unmet (§7.4).
12. **No A/A timing control at the same ceiling** was run; the six A and five B samples are the only
    spread estimate, and the same-work gates prove they are the same publications.
13. **The decision arithmetic in `analyse200.py` implements only the two scalar clauses** of the
    pre-registered rule (`S > V`, `S ≥ 9.4011`). The per-ordering clause, the gate clause and the
    `INCONCLUSIVE` branch were evaluated by hand in §6.3–§7 and are not automated; the JSON field
    names should be read as "scalar clauses only".
14. **One extra publication exists in the server log without a run JSON** (backend pid 340, ~15:07,
    per-pid spill 584,523,022 B — a *different* prepared artifact, i.e. the first end-to-end attempt
    disclosed in §2 as undiagnosable). Its spill differs from the campaign artifact's by 3,582 B,
    which is consistent with that attempt having prepared its own rows. It is not used anywhere in
    this report.

## 11. Reproduction, artefacts, teardown

Owned resources: network `mkobi-200-net`, containers `mkobi-200-db` (pinned digest) and
`mkobi-200-redis`, all labelled `mkobi.task=200`, plus the probe image. Reproduction:

```bash
git archive --format=tar HEAD src alembic alembic.ini | tar -x -C build
# build/Dockerfile: FROM mkobi/codex-review:182 ; COPY src/ /app/src/ ; COPY alembic/ /app/alembic/ ; COPY alembic.ini /app/alembic.ini
docker build -t mkobi/200-probe:3859bcad build
docker network create --label mkobi.task=200 mkobi-200-net
docker run -d --name mkobi-200-db --label mkobi.task=200 --network mkobi-200-net \
  --cpus 2 --memory 2g --memory-swap 2g -p 127.0.0.1::5432 \
  -e POSTGRES_DB=bidb -e POSTGRES_USER=postgres -e POSTGRES_PASSWORD=… \
  -e MKOBI_APP_PASSWORD=… -e POSTGRES_INITDB_ARGS="--locale-provider=builtin --locale=C.UTF-8" \
  -v "$PWD/docker/init-scripts:/docker-entrypoint-initdb.d:ro" \
  postgres@sha256:3725f4e2499eef5134592b3b4ab79a543ed7f8e533b05b5b637af926630f6650 \
  -c log_min_duration_statement=0 -c "log_line_prefix=%m [%p] " -c log_statement=none \
  -c log_parameter_max_length=0 -c log_temp_files=0
docker run -d --name mkobi-200-redis --label mkobi.task=200 --network mkobi-200-net redis:7.4-alpine

# whole path, then the A/B (one artifact, replayed)
docker run --rm --network mkobi-200-net --cpus 4 --memory 5g --memory-swap 5g \
  -e PROBE_APP_ROOT=/app -e UPLOAD__TEMP_DIR=/work/staging \
  -e PROBE_DB_HOST=mkobi-200-db -e PROBE_DB_NAME=bidb_test_200probe \
  -e PROBE_DB_PASSWORD=… -e PROBE_ADMIN_PASSWORD=… -e REDIS__HOST=mkobi-200-redis \
  -v "$PWD/.ai/tmp/200-evidence:/probe" -v "$PWD/.ai/tmp/200-evidence/work:/work" \
  -v "$PWD/.ai/tmp/187-evidence/input:/input:ro" \
  --entrypoint /app/.venv/bin/python mkobi/200-probe:3859bcad /probe/probe200.py \
  --spec full --out /work/raw/full-1.json
#   --spec a,b | b,a | a,b,a,b | ra,rb | rollback

# server-side split and the post-review recomputations (host-side, no container)
docker logs mkobi-200-db > work/db.log
python analyse200.py        # writes work/analysis.json (scalar clauses only, see §10.13)
python paired.py            # per-pair decomposition, §5
python post-review.py       # driver residual, retained decomposition, checkpoints
python g2-recompute.py      # G2 from the artifact, §7.2
python f11-reconcile.py     # serializer-character reconciliation, §4.3
```

Artefacts (all under `.ai/tmp/200-evidence/`, ~383 MB total, scratch/ignored): `preregistration.md`,
`probe200.py` (the harness), `analyse200.py`, `closure.py`, `final-numbers.py`, `dbmem.py`,
`paired.py`, `post-review.py`, `g2-recompute.py`, `f11-reconcile.py`, `sample-db-memory.ps1`,
`build/` (the exact build context), `work/artifact/` + `work/artifact2/` (the prepared artifacts with
per-part sha256 — they make a re-run possible without a new preparation; the per-arm staging copies
were deleted after the campaign), `work/raw/*.json` + `.log` (per-run evidence), `work/db.log` (all
server-side statements), `work/analysis.json`, `work/paired.out`, `work/post-review.out`,
`work/gate-g2.out`, `work/gate-g4-encoding.out`, `work/db-memory.csv`, `work/int-float-control.out`.

**Teardown**, verified after the last run:

```text
docker ps -a --filter label=mkobi.task=200 --format '{{.Names}}'   -> (empty)
docker volume ls --filter label=mkobi.task=200 --format '{{.Name}}' -> (empty)
docker network ls --filter label=mkobi.task=200 --format '{{.Name}}' -> (empty)
docker ps -a --filter name=mkobi-200 --format '{{.Names}}'          -> (empty)
docker images | grep 200-probe                                      -> (none; image deleted)
```

The pre-existing reference/development stacks (`mkobi-app-1`, `mkobi-db-1`, `mkobi-rq-worker-1`,
`mkobi-redis-1`, `mkobi-frontend-1`, `mkobi-test-test-*`, `qdrant`) were never started, stopped or
touched; their start times predate the campaign. The 187 input files are read-only mounted and their
sha256 values are unchanged.

**No change to production, tests, docs or plans.** `git status --porcelain` after the campaign lists
only pre-existing third-party edits (`M .ai/plans/codex/72-managed-import-performance.md`,
`M .ai/plans/codex/75-clean-checkout-gate-merge-review.md`, `?? .ai/research/197-…`, `?? .ai/tasks/todo/`)
and this task's own untracked outputs. `git diff --stat 3859bcad..HEAD -- src tests docs alembic` is
**empty**; `src/` is byte-clean. `HEAD` advanced from `3859bcad` to `a3755527` during and after the
campaign, but only through other agents' task/plan commits under `.ai/` (6 files, none outside
`.ai/`) — nothing was committed by this task. The task file is untracked and unmodified
(`sha256 f8c3f76e98d4352bcb6a04399611dc75207ef2b429c33ca993cc48f1c5a5dab6`, still `status: pending`,
`validate_gate: pending`).

## 12. Recorded decision — 2026-12-02

Recorded by the Tech Lead / verification owner of task 200. This is the decision of record; §9 states
the measurement that implements it.

1. **The 4,000-row ceiling is PARKED PERMANENTLY.** Do not schedule that change. The basis is the
   materiality bound (§6.2: eliminating the entire spill is worth at most 6.39 s of server execute,
   6.8 % of the reference import, below the 9.4011 s bar) and the equivalence of every publishable
   outcome (§7: byte-identical payloads, options, revisions, terminal status, rollback), **not** a
   point estimate whose sign is not identified (`S` moves from −9.556 s to +9.101 s on defensible
   sample-inclusion choices, §6.3).
2. **The retained-table reversal is recorded as SUGGESTIVE, not established.** It must not be cited
   as evidence that smaller writes are harmful until a paired, reversed retained-table test with WAL
   decomposition (`wal_fpi`, `wal_records`, checkpoint counts) identifies the mechanism. The reasons
   are in §3.4: only 8.70 s of the +18.03 s is named write-path cost, 9.33 s sits in the reader
   residual this same document calls ceiling-independent on a fresh table, the WAL difference
   coincides with one extra checkpoint inside B's window, and it is n = 1 per arm.
3. **Next measurement unit:** a paired, reversed **retained-table test at 16,000 rows** (toward
   `ROWS_PER_STATEMENT = 16,383`), **not** the `aggregate_record` split. Rationale: 188's reopen
   trigger — publication ≥ 50 % of a whole import — is unmet at **43 %** (139.9 s of 322.8 s,
   §6.4), so re-opening its parked candidate now would re-litigate without new information; and the
   retained result, if real, points the opposite way from the tested hypothesis, which is the only
   direction with a measured signal to confirm or kill.
4. **The whole-import projection stays labelled as a projection: 0.92 %** (§6.4). It is not an
   observed whole-import saving and must not be quoted as one.
5. **G2 is closed as "equivalence holds under a stable projection"** (§7.2): the option value set
   recomputes from the fixed artifact to `88862632…`, the value observed in two independent
   dashboards, and the fourteen stored digests were an artefact of the earlier un-normalised query.

