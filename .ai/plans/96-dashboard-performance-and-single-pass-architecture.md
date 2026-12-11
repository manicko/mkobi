# Plan 96 — Dashboard performance and single-pass architecture

| Field | Value |
| --- | --- |
| Plan | 96 (free; `91`, `94` and `95` are already duplicated by other work and are not this plan's concern) |
| Milestone | `PERF-01` — *Dashboard performance and single-pass architecture* · `track: perf` · owner `tech-lead` · `review_by` set at dispatch (`planned → in-progress`) · registered in `.ai/roadmap.yaml`; this plan serves it and performs no milestone transition |
| Track document | [r-05 Dashboard performance](../../docs/roadmap/r-05-dashboard-performance.md#perf-01) |
| Repository / revision | `C:\py_dev\mkobi\.worktrees\neon-pixel` · branch `worktree/mkobi-neon-pixel-926ae853` · HEAD `040dd7f9` at plan time |
| Batch | `369` → `370` (parallel first lane) → `371` → `372` · `373` · `374` → `375` → `376` → `377` → `378` |
| Inputs (read, not restated) | [architecture map](../tmp/audit-theiss-loading/architecture-map.md) · [planning audit](../tmp/audit-theiss-loading/planning-audit.md) · `.ai/tmp/research-theiss-loading/researcher-1.md`, `researcher-2.md` · `.ai/tmp/audit-theiss-loading/auditor-a.md`, `auditor-b.md` · `.ai/research/357-theiss-old-new-input-benchmark.md` · [task 365](../tasks/todo/365-remediate-managed-read-path-capacity.yaml) |
| Authoring contract | [development-process.md › Plan authoring](../../docs/00-overview/development-process.md#plan-authoring) |

This plan carries no task status, no per-task progress, no roadmap table and no milestone state. Task state lives
only in the task files; milestone state only in `.ai/roadmap.yaml`. Where this plan and a task file disagree, the task
file wins on what must be proven and the registry wins on what the milestone accepts. The audit's finding ids (`F-1` …
`F-21`) are the anchors; its line references are evidence, never targets.

Registration note: the `PERF-01` row in `.ai/roadmap.yaml` sets
`plan: .ai/plans/96-dashboard-performance-and-single-pass-architecture.md`, so this plan is the registered plan for
the milestone, and the track page's `Plan` pointer is set by that same registration. The row's `review_by` is set at
dispatch; this plan writes no registry state and performs no milestone transition.

## 1. Goal

Make a dashboard's work proportional to the data it holds rather than to the number of charts drawn, and prove it
under measurement: a member's canonical transformation executes once and is reused, publication probes only what can
exist, the read path counts each reduction once and derives completeness from the result it already produced, and the
aggregate-row ceiling describes what a batch publishes. Both stages the milestone names are in scope — **T1**
(ingestion and publication) and **T2** (dashboard retrieval) — and the proof is a before/after comparison taken under
one recorded environment.

Out of this plan's scope: editing source, tests or docs (each task's own lane does that); accepting `PERF-01`; tasks
`338`, `339`, `342`, `343`, `357`, `358`, `360`, `362`, `365`'s capacity programme and `309`'s stored-grain gate; and any
answer to a performance finding that spends more CPU, memory, timeouts, caps or budgets.

## 2. Order and dependencies

```
369 ─┐
     ├─> 371 ─> 372
370 ─┤
     ├─> 373
     └─> 374 ─> 375 ─> 376
                          └──> 377 ─> 378
```

1. **369 and 370 open the batch, and they are independent.** `369` fixes the aggregate-row accounting inside
   `data/processing/package_batch.py`. `370` measures the unmodified implementation: it pins the revision and the
   environment, so it must not measure a tree that carries any PERF-01 implementation commit. If `369` lands first,
   `370` checks out the pinned base revision in a clean tree and records that; a baseline taken on post-`369` code is
   not a pre-change baseline and is refused.
2. **`371` follows both.** It edits the same file as `369` (serialised), and its acceptance reports a before/after
   against `370`'s environment.
3. **`372` follows `371`.** Same file, same function neighbourhood; a vectorised predicate measured on a tree that
   still re-executes the plan nine times would confound two effects.
4. **`373` and `374` may run beside `371`.** `373` edits `data/storage/manager.py` and
   `workers/ingestion_batch_worker.py`; `374` edits `services/dashboard_query_service.py` and
   `db/repositories/dashboard_query_repo.py`. Neither shares a file with the `371`→`372` lane. Both depend on `370`
   only for the recorded environment.
5. **`375` follows `374`, `376` follows both.** All three edit the same two read-path modules; the order is the
   serialisation, not a preference.
6. **`377` closes the documentation lane after every implementation task**, and **`378` verifies after `377`** —
   gated on `377` and, explicitly, on each of `369`–`376` that it verifies, so a green documentation lane can never
   carry an unverified delivery. `378` is the only lane that may score the batch, and it implements nothing.

No task may start while another task holds one of its files. That sentence is repeated inside each affected task
because a rebase collision would otherwise be discovered as a merge conflict rather than as a sequencing defect.

## 3. Fixed decisions and rejected scope

### 3.1 The two approved rules (already recorded; restated nowhere)

- **`PERF-R1` / D1 — one canonical transformation per member.** A member's canonical transformation executes exactly
  once and its materialised result is reused by every aggregate reduction that follows. Re-running the transform per
  aggregate graph, including a lazy plan collected once per graph, is prohibited. The escape hatch is **memory, not
  repetition**: where the whole-member frame cannot fit the worker's ceiling, bounded-memory chunked processing with
  incremental reduction is the permitted alternative, and the choice must be measured. The rule governs the
  transformation, not the number of reductions.
- **`PERF-R2` / D2 — derived completeness.** Where exact equivalence can be proven, a chart's completeness counters
  are derived from the reduction's own result instead of re-processing the same population in a second statement.
  Exactness is the gate: `observed_facts == applicable_facts`, `measured_facts`, `missing_dimension_facts`, the
  source-absent versus system-omitted distinction and a truthful `output_limit` all keep their meaning. **One**
  bounded refusal-path query remains allowed; a second statement elsewhere needs its equivalence argued.

The normative statement is `docs/06-backend/architecture.md` (§ *Single-pass transformation and derived completeness*);
the rows are `PERF-R1`–`PERF-R3` in the decision register. This plan adds no ruling and edits none.

### 3.2 Three scope items this batch rejects

| Rejected | Why, and where it stays |
| --- | --- |
| **Removing the per-row additive validation** (`F-7`) — skipping `validate_additive_metrics` for a graph with no stored rows | It is a contract ruling, not a provable no-op. The call is store-independent and is the only write-time enforcement of the value-versus-count invariant for the **incoming** documents: `_stored_coverage` does not re-check it and the read path does not validate. Skipping it would trade correctness for speed, and bundling it with the probe skip would let a rejected contract change block an unconditionally safe one. Recorded as `out_of_scope` in `373`, where a reviewer can reject it alone. The registered condition 6 requires this validation to stay in force, so the refusal is compliance rather than an unmet clause. |
| **A composite scope index** for the read path | Unpriced, and explicitly not where the work starts: `365` records that the index is a candidate selected from measurement, never the premise, and its own correction withdrew the scan-uniformity attribution that made an index look first. `339` owns the GIN question. No task here designs, adds or benchmarks an index. |
| **Any resource increase as the remedy** (`PERF-R3`) | A finding is closed by removing the redundant scan, query, validation or transformation, never by more CPU, memory, replicas, timeouts, caps or budgets. The admission override `370` records is an input that lets the corpus run at all; it is never the fix, and no task may accept a raised limit as its outcome. |

**Condition 6 is discharged by `373`, in full, and no ruling is pending.** The registered clause asks two things of a
graph that provably has no stored rows: no stored-row probe, and that per-row additive value-and-count validation stays
in force because it is store-independent and the only write-time enforcement of that invariant. `373` delivers the
first with its per-publication gate and keeps the second — which is exactly why the validation removal above is
refused — and measures the improvement independently rather than asserting it. `378` proves the condition from
`373`'s evidence: the zero probe count on a fresh import, the identical stored documents, the populated-import
negative control that still runs the probe and still merges, and the per-row validation call still present. This plan
does not amend the registry and does not narrow the condition.

## 4. The environment rule

One recorded policy, one recorded container envelope, one recorded revision per comparison.

- **T1 comparison unit.** The 11-archive corpus at `C:\py_dev\mkobi\data\tmp_uploads\theiss\data` (11 archives,
  34,220,706 compressed bytes, 451,412,832 expanded bytes, 1,044,533 source rows, 886,198 eligible facts, 677,349
  stored rows over eight stored graphs). `370` records the revision, the corpus manifest, the accepted
  `AcceptedExecutionPolicy`, both container limit sets, the PostgreSQL settings and the host. `378` re-establishes
  the same record or declares a confound.
- **T2 comparison unit.** One request carrying all eleven charts on a store `370`'s import produced, at a recorded
  scope, audience and period, with the cache state labelled. Read cost is per chart and scope-dependent; an unlabelled
  scope is not comparable.
- **The admission override is evidence, never the fix.** The shipped budgets refuse this corpus: 451,412,832 expanded
  bytes against a 100 MiB total-expanded ceiling, and 677,349 stored rows against the 250,000 default. The policy that
  admits it is recorded, and so is the fact that it does not touch the worker's memory limit.
- **Memory is measured where it means something.** The 512 MiB worker ceiling is a container setting separate from the
  admission budgets, and it stays 512 MiB even when they are raised. The 512 MiB claim is therefore made on a
  base-admitted scope (one or two members fit inside the shipped total-expanded ceiling); a whole-corpus peak is
  reported separately as measured on the larger envelope and labelled so. Fusing the two would make every memory
  claim vacuous.
- **Report run sets.** Median/min/max over at least three runs, per stage. A best run is not a baseline.
- **The baseline host is contended, by maintainer decision.** Quiescing the host was declined — at the decision
  five compose projects were live, about 2.0 GB of 15.3 GB RAM was free, and a foreign worktree's database held
  roughly 90 % CPU — and the baseline is accepted **as measured**. Each run records free RAM, the live compose
  projects with their CPU and RAM share, the foreign load observed at the start and end of the window, and the host
  identity; the report states that the baseline is contended and that every before/after comparison inherits its
  variance, with the spread across the at-least-three runs as the significance threshold. A percentage difference
  smaller than that spread is not a finding. This is a decision, not an oversight: a quieter host would be a
  *different* environment, not a better one, and cannot be mixed into the same comparison.

## 5. Exactness gates

Every gate below must be green at the revision `378` records. They are the proof obligations; none may be waived to
reach a pass.

| Gate | What it proves | Oracle |
| --- | --- | --- |
| **Grain parity** | The stored grain, values and coverage are unchanged by every T1 change | `tests/dashboard_packages/test_theiss_grain_parity.py`: non-float exact, floats `rel_tol=1e-6`, `abs_tol=1e-9`; non-vacuity and perturbation arms included |
| **G01 witness** | The annual/weekly census derivation is exact, not approximately equal | `tests/dashboard_packages/test_theiss_witness_oracle.py` + the coverage cases; counters compared exactly as integers |
| **G07 witness** | The segment census and missing-dimension derivation partition the scope exactly | Same oracle; `census == Σ bucket_facts + missing_dimension_facts` as integer equality |
| **Query coverage** | Completeness three-state behaviour survives: covered store with empty window, no rows at all, legacy store, and the refusal states | `tests/dashboard_packages/test_dashboard_query_coverage.py` (full case set) |
| **Aggregate row caps** | The admitted ceiling refuses over it and admits at it, and a truthful `output_limit` states exact counters with no partial payload | `tests/test_aggregate_row_caps.py`; the new accounting regression in `369`; boundary arms at `cap` and `cap + 1` |
| **Refusal boundary** | `true_row_count`, `output_limit`, `returned_row_count: 0`, `unavailable_reason`, no coverage object on the five branches that carry none | `test_refusal_states_the_limit_and_coverage_follows_the_pre_count_census`, `test_refusal_states_the_same_coverage_as_the_complete_chart` |
| **Publication atomicity** | One transaction, rollback of all publication state on a late failure, lock not held during preparation or a confirmation wait, lock hold and wall clock recorded | `tests/dashboard_packages/test_batch_publication.py` (atomicity and idempotency cases) |
| **APPEND additive semantics** | On a populated dashboard a second managed publication still adds while a legacy upload replaces; the probe skip cannot silently disable merging | `test_managed_publication_adds_while_legacy_upload_replaces`, `test_second_overlapping_managed_batch_adds_on_confirmation`, `test_append_anyway_adds_to_the_matched_key`, plus `373`'s negative control |
| **Error classification** | A malformed retained value still answers `VALIDATION_ERROR` through the package path under a single materialisation | `371`'s refusal case; the shipped barrier behaviour is the oracle |
| **Diagnostics equality** | The vectorised blank predicate is byte-identical, including the whitespace class the corpus cannot exercise | `tests/dashboard_packages/test_batch_blank_diagnostics.py` + `372`'s generated truth set |

## 6. Limits the work must respect

| Limit | Value it keeps | Where it is pinned |
| --- | --- | --- |
| `managed_batch.max_aggregate_rows` | 250,000 shipped; compared only with what a batch publishes | `369` |
| `managed_batch.max_intermediate_bytes` | 128 MiB shipped; the only bound on intermediate artefacts | `369`, `371` |
| `managed_batch.max_total_expanded_bytes` / `max_member_expanded_bytes` | 100 MiB shipped; not re-decided here | `370` records what admitted the corpus |
| `data.max_rows_per_graph` / `max_rows_total` / `max_graphs_per_dashboard` | 2000 / 20000 / 50 | `374`, `376` |
| `data.managed_query_timeout_seconds` | 30 | `374`, `378` |
| Worker container limits | 512 MiB / 0.5 CPU shipped; a bigger envelope may be **measured** and must be labelled | `370`, `371`, `378` |
| Managed job deadline | 900 s shipped; a longer recorded value is an environment input | `370` |

Rules that follow from the list: no task raises a cap, timeout, budget or container limit as its outcome; no task adds
a setting without an argued measurement; no task narrows the supported query scope, truncates silently or reduces
result completeness; no task trades atomicity, idempotency or product behaviour for speed.

## 7. Evidence locations

| Evidence | Home | Owner |
| --- | --- | --- |
| T1 and T2 before | `.ai/research/370-perf-01-baseline.md` | `370` |
| Per-change before/after (T1: `371`, `373`; T2: `374`–`376`) | the task files and their commits | each task |
| Diagnostics parity and truth set | `tests/dashboard_packages/test_batch_blank_diagnostics.py` and its run record | `372` |
| Cross-template conformance disposition | `docs/06-backend/architecture.md`, recorded by `377` | `377` |
| Independent verification and the T1/T2 after comparison | `.ai/tasks/validation/perf-01-verification.md` | `378` |
| Scale verdict, plans and residual capacity | `.ai/research/365-managed-read-path-capacity.md` | `365` (not this batch) |

Scratch under `.ai/tmp/` is referenced by path and never linked from `docs/`; a number that exists only in scratch
cannot be compared and is not an acceptance evidence.

## 8. Exit criteria for the batch

The batch ends when all of the following hold, each at the revision `378` records:

1. `369`–`377` are delivered against their own acceptance criteria, and every re-pinned test that encodes a defect carries
   the reason in its diff.
2. The grain-parity, G01 and G07 gates, the coverage case set, the row-cap and refusal-boundary gates, the publication
   atomicity cases and the APPEND additive cases are green.
3. T1 and T2 are compared before and after under the recorded environment, absolutely and in percent, with peak memory
   and residual bottlenecks, and with measured improvements distinguished from estimates.
4. Every one of `PERF-01`'s nine acceptance conditions is proven or reported blocked with an owner and the missing
   input; condition-to-task mapping is: 1 → `377` (supersession) and the already-recorded rules; 2 → `369`; 3 → `371`;
   4 → `372`; 5 → `370`; 6 → `373` in full (probe removed, per-row validation retained, improvement measured);
   7 → `374`, `375` and `376`, with G06–G10 derived and **each** retained separate population statement carrying its
   stated reason in the code and in `377`'s documentation: G03's `comparable_ytd_census` (a separate bounds
   subquery), G05's `scope_census` and `group_missing_dimension_facts` (both underivable because
   `duration_family_totals` is limit-bounded), G11's `scope_census` for `store_covered` (scope-local where
   `_graph_is_covered` is graph-wide), and the scatter family's `scatter_window_census` (its windowed reduction
   returns positions, not facts, so no derivation exists; the family is not reachable by the shipped package
   today). The one bounded `_graph_is_covered` probe is the **permitted refusal-path query**, not an exception,
   and the two must never be conflated. `378` proves condition 7 by enumerating the survivors from the tree at
   the recorded revision; this list is the expected result it is checked against, so an unlisted survivor fails
   it. 8 → `377`; 9 → `370` and `378`. Exceptions with stated reasons do not block condition 7; a missing reason
   does.
