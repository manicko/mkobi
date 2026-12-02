# Window G: the oracle digest and the 28.28 % dispersion

Written 2026-11-30 by the t2.4 harness session that took over at the 80 %-context stop.
No production code was changed, no ingestion was run, the reference stack stayed
stopped and the dataset was not touched. One **read-only** re-export was made from the
retained disposable database (Task 1 permits it; §1.3). Everything else below is
recomputed from the retained window-G artefacts.

Artefacts read: `U8/`, `U9/`, `U10/`, `W4/` under `.ai/tmp/t24-evidence/`,
`windowG/series.json`, `windowG/receipt.json`, `ledger.jsonl`.
Scratch produced by this session: `.ai/tmp/t24-evidence/t24-timing/`
(`analyse_g.py`, `compare_samples.py`, `probe_retained_db.py`, `probe_corrected_o4.py`,
`probe_graph_config.py`, `probe_stat_io_columns.py`, `verify_o4_fix.py`, `o4-recheck.json`).
Harness change: `t2.4/bench/evidence_export.py::oracle` (§1.4, §1.5).

---

## 0. Verdicts

| Question | Verdict |
|---|---|
| Why do `O4_key_set_digest` values differ between U8/U9/U10? | **(a) harness defect.** The digest hashed `graph_id`, which is `uuid5(NS, f"{dashboard_id}:…")` over a dashboard id that is fresh in every run. It also hashed the *sorted order* of those ids, so it could not be equal across runs even if content were byte-identical. Not a content difference. |
| Is the content identical? | **Every invariant the artefacts retain is identical** (per-chart row multiset, per-chart dims-hash sums on the retained DB, coverage, eligible-facts sums, payload widths, relation sizes, counters, filter counts, chart definitions and read). Row-level identity for U8/U9 is **not provable** — those databases were destroyed by the next `down -v` and the retained 200-row sample recorded only graph ids (§1.6). |
| What produced δ = 28.28 %? | A **uniform loss of per-second capacity in the guest**, not extra work and not a discrete event: identical I/O volume, identical fsync latency, worker CPU-seconds **+33 %** for identical output, every phase slower, no stall > 3 s. 89.7 % of the 534.4 s sits in the upsert phase. |
| What remains unattributed | Whether that capacity loss was Windows-host vCPU contention, CPU frequency/thermal state, or memory bandwidth. The harness had **no in-run host measurement**, and the one field that would have separated disk latency from CPU (per-operation I/O timing) was never exported. |
| Recommended baseline | n = 5–7 runs in one session, distribution not point estimate, **paired** A/B within the same session, δ_tier taken from that session's own range, plus four missing per-run measurements. The pre-registered `2.5 × δ` rule is **not purchasable** at δ = 28 % (see §3.4). |

---

## 1. Task 1 — the digest

### 1.1 What `O4_key_set_digest` actually hashed (before)

`evidence_export.py::oracle`, window-G version:

```python
digest_rows = _psql(
    "select graph_id, "
    "sum(('x' || substr(md5(dims::text), 1, 15))::bit(60)::bigint), "
    "count(distinct md5(dims::text)) "
    "from aggregated_data group by graph_id order by 1"
)
digest = hashlib.sha256()
for row in digest_rows:
    digest.update(f"{row[0]}:{row[1]}:{row[2]}\n".encode())
```

So the hashed bytes are, per graph, `"<graph_id>:<sum of 60-bit md5 prefixes of dims::text>:<count distinct dims>\n"`,
concatenated in `graph_id` order. Two run-varying things entered the digest:

1. **`graph_id` itself.** `dashboard_package_service.runtime_id` derives it:
   `uuid5(UUID("14aac124-d472-518d-807c-7157d1066b1c"), f"{dashboard_id}:{package_key}:{kind}:{local_key}")`.
   `dashboard_id` is a fresh random UUID per run (`7e40c527…` U8, `846edfda…` U9,
   `7a4abcee…` U10), so **all 11 graph ids differ in every run** — visible directly in
   `O3_per_graph` of the three `oracle.json` files, whose key sets are disjoint.
2. **The sort order**, `order by graph_id`, which is a function of those same ids.

