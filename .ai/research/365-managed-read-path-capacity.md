# 365 — Managed read-path capacity: re-measurement and change set (TRR-02)

Every number below is quoted from an artifact under `.ai/tmp/365/` (ignored scratch;
cited per table). This report is a **re-measurement**, not a re-derivation of 342 —
`.ai/tmp/342/`, `.ai/tmp/validation-342.md` and `.ai/tmp/357/` are gone
(`RESOURCES.md`, §11).

## 1. Verdict

AC2 is **met**: a real series-count crossing refuses truthfully at 1×/3×/10× with
exact counters and `metric_coverage` present. AC1 is **unmet**: on the pinned
environment the full 10× dashboard read completes in **70.36 s at best / 90.76 s
median** against the 30 s budget and still returns `503` at the wall. The measured
floor is per-row JSONB aggregation over the 313,760-row channel scope and the
141,930-row position scope at 1 vCPU; the one structural option left (a ~7 GB
covering index, §10) is *estimated* to reach only ~45–50 s. No measured change
and no credibly estimated option of this read path closes the gap; the only
remaining levers are a different storage model, a larger budget or reduced
completeness, each outside this task's permitted scope.

## 2. Environment and revision

Pinned acceptance environment (`environment-manifest.json`): worktree
`mkobi-gentle-planet-f484d788`, app and db each `cpus=1.0` / `memory=1 GiB`,
PostgreSQL 19.0 (Debian) image defaults, HEAD `41cd01c4`; change commits in scope
`773cfa77` (production change set) and `3438a6a8` (test tightening).

| PostgreSQL setting | value | `pg_settings.source` |
| --- | --- | --- |
| `shared_buffers` | 128 MiB | configuration file (image) |
| `work_mem` | 4 MiB | default |
| `maintenance_work_mem` | 64 MiB | default |
| `effective_cache_size` | 4 GiB | default |
| `max_parallel_workers_per_gather` | 2 | default |
| `random_page_cost` | 4 | default |
| `jit` | off | default |

Read-path settings (shipped defaults): `max_rows_per_graph` 2000, `max_rows_total`
20000, `max_graphs_per_dashboard` 50, `managed_query_timeout_seconds` 30,
`managed_query_teardown_grace_seconds` 3.0 (`environment-manifest.json`).

