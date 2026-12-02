# 188 — Residual ingestion/publication cost after the fast paths

Owner of the decision: Codex. Executor: DeepSeek V4.1 Flash. Milestone P03. Research only: no
production, test, schema, dependency or configuration change was made, and no reference dashboard was
touched. Deliverable of task `.ai/tasks/done/188-profile-residual-ingestion-publication-cost_DONE.yaml`.

**Verdict in one paragraph.** On the accepted 186 baseline (`29421a82`), a bounded production-shaped
publication of **302,793 aggregate rows in 41 writes** takes **38.91 s** near-uninstrumented and
**36.32 / 42.47 s** instrumented. **Per-row record and coverage construction is 35.0 % and 35.5 % of the
instrumented publication** (13.10–14.98 s), after subtracting a **measured** in-process wrapper overhead
of 0.13–0.21 s. **Payload encoding, measured for the first time through a dialect-level serializer hook,
is 14.9–15.2 %** (5.42–6.45 s; 247.6 MB of JSONB text, reconciling to **0 bytes** against the published
payload). **Inclusive DB time is 34.5–35.0 % client-observed**, of which **9.74–10.97 s (25.8–26.8 %) is
PostgreSQL execution and 2.47–3.50 s (6.8–8.3 %) is server-side bind**, leaving a **0.31–0.39 s (0.9 %)
driver+transport residual**. The pre-registered rule resolves to **SUPPORTED**: `S_row` is 34.97 % and
35.48 % in the two replays (1.44 % relative spread), inside the pre-registered 25–37 % band, above
`S_enc` in both, and the maximum end-to-end saving if all row construction vanished is 13.6–13.8 s of
the anchor's 38.91 s. The hypothesis is therefore settled — but **the implementation is PARKED**, for two
independent reasons. First, **the one candidate is not a drop-in**: on the baked image it persists `1000`
where production persists `1000.0` when a pair sum arrives as an `int` (§6.1, reproduced with the exact
command and output), so it is not contract-equivalent and must not be implemented in that form. Second,
the payoff is bounded: ~92 % of `MES_row` is the coverage object graph, only its `model_dump` walk and the
validated-model→mapping step are removable, the measured composition is **image-specific** (the same
microbenchmark is *slower* on the repository's Python 3.14 venv, §8.13), and ~10 % of one bounded
publication is a few per cent of a whole import while the residual cost sits DB- and encoding-side.

This is research evidence on one fixed input, one revision and a fresh table. It claims no whole-import
speedup, no ETA and no production extrapolation.

> **Revision note (post-validation).** This document was corrected after the independent review in
> `.ai/tmp/validate-188.md` (ACCEPT-WITH-NOTES). The measured numbers, the six §8 answers, the
> serializer-hook proof and the `SUPPORTED` verdict are unchanged. Corrected here: the candidate's
> equivalence claim (§6.1, a reproduced contract break instead of "already passes"), the verdict
> (PARK, §6.2), the §3.3 double count, the §2.3 sample sentence, the §3.2 closure, the portability of the
> candidate saving (§6.3, §8.13), the stated mechanism (§6.3, no double instance construction), one
> derived percentage (§6.3), the anchor label wherever `W_clean` is used, and the attribution of the
> 14.5 % replay spread (§4.3, §8.11). No measurement was re-run and no production file was touched.

---

## 0. What was asked, and what this closes

Task 188: *"On the accepted 186 baseline, determine whether per-row coverage and record construction
remains a meaningful cost relative to payload encoding and writes."* Two things had to be established
before any number could be trusted:

1. **184's `6.041 s "document build + _canonicalize_dims"` bucket was a conflation.** SQLAlchemy applies
   the JSONB bind processor — stdlib `json.dumps` over an ~8,000-row document — during `_init_compiled`,
   i.e. **before** `before_cursor_execute`. An event-based probe therefore never sees the ~227 MB of
   payload encoding and silently files it into "document build". §2 installs a dialect serializer hook,
   proves it intercepts the **cached compiled statement** on flushes 2..41, and reconciles its byte count
   against the published payload to the byte.
2. **184's per-row wrappers cost 10.7–21.1 % and biased the very component under test.** Here the
   wrappers are allocation-free and their cost is calibrated in-process, then subtracted. Baseline
   details in `.ai/tmp/188-bounds.md` §3.

---

## 1. Identity

| Item | Value |
| --- | --- |
| Revision | `29421a82` (task 186). `git rev-parse HEAD` = `1bca65e5`, whose only change over `29421a82` is one `.ai/tasks/done/187-…yaml` (`git diff --stat 29421a82..HEAD` → 1 file). |
| Image | `mkobi/187-candidate:29421a82` (id `f12f7ce841e2`), `FROM mkobi/codex-review:182` + `COPY src/ /app/src/`. Runtime `source_identity()` reported **the seven tracked module hashes equal to `29421a82`'s blobs**, e.g. `package_batch.py 07812735…`, `manager.py 6f3a04b2…`, `worker bc09234a…`, `metrics.json f6c47923…` (§8). |
| Client | 4 CPU / 5 GiB / no swap, Python 3.12.15, Linux, `POLARS_MAX_THREADS=1` |
| Database | owned `postgres@sha256:3725f4e2499eef5134592b3b4ab79a543ed7f8e533b05b5b637af926630f6650` = PostgreSQL 18.6, 2 CPU / 2 GiB / no swap, loopback-only, stock settings (`shared_buffers=128MB`, `work_mem=4MB`, `fsync=on`, `synchronous_commit=on`, `full_page_writes=on`, `wal_level=replica`), plus `log_min_duration_statement=0`, `log_parameter_max_length=0` (logging only) |
| Broker | owned `redis:7.4-alpine` (rate limit + one enqueue; outside the measured interval) |
| Schema | Alembic head `000000000003`, recreated per repetition; the seven production aggregate indexes present (pkey 6.9 MB, `uq_…_dashboard_graph_dims` 119.0 MB, GIN 14.8 MB, four others) |
| Workload | deterministic synthetic Theiss shape, 23,750 base groups / 92,032 facts, one `.csv.gz` member of 2,562,947 bytes, uploaded through the real service; 302,793 aggregate rows, 155 chunk yields, 41 writes |
| Limits | B07: 35 members, 16 MiB/member compressed, 384 MiB total compressed, 256 MiB/member expanded, 5 GiB total expanded, 2 GiB intermediate, 20 M aggregate rows, 2400 s job timeout — identical to 184 |
| Probe | `.ai/tmp/188-measure/reproduce188m.py` (sha256 `1a3d3bb8…`), analyser `analyse.py` (`859d7eaa…`), pre-registration `preregistration.md` (`29bdd800…`), candidate check `candidate_probe.py` (`142d5c02…`), int-sum check `int_sum_check.py` (`3d330e23…`), raw evidence and the check's captured output `raw/int-sum-check.txt` |
| Host load | see §4.3 — mean 7.08 / 7.31 / 7.15 % of all cores, sampled in-process at 4 Hz |

Reproduction check against 184's *resource* facts (not its timings): WAL **810.0 / 807.6 MB** (184:
807 MB), `temp_bytes` **281,650,204 / 281,651,658 B** (184: 281.65 MB), `blks_read` **3,293 / 3,263**
(184: 3.3 k), `blks_hit` **10.10 M / 10.03 M** (184: 10.0 M). The workload and the accepted writer's
behaviour reproduce 184's measurements essentially exactly; only the client-side cost moved, which is
what 186 changed.