Nothing else entered it. `dims`/`metrics` are `jsonb` (verified: `information_schema` says
`jsonb`, and `count(*) where dims::text <> jsonb(dims::text)::text` = 0), so
`md5(dims::text)` is canonical and order-insensitive to key insertion;
`sum(bigint)` is computed as `numeric` (max value seen 1.29e24) and cannot overflow.

`count(distinct md5(dims::text))` equals `count(*)` for **all 11 charts** on the retained
database, i.e. every dims tuple is unique within its chart: the distinct-count component
carries no information that `O3_per_graph` does not already carry. The discriminating
power of O4 rests entirely on the 60-bit prefix sums.

### 1.2 The database was not destroyed for the last run

`run_measured.ps1` starts with `docker compose … down -v` and ends with `down`
(volumes kept). The last measured step was U10, so **`mkobi-t2_postgres_data` still holds
U10's 7,112,420 rows**. It was re-opened read-only for this task and closed again
(`up -d db` → queries → `down`, volumes kept).

### 1.3 Reproduction: the old formula is a stable function of content **and ids**

On the retained (U10) database, the unchanged window-G query was run twice, in two
separate processes:

| | value |
|---|---|
| stored `U10/oracle.json` `O4_key_set_digest` | `ecca19414385c64b04e0fa6fa9d262ed3a7a43e3395c217bb4cddb5bb51c019c` |
| recomputation 1 | `ecca19414385c64b04e0fa6fa9d262ed3a7a43e3395c217bb4cddb5bb51c019c` |
| recomputation 2 | `ecca19414385c64b04e0fa6fa9d262ed3a7a43e3395c217bb4cddb5bb51c019c` |

The digest is deterministic and reproduces byte-for-byte. That also confirms the retained
volume **is** U10's. Since the only cross-run-varying input is `graph_id`, the U8/U9/U10
mismatch is fully explained by (a): *same content, different ids*.

### 1.4 The fix

`evidence_export.py::oracle` now keys the digest on the **chart definition** instead of
the graph id, and records the components so a future mismatch is diffable:

```sql
select g.type::text, g.name, g.dimensions::text, g.metrics::text,
       count(*),
       sum(('x' || substr(md5(a.dims::text), 1, 15))::bit(60)::bigint),
       count(distinct md5(a.dims::text))
from aggregated_data a join graphs g on g.id = a.graph_id
group by 1,2,3,4 order by 1,2,3,4
```

`type`, `name`, `dimensions`, `metrics` are declared by the dashboard package and are
identical in every run (the package projection writes them, and the driver requests the
same 11 chart ids). Each row is serialised as canonical JSON (`sort_keys`, UTF-8) and the
sha256 is taken over the 11 lines. New artefact fields: `O4_method`, `O4_excluded`,
`O4_per_chart_components` (the 11 verbatim tuples). Schema bumped to `mkobi.t24.oracle/2`.

Verified against the retained database, twice, in two processes:

| | value |
|---|---|
| new digest (run 1) | `f6a81b0e6f0de7751e90991721c8ee0436dbdd484de1236c43b94eae30e4f1c0` |
| new digest (run 2) | `f6a81b0e6f0de7751e90991721c8ee0436dbdd484de1236c43b94eae30e4f1c0` |
| charts / rows | 11 / 7,112,420 |

`py_compile`, `ruff check --isolated --select E,F,W,I,B,UP,SIM --line-length 100` on
`t2.4/` pass.

### 1.5 Second defect found: the row sample was empty of content

`bounded_row_sample_200` was selected as `graph_id || '|' || dims::text || '|' || metrics::text`
but `db.py` runs psql with `-F '|'`, so psql split that single column on the pipes and the
exporter kept `row[0]` — **the artefact contains 200 graph ids and no dims/metrics at all**
(all 200 entries in all four oracle files). It is now
`select graph_id, md5(dims::text), md5(metrics::text) … limit 200`, recorded as
`[{graph_id, dims_md5, metrics_md5}]` with a note that the comparable part across runs is
the `(dims_md5, metrics_md5)` multiset.

### 1.6 What the retained artefacts do and do not prove about content

Identical in U8 / U9 / U10 (source in brackets):

