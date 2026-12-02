# 185 — Per-member, grouped and whole-batch preparation scope

Executor: DeepSeek V4.1 Flash. Verification owner: Codex. Milestone P02. Research only: no
production, test, dependency, configuration or schema change. Probe:
`.ai/research/185-processing-scope-comparison/reproduce.py`; raw samples:
`.ai/tmp/185-processing-scope/` (ignored).

**Verdict in one paragraph.** The current preparation is **not** missing a global reduction:
`prepare_batch` already merges every graph's member parts with `merge_parts`, a single lazy
`Parquet SCAN` over many paths. What it does repeat is *per member*: the source CSV is
executed once for each of the two row counts and once per graph reduction — **13 batch-seam
executions plus 6 blank-evidence collects, i.e. 19 source parses per member** (466
`checked_batches` executions at 35 files, verified from the plans and the seam counters) —
producing 422 intermediate parquet parts at 35 files. Because a `LazyFrame` is a plan and not
a materialised result, the 11 `_group(canonical, …)` branches re-run the CSV scan and the
processor's `OPAQUE_PYTHON` barriers every time. On identical inputs, a bounded-group scope
reduced preparation by **67 %** and a whole-batch scope by **80 %** at 35 files (6.67 s →
2.19 s / 1.36 s; medians of 3). The whole-batch scope does this by holding every member's
normalised rows in RAM, which is *not* bounded by the existing byte budget (the B07 envelope
admits 5 GiB of expanded input); the bounded-group scope keeps the same final reduction and
bounded memory at **82–84 % of the batch gain**. **Recommendation: replace the per-member
execution scope with a bounded group scope, bound the group by expanded bytes, and keep the
per-member admission and the cross-group merge; do not adopt whole-batch as-is.** The
preparation phase is ~22 % of finalize-to-completion on the accepted full run, so even the
best arm bounds the whole-import effect at that phase.

---

## 1. Scope diagram of the current code (verified)

Every step below is the symbol path actually executed; `prepare_batch` is
`src/mkobi/data/processing/package_batch.py:581`.

```
run_ingestion_batch
  claim_execution / repo.get / repo.members                       BATCH  (DB, once)
  prepare_owned → prepare_batch                                   BATCH  (loop)
    per member (declaration):
      staging.resolve(original_reference)                        MEMBER
      loader.checked_scan(path)                                  MEMBER  (1 lazy CSV scan)
        _measure_decompressed_size                                   (gzip read #1)
      _blank_evidence(source, processing)                        MEMBER  (6 collects)
        _blank_flag → source.select(map_elements).collect(streaming)   numeric fields (6)
      _count(source, chunk_rows)                                 MEMBER  (1 batch pass)
      _blank_diagnostics(evidence, processing)                   MEMBER  (in-memory)
      processor = get_preprocessor(...)                          MEMBER
      canonical = processor(source)                              MEMBER  (lazy plan)
      _count(canonical, chunk_rows)                              MEMBER  (1 batch pass)
      for graph in 11 templates:                                 GRAPH
        _group(canonical, dims, measures)                        GRAPH   (lazy plan)
        _write_parts(...)                                        GRAPH   (1 batch pass + parquet part)
    for graph in 11 templates:                                   GRAPH GLOBAL MERGE
      merge_parts(all member parts of that chart)                 (1 lazy multi-path parquet scan)
      _write_parts(...)                                          (final merged part)
```

Measured operation counts for the 35-file, 20 000-fact arm (median of 3; counters wrap the
real seams, see §5):

| Work | Count | Scope |
| --- | ---: | --- |
| `checked_scan` (lazy CSV scan creation) | 35 | per member |
| `_blank_evidence` (8 column collects) | 35 | per member |
| `checked_batches` plan executions | **466** | 35 × (2 counts + 11 graphs) + 11 merges |
| `_group` calls | 396 | 35 × 11 |
| `_write_parts` calls / parquet parts | 396 / **422** | 35 × 11 + 11 merged |
| `merge_parts` calls | 11 | one per chart, global |

The two extra parts per chart beyond the member parts are the merged outputs; a merged chart
can exceed the 2 000-row part bound, so 11 merged graphs produced 26 parts at 35 files /
20 000 facts (422 in total). Nothing is computed per file *after* the merge: the merged parts
are written once and are what publication reads.

### 1.1 What the plans prove

`explain()` of the real production plans (probe script `plans.py`, same image):