5. No limit, cap or budget moved, and no ADR was written for a rationale that belongs in a commit body.
6. `378`'s verdict is `ACCEPTED` or `ACCEPTED WITH ADVISORIES`. A `REQUIRES REWORK` or `BLOCKED` verdict returns the
   named task through the task-authoring path; the batch does not close on an unresolved condition.

Milestone acceptance, the archive row and the artefact purge remain the maintainer's gate and are not this plan's
outcome.

## Split rationale

The batch is split by **proof**, not by file. Each task carries a different exactness oracle, a different failure
mode, and a different thing a reviewer must be able to reject without rejecting its neighbours.

- **`369` is one task with two reviewable commits** (the accounting change, then the re-pinned tests and the new
  regression). Splitting the semantics decision from its code would leave the repository half-documented, and no other
  task depends on the *naming* decision — only on the accounting being fixed.
- **`371` and `372` are separate** although both edit the same file. `371`'s oracle is grain parity at a documented
  tolerance plus an execution count; `372`'s oracle is a byte-identical diagnostics payload plus a generated truth set
  for a whitespace class the corpus cannot exhibit. Bundling them would let a vectorisation defect hide behind a
  parity gate that never looks at the diagnostic payload, and would make one revert undo two unrelated claims.
- **`370` is a task of its own and changes no code.** A measurement task must be reproducible at a pinned revision on
  unmodified code; folding it into `371` would make the baseline a by-product of the change it is supposed to judge.
  It also must not be served by `360`, which verifies `357`'s old/new input benchmark and excludes a full fixture
  upload from its scope.