---

## 2. Gate 0 — the measured boundaries, and the six answers

### 2.1 The four figures, kept strictly apart

| Boundary | Seam | Timer | It attributes | It cannot attribute |
| --- | --- | --- | --- | --- |
| **R** | `aggregate_record` inclusive (`package_batch.py:883-902`) with nested `_stored_coverage` (`:849-880`) | two integer `perf_counter_ns` counters, no allocation per row, on the reader thread | row construction inclusive; coverage inclusive; record exclusive = R − C | which construct inside coverage costs what — obtained offline (§3.3) and apportioned |
| **E** | E1 document projection (`manager.py:579-586`), E1a `_canonicalize_dims` (`:116-140`), **E2 the stdlib `json.dumps`** captured through `dialect._json_serializer` | E2: `perf_counter_ns` around the real serializer; E1a: wrapper on the module-level function; E1: residual of `_write_set_based` | payload encoding, in three named pieces | E1's residual mixes the per-row dict build with the statement-cache lookup and cursor creation; it is labelled, not claimed as encoding |
| **D-client** | SQLAlchemy `before_cursor_execute` → `after_cursor_execute` | wall, per statement | asyncpg str→bytes, protocol write, response read, server round trip. **Excludes E2 by construction** (bind processors run before the event) | the internal split |
| **D-server** | PostgreSQL log `duration: … parse/bind/execute …`, per flush, ordered | server clock | server execute (planning, `jsonb_to_recordset`, conflict check, index maintenance, WAL, temp spill) and server bind (decoding `$2` text into `jsonb`) separately | anything the log rounds at millisecond resolution |

`D-client − (D-server-bind + D-server-execute)` is reported as one labelled **driver+transport
residual** and is not split further. `_write_set_based`'s own total is measured as a wrapper, so
`E1 = write_set_based − E1a − E2 − D-client`.

### 2.2 Q1 — does the serializer hook intercept the **cached** compiled statement?

**Yes, proved three ways.**

1. **Installation order.** `install_serializer_hook(engine)` runs in `run_campaign` immediately after
   `get_async_engine()` and **before** `install_instrumentation`, `DatabaseStarter`, the package apply and
   both warm-up publications — i.e. before any aggregate statement can compile. The hook is a closure
   stored on `engine.sync_engine.dialect._json_serializer`, and `sqltypes.py:2806-2810` reads that
   attribute when `bind_processor()` builds the memoised closure at compile time.
2. **The statement was compiled *outside* the measured window, and the hook still fired in it.**
   Server-log evidence from the 40-group gate-0 smoke: exactly **one** `parse` of
   `INSERT INTO aggregated_data …` in the whole run, at `2026-12-01T19:05:14.879Z` on PID 837, while
   the measured publication window was `19:05:16.028 → 19:05:16.303`. The compiled statement (and its
   memoised bind processor) therefore predates the measured interval — and the hook still recorded
   **11 calls for 11 flushes** inside it. If the processor had captured plain `json.dumps`, the count
   would have been 0.
3. **Call count equals flush count in every measured run.** 41/41 (replays), with per-call row counts
   `8,000 × 30`, `7,750 × 6` and the five tails — the exact flush shape, in order, and
   `structure_mismatches = 0` (each call's text starts `[`, ends `]`, and contains exactly one
   `"graph_id"` per row).

The server log shows **0** `parse` calls *inside* the measured window and 11/41 `bind`+`execute` pairs:
asyncpg's prepared statement and SQLAlchemy's compiled statement are both reused, and every reuse still
called the hook. That is the exact failure mode §8 Q1 warned about, and it did not occur.

### 2.3 The bytes reconcile **exactly**

| Quantity | replay 1 | replay 2 |
| --- | ---: | ---: |
| serializer calls | 41 | 41 |
| serializer rows | 302,793 | 302,793 |
| serializer bytes (hook) | **247,616,731** | **247,619,474** |
| published `dims` text bytes (`sum(octet_length(dims::text))`) | 58,660,807 | 58,660,807 |
| published `metrics` text bytes | 165,640,863 | 165,643,606 |
| document scaffold (`75 B × 302,793`) | 22,709,475 | 22,709,475 |
| array brackets/commas (`2 + 2(n−1)`) | 605,586 | 605,586 |
| **expected bytes** | **247,616,731** | **247,619,474** |
| **delta** | **0 B (0.0000 %)** | **0 B (0.0000 %)** |

The scaffold is not hand-counted: it is `len(json.dumps({"graph_id": <uuid>, "dims": {}, "metrics": {}})) − 4`,
i.e. the exact literal `json.dumps` emits with default separators. A 500-row sample additionally shows
`sum(octet_length(metrics::text)) == sum(len(json.dumps(metrics)))` **exactly**, per replay:
274,783 = 274,783 in replay 1 and 274,374 = 274,374 in replay 2, `metrics_delta_bytes = 0` in both. So
PostgreSQL's `jsonb` text rendering is length-identical to the client's `json.dumps` for this payload.

Two assumptions behind the exact zero, stated so the identity is not over-claimed: the hook counts
**characters**, so it equals `octet_length` only while the payload is ASCII (`non_ascii_calls = 0` in both
replays, verified but previously not reported), and the identity would break for a number rendered in
exponent form (`json.dumps(1e-07)` = `1e-07` versus jsonb numeric `0.0000001`), which this fixture does
not contain (§8.12).

The hook is capturing the encoding, and the boundary is agreed.

The 2,743-byte difference between the two replays is float text non-determinism in the Polars reduction
(the same last-ULP non-associativity 184 documented), not a difference in content: both replays publish
the same content digest.

### 2.4 Q2 — how large is flush #1 relative to flushes 2..41?

Measured, per flush, both replays:

| Quantity | flush #1 | flushes 2..41 (mean) | rest median | rest max |
| --- | ---: | ---: | ---: | ---: |
| D-client, replay 1 | **0.525 s** | 0.358 s | 0.377 | 0.465 |
| D-client, replay 2 | **0.409 s** | 0.303 s | 0.316 | 0.419 |
| server bind, replay 1 | **0.162 s** | 0.084 s | 0.089 | 0.123 |
| server bind, replay 2 | **0.142 s** | 0.058 s | 0.054 | 0.123 |
| server execute, replay 1 | **0.335 s** | 0.266 s | 0.279 | 0.362 |
| server execute, replay 2 | **0.246 s** | 0.237 s | 0.249 | 0.323 |
| `save_aggregates`, replay 1 | **0.678 s** | 0.525 s | 0.543 | 0.768 |
| `save_aggregates`, replay 2 | **0.542 s** | 0.443 s | 0.450 | 0.650 |