- one chart's plan contains exactly one `CSV SCAN`, and **the same `canonical` LazyFrame
  reused for all 11 charts yields 11 `CSV SCAN`s** (`csv_scans_across_all_charts = 11`).
  Official Polars guidance: "`LazyFrame`s are query plans … every time you reuse it in
  separate downstream queries after it is defined, it is computed all over again"
  (`/pola-rs/polars`, docs/user-guide/lazy/execution.md).
- the processor contributes **`OPAQUE_PYTHON`** nodes (`map_batches(_validate_decimal_tokens)`
  and `map_batches(_validate_retained_observed)` in `prepare_source_v2`,
  `src/mkobi/dashboard_packages/theiss/preprocessing.py:227`). An opaque Python barrier
  blocks projection/predicate push-down and plan fusion across it, so every graph branch
  re-runs the whole normalisation chain behind it.
- `merge_parts` produces a single plan with one `Parquet SCAN [p1, p2, …]` and the same
  `AGGREGATE` reduction; the cross-member merge already exists and is already lazy over many
  paths.
- the whole-batch prototype's plan starts from `DF [...]` (an in-memory DataFrame), not a
  `CSV SCAN`: the normalised rows are materialised in RAM by construction.

`CSVLoader.checked_batches` uses `collect_batches(engine="streaming")`
(`src/mkobi/data/loaders/loader.py:278`), so each of the 13 executions is itself a streaming
execution; streaming does not make two executions share work.

## 2. The three arms

All arms use the production processor (`prepare_source_v2`), the production reducer
(`_group`), the production part writer (`_write_parts`), the production merge
(`merge_parts`), the production record conversion (`iter_prepared_graph_chunks`) and the same
`_Budget`. Only the loop that chooses the execution scope is prototype code (marked
`PROTOTYPE` in the probe).

| Arm | Admission per member | Normalisation | Graph reductions | Merge |
| --- | --- | --- | --- | --- |
| `baseline` | yes | lazy plan re-executed per graph branch | 11 per member (396 at 35 files) | over member parts, 11 |
| `groups` | yes | one materialised canonical frame per group of N members | 11 per group (88 at 35 files, N=5) | over group parts, 11 |
| `batch` | yes | one materialised canonical frame per member, all concatenated | 11 over the whole batch | none |

Feasibility: all three arms ran; none was unsupported. The prototypes do not re-implement the
per-member byte/row admission checks (the synthetic input is inside them) and every parquet
write is charged through the same `_Budget`. The group arm uses `pl.concat` of the group's
lazy canonical plans and one `collect(engine="streaming")`; the batch arm materialises each
member's canonical frame and concatenates the *eager* frames (a deliberate RAM-resident
choice, not a lazy multi-path scan).

## 3. Identical inputs and negative controls

Deterministic synthetic Theiss-shaped facts, unevenly split across members by
`assign_file(group, fact, files, weights)` with member weights `1,3,2,4,2,3,…`; the same
combined facts are used for the 1-, 5- and 35-file configurations, and the 35-file
configuration is repeated with twice the facts.

| Input | facts | gz bytes | source SHA-256 (prefix) | all-null control group files |
| --- | ---: | ---: | --- | --- |
| 1 file / 20 000 | 20 000 | 469 482 | `aff63a1c672ae906` | [0] |
| 5 files / 20 000 | 20 000 | 659 687 | `0b56084fab3396e5` | [0, 1, 3] |
| 35 files / 20 000 | 20 000 | 730 251 | `475d2859d662eec2` | [0, 3, 5] |
| 35 files / 40 000 | 40 000 | 1 414 452 | `f4704edc037a2328` | [0, 3, 5] |

Every fact of a base group is assigned to one member, so groups repeat across files: the
all-null control group 0 is spread over three different files at 35 files. The input also
contains true zeros (`RtgPerSum="0,000"`), blank numeric cells, an **all-blank
`SalesRtgPerSum` column in the last member**, and one base group that is blank in every
member.

Negative/positive controls, checked in every run:

- `control_all_null_ok`: group 0's merged row has `SalesRtgPerSum = null` (not `0`) in all
  three arms.
- `control_facts_sum_expected`: group 0's `eligible_facts` equals the number of its facts
  (3), i.e. the cross-file merge summed facts instead of replacing them.
- `eligible_facts_sum_equal` across arms: the sum of `__mkobi_coverage.eligible_facts` over
  all 11 charts equals 11 × admitted eligible facts, so no fact was lost or duplicated by
  either wider scope.