**Contention caveat.** The host carried foreign compose projects
(`mkobi-neon-pixel-926ae853` and `mkobi-*`) whose frontend/rq-worker held ~50–64 %
CPU throughout; no clean window was available and foreign containers were never
stopped (only this worktree's own, recorded in `RESOURCES.md`). Per-run
`docker stats` is in `changes/out/retake-1x.stats.log` and
`changes/out/retake-10x.stats.log`: in the 1× set the foreign frontend read 52–64 %
and the foreign rq-worker 24–54 %; the same in the 10× set. The Lane A baseline and
the 3× point (`SUMMARY.md`, `volume/3x/runs.json`) were taken on a quieter host.
Contended runs are reported with their spread and are never used as one half of a
before/after pair; the per-change pairs (§6) are statement-shape and same-protocol.

## 3. Re-derived attribution at 1×/3×/10× (before any change)

Per-family matrix (`attribution/attribution-table.md`); `stmts` counts
`aggregated_data` SELECT executions, `examined` is scan rows incl. filter:

| chart | 1× wall / stmts / examined | 3× wall / stmts | 10× wall / stmts / examined / returned |
| --- | --- | --- | --- |
| G01 | 0.17 s / 6 / 71,664 | 0.97 s / 6 | 5.79 s / 6 / 716,640 / 187 |
| G02 | 0.18 s / 6 / 71,788 | 0.78 s / 6 | 3.12 s / 6 / 716,764 / 187 |
| G03 | 0.17 s / 5 / 59,844 | 0.99 s / 5 | 3.38 s / 5 / 597,324 / 128 |
| G04 | 0.66 s / 7 / 95,551 | 2.68 s / 7 | 10.37 s / 7 / 836,080 / 2,138 |
| G05 | 0.30 s / 9 / 140,080 | 2.35 s / 9 | 7.07 s / 9 / 1,395,324 / 232 |
| G06 | 0.36 s / 8 / 103,610 | 1.51 s / 8 | 7.39 s / 8 / 1,023,660 / 165 |
| G07 | 0.18 s / 8 / 106,484 | 1.60 s / 8 | 8.91 s / 8 / 1,060,163 / 155 |
| G08 | 0.25 s / 8 / 135,199 | 5.08 s / 8 | 7.19 s / 8 / 1,328,155 / 190 |
| G09 | 0.48 s / 8 / 220,256 | 2.21 s / 8 | 13.79 s / 8 / 2,174,492 / 287 |
| G10 | 1.11 s / 8 / 767,887 | 6.05 s / 8 | 30.16 s / 4 / 7,125,592 / 48 (503) |
| G11 | 0.16 s / 7 / 83,608 | 0.86 s / 7 | 4.16 s / 7 / 819,530 / 95 |

Executions per relation: **every reduction executes its filtered relation twice**
(count, then bounded fetch — `_count_and_fetch`); each census and each
missing-dimension pass executes once. The omitted passes (`census-cost.json`,
`attribution-table.md` per-pass sections), 10×:

| pass | G01 | G02 | G03 | G04 | G05 | G06 | G07 | G08 | G09 | G10 | G11 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `market_entity_rank` (×2) | 3.31 | 1.10 | — | 1.12 | 0.77 | 0.65 | 0.83 | 0.66 | 0.62 | 0.59 | 1.04 |
| `observed_range` (per chart) | 0.38 | 0.36 | 0.42 | 0.41 | 0.38 | 2.14 | 2.44 | 0.82 | 0.80 | 1.46 | 0.38 |
| `latest_profile_year` | — | — | — | — | 0.25 | 0.27 | 0.27 | 0.25 | 0.24 | 2.45 | 0.30 |
| `duration_family_totals` | — | — | — | — | 1.00 | — | — | — | — | — | — |
| `comparable_ytd_bounds` | — | — | 0.28 | — | — | — | — | — | — | — | — |
| `weekly_prior` | — | — | — | 6.59 | — | — | — | — | — | — | — |

342's **"~800 k rows removed per chart" is not established**: the cheapest four
families finish 3.1–5.8 s at 10× on the same table, which a uniform ~11.9
s-per-chart scan cannot produce, and only the channel family scans the whole
table (§4). Do not repeat that figure.

## 4. The two contradictions

**C1 — "are the scans uniform across families?" — disproven** (`attribution/contradictions.md`,
`explain-dump/10x-G10-dump.json`). At 10× every family except `channel` uses
`Index Scan idx_aggregated_data_dashboard_graph_audience` (or the date index),
`Rows Removed by Filter = 0`, ~119,440 rows/graph, 3.1–13.8 s. The `channel`
family alone plans `Seq Scan on aggregated_data` with `Rows Removed by Filter:
2,153,243` per loop × 3 loops (~6.46 M examined) to produce ~313,760 rows. At 1×
and 3× the channel family used a bitmap scan on the same index. The cost is
per-graph planner behaviour, not a charge every chart pays. Settled by the
campaign's own `EXPLAIN (ANALYZE, BUFFERS)` at 1×/3×/10× (`attribution/explain/`,
`explain-dump/`).

**C2 — "why does a per-graph census report ≈2.9 M candidate rows?" — a planner
access-path fact, not a widened query** (`attribution/contradictions.md`,
`changes/D0-evidence.json`). `scope_census` is one aggregate with no join and no
CTE and keeps both `dashboard_id =` and `graph_id =`; the 10× plan ignores the
graph predicate as an index condition and walks the table, which is the same
whole-table scan C1 shows. The "2.9 M" was a per-loop average of a parallel plan.
Settled by the channel census SQL/plan in `explain-dump/10x-G10-dump.json` and the
literal-key matchability proof in `tests/dashboard_packages/test_dashboard_query_generic_plan.py`.