| invariant | U8 | U9 | U10 |
|---|---|---|---|
| rows (O1) | 7,112,420 | 7,112,420 | 7,112,420 |
| per-chart row multiset (O3) | 1,066,247 · 815,549 · 714,924 · 604,940 · 565,418 · 6 × 557,557 | same | same |
| coverage-bearing / rows (O6a) | 7,112,420 / 7,112,420 | same | same |
| `eligible_facts` per chart (O5) | 2,152,877 | 2,152,877 | 2,152,877 |
| per-chart `dims_md5_sum` (retained DB, corrected export) | n/a (DB gone) | n/a | 5 × 321,474,609,519,324,963,774,365 · 321,141,312,873,584,707,666,876 · 326,051,662,770,116,501,380,167 · 348,976,487,820,214,800,182,954 · 412,375,112,641,585,286,373,020 · 470,664,771,027,247,962,615,710 · 614,444,335,905,082,343,275,829 |
| payload width `count,avg dims,max dims,avg metrics,max metrics,avg metrics−coverage` | 7,112,420 · 276 · 396 · 722 · 740 · 151 | same | same |
| relation heap / index / total (B) | 8,299,454,464 / 4,202,135,552 / 12,503,793,664 | 8,299,110,400 / 4,204,642,304 / 12,505,939,968 | 8,299,356,160 / 4,201,684,992 / 12,503,252,992 |
| counters: flushes, Σ rows, max, short, last | 893 · 7,112,420 · 8,000 · 11 · 5,557 | same | same |
| dashboard counts / eligible / excluded / source | 3,421,233 / 2,152,877 / 1,268,356 / 7,112,420 | same | same |
| filter-value counts (worker log) | 6 / 1023 / 7 / 3 | 6 / 1023 / 7 / 3 | 6 / 1023 / 7 / 3 |
| chart ids requested, charts read, `published_revision` | 11 ids · 11 · 1 | same | same |
| `data_contract_fingerprint`, definition `fingerprint` | `ca33a50c…`, `742e3ddd…` | same | same |
| input identity digest (35 members, 352,112,434 B) | `434760185…` | same | same |

Not provable from what survives:

- **Row-level identity for U8 and U9.** Their databases were removed by U9's and U10's
  `down -v`; the only row-level artefact (the 200-row sample) was contentless (§1.5).
- Exact measure **values**: the oracle records `eligible_facts` sums only. There is no
  per-measure sum in the artefact, so "measures equal" rests on the payload-width
  invariants and the identical chart definitions, not on a value comparison.

### 1.7 The content-equality oracle, stated

For two runs of the same workload, **must be equal**:

1. `O1_rows`; `O3_graph_count` = 11; the per-chart row multiset keyed by chart definition;
2. per-chart `distinct_dims` (= rows) and per-chart `dims_md5_sum` — exact, no tolerance;
3. `O4_key_set_digest` (schema `/2`) — exact, chart-keyed and id-free;
4. coverage bearing rows / rows, `eligible_facts` per chart (exact);
5. counters: flush count, sum of rows, max batch, short writes, last write;
6. relation sizes: total within **0.25 %** (observed spread 0.05 %);
7. payload widths: average dims and metrics within **1 byte** (observed exact).

**May differ** (and must not be hashed or compared): `graph_id`, `dashboard_id`,
`batch_id`, task/job ids, worker and lock ids, all timestamps (`recorded_utc`,
`stats_reset`, `started/finished`), page-cache counters, WAL volume, checkpoint placement,
and anything derived from them. `graph.name` is allowed in the key because it is a
package-declared title, not a generated identifier; if a future package renames a chart the
digest *should* change.

**Missing and recommended**: add per-measure sums per chart (numeric, compared at 1e-9
relative) to O5 — that is the only measure-value equality the plan asks for and the
current oracle cannot express it.

### 1.8 Verdict on Task 1

**(a), a harness defect.** The digest was not a content oracle: it hashed a per-run UUID
and a per-run ordering. It has been fixed, the fixed form has been verified stable on the
retained U10 database, and the content of U8/U9/U10 is identical in every invariant the
artefacts retain. The residual risk is narrow and should be stated rather than hidden:
row-level dims values for U8/U9 cannot be re-derived, because the only row-level export
was empty of content and those databases no longer exist.

---

## 2. Task 2 — δ = 28.28 %

Durations 1,562.400 / 1,889.753 / 2,096.808 s; range 534.408 s; max/min 1.342; the
per-step increments are **+327.4 s then +207.1 s** — a monotone ramp, not a step.