- `null_measures_equal`, `zero_measures_equal`, `coverage_rows_equal` across arms.
- `per_chart_digest_equal`: per chart, the sorted list of SHA-256 hashes of
  `dims | rounded metrics` is identical to the baseline; this covers every value, both pairs,
  the counts and the dims at 1e-6 rounding, not only totals.

## 4. Measured results

Container: project application image `mkobi/codex-review:182` (Python 3.12.15, Polars 1.41.2),
`--cpus 4 --memory 5g --memory-swap 5g`, no network, no database. Measured modules are
hash-identical to the working tree (SHA-256):
`package_batch.py eab1d39…`, `loader.py c184051…`, `preprocessing.py a3b1e60…`,
`registry.py 620d3c3…`, `models/ingestion_batch.py b162bb3…`.

All scratch and staging lived in the container's own filesystem (`/tmp`), never a bind mount:
the same workload on a Windows bind mount had taken 116 s instead of 6.7 s for the 35-file
baseline, which is a mount artifact, not a preparation cost.

### 4.1 Matched arms (facts = 20 000, n = 3; growth n = 1)

| Files | Arm | Wall median s | CPU median s | Peak RSS MiB | Conversion s | Parts | Plan execs | Groups | Writes | Merges | Blank evid. s | Materialise s | Interm. MB |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | baseline | 1.244 | 1.365 | 152.0 | 7.21 | 74 | 24 | 22 | 22 | 11 | 0.05 | 0.00 | 6.9 |
| 1 | groups | 0.675 | 0.734 | 142.3 | 7.25 | 74 | 24 | 22 | 22 | 11 | 0.06 | 0.05 | 6.9 |
| 1 | batch | 0.442 | 0.490 | 136.6 | 7.28 | 37 | 13 | 11 | 11 | 0 | 0.05 | 0.06 | 3.5 |
| 5 | baseline | 2.326 | 2.557 | 137.9 | 7.31 | 158 | 76 | 66 | 66 | 11 | 0.10 | 0.00 | 16.7 |
| 5 | groups | 0.869 | 0.944 | 135.5 | 7.31 | 74 | 32 | 22 | 22 | 11 | 0.11 | 0.09 | 9.5 |
| 5 | batch | 0.595 | 0.668 | 134.5 | 7.21 | 37 | 21 | 11 | 11 | 0 | 0.10 | 0.09 | 4.7 |
| 35 | baseline | 6.672 | 7.073 | 128.6 | 7.30 | 422 | 466 | 396 | 396 | 11 | 0.41 | 0.00 | 22.7 |
| 35 | groups | 2.190 | 2.309 | 130.6 | 7.29 | 138 | 158 | 88 | 88 | 11 | 0.40 | 0.28 | 15.5 |
| 35 | batch | 1.363 | 1.438 | 130.6 | 7.36 | 37 | 81 | 11 | 11 | 0 | 0.38 | 0.28 | 4.8 |
| 35 / 40 000 | baseline | 8.606 | 9.261 | 141.9 | 14.61 | 458 | 466 | 396 | 396 | 11 | 0.47 | 0.00 | 39.1 |
| 35 / 40 000 | groups | 3.098 | 3.318 | 140.9 | 14.92 | 251 | 158 | 88 | 88 | 11 | 0.47 | 0.34 | 30.6 |
| 35 / 40 000 | batch | 1.880 | 2.040 | 150.3 | 14.67 | 73 | 81 | 11 | 11 | 0 | 0.46 | 0.36 | 9.5 |

Preparation only (paired against the baseline wall of the same configuration):

| Configuration | `groups` vs baseline | `batch` vs baseline |
| --- | ---: | ---: |
| 1 file / 20 000 | −45.7 % | −64.5 % |
| 5 files / 20 000 | −62.6 % | −74.4 % |
| 35 files / 20 000 | **−67.2 %** | **−79.6 %** |
| 35 files / 40 000 | −64.0 % | −78.2 % |

CPU tracks wall (the client is not waiting on the database: there is none); the whole arm is
Python/Rust CPU plus container-local file I/O.

### 4.2 Separate exclusive costs in every arm

The admission work is the same code in all arms (`_admit_member` in the probe and the same
functions inside `prepare_batch`), so its measured cost is identical and only the graph work
differs. Exclusive buckets at 35 files / 20 000 facts (single repetition, same revision):