Flush #1 is a different population, and the difference is in **bind** (+95 % / +144 %) and the client
window (+46 % / +35 %), exactly as a first-parse/first-spill effect predicts. It is reported separately
everywhere and is never folded into a "mean flush".

### 2.5 Q3 — the wrapper overhead per row, as implemented

Allocation-free closures, A/B in the measured process over 6 × 6,000 real `aggregate_record` calls,
minimum of the bursts (drift-cancelled), with an independent synthetic-wrapper cross-check:

| Replay | bypass µs/call | wrapped µs/call | **Δ (both wrappers)** | one coverage wrapper | synthetic wrapper | bounds |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 18.376 | 18.788 | **0.412** | 0.280 | 0.212 | [0.412, 0.560] |
| 2 | 19.286 | 19.991 | **0.705** | 0.106 | 0.211 | [0.212, 0.705] |

So `O = rows × Δ` is **0.125 s** and **0.214 s** — 0.29 % and 0.59 % of the publication, i.e. **~26× less
than 184's ~5.5 s**, which was the single largest threat to this decision. The residual A/B noise
(≤ 0.3 µs/row ≈ 0.09 s) is stated, and `O` is subtracted from `R` in every share that uses `R`
(`S_row` and `MES_row`). `S_enc` carries no subtraction, by the rule's own formula, and needs none: the
encoding seams are 41 calls, not 302,793. **A third "coarse" arm was not run** and was not used as a
substitute.

In-situ corroboration that the wrappers do not distort the reader: the **near-uninstrumented** anchor's
`chunk_wait` is **15.246 s**; replay 2's instrumented `chunk_wait` is **15.221 s** — the same interval,
with 13.10 s of it accounted as row construction plus 2.12 s parquet. Independently, subtracting the
replays' parquet estimates (2.12–2.25 s) from the anchor's own `chunk_wait` implies **~13.0–13.1 s of row
construction inside the near-uninstrumented 38.914 s wall**, i.e. ≈ 33.6–33.7 % — within ~1.5 points of
the within-arm 34.97/35.48 %, and almost exactly replay 2's measured `R` (13.098 s). That is the
strongest available defence against "the wrappers inflated `R`".

### 2.6 Q4 — does the post-186 publication land near the predicted 43.8 s?

The instrumented replay 1 is **42.474 s**, −3.0 % of the 43.77 s predicted by removing 186's cached
`metrics_definition` from 184's median; replay 2 is **36.315 s**, −17.0 %. The anchor is **38.914 s**,
−11.1 % of the *instrumented* prediction, which is the expected direction for the lighter arm. The
pre-registered arithmetic therefore holds for the arm it was written for (replay 1) and the shares
computed from it are admissible; replay 2 is faster for host reasons discussed in §4.3, not because the
work changed (its counts and digests are identical).

### 2.7 Q5 — is the intra-row split obtainable offline at the same version?

Yes, and it is the only defensible way. The pipeline carries `R` and `C` (coverage inclusive) and
nothing finer; a five-wrapper per-row breakdown would multiply the overhead it is trying to measure.
The offline microbenchmark (§3.3) runs the *real* `_pairing`, `PairObservation`, `MeasureObservation`,
`AggregateCoverage` and `PreparedAggregateRecord` from the same baked image over a production-shaped row,
so it stands in for the pipeline for *composition* and not for absolute cost.

### 2.8 Q6 — are two replays enough?

For the decision, yes: `S_row` differs by **1.44 % relative** between replays and both are 34.97–35.48 %.
For absolute timings, no: the two replays differ by **14.5 %** in `W_full` while their sampled host load
is indistinguishable (means 7.31 % vs 7.15 %, p90 9.22 % vs 9.18 %). The pre-registered invalidation
threshold (`|W_full − W_clean| > 20 %`) is **not** crossed (replay 1 = +9.15 %, replay 2 = −6.68 %), so
the verdict stands, but the 14.5 % replay-to-replay spread is **not explained**: it is not workload, and
it is not resolvable by the whole-host `/proc/stat` fraction because **two co-resident container stacks
were sharing the host for the whole measurement window** (§4.3). It is reported as unexplained variance on
absolute seconds, not attributed to a mechanism. No fourth arm was added outside the task's arm budget.
**Codex should read absolute seconds as ±15 % and shares as ±2 %.**

---

## 3. Every sample, and the decomposition

### 3.1 The three runs

| | anchor (`--mode anchor`) | replay 1 (`--mode full`) | replay 2 (`--mode full`) |
| --- | ---: | ---: | ---: |
| publication wall `W` | **38.914 s** | **42.474 s** | **36.315 s** |
| `store_prepared` | 38.647 s | 42.218 s | 36.093 s |
| worker wall (claim+prepare+publish) | 44.302 s | 48.200 s | 41.850 s |
| worker process CPU | 29.226 s | 33.976 s | 29.751 s |
| publication process CPU | 23.559 s | 27.887 s | 23.973 s |
| rows / chunks / writes | 302,793 / 155 / 41 | 302,793 / 155 / 41 | 302,793 / 155 / 41 |
| content digest | `95451d475a782d874a0f3d7a322535d5` | same | same |
| identity digest | `937822a209eebbad5b8853adfd306533` | same | same |
| host load mean / p90 / max | 7.08 / 8.72 / 11.68 % | 7.31 / 9.22 / 12.53 % | 7.15 / 9.18 / 12.81 % |
| `W` deviation from anchor | — | +9.15 % | −6.68 % |

Operation counters, identical in all three runs: 41 aggregate upserts, 42 graph-ownership selects,
367 lease renewals, 6 option distinct selects, 4 option-value inserts, 1 commit.

### 3.2 The four figures, per replay

`W` is that replay's own publication wall; shares are within-arm. Per-8,000-row rates are
`value × 8,000 / 302,793`; a flush averages 7,385 rows (the 41 writes include five tails), so dividing by
41 flushes gives a *per-flush* rate, not a per-8,000-row rate.