## 5. The dominant term before any change

Re-based from Lane A's single-chart runs with G10 measured under an enlarged
deadline instead of its truncated 30.16 s: the true 10× aggregate is **≈164.8 s**
(`SUMMARY.md`, `candidates.json`). The dominant single term is the **channel
family, G10 alone 93.6 s** (`explain-dump/10x-G10-dump.json`: `profile_segments`
46.4 s, `group_missing_dimension_facts` 22.5 s, `scope_census` 19.9 s,
`latest_profile_year` 2.5 s, `observed_range` 1.5 s, `market_entity_rank` 0.9 s).
The census family across charts is ~63.6 s; reductions ~85.3 s; assembly ~2 %
(`assembly-time.json`: 0.63 s of 30 s at 10×). The whole read was later measured
directly at ~150 s warm (`changes/out/before/whole-10x.json`).

## 6. Applied changes

Pre-registration: `changes/index.md` (B0 table) and `candidates.json`.

### 6.1 Composite audience+date expression index — `773cfa77`
Pre-registered expectation (`candidates.json` C2): remove the channel family's
whole-table scans if the access path is the cause. Before/after at 10×, same warm
protocol (`changes/out/warm-before/`, `changes/out/b2-index/`): whole read
**148.48 s → 127.92 s** (run0; run1 194.10 → 145.80). The contention-free
evidence here is the plan change and the channel statements' per-statement
timings; the whole-read deltas above are a same-protocol, same-contention
observation, not a clean measurement. Plan change
(`changes/D0-composite.json`): the four channel statements move from
`Seq Scan on aggregated_data` (6.77 M rows examined) to
`Index Scan idx_aggregated_data_dashboard_graph_audience_date` (313,760 rows) **at
the pinned `random_page_cost = 4`** (cost 1,090,171 → 479,132). The channel
family itself (`changes/out/warm-before/whole-10x.json` →
`changes/out/b2-index/whole-10x.json`, run0) falls from **87.9 s to 57.9 s** —
profile_segments 42.35 → 26.05 s, census 20.41 → 17.97 s, missing-dimension
25.14 → 13.88 s. Out-of-band
`CREATE INDEX CONCURRENTLY` on the populated 6,773,490-row table: built twice,
valid, **50 MB** (btree deduplication). Migration `000000000013` + model
`__table_args__`. Executions unchanged; the survival path removes the whole-table
scan.

### 6.2 Fused profile census + missing-dimension — `773cfa77`
Pre-registered (`candidates.json` C1/C4): merge the two passes over the same
filtered relation. Before/after (`changes/out/b2-b14/`): statements **52 → 46**
(one fewer scan per profile chart); channel census+missing **31.9 s → 8.89 s**;
whole read **127.92 → 85.93 s** (run0). The contention-free evidence here is the
statement count (52 → 46) and the per-pass timings; the whole-read delta is a
same-protocol, same-contention observation, not a clean measurement.
`scope_census_with_missing` returns
facts/covered/missing/observed in one grouped pass; the success-path coverage
counters are **unchanged** (channel and every profile chart
`observed == applicable == measured`, `missing 0`; annual/comparable/scatter
identical).