| Exclusive bucket | baseline | groups | batch | What it contains |
| --- | ---: | ---: | ---: | --- |
| `checked_scan` | 0.030 | 0.031 | 0.030 | gzip size check (one full read per member) + lazy CSV scan creation |
| `_blank_evidence` (6 collects) | 0.403 | 0.419 | 0.401 | required blank-numeric diagnostics, per member |
| `_count` (2 passes per member) | 0.325 | 0.339 | 0.319 | source row count + eligible row count |
| `_write_parts` (graph reductions) | **5.532** | **0.977** | **0.285** | CSV decompress + parse + processor + `_group` + parquet write |
| `merge_parts` | 0.051 | 0.020 | 0.000 | cross-part reduction; absent in the batch arm |
| canonical materialisation (prototype only) | 0.000 | 0.289 | 0.289 | one `collect(engine="streaming")` per group / per member |
| residual (plan building, diagnostics, objects) | 0.35 | 0.17 | 0.09 | — |

`_write_parts` is where the 19× difference lives (5.53 s vs 0.29 s): the baseline executes the
CSV decompress/parse and the `OPAQUE_PYTHON` normalisation inside every one of the 396 calls,
the batch arm only 11 times over materialised rows. The required diagnostics and the input
decompression check are the same 0.75–0.79 s in every arm and are **not** what a wider scope
removes.

- Prototype-only normalisation materialisation (not present in the baseline): 0.28–0.36 s at
  35 files, i.e. 13–19 % of the batch arm's whole wall; grouped arm 0.28–0.34 s.
- Record conversion (`iter_prepared_graph_chunks` → `aggregate_record` + coverage), which is
  publication-phase work measured separately per the task: **7.2–7.34 s** for 65 811 rows
  and **14.6–14.9 s** for 131 611 rows, identical across arms. This is ~5.4× the 35-file
  baseline preparation at 20 000 facts, and it is where the next whole-import cost sits
  (task 184 measured the same per-row materialisation on the publication path).

### 4.3 Memory and scale curve (35 files, conversion skipped, so the arm's own peak)

| Facts | Final rows | Baseline wall / RSS | Groups wall / RSS | Batch wall / RSS | Baseline parts | Batch parts |
| ---: | ---: | --- | --- | --- | ---: | ---: |
| 100 000 | 329 014 | 13.46 s / 176.5 MiB | – | 3.30 s / 209.2 MiB | 938 | 168 |
| 200 000 | 658 015 | 22.08 s / 220.8 MiB | 10.28 s / 208.8 MiB | 5.20 s / 280.0 MiB | 1 676 | 334 |
| 400 000 | 1 316 032 | 37.86 s / 321.0 MiB | – | 9.22 s / 436.9 MiB | 3 029 | 664 |

The whole-batch residency grows by **≈0.28 MiB per 1 000 facts above the baseline** in this
equal-split synthetic (0.76 vs 0.48 MiB per 1 000 facts overall). The baseline slope is an
artifact of splitting the same facts evenly: in production each member is capped by
`max_member_expanded_bytes` (256 MiB) and `max_total_expanded_bytes` (5 GiB), so its peak is
bounded by the largest member, while the whole-batch arm's peak is bounded by every eligible
row in the batch. Extrapolating the measured incremental residency to the accepted run's
2.15 M eligible facts gives **≈0.6 GiB of additional canonical-frame residency** (derived,
not measured); the admissible 5 GiB expanded batch would exceed the worker's 5 GiB limit by
construction.

## 5. Parity

All configurations and all arms:

| Check | Result |
| --- | --- |
| final rows, per-chart rows | equal to baseline in every arm |
| per-chart sorted row-hash digest | equal to baseline in every arm |
| null measures / zero measures / coverage rows | equal |
| sum of `eligible_facts` (11 × facts) | equal |
| distinct dates | equal |
| member source/eligible/excluded counts, blank affected rows/cells/samples | equal (member diagnostic tuples unchanged) |
| control group: `SalesRtgPerSum` null, `eligible_facts` = 3 | true in every arm |
| member parquet-part ownership | **differs by design**: baseline members own their parts; the wider arms have no member parts (references 0) |

No arm failed, was refused, or hit the memory cap: every one of the 30 campaign runs and every
memory-probe run completed and produced the same output. The 5 GiB container limit was never
approached (measured peak 130–437 MiB); the §4.3 projection, not an observed refusal, is what
makes whole-batch inadmissible at the maximum admitted batch.