### 2.1 Where the time is

From `rq-worker.log` (job duration, dequeue, first/last `Upserted`) and `driver/result.json`:

| phase | U8 | U9 | U10 | U8→U10 |
|---|---|---|---|---|
| client upload (`batch_created→members_uploaded`) | 11.324 | 12.972 | 13.533 | +2.2 s |
| queue + prep (`queued` seen at …) | ~2 | ~2 | ~2 | 0 |
| **ingest before first flush** (dequeue → first upsert) | **385** | **442** | **440** | +55 s (+14.3 %) |
| **upsert phase** (first → last flush, 893 round-trips) | **1,175** | **1,447** | **1,654** | **+479 s (+40.7 %)** |
| tail (filter values, dispose) | 2 | 2 | 3 | +1 s |
| worker job total | 1,562.187 | 1,890.598 | 2,096.145 | +534.0 s |
| chart read (`status_settled→package_query`, 3 groups) | 42.34 | 44.20 | 54.97 | +12.6 s (+29.8 %) |

**89.7 % of δ is the upsert phase**, and inside it the loss is uniform: mean flush spacing
1.32 → 1.62 → 1.85 s, median 1 → 2 → 2 s, p90 2 → 2 → 2 s, p99 2 → 2 → 3 s, max 2 → 2 → 3 s,
top-10 gaps = 1.4–1.8 % of the phase. There is no stall, no retry, no re-dequeue: per-flush
throughput fell 6,053 → 4,301 rows/s (−29 %).

### 2.2 Page cache / I/O — **excluded as the explanation**

`fingerprint.json` (before→after deltas, `pg_stat_io` summed over all backends):

| | U8 | U9 | U10 | spread |
|---|---|---|---|---|
| `read_bytes` | 62,321,901,568 | 62,329,896,960 | 62,402,117,632 | **0.13 %** |
| `reads` | 4,274,103 | 4,275,417 | 4,284,147 | 0.23 % |
| `hits` | 313,582,008 | 313,283,568 | 312,940,960 | 0.20 % |
| `evictions` | 6,552,038 | 6,643,975 | 6,543,210 | 1.54 % (slowest run has the **fewest**) |
| `extends` | 1,526,745 | 1,527,008 | 1,526,677 | 0.02 % |
| miss fraction | 2.3686 % | 2.3711 % | 2.3763 % | 0.33 % relative |
| `write_bytes` | 71,215,292,416 | 73,277,046,784 | 70,793,068,544 | 3.5 % (slowest run writes the **least**) |

The identical `read_bytes`/`evictions`/`extends` mean the guest requested the same pages
in the same order; the miss fraction moves 0.33 % relative while the run takes 34 % longer.
Cache behaviour does not separate U8 from U10 — if anything it points the other way (U10
evicted least, wrote least, and was slowest). `memory.stat` `pgscan/pgsteal` are 0 in all
three (WSL cgroup v2 does not populate them), so they neither confirm nor exclude
host-level reclaim.

### 2.3 Background load — **the strongest correlate, and still not a cause**

Gate receipts (60 s window, 120 s settle, before each run):

| | mean | p90 | max | duration | top attributed process |
|---|---|---|---|---|---|
| W4 (excluded) | 2.07 % | 6.58 % | 10.54 % | **1,552.206** | — |
| U8 | 1.79 % | 4.13 % | 6.03 % | 1,562.400 | `com.docker.backend` 1.03 CPU-s |
| U9 | 4.49 % | 6.55 % | 9.45 % | 1,889.753 | `OpenCode` 5.67 CPU-s (32 % of attributed) |
| U10 | 4.92 % | 9.35 % | 27.79 % | 2,096.808 | `ChatGPT` 8.30 CPU-s (40 % of attributed) |

Among the three measured runs, mean, p90 and max are all monotone with duration (3/3), and
the two slowest runs are the two whose pre-run host carried 2.5× the mean load of the fastest
pair. **But the ordering breaks on W4**: 2.07 % mean and a p90 of 6.58 % — statistically
indistinguishable from U9's — for the fastest run of the window, 338 s quicker than U9.