### 6.3 Refusal-path `metric_coverage` on the omitting branches — `773cfa77`
Pre-registered (`refusal_payload_correction`, `changes/index.md` C6): attach
coverage on `_annual_chart` (shares, totals), `_weekly_chart`, `_profile_chart`
via `_census_coverage`, the census summing the selected measure's observations in
the same pass. Success path unchanged; `_scatter_chart` (unbound) untouched. The
refusal payload satisfies `applicable + missing == observed`; a bucket family
states `measured == applicable`, the entity scatter `measured == 0`. Effect on
AC2 in §9; the refusal-path census is now affordable (channel census ~9 s inside
the read, not the ~42 s that made attachment unaffordable in 343's record).

## 7. Rejected candidates

| candidate | measurement that rejected it |
| --- | --- |
| transaction-local `random_page_cost = 1.1` | whole read 150.25 → 115.41 s (`changes/out/b2-rpc/`), but the channel census then read 899,640 W50+ rows across all dates (20.1 s, worse than 17.6 s seq) and G05 profile_segments regressed 3.56 → 6.32 s. Replaced by the composite index, which keeps the pinned cost. |
| bitmap heap scan (`enable_indexscan=off`) | `changes/item3a-bitmap.json`, 2 reps: census default 8.87/2.88 s vs bitmap 3.54/2.07 s (direction reproduces, magnitude 5.4 s vs 0.8 s — unstable); `profile_segments` 1.88/1.90 → 3.09/3.58 s and `group_missing` 4.88/4.25 → 5.92/5.10 s (consistently slower). A blanket setting is not a clean win. |
| fetch budget+1, count on overflow | `changes/item3b-fetch-split.json`: exact count 2.56 s vs bounded fetch 5.95 s (fetch ≈ 2.3× count, sort-dominated), so removing the count saves only ~30 % of a reduction (~16 s at 10×) and adds a full `budget+1` scan on every refusal — the 10× cardinality G02 refusal already measures 23 s, so a third scan risks the wall; it also changes the "a refusal fetches no payload" contract. |
| shared annual-graph reduction (G01–G04) | Only G01/G02 share the `annual_relation` (G02 a superset with a `year_total` window); G03 is comparable-YTD, G04 is ISO-week current+prior. Reusing G02 for G01 saves the measured `annual_totals` pass (~1.65 s at 10×). `changes/floor.md`. |
| statement-local `work_mem = 64 MB` | three runs 79.80/111.66/104.02 s vs 85.93/129.17 s without — medians within the host spread; per-pass split mixed (channel 18.59 → 15.45 s better, G07–G09 and comparable worse). Did not survive repetition. |
| drop the redundant `EXTRACT(year)` term | `changes/D0-no-extract.json`: removing it lifts the estimate from 3 to 616 rows, but at `random_page_cost = 4` the channel still plans `Seq Scan`; it is not the access path. |
| application-level assembly | `assembly-time.json`: 0.63 s of 30 s at 10× (2.1 %), 0.38 s of 3.4 s at 1× (11 %). A null result — the read is DB-bound. |

## 8. AC1 result — blocked

Clean run sets (`changes/out/retake-1x/`, `retake-10x/`, `retake-10x-503/`), warm,
one cache protocol, no before/after half taken from a contended run:

| set | wall s (each) | median | spread | foreign load |
| --- | --- | --- | --- | --- |
| 1× (5 runs) | 2.96 / 4.10 / 4.10 / 5.87 / 5.98 | 4.10 | 2.02× | frontend 52–64 %, rq-worker 24–54 % |
| 10× completion (3, 900 s) | 70.36 / 90.76 / 105.79 | 90.76 | 1.50× | frontend ~60 %, rq-worker ~25–50 % |
| 10× acceptance (3, 30 s) | `503` ×3 at 30.03 / 30.10 / 30.05 | 30.05 | 1.00× | same |

**1× verdict: no regression.** The fastest clean 1× run (2.96 s) is **below Lane
A's 3.40 s**; the 1× per-pass times are at or below Lane A's (channel
`profile_segments` 0.295 s vs 0.660 s; fused census+missing 0.203 s vs
0.338 s — `changes/out/retake-1x/run2/whole-1x.json` vs `attribution/census-cost.json`).
Payload identity vs Lane A's 1× capture (`volume/1x/runs.json` vs the re-taken
run): **0 non-numeric mismatches**, max numeric relative difference **1.18e-15**
(float last-bit only). The earlier 5.6–7.4 s readings were contention.