- **`373` is separate from `369`, `371` and `374`** because it is the only publication-path change in the batch, it
  edits two files nobody else edits, and its safety argument rests on the advisory-lock identity rather than on a
  numeric proof.
- **`374`, `375` and `376` are three tasks** because D2's exactness gate has three different proofs: a statement count
  and a refusal payload (`374`); an integer identity over buckets on G01 (`375`); an integer identity over a partition
  with a retained null row, a filtered count and a named exception on G07 (`376`). `376` also depends on `374` for a
  mechanical reason — a filtered `true_row_count` is only acceptable once counting is single-execution — and on `375`
  for the derivation pattern a reviewer will already have accepted.
- **`377` is documentation only.** It supersedes statements the implementation invalidates, records the cross-template
  disposition once, and writes no ADR. Folding it into an implementation task would let an unmeasured number enter a
  page on the way past.
- **`378` is a separate lane and implements nothing.** The lane that executes a change never judges it; verification
  comes from a separate lane, executed by the verification-lane role — a separate session with its own context and no
  authorship in `369`–`377` — and it fails rather than passes by omission. Independence comes from that seat, not from
  a vendor or model name: the same model family on both sides is fine, because the reviewer never wrote the change.
- **`365` is amended, not duplicated.** Its `depends_on` gains `374`–`376`; it keeps the residual capacity
  measurement and the 10x verdict, and the read-path implementation it listed as a candidate is delivered here. Two
  writers on the same two modules is the one outcome its own header forbids.