So the pre-run load separates the fast pair from the slow pair only if W4 is ignored, i.e.
it is a 2-of-4 pattern on one variable, with one clear counterexample. It is the strongest
correlate available in the artefacts and it is *not* sufficient to attribute δ. It is also a
*pre-run* sample: there is **no post-run or in-run background fingerprint anywhere** in the
artefacts, so the campaign cannot say the load was present while the run executed.

Loads of this size cannot directly account for 34 % of wall time on 16 logical CPUs; what
they *can* do is mark a host state (something resident) during which the guest was slower.
That is the interpretation the evidence supports, and no stronger one.

### 2.4 Gap between runs — **excluded**

Ledger arithmetic (previous `finished_utc` → next `started_utc`):

| | gap | duration |
|---|---|---|
| W4 → U8 | 16.6 min | 1,562.400 |
| U8 → U9 | 16.8 min | 1,889.753 |
| U9 → U10 | 18.3 min | 2,096.808 |

The gaps are constant to ±1.7 min while durations move 34 %; the correlation is
arithmetically incapable of explaining δ. **But the receipts that report the gap are
wrong**: `gate.json` claims 75.438 / 75.601 / 77.108 min, while its own inputs
(`recorded_utc` − `previous_utc`) give 12.3 / 12.5 / 14.0 min — a **constant +63.1 min
offset** in all three. The runner's own check (which computed 16.6 min from the ledger and
allowed the run) was right; the gate's `since_previous_step` figure must not be quoted,
and on the gate's own arithmetic the 15-minute floor would *not* have been met (12–14 min).
This is an evidence-integrity defect to fix before the next window, not a cause of δ.

### 2.5 WAL, checkpoints, `stats_reset`, autovacuum — **excluded**

| | U8 | U9 | U10 |
|---|---|---|---|
| `wal_bytes` | 32.57 GB | 33.65 GB (+3.3 %) | 32.37 GB (−0.6 %) |
| `wal_fpi` | 1,958,801 | 2,099,497 | 1,934,095 |
| `wal_records` | 66,969,171 | 67,107,579 | 66,938,977 |
| `wal_buffers_full` | 2,932,284 | 3,042,660 | 2,755,431 |
| checkpoints done / requested | 58 / 65 | 57 / 65 | 58 / 66 |
| checkpoint `write_time` (Σ, s) | 1,187.5 | 1,427.5 | 1,606.2 |
| checkpoint fsync `sync_time` (Σ, s) | 5.0 | 5.5 | 5.6 |
| mean fsync per file (ms) | 6.22 | 6.09 | 6.36 |
| longest single sync (ms) | 90 | 97 | 105 |
| mean checkpoint interval (s) | 20.7 | 25.2 | 27.9 |

The slowest run produced the **least** WAL, the fewest full-page images and the fewest
checkpoint buffers; the middle run produced the most. WAL volume therefore does not order
the durations. Checkpoint `write_time` tracks the interval almost exactly
(1,187.5/58 ≈ 20.5 s vs 20.7 s), i.e. the checkpointer is spread over
`checkpoint_completion_target` and the number is an **effect** of the longer run, not a
cause. Fsync latency is flat (6.1–6.4 ms mean, 90–105 ms worst case) — the one disk-level
signal available says the device did not get slower.

`stats_reset`: before = after = 05:38:25.200 / 06:27:12.423 / 07:23:09.418, i.e. 25 / 13 / 11 s
before each job started, and never during a run. The counters are true per-run deltas.

Autovacuum/analyze: `autovacuum_count = 0`, `autoanalyze_count = 0`, `n_dead_tup = 0`,
`n_tup_upd = 0` in all three, and `db.log` has **no** autovacuum or analyze lines. Nothing
competed with the load from inside the database.

### 2.6 Container restarts — **unrecorded; no evidence of an in-run restart**

`RestartCount` is not written by any exporter or ledger entry, and the containers have been
removed, so it cannot be read after the fact. The logs argue against an in-run restart: each
`db.log` has exactly two `database system is ready to accept connections` (initdb's temporary
server, then the real one), **no** `terminated`/`reinitializ`/`PANIC` line, and each
`rq-worker.log` has one dequeue and one `Job OK`. The run's own lifecycle is intact. This is
still a measurement gap: it should be recorded per run from now on.

### 2.7 The explanation the whole picture supports

Take the measurements that are *independent of the workload*:

| | U8 | U9 | U10 |
|---|---|---|---|
| worker CPU-seconds (`cgroup usage_usec` Δ) | 1,936.4 | 2,373.2 | 2,580.4 |
| average cores used (of a 4-core quota) | 1.112 | 1.145 | 1.126 |
| cgroup CPU throttling (`throttled_share`) | 0.25 % | 0.15 % | 0.15 % |
| container CPU pressure ("some"), whole window | 3.6 s | 3.9 s | 4.2 s |
| **CPU-seconds per 1 M rows** | **272.3** | **333.7** | **362.8** |
| worker cgroup bytes written | 1,463 MB | 1,463 MB | 1,464 MB |

Identical output, identical write volume, the same ~1.1 cores of a quota it never came close
to, essentially no throttling and no CPU queueing inside the container — yet **33 % more
CPU-seconds** and 34 % more wall time for the same rows. Whatever the worker waited on, it
did not become CPU-starved by its own cgroup, and the fall in throughput is spread evenly
across every phase (ingest +14 %, upsert +41 %, chart read +30 %, upload +19 %), not localised.

That is the signature of the **guest's per-second capacity being lower** during U9/U10 —
fewer usable cycles per second, or more cycles per unit of work (higher stall rate) —
upstream of the container. It is *not* the workload (§2.1, §2.5), *not* the page cache
(§2.2), *not* the gap (§2.4), *not* autovacuum (§2.5) and *not* a discrete interference
event (§2.1, no gap > 3 s in 892).

### 2.8 What remains unattributed

1. **Which** capacity mechanism: Windows-host vCPU contention/preemption of the WSL VM,
   CPU frequency/thermal/power state, or memory-bandwidth/reclaim pressure. The in-guest
   `cpu.pressure` cannot distinguish them (the harness says so itself), and there is no
   host-side series during the run.
2. **In-run host load.** Only a 60 s pre-run sample exists (§2.3), and it cannot be
   converted into an effect size.
3. **I/O latency per operation.** `track_io_timing = on` was set, `pg_stat_io` carries
   `read_time`, `write_time`, `writeback_time`, `fsyncs`, `fsync_time` — and
   `pg_snapshot.py`'s `stat_io` query selected none of them. Those counters died with the
   container restart; they cannot be recovered for U8/U9/U10.
4. **`RestartCount`** per run (§2.6).
5. Whether the *historical* 2,096.597 s reference is a fast/slow draw of this same wide
   distribution. With U2 1,843.9, U9 1,889.8, U10 2,096.8 on one side and 1,552–1,651 on
   the other, the "the tier is now 25 % faster" claim in the handoff is inside the range
   this host has produced within one day. It is not resolvable with the current evidence.

The honest headline for the campaign: **on this host, on this day, the same workload took
between 1,552 and 2,097 s, and the campaign cannot say why.** That is a property of the
measurement environment, not of the ingestion tier, and it is the finding that should
govern the baseline protocol.

---

## 3. Task 3 — recommended baseline protocol (not executed)

### 3.1 Design

1. **One session, n = 5–7 measured runs**, same arm, same reset mode (`down -v` + migrate),
   no ad-hoc exclusions. Pre-register exactly one warm-up (`W`) and publish it.
2. **Gap policy**: ≥ 15 min from the ledger's `finished_utc` to the next `started_utc`
   (window G achieved 16.6–18.3 min), the idle period measured, teardown inside it declared,
   and the gate's arithmetic fixed so the receipt agrees with its own inputs (§2.4).
3. **Report a distribution, never a point estimate**: n, min, median, max, range, sd, CV,
   the individual signed consecutive deltas, and the drift (first vs last anchor). A single
   number must not be quoted as "the baseline".
4. **Paired A/B, same session, alternating order** (A/B/A/B…), 4–5 pairs minimum, statistic
   = median of the per-pair signed differences with a sign test, *not* the between-run CV.
   Pairing is the only device that removes the day-long drift this window demonstrated
   (327 s then 207 s of ramp).
5. **Every run carries**: arm state read back, reset mode, ledger gap, background
   fingerprint (mean/p90/max/attribution), cache fingerprint *with its predecessor*,
   timebase ratio, image id, `RestartCount`, worker CPU-seconds and CPU-seconds per 1 M rows.

### 3.2 Additions the harness must make first (cheap, all in existing files)