| Component | replay 1 s | % of `W` | ms/8k | replay 2 s | % of `W` | ms/8k |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **R** row construction inclusive (pre-`O`) | **14.976** | **35.26** | 396 | **13.098** | **36.07** | 346 |
| ├ coverage inclusive | 13.776 | 32.43 | 364 | 11.886 | 32.73 | 314 |
| └ record exclusive | 1.200 | 2.83 | 32 | 1.211 | 3.34 | 32 |
| **E** encoding total (E1+E1a+E2) | **6.455** | **15.20** | 171 | **5.417** | **14.92** | 143 |
| ├ E2 `json.dumps` (247.6 MB; 66 / 86 MB/s) | 3.747 | 8.82 | 99 | 2.893 | 7.97 | 76 |
| ├ E1a `_canonicalize_dims` | 1.751 | 4.12 | 46 | 1.741 | 4.79 | 46 |
| └ E1 document projection + cache/cursor residual | 0.957 | 2.25 | 25 | 0.783 | 2.16 | 21 |
| **D-client** (`before→after_cursor_execute`) | **14.862** | **34.99** | 393 | **12.515** | **34.46** | 331 |
| ├ D-server execute (log) | 10.970 | 25.83 | 290 | 9.739 | 26.82 | 257 |
| ├ D-server bind (log) | 3.504 | 8.25 | 93 | 2.466 | 6.79 | 65 |
| └ driver+transport residual | 0.388 | 0.91 | 10 | 0.310 | 0.85 | 8 |
| parquet scan/decode (chunk − R) | 2.253 | 5.30 | 60 | 2.124 | 5.85 | 56 |
| lease renewals (store) | 1.228 | 2.89 | 32 | 0.965 | 2.66 | 26 |
| buffer / adapter / loop residual (store) | 2.086 | 4.91 | 51 | 1.653 | 4.55 | 40 |
| `_validate_aggregates` | 0.239 | 0.56 | 6 | 0.210 | 0.58 | 5 |
| graph-ownership selects (42) | 0.062 | 0.15 | 2 | 0.058 | 0.16 | 1 |
| **save residual** (per-row `save_aggregates` loop + log) | **0.058** | **0.14** | 5 | **0.055** | **0.15** | 4 |
| `metrics_definition` during publication | **0.000** | 0.00 | 0 | **0.000** | 0.00 | 0 |
| **subtotal = `store_prepared`** | **42.218** | **99.40** | — | **36.093** | **99.39** | — |
| **publish-level overhead** (below `store_prepared`) | **0.256** | **0.60** | — | **0.222** | **0.61** | — |
| **total = `W`** | **42.474** | **100.00** | 1,122 | **36.315** | **100.00** | 960 |

The table closes on `W` in two steps, because that is how the probe measures it:

* `R + parquet = chunk_wait` exactly (17.22921 / 15.22132 s), `chunk_wait + save_aggregates + lease +
  store residual = store_prepared` (42.218207 / 36.093125 s), `validate + graph + write_set_based +
  save residual = save_aggregates` (21.674793 / 18.254235 s), and `E1a + E2 + D-client + E1 residual =
  write_set_based` (21.316371 / 17.931912 s) — all identities hold to 1e-6.
* `W − store_prepared` is **0.256 / 0.222 s** of publish-level work: `rebuild_options` 0.187 / 0.158,
  `lease_renew_outer` 0.045 / 0.044, `managed_target` 0.014 / 0.013, `overlap_select` 0.011 / 0.011,
  `complete_publication` 0.008 / 0.005, `commit` 0.005 / 0.005, `enter_publication` 0.003 / 0.003,
  `batch_read` 0.002 / 0.001, `heartbeat_join` 0.0001 / 0.0001. Those nine wrappers **sum to 0.276 /
  0.239 s**, i.e. they over-count the interval by 0.020 / 0.017 s because nested timers are read at
  slightly different instants. That difference — not the table's closure — is the "top-level residual"
  reported in the run JSON as −0.020 / −0.017 s; it is a nested-timer boundary note, and it is not
  subtracted from any share.

`metrics_definition` is **0.000 s with 0 calls** in both replays: 186's cached `_pairing` is confirmed
prod-side, and the bucket 184 ranked first (24.187 s, 35.6 %) no longer exists on this path.

### 3.3 The mechanism: what the per-row coverage object costs

Per stored row, `_stored_coverage` (`package_batch.py:849-880`) is observed to construct, for every one
of the 302,793 rows: **2 `PairObservation`** (`models/ingestion_batch.py:333-361`, one `@model_validator`
each), **4 `MeasureObservation`** (`:322-330`), **1 `AggregateCoverage`** (`:364-409`, whose
`@model_validator` is collection-level *within the row*), and then **1 `model_dump(mode="json")`
traversal** (`:879`), whose plain dict is re-accepted by `PreparedAggregateRecord.metrics:
dict[str, Any]` (`:319`) with no further per-key validation. `aggregate_record` adds the dims dict, the
metrics dict and **1 `PreparedAggregateRecord`** (frozen, `extra="forbid"`, union-typed values). So a row
pays **8 Pydantic object constructions, 3 after-validators and 1 dump**.

Offline microbenchmark, same image, 3,000 iterations, minimum of 3 (thread CPU per call):

| Construct | replay 1 µs | replay 2 µs |
| --- | ---: | ---: |
| `_pairing(measures)` cached hit | 0.082 | 0.084 |
| **coverage object graph** — 2 `PairObservation` + 4 `MeasureObservation` + `AggregateCoverage` + validator, built in one function (this row **includes** the two below it) | 12.001 | 12.689 |
| ├ 2 × `PairObservation` (+validator) | 3.402 | 3.497 |
| ├ 4 × `MeasureObservation` | 3.808 | 3.897 |
| └ `AggregateCoverage` itself + its validator | 4.791 | 5.295 |
| `model_dump(mode="json")` | 2.593 | 2.655 |
| `_stored_coverage` inclusive | 14.964 | 15.927 |
| `aggregate_record` inclusive | 18.341 | 19.879 |
| `PreparedAggregateRecord` alone | 2.200 | 2.261 |
| `_canonicalize_dims` | 3.588 | 3.634 |
| `json.dumps` of one 8,000-row document (6,544,000 chars) | 59.16 ms | 53.45 ms |