The only failed check is `member_artifact_ownership`, and it is the expected architectural
difference, not a lost value: the wider scope stores intermediates per group/batch instead of
per member. That difference is a lifecycle consequence, discussed in §7.

## 6. What the evidence supports

1. **Per-member execution repeats work, and the repetition is per member × per graph.** 466
   plan executions at 35 files, 422 intermediate parts, and 11 `CSV SCAN`s across 11 charts
   from one `canonical` plan. This is a property of `LazyFrame` plan reuse plus `OPAQUE_PYTHON`
   barriers, not an assumption.
2. **A global reduction already exists** (`merge_parts`). The wider scope does not add global
   aggregation; it removes redundant *pre-merge* executions and part fan-out.
3. **The gain is bounded by the preparation phase.** At 35 files/20 000 facts, preparation +
   record conversion falls from 13.97 s to 9.48 s (−32 %) for groups or 8.72 s (−38 %) for
   batch. If a later change also removed the record-conversion cost, the preparation saving
   would still be the whole of what the scope change can affect.
4. **Whole-batch is faster but not bounded.** It removes the merge and keeps only 11 graph
   passes, but it materialises every eligible row for the whole batch; the measured residency
   slope and the 5 GiB expanded-input admission make it inadmissible at the maximum allowed
   batch without a new memory bound.
5. **Bounded groups are the balanced point.** With 5 members per group at 35 files, the
   grouped arm reaches 82–84 % of the batch arm's speedup (−67 % vs −80 % at 20 000 facts;
   −64 % vs −78 % at 40 000) while its extra memory is one group's canonical frame and it
   keeps the production global merge and per-member admission.

## 7. Recommendation (Codex decides)

**Adopt a bounded-group execution scope inside `prepare_batch`; keep per-member admission,
keep the per-graph global merge, and bound the group by expanded bytes rather than by a bare
member count.**

Smallest compatible boundary:

- `prepare_batch` (`src/mkobi/data/processing/package_batch.py:581`): replace the
  per-member `graphs = tuple(_write_parts(_group(canonical, …)) …)` block with a group loop
  that materialises the group's canonical plan once and reduces each template once per group.
- `_group`/`_write_parts`/`merge_parts` stay exactly as they are; the merge already consumes
  the group parts the same way it consumes member parts.
- `pl.concat([processor(scan_i) …])` for the group, with one
  `collect(engine="streaming")`; this is the only new Polars boundary. The per-member blank
  evidence and counts stay where they are (they are required per-file work and are reused
  unchanged).
- The group should be chosen by cumulative `expanded_bytes` of its members (e.g. a fraction
  of the worker's memory bound) plus a member-count cap, so the canonical frame is bounded
  regardless of member sizes. `chunk_rows` stays the write bound.

Compatibility implications Codex must settle before implementation:

| Area | Consequence of the grouped scope |
| --- | --- |
| Per-member artifact ownership | members no longer own graph parts. `record_prepared_member` `prepared_references`, `_invalidate_outputs` retirement, `BatchStaging.cleanup_pass` shape (`generations/G/T/<file>.parquet`) and recovery must reference **group** artifacts. Either a batch-level reference list (schema change) or a group-owner record is needed; storing group parts under the first member would misstate ownership. |
| Progress truthfulness | a member is only truly prepared when its group's parts are written. Recording PREPARED after admission would overstate progress; after the group flush keeps the current `progress = min(99, (uploaded+prepared)…)` truthful. |
| Per-member failure attribution | a Polars failure in a group plan is attributable to the group, not to one member. Per-member diagnostics and counts still exist, but a content error would need a per-member re-run to name the file. The current per-member loop attributes it directly. |
| Cancellation/deadline | the baseline checks cancellation between members and parts; a group `collect` is one uninterruptible Polars call. Keep the deadline check before/after each group and bound the group so the collect is short. |
| Cap accounting | `_Budget` is cumulative and unchanged; charging per group preserves `max_aggregate_rows` / `max_intermediate_bytes`. |
| Atomic publication | unchanged: `PreparedBatch.graphs` still carries the final merged graphs, and publication still reads only those. |
| Cleanup volume | fewer parts (138 vs 422 at 35 files/20 000) and less intermediate bytes (15.5 vs 22.7 MB), so cleanup and staging work fall by roughly the same ratio. |

Regression/acceptance checks for the later implementation:

- this probe's parity set (both digests, per-chart rows, null/zero/coverage counts,
  `eligible_facts` sum, member counts and blank sample ordinals) on 1/5/35 files and repeated
  keys across files;