- `pg_snapshot.py` `stat_io`: also select `sum(read_time)`, `sum(write_time)`,
  `sum(writeback_time)`, `sum(fsyncs)`, `sum(fsync_time)` (all present on PG 18.6, verified)
  and export their deltas in `fingerprint.json`. This is the measurement that separates
  "disk slower" from "CPU slower" and it was available and discarded.
- `host.json`: record `docker inspect … .RestartCount` and `.State.StartedAt` for every service.
- `quiescence.ps1`: fix the `since_previous_step` arithmetic (constant +63.1 min error).
- Run `typeperf` for the **whole run**, not 60 s before it, into the run directory.
- Keep the corrected O4 (§1.4); re-baseline the digest value (`f6a81b0e…` for U10's content).

### 3.3 What δ the campaign should use

Take `δ_tier` from the baseline session's own range: `(max − min)/median`. Window G gives
28.28 % on that definition (CV 14.6 %); window E's trio gives **0.74 %** on the same
definition (CV 0.37 %); window D's U3-vs-U4 pair differs 11.8 %. Note the definitional trap:
window E's headline "δ = 0.37 %" is the **CV**, window G's "28.28 %" is **range/median** —
they are different statistics and must not be compared as such. On a common definition the
contradiction is 0.74 % vs 28.28 %, which is still two orders of magnitude and still cannot
both describe the same tier. The tier's true reproducibility is **at least as bad as the
worst window observed**, so a single-session baseline is the only defensible source and the
number must be re-measured, not inherited — and the statistic must be named every time it is
quoted.

### 3.4 Where the pre-registered criteria conflict with the host

- `δ_eff = max(δ_tier, 5 %)` and "a causal claim needs ≥ 2.5 × δ_eff". At δ = 28.28 % that
  is a **70 % effect**; at the campaign's honest mid range (~12 %) it is 30 %. **No
  hypothesis in the campaign predicts 70 %**, and only HYP-04's 29–34 % candidate could
  clear 30 % — and only if the baseline session reproduces ~12 % rather than 28 %.
  As written, the rule makes full-tier A/B unaffordable *and* unnecessary: it forbids the
  claim it was designed to discipline.
- The G1-d absolute band around 2,096.597 s cannot be used while one day's own runs span
  1,552–2,097 s; the validator's fix 7 (distributions, not a point) is the correct remedy
  and should be completed by deleting the band from the plan text, not only from the gate.
- `G1-f`'s trend rule (`|r| < 0.5`) is invented in `windowE_series.py`; with n = 3 it cannot
  discriminate drift from noise. Replace with the paired design (§3.1.4).
- The 15-minute gap floor is met on ledger arithmetic but **not** on the gate receipt's
  arithmetic (§2.4); until the gate is fixed, the criterion is untestable as implemented.

**Recommendation, one line**: run 5–7 unpaired runs to *characterise* the distribution and
4–5 **paired** A/B replications inside the same session for every causal claim; spend the
pair budget only on HYP-04's candidate and on the direct quantity measurements; move
everything below ~20 % to the 7.1 M ballast rung, where the between-run noise is smaller and
the tier is still production-shaped in row count.

---

## 4. Reproducing

```powershell
$env:PATH = "C:\py_dev\mkobi\.venv\Scripts;" + $env:PATH
$py = "C:\py_dev\mkobi\.venv\Scripts\python.exe"
$d  = "C:\py_dev\mkobi\.ai\tmp\t24-evidence\t24-timing"

& $py $d\analyse_g.py             # flush cadence + per-checkpoint write/sync from the logs
& $py $d\compare_samples.py       # what the 200-row sample actually contains
& $py $d\probe_retained_db.py     # (needs the bench db up) old digest x2 + id-free digest x2
& $py $d\verify_o4_fix.py         # (needs the bench db up) corrected oracle x2
```

The retained-database probes need
`docker compose -p mkobi-t2 -f .ai/audit/pipeline_report_02/t2.4/bench/docker-compose.bench.yml --env-file .ai/tmp/t24-evidence/bench.env up -d db`
and end with `… down` (volumes kept). All queries were read-only; the stack is down again
and the volumes `mkobi-t2_postgres_data`, `mkobi-t2_app_data`, `mkobi-t2_probe_*` are intact.