## 9. AC2 result — met

Cardinality workload (2500 brands crossing `max_rows_per_graph = 2000`), at
1×/3×/10× source volume (`changes/out/card-1x/`, `card-3x/`, `card-10x/`):

| scale | chart | status | `true_row_count` | `returned_row_count` | reason | coverage | latency |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1× | G02 annual shares | `output_limit` | **6395** | 0 | `output_limit` | present (obs 295,483) | 1.00 s |
| 1× | G03 comparable YTD | `output_limit` | **6225** | 0 | `output_limit` | present | 0.32 s |
| 3× | G02 annual shares | `output_limit` | **6395** | 0 | `output_limit` | present (obs 886,449) | 0.87 s |
| 10× | G02 annual shares | `output_limit` | **6395** | 0 | `output_limit` | present (obs 2,954,830) | 23.07 s |
| 10× | G03 comparable YTD | `output_limit` | **6225** | 0 | `output_limit` | present (obs 2,832,370) | 5.28 s |

The refusal count is identical across volume (cap on series, not rows/time); the
covered population scales ×3/×10. Per-branch refusal census: `_annual_chart`
shares/totals, `_weekly_chart`, `_profile_chart` now carry `metric_coverage`
inside `managed_query_timeout_seconds`; `_scatter_chart` has **no shipped chart**,
so it is measured at repository level only and is **never scored as a green
branch**. (Absolute counts differ from Lane A's 6404/6285 only because
`row_number()` re-assigned brands on the rebuilt fixture.)

## 10. Floor and the remaining option

Best clean 10× = **70.36 s** (`changes/out/retake-10x/run1/whole-10x.json`); residual
shares (`attribution/residual.json`, `changes/floor.md`): channel 22.17 s (31.5 %),
position 11.05 s (15.7 %), `weekly_prior` 6.81 s (9.7 %), G05 4.77, G08 3.65, G07
3.54, G06 2.69, scatter 2.60, comparable 2.41, `observed_range` 2.09, G01 2.03,
weekly_current 1.85, G02 1.79, rank+latest 1.70. The floor is per-row JSONB
extraction/aggregation at 1 vCPU.

**Remaining option — ESTIMATE, not measured, not applied.** A covering expression
index `(dashboard_id, graph_id, (dims->>'audience'), (dims->>'date')) INCLUDE (dims,
metrics)` would let the profile reductions run index-only instead of fetching
313,760 heap rows. Estimated from the measured plain-index (heap read 93,572
buffers) versus bitmap costs: 10× **~45–50 s**; **~7 GB** extra (table+indexes
~9.5 → ~16.5 GB); every write appends to a heap-sized index (~2× write I/O). It
still misses 30 s, so no covering-index variant of this shape closes AC1.

## 11. Missing artifacts from 342

`.ai/tmp/342/`, `.ai/tmp/validation-342.md` and `.ai/tmp/357/` are gone; no
EXPLAIN text, census timing or ordinary timing exists from 342. This report is a
**re-measurement** and inherits none of `extra_context`'s numbers; every figure
above is produced by this campaign (§`RESOURCES.md`).

## 12. What was not measured, and why

- A **quiet-host** 1×/3×/10× set: no clean window existed (foreign load above);
  the sets are reported with per-run contention and the fastest clean point is the
  floor proxy.
- **Index-only scan** cost: only the covering-index *estimate* is given; the index
  was deliberately not built (schema decision + write cost).
- **`_scatter_chart` refusal latency**: unbound, no shipped chart can evidence it.
- **3× cardinality G03**: only G02 measured at 3×; identical code path to the
  measured G02.
- **Byte-exact float identity**: the aggregate-plan change makes sums differ in the
  last bit; proven within 1.2e-15 relative, not byte-equal.