- `tests/dashboard_packages/test_batch_preparation.py`,
  `test_batch_null_aggregates.py`, `test_batch_publication.py`,
  `test_batch_blank_diagnostics.py` unchanged and passing;
- a negative case where the same key appears in two files of different groups must still sum
  its facts once; a group-level failure must still roll back and record a terminal failure;
- cancellation while a group is materialising must remain bounded by the group size;
- cleanup/recovery must remove group artifacts and leave no orphaned references.

**Do not adopt whole-batch as-is.** Its measured advantage over grouped scope is 0.8–1.2 s
at 35 files/20 000–40 000 facts (−80 % vs −67 %), bought with unbounded per-batch residency.
If whole-batch is ever revisited, it needs a new admitted bound on total eligible rows (not
just expanded bytes) and an OOM outcome recorded at that bound; the probe does not provide
that bound.

**Keep-current is not supported by the data** for the preparation phase: it costs 13 source
plan executions per member and 422 parts at 35 files, and it is 3–5× slower than either wider
scope for the same output.

## 8. Bounds, limits and missing evidence

- Preparation phase context: on the accepted full run (182/184 record) all 35 members were
  prepared **455.981 s** after finalize and the import completed at **2,096.597 s**, so
  preparation is ~22 % of finalize-to-completion. A 67–80 % preparation saving therefore
  bounds the whole-import effect at roughly **15–17 %** *if* the probe's per-file mix
  transfers; the probe is 20 000–400 000 facts, not 2.15 M eligible facts. No whole-import
  speedup is claimed.
- Publication is unaffected by the scope choice (same final merged rows), so none of this
  changes SQL time; 184 measured that separately.
- The campaign was 20 000 facts (65 811 rows) per arm, 3 repetitions, with a single-repetition
  40 000-fact growth point; the memory curve used 100 000/200 000/400 000 facts with
  conversion skipped. `POLARS_MAX_THREADS=1` bounds reader CPU and makes the reduction order
  repeatable; a multi-threaded run may change absolute times, not the plan structure.
- Not measured: the 35 real inputs, a reserved-memory/cgroup OOM at the 5 GiB limit, the
  effect of the group size curve (only group size 5 was measured), and multi-host/IO
  variability. The smallest missing measurement for the memory decision is the same memory
  probe on the maximum admissible batch (35 × 16 MiB gzip / 5 GiB expanded) at group sizes
  4/8/16, recording whether the batch arm is refused or OOMs.
- Owned probe resources were only the container above and container-local `/tmp`; no
  database, broker, volume, network or user service was created or changed.

## 9. Reproduction

```bash
docker run --rm --network none --cpus 4 --memory 5g --memory-swap 5g \
  -e PROBE_APP_ROOT=/app \
  -v "$PWD/.ai/research/185-processing-scope-comparison:/probe:ro" \
  -v "$PWD/.ai/tmp/185-processing-scope:/raw" \
  --entrypoint /app/.venv/bin/python mkobi/codex-review:182 \
  /probe/reproduce.py --facts 20000 --reps 3 --growth-reps 1 --out /raw/campaign

# memory/scale probe (conversion skipped, container-local work dir)
docker run --rm --network none --cpus 4 --memory 5g --memory-swap 5g \
  -e PROBE_APP_ROOT=/app \
  -v "$PWD/.ai/research/185-processing-scope-comparison:/probe:ro" \
  --entrypoint sh mkobi/codex-review:182 -c \
  "/app/.venv/bin/python /probe/reproduce.py --facts 200000 --inputs-only &&
   /app/.venv/bin/python /probe/reproduce.py --arm batch --files 35 --facts 200000 \
     --input-dir /tmp/185-processing-scope/inputs/35-200000 \
     --scratch /tmp/185-processing-scope/scratch/batch --skip-conversion"
```

`--work` (default `/tmp/185-processing-scope`) is the container-local input/scratch root;
never point it at a bind mount. `--group-size` (default 5), `--facts`, `--reps`,
`--growth-reps`, `--skip-conversion`, `--inputs-only` are the only knobs; inputs are
deterministic and every arm recreates its own admission and staging. The probe has no
database or network dependency.