The decomposition is **one partition, not a sum of independent parts**: `12.001 + 2.593 = 14.594 µs`
against 14.964 µs inclusive (the residual is the function's own loop and call overhead), i.e. **the object
graph is ~80 % of the coverage cost and `model_dump` ~17 %**. The two sub-rows are the same time seen
piecewise and must not be added to the 12.001 row; they exist to show where inside the graph the cost
sits (roughly split pair 28 %, measure 32 %, container + validator 40 %).

The pipeline's own per-row coverage cost is **45.5 µs** (replay 1) and **39.3 µs** (replay 2) against
**15.0–15.9 µs** here — a **~3× environment gap** (allocator and cache behaviour on real Polars rows,
versus one hot row in the microbenchmark; 184 saw the same effect at factor 2). The gap does not affect
the shares, which are measured in the pipeline, but it does affect how the offline *composition* is
turned into seconds, and §6 says so explicitly.

### 3.4 Scale- and pacing-level facts that make the share arithmetic legitimate

`store_prepared` (`worker:598-624`) never overlaps the reader with the flush: the next chunk's
`to_thread` task is created only after the previous `save_aggregates` returned. The publication wall is
therefore **client CPU + write wait, strictly serial**, and a client-side removal translates 1:1 into
wall time on this path. Evidence: `chunk_wait` 17.229 s + `save_aggregates` 21.675 s + lease 1.228 s +
residual 2.086 s = 42.218 s = `store_prepared`, and `store_prepared` is 99.4 % of the publication.

---

## 4. Pre-registered decision and verdict

### 4.1 The rule, fixed before the first measured run (verbatim)

Written to `.ai/tmp/188-measure/preregistration.md` before the anchor ran; copied here unchanged.

```
PRE-REGISTERED (do not edit after seeing data)
Workload/revision: pinned HEAD, 184's synthetic fixture (23,750 base groups), owned DB,
B07 limits, fresh table, one anchor (uninstrumented) + two measured replays.
Seams: R (aggregate_record inclusive, _stored_coverage nested), E1 (document projection),
       E1a (canonicalize_dims), E2 (json serializer hook), E3 (save_aggregates residual),
       D-client (before/after cursor execute), D-session (session.execute), D-server (log
       parse/bind/execute durations). Label the leftover as "driver+transport residual".
Per run report: rows, chunk yields, flush count + tails, W, W_cpu(thread), every seam in
       seconds AND per-8,000 rows, O (rows x wrapper us/row measured in-process), host load.

DECIDE:
  # W_full = publication wall of this instrumented replay
  # W_clean = publication wall of the uninstrumented anchor (same session)
  S_row   = (R_inclusive_sum - O) / W_full              # within the instrumented arm
  S_enc   = (E1 + E1a + E2) / W_full
  MES_row = S_row * W_clean                             # seconds, bounded publication

  SUPPORT      iff MES_row >= 0.20*W_clean in BOTH replays
                   AND replays agree on S_row within 25% relative (or both >= 0.20)
                   AND S_row >= S_enc
                   AND 0.25 <= S_row <= 0.37, or a prior-refuting explanation that does
                       not cite measurement noise.
  FALSIFIED    iff MES_row <= 0.10*W_clean in BOTH replays
                   OR S_row < S_enc in both replays.
  INCONCLUSIVE otherwise, and ALWAYS if either replay's W strays >20% from the anchor
                   without a matching host-load difference, or if rows/flushes/tails
                   differ from the anchor.
  BANNED: computing a share against W_clean; omitting O; reporting the 184 "document
          build" 6.041 s as an encoding figure; claiming a speedup or an ETA; a third
          "coarse" arm as a substitute for O.
```

One term in the pre-registration needs a note rather than an edit (the rule may not be edited after
seeing data): the rule says "one anchor (uninstrumented)". The arm actually run is the
**near-uninstrumented** anchor of §8.8 — no per-row wrapper, no statement ledger, no wait sampler, and the
serializer hook short-circuits, while the O(1)-per-call interval marks stay. That is strictly lighter than
184's `coarse` arm, and it is what `W_clean` means everywhere below.

### 4.2 Evaluation

| Quantity | replay 1 | replay 2 |
| --- | ---: | ---: |
| `W_full` | 42.474 s | 36.315 s |
| `W_clean` (**near**-uninstrumented anchor) | 38.914 s | 38.914 s |
| rows measured (`row_calls`) | 302,793 | 302,793 |
| `R_inclusive` | 14.976 s | 13.098 s |
| `O` | 0.125 s | 0.214 s |
| **`S_row` = (R − O)/`W_full`** | **0.3497** | **0.3548** |
| `S_enc` = (E1+E1a+E2)/`W_full` | 0.1520 | 0.1492 |
| `S_enc_core` = (E1a+E2)/`W_full` | 0.1295 | 0.1276 |
| **`MES_row` = `S_row` × `W_clean`** | **13.607 s** | **13.806 s** |
| `MES_row` / `W_clean` | 0.3497 | 0.3548 |

`W_clean` is the **near**-uninstrumented anchor's wall: it keeps the interval marks, the chunk-generator
wrapper and ~900 O(1)-per-call repository wrappers (sub-10 ms in total) and no per-row wrapper, statement
ledger or wait sampler (§8.8). Every use of `W_clean` in this document carries that qualifier.

| Condition | Result |
| --- | --- |
| `MES_row ≥ 0.20 × W_clean` in both | **true** (13.6–13.8 s ≥ 7.8 s) |
| replays agree on `S_row` within 25 % relative, or both ≥ 0.20 | **true** (1.44 % relative) |
| `S_row ≥ S_enc` in both | **true** (35 % vs 15 %) |
| `0.25 ≤ S_row ≤ 0.37` in both (or a non-noise explanation) | **true** (34.97 / 35.48 %) |
| falsification: `MES_row ≤ 0.10 × W_clean`, or `S_row < S_enc` | **false** |
| invalidation: equivalence gates, `|W_full−W_clean| > 20 %` | **not triggered** (gates all pass; +9.15 % / −6.68 %) |

**Verdict: SUPPORTED** (the hypothesis), with the implementation **PARKED** (§6). Per-row record and
coverage construction remains a meaningful cost — the largest single client-side component, at 35 % of the
bounded publication, roughly 2.3× the encoding share and about 0.7× the storage-write share — inside the
pre-registered band, with a 1.44 % spread between replays and 0.3–0.6 % wrapper overhead.

Its honest reading is bounds §4.4's: *"the largest remaining client-side component, worth exactly one
narrowly scoped experiment, whose expected payoff is a few per cent of the publication window, not a
step change."* That experiment, when specified, turned out not to be a drop-in (§6.1), which is why the
decision below is to park rather than to propose it.

### 4.3 Why the two replays differ by 14.5 %

Sampled host load is flat (7.08 / 7.31 / 7.15 % mean; p90 8.72 / 9.22 / 9.18 %), and every count, tail,
digest, sum and per-graph row count is identical, so the difference is **not workload**. It is **not
explained either**, and one earlier draft attributed it to WSL2 without evidence. The facts to record:
the host has 16 logical CPUs, the probe was capped at 4, and **two unrelated container stacks were
running throughout the measurement window** (the `mkobi-082-review182-*` fixture stack, restarted
2026-12-01 15:41 UTC, and the main `mkobi-*` development stack, created 2026-11-29) — i.e. about 1.1 core
busy on 16 by the documented metric, which is precisely the co-tenant scheduling pressure that a
whole-host `/proc/stat` fraction cannot resolve inside a 4-CPU quota. The client is CPU-bound (process
CPU / wall = 66 % in both replays, the reader thread owning most of it), so per-core steal or frequency
state is the plausible mechanism, but **this study did not measure it and does not claim it**. The share
arithmetic is immune: `S_row` is computed inside each arm and the two arms agree to 1.44 %. This is
reported as an unexplained ±15 % on absolute seconds, with the co-resident stacks named, rather than
modelled away. A future arm should stop the co-tenants or pin the probe's CPUs.

---

## 5. Equivalence evidence

All three runs compared by `analyse.py`:

| Gate | anchor | replay 1 | replay 2 | equal |
| --- | --- | --- | --- | --- |
| status | completed | completed | completed | ✓ |
| persisted rows | 302,793 | 302,793 | 302,793 | ✓ |
| rows sent | 302,793 | 302,793 | 302,793 | ✓ |
| writes / rows written | 41 / 302,793 | 41 / 302,793 | 41 / 302,793 | ✓ |
| flush tails (in order) | identical | identical | identical | ✓ |
| content digest | `95451d475a78…` | same | same | ✓ |
| identity digest | `937822a209ee…` | same | same | ✓ |
| per-graph rows | identical | identical | identical | ✓ |
| measure sums (rel 1e-9) | — | equal | equal | ✓ |
| coverage: rows with `__mkobi_coverage` / with both pairs | 302,793 / 302,793 | same | same | ✓ |
| `SalesRtgPerSum` null / `RtgPerSum` zero | 99 / 1,807 | 99 / 1,807 | 99 / 1,807 | ✓ |
| dims / metrics / dim keys per row | 194 B / 547 B / 6.61 | same | same | ✓ |
| sent-vs-persisted row sample | — | equal | equal | ✓ |

Flush tails, identical in all three runs and identical to 184's: `30 × 8,000`, `6 × 7,750`, then
1,770 / 6,401 / 2,676 / 5,362 / 84. Per-graph rows: six base-grain charts 23,750 each, position 24,084,
duration 25,770, ad-type 30,401, distribution 34,676, prime 45,362. Every value reproduces 184's
published table and both digests byte-identically, which is the strongest available statement that the
three arms measured the same work.

---

## 6. The one candidate — and why it is PARKED

**Candidate as specified (single, narrow).** Inside `_stored_coverage` (`package_batch.py:849-880`),
build the JSON-ready mapping directly, validate it **once per row** with
`AggregateCoverage.model_validate(payload)`, and store that payload instead of
`AggregateCoverage(...).model_dump(mode="json")`. Everything else stays: the same counts, the same null
semantics, the same per-row relations (`joint ≤ marginal ≤ eligible_facts`, sums present iff jointly
observed, non-negative counts, `None` ≠ `0`), the same models and the same validator. Explicitly **not**
proposed, per the auditor's contract finding (bounds §2): hoisting any `AggregateCoverage` validation to
graph or chunk scope.

### 6.1 The candidate is NOT contract-equivalent — reproduced

The specification is wrong in a way the original equivalence probe could not see, and the correction is
the reason this document changed. **When a pair sum arrives as a Python `int`, the current path persists
`1000.0` and the candidate persists `1000`.** `PairObservation.raw_sum: float` (`models/ingestion_batch.py:333-346`)
coerces `1000 → 1000.0` on construction, so `model_dump` emits `1000.0`; the candidate stores the raw
input mapping, so `1000` reaches the JSONB column. The validator still passes — nothing raises — and the
stored bytes, `octet_length(metrics::text)` and any byte-level digest change. Note what would *not* catch
it: this study's own content digest rounds each value to six decimals before hashing
(`round(x::numeric, 6)::text`), so `1000` and `1000.0` render identically and the digest is unchanged;
`_same_metrics` treats `int` and `float` as equal for the same reason. That is exactly why the gate has to
be byte-level (§6.4).

Reproduced on the baked image, with the exact command and output:

```
docker run --rm --entrypoint /app/.venv/bin/python \
  -v "$PWD/.ai/tmp/188-measure:/probe" -e PROBE_APP_ROOT=/app \
  mkobi/187-candidate:29421a82 /probe/int_sum_check.py
```

```text
"int_sums": {
  "current_raw_sum": 1000.0,  "current_raw_sum_type": "float",
  "candidate_raw_sum": 1000,  "candidate_raw_sum_type": "int",
  "dicts_equal": true,
  "md5_current": "f9a6bbdb22ee1efbdbc034c89619aeb7",
  "md5_candidate": "f67b80bf44ec5348192b00a2a76434e5",
  "md5s_equal": false,
  "json_bytes_current": 386,  "json_bytes_candidate": 378,
  "payload_roundtrip_equal": true,
  "payload_roundtrip_bytes_equal": false,
  "md5_of_validated_dump": "f9a6bbdb22ee1efbdbc034c89619aeb7",
  "validator_raised": false
}
"nested_instance_identity": true
"pair_rejected_control": { "joint_zero_with_sums": "rejected: ValidationError",
                           "joint_exceeds_marginal": "rejected: ValidationError" }
"pydantic_version": "2.13.4"   "python": "3.12.15"
```

(Control: the same row with `float` sums gives `dicts_equal: true`, `md5s_equal: true`, 386 = 386 bytes.)

Three consequences, all of which the report must carry:

1. **`dicts_equal: true` and `payload_roundtrip_equal: true`.** Python's `1000 == 1000.0`, so neither a
   dict comparison nor the naive invariant `payload == model_validate(payload).model_dump()` sees the
   break. Only a **byte-level** comparison does (`payload_roundtrip_bytes_equal: false`,
   `md5s_equal: false`, 386 → 378 bytes: `+2` characters per coerced value, 2 pairs × 2 values).
2. **The four probe rows were insufficient.** They exercised observed / observed-zero / no-joint /
   all-null values, all with `float` sums, so the coercion never ran. The reviewer's reproduction and
   this one agree on the mechanism and the numbers.
3. **The break is latent on today's Theiss path, and still a contract break.** `_as_contributions`
   casts every sum column to `Float64` (`package_batch.py:362-453`), so the pipeline currently always
   passes `float`; the observed fixture therefore cannot exhibit it (both replays' content digests are
   unchanged). But `_stored_coverage` declares `float` and relies on Pydantic to enforce it, and the
   candidate silently narrows that guarantee to "whatever the caller passed". Nothing in the type system,
   the current tests, or this report's digest gate would catch a regression if an upstream dtype changed.

**The candidate as specified must not be implemented in that form.** A corrected design must either
coerce while building the payload (`raw_sum=float(value) if stated else None`, i.e. reproduce the model's
post-validation representation) or keep the schema-driven dump; either way it needs the invariant below.

### 6.2 Decision: PARK the implementation

Not "propose" and not "inconclusive" — the measurement succeeded and the change is parked. Five reasons,
in the order a maintainer needs them:

1. **The hypothesis is settled.** Row construction is 35 % of a 39–42 s bounded publication and the
   removable part is ~10 % of the publication. Nothing further is learned by implementing it.
2. **~10 % of the publication is a few per cent of a whole import.** The bounded publication is 87–88 %
   of a one-member worker run; 187's whole-import baseline for two members is 94.0 s, and if publication
   dominates and per-row cost scales linearly the end-to-end ceiling is ≈ 5 % of a full import — with
   none of that measured at scale, and with 184's retained-table evidence (`S_row` ≈ 27 % at 1.5 M rows)
   pushing the production share *down*. Reporting ~10 % as if it were an import-level number would be the
   same error 184's 35.6 % became.
3. **The candidate is not a drop-in** (§6.1). Shipping it needs a re-derived design plus a permanent
   equivalence property test — real maintenance surface on the code path that is the *only* enforcement
   point of the coverage invariants.
4. **The saving cannot be demonstrated on this host.** The only harness inside the task budget has ±15 %
   wall noise against an expected ~10 % effect on one interval; proving it end-to-end would need a
   repetition campaign 188 does not authorise. It would ship on a microbenchmark plus a digest gate.
5. **The residual cost is DB- and encoding-side.** Server execute 25.8–26.8 %, server bind 6.8–8.3 %,
   `json.dumps` 8.0–8.8 %, canonicalisation 4.1–4.8 %, parquet 5.3–5.9 %. The next structural lever is
   fewer or cheaper rows and writes, not one fewer Pydantic traversal.

### 6.3 Measured rationale, and the two corrections to it

Thread CPU, 30,000 iterations, minimum of 5, one hot production-shaped row, **baked image (Python
3.12.15 / pydantic 2.13.4)**:

| | µs/row |
| --- | ---: |
| current `_stored_coverage` | 15.070 |
| candidate | 9.948 |
| Δ | **5.123 (34.0 % of the pipeline-microbench coverage cost)** |

*Correction A — the mechanism, stated accurately.* The candidate does **not** stop instances being built
twice: Pydantic's `revalidate_instances` defaults to `never` (`BatchContract` sets only `extra`/`frozen`),
and the probe proves it by object identity — `AggregateCoverage(measures={"a": mo}, …).measures["a"] is mo`
returns `True`. What the candidate removes is **the `model_dump` walk** plus the "validated model →
plain dict" step, and it replaces validated-model storage with a validated-input mapping. The measured
Δ (5.1–5.4 µs) is also ~2× the measured `model_dump` cost (2.59 µs), so the Δ is **reported as measured,
not as explained** by any single construct.

*Correction B — the Δ is not portable.* The same probe on the repository's own development venv
(`.venv`, Python **3.14.0**, pydantic 2.13.4; the project declares `requires-python = ">=3.12"`) shows the
candidate **slower**: current 16.146 µs, candidate 19.792 µs, **Δ = −3.646 µs/row** (reproducing the
reviewer's −2.60 / −3.65). A re-run on the image gives **+5.380 µs**, inside 5 % of 5.123. The earlier
"floor 1.55 s" (5.123 µs × 302,793) is therefore **withdrawn as a portable figure**; the Δ and every
second derived from it are **specific to the deployment interpreter (CPython 3.12 / Linux)**, and the
composition effect is not understood well enough to promise it across the supported range.

What survives is the **proportional** estimate: the candidate removes 34.0 % of a per-row cost the
pipeline measures at 13.776 s / 11.886 s, i.e. **4.03–4.68 s (9.5–11.0 % of `W_full`)**, which lands
where bounds §4.4 predicted the realistic ceiling (*"≈ 3–6 s of a ~44 s bounded publication"*). That band
is **image-specific** and is what a future attempt must reproduce.

### 6.4 Reopen trigger and the ready-made acceptance criterion

**Reopen when either holds** (so the decision is not re-litigated from scratch):

* a profile at production scale, on a retained table, shows publication ≥ 50 % of a whole import **and**
  row construction ≥ 30 % of publication; **or**
* `_stored_coverage` / `AggregateCoverage` is being modified for another reason, in which case fold this
  in at marginal risk with the criterion below.

**Acceptance criterion for any future attempt** — all four, on the standard fixture, with no change to
`coverage_of`, to the stored JSON shape or to `AggregateCoverage`'s predicates:

1. **Byte-identical publication.** Content digest `95451d475a782d874a0f3d7a322535d5`, identity digest
   `937822a209eebbad5b8853adfd306533`, all 11 per-graph digests, 302,793 rows / 41 writes with the same
   tails as §5 — *and* the byte-level check the digest above cannot make: for the four representative
   rows (observed / observed-zero / no-joint / all-null) plus type-stress rows, the candidate's payload
   and the current path's `model_dump` must be equal **as serialised bytes**
   (`json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)`), because `==` and the rounded
   content digest both pass on the `1000`/`1000.0` break (§6.1).
2. **A permanent property test** asserting `json.dumps(payload, sort_keys=True) ==
   json.dumps(AggregateCoverage.model_validate(payload).model_dump(mode="json"), sort_keys=True)` for
   every published row of the fixture; **and rejection parity** on the invalid shapes — `joint_observed = 0`
   with sums present, joint > marginal, joint > `eligible_facts`, negative counts — plus the **int-valued
   sum** row that exposes the parked defect. The dict-level form of this assertion is insufficient and
   must not be substituted.
3. **Measured saving inside 1.5–4.7 s of the bounded publication on the deployment interpreter (CPython
   3.12 / Linux)**, using this probe and `O` subtracted. **Revert rule:** below 1.5 s, revert and park
   again; above 4.7 s, treat as a broken composition model and re-derive — do not ship. The band is
   image-specific (§6.3); a number measured on another interpreter does not satisfy this clause.
4. `tests/dashboard_packages/test_batch_publication.py` and `test_batch_preparation.py` unchanged and
   passing, and no weakening of the coverage, null/zero or atomicity semantics.

### 6.5 Why not more

92 % of `MES_row` is the coverage object graph, and within coverage only the dump and the
validated-model→mapping step are removable. The remaining ~31 s of the bounded publication is:
PostgreSQL execute 10.0–11.0 s, server bind 2.5–3.5 s, `json.dumps` 2.9–3.7 s, canonicalisation 1.7 s,
parquet 2.1–2.3 s, lease 1.0–1.2 s, buffer 1.7–2.1 s. None of those is a row-construction cost, and none
of them is addressed by this candidate.

---

## 7. Representative publication cost vs whole-import observations

Everything in §3 is the **publication interval only**: `publish_prepared` entry → after the last
`save_aggregates` returns, one atomic transaction. It is **not** a whole-import time, and it must not be
compared with one.

* The worker whole-run wall here is **44.30 / 48.20 / 41.85 s** (claim + `prepare_batch` in a thread +
  `publish_prepared`), i.e. publication is 87–88 % of the worker and preparation+claim is **5.4–5.7 s**
  on 92,032 facts. That is a *worker* observation on a one-member synthetic batch.
* 187's **94 s end-to-end for two members** is a **whole-import** observation on the accepted baseline
  (after 186's single-materialisation preparation: work-horse CPU 162.29 → 73.99 s, whole-import wall
  150.418 → 94.011 s). It includes upload, queue, claim, preparation, publication, option rebuild and
  completion, for a different member count and a different fixture. It says nothing about the
  publication's internal split and is not used here for any share.
* Storage write is **50.3 / 51.0 %** of the publication and row construction **35.0 / 35.5 %**; those two
  are of the same order, and row construction is the larger *client-side* component by 2.3× over
  encoding.

---

## 8. Blocked, unverified and limited

Every one of these is a limit of the evidence, stated with its cause.

1. **The intra-row split is apportioned, not measured in the pipeline.** Which construct inside
   `_stored_coverage` costs what can only be timed with 4–5 extra wrappers per row, which multiplies the
   overhead it is measuring. §3.3's numbers are an offline microbenchmark on the same image; the
   pipeline's own coverage total (13.776 / 11.886 s) is measured.
2. **Client bind vs transport is one residual** (0.388 / 0.310 s, 0.9 %). Separating asyncpg's str→bytes
   encode from socket write/read would need `pg_stat_statements`, eBPF or packet capture — out of scope
   and out of budget, and 184 reached the same conclusion.
3. **The temporary-file spill is inside server execute and was not timed separately.** `temp_bytes` is
   recorded as a **volume** (281.65 MB, §1), reproducing 184, but it is not a duration and must not be
   presented as one. `log_temp_files` was not enabled this time.
4. **A fresh table overstates the client share.** 184's retained arm (1.5 M ballast rows) raised
   publication 67.954 → 83.549 s with the client reader unchanged, i.e. `S_row` ≈ 16.2 / 59.3 ≈ **27 %**;
   production runs at 7.1 M rows with a 4 GB index set. The 35 % measured here is an **upper bound** for
   production, and no production saving may be extrapolated from it. Task 188 permits no retained arm.
5. **One fixed input and revision.** Theiss shape: 4 measures, 2 duration families, all 11 charts on one
   identical four-measure tuple, 6.61 dim keys/row, 547 B metrics/row, coverage on 100 % of rows, 2 pairs
   on 100 %. Per-row coverage cost is roughly linear in `measures + pairs`; a package with 10 measures or
   5 pairs scales `S_row` up, a package with no pairs scales it down. Nothing here generalises to another
   dashboard package, to a different `chunk_rows`, or to `PUBLICATION_ROWS_PER_WRITE ≠ 8,000`.
6. **The ~3× pipeline-vs-microbenchmark gap for coverage is unexplained.** It does not affect the shares
   (both measured in the pipeline) but it is exactly why the candidate's saving is expressed
   proportionally, and why the microbenchmark Δ is never quoted as a portable gain.
7. **No same-revision A/A timing control** (the arm budget forbids it). 187's output-parity control
   (max_abs 2.84e-14) is cited for *content* reproducibility only, not for timing.
8. **The anchor is *near*-uninstrumented**, not bare: it keeps the `publish_prepared`/`store_prepared`/
   `save_aggregates` interval marks, the chunk-generator wrapper and O(1)-per-call repository wrappers
   (~900 calls, sub-10 ms in total), and it short-circuits the serializer hook. No per-row wrapper exists
   in it and no statement ledger or wait sampler is installed (`row_calls = 0`, `serializer_calls = 0`,
   `executed_statements = 0`). `W_clean` carries that qualifier at every use in this document.
9. **`_pairing`'s cache is warm** at measurement start in all three runs (the warm-ups populate it), which
   is the production condition; a cold first call per process is not on the measured path.
10. **No production-scale attribution.** The bounded probe reproduces the production per-8,000-row cycle
    and the fan-out, at 1/23 of the production row count on a fresh table.
11. **The 14.5 % replay-to-replay wall spread is reported but not explained.** §4.3 records that it is not
    workload and not detectable in the whole-host `/proc/stat` fraction, and names the two co-resident
    container stacks that were running throughout (the `mkobi-082-review182-*` fixture stack and the main
    `mkobi-*` development stack) — i.e. the probe's 4-CPU quota was shared, which that metric cannot
    resolve. No attribution to a specific mechanism (WSL2, thermal, frequency) is made, because none was
    measured. A future arm should stop the co-tenants or pin the probe's CPUs.
12. **The exact-zero byte reconciliation rests on two properties of this payload.** The hook counts
    characters, so it equals `octet_length` only while the document is ASCII — verified, `non_ascii_calls
    = 0` in both replays — and the identity requires no number to be rendered in exponent form
    (`json.dumps(1e-07)` is `1e-07`, a `jsonb` numeric prints `0.0000001`). This fixture satisfies both;
    another package might not.
13. **The candidate's saving is interpreter-specific and the candidate is not contract-equivalent.**
    +5.123 µs/row on the deployment image (CPython 3.12.15) but **−3.646 µs/row on the repository's
    Python 3.14 venv** with the same pydantic 2.13.4; and it persists `1000` where production persists
    `1000.0` for an `int` pair sum (§6.1). §6.3 withdraws the portable "floor" figure; §6.2 parks the
    change. Neither limit affects `S_row`, `S_enc`, `MES_row` or the `SUPPORTED` verdict.

---

## 9. Reproduction

```bash
# owned stack, project mkobi188 (loopback only, B07-adjacent resource envelope)
docker compose -p mkobi188 --env-file .env -f docker-compose.yml up -d

# anchor (near-uninstrumented)
docker run --rm --network mkobi188_default --cpus 4 --memory 5g --memory-swap 5g \
  --entrypoint /app/.venv/bin/python \
  -e PROBE_APP_ROOT=/app -e PROBE_STAGING=/tmp/probe-staging \
  -e PROBE_DB_HOST=db -e PROBE_DB_PORT=5432 \
  -e PROBE_REDIS_HOST=redis -e PROBE_REDIS_PORT=6379 \
  -e PROBE_DB_PASSWORD=… -e PROBE_ADMIN_PASSWORD=… -e PROBE_DB_NAME=bidb_test_188probe \
  -v "$PWD/.ai/tmp/188-measure:/probe" -v "$PWD/.ai/tmp/188-measure/raw:/raw" \
  mkobi/187-candidate:29421a82 /probe/reproduce188m.py \
  --mode anchor --groups 23750 --warmup-groups 200 --reps 1 --out /raw/anchor

# replay (twice, identical input)
… --mode full --groups 23750 --warmup-groups 200 --reps 1 --out /raw/replay-1

# server-side split (per run, from the container log bounded by --since)
docker logs --since <rfc3339> mkobi-188-db > raw/db-replay1.log
… /probe/reproduce188m.py --parse-only /raw/replay-1/latest.json --db-log /raw/db-replay1.log

# decision (pure stdlib, applies the pre-registration to the three JSONs)
python .ai/tmp/188-measure/analyse.py .ai/tmp/188-measure/raw

# candidate equivalence + cost (no database, image interpreter)
… --entrypoint /app/.venv/bin/python mkobi/187-candidate:29421a82 /probe/candidate_probe.py

# the int-sum contract break (no database, image interpreter), and the same on the dev venv
… --entrypoint /app/.venv/bin/python mkobi/187-candidate:29421a82 /probe/int_sum_check.py
PROBE_APP_ROOT="$PWD" .venv/Scripts/python.exe .ai/tmp/188-measure/candidate_probe.py   # Python 3.14
```

Raw evidence (ignored, on this machine): `.ai/tmp/188-measure/raw/{anchor,replay-1,replay-2}/latest.json`
(every flush, every chunk, every statement, every serializer call, every wait sample, the pg snapshots
and the host-load series), `raw/decision.json`, `raw/db-replay{1,2}.log`, `raw/int-sum-check.txt`.

Note that no measurement was re-run for the post-validation revision of this document; the only new
executions were the two read-only, database-free contract checks above (§6.1, §6.3).

---

## 10. Cleanup

Both containers, the network and the volume of project `mkobi188` were removed after the runs and the
removal verified by label (`mkobi.task=188` → no containers, volumes or networks; no probe container
left running). The reference dashboard (082 fixture) was never started, read or written. No production,
test, schema, dependency or configuration file was modified; the pre-existing dirty set in the working
tree is untouched.