## Task graph

Solid arrows are `depends_on` (a task). There are no dashed edges: every prerequisite in this batch is a task, and the
milestone gate is the registry, not a node. Node labels carry `id · owner · classification` — classification, not
state, because a plan may not carry task status; state lives in the task files and in `.ai/roadmap.yaml`.

`378` carries an explicit edge from each task it verifies as well as from `377`, because a verification card's
`verifies` set is a subset of its `depends_on` in this repository's convention: the verifier is gated on the delivery,
not merely on the documentation lane that closes it.

```mermaid
flowchart LR
    T369["369 · DeepSeek · implementation"] --> T371["371 · DeepSeek · implementation"]
    T370["370 · DeepSeek · measurement"] --> T371
    T371 --> T372["372 · DeepSeek · implementation"]
    T370 --> T373["373 · DeepSeek · implementation"]
    T370 --> T374["374 · DeepSeek · implementation"]
    T374 --> T375["375 · DeepSeek · implementation"]
    T374 --> T376["376 · DeepSeek · implementation"]
    T375 --> T376
    T369 --> T377["377 · DeepSeek · documentation"]
    T370 --> T377
    T371 --> T377
    T372 --> T377
    T373 --> T377
    T374 --> T377
    T375 --> T377
    T376 --> T377
    T377 --> T378["378 · Verification lane · verification"]
    T369 --> T378
    T370 --> T378
    T371 --> T378
    T372 --> T378
    T373 --> T378
    T374 --> T378
    T375 --> T378
    T376 --> T378
    classDef task fill:#cfe8ff,stroke:#2f6f9f,stroke-width:1px,color:#000000
    classDef verify fill:#e6f4d7,stroke:#4f7f2f,stroke-width:1px,color:#000000
    class T369,T370,T371,T372,T373,T374,T375,T376,T377 task
    class T378 verify
```

The three concurrent lanes after the two openers are visible in the graph: the preparation lane (`369` → `371` →
`372`), the publication lane (`373`), and the read-path lane (`374` → `375` → `376`). They are disjoint in files;
`377` is the join and `378` the judge.
