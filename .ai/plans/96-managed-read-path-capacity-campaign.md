# Plan 96 — Managed read-path capacity campaign (task 365)

| Field | Value |
| --- | --- |
| Plan | 96 (`.ai/plans/` holds up to 95) |
| Milestone | `TRR-02` — *Theiss dashboard follow-ups* · `track: trr` · owner `tech-lead` · `review_by: 2026-12-24` · already registered in `.ai/roadmap.yaml`; this plan serves it and performs no transition |
| Track document | [r-04 Theiss row reduction › TRR-02](../../docs/roadmap/r-04-theiss-row-reduction.md#trr-02) |
| Repository / revision | `C:\py_dev\mkobi\.worktrees\gentle-planet` · branch `worktree/mkobi-gentle-planet-f484d788` · HEAD `41cd01c4` · tree clean at plan time |
| Task | `.ai/tasks/todo/365-remediate-managed-read-path-capacity.yaml` (`TRR-02`, `depends_on: [342, 343]`, both delivered) |
| Authoring contract | [development-process.md › Plan authoring](../../docs/00-overview/development-process.md#plan-authoring) · [Gates](../../docs/00-overview/development-process.md#gates) |
| Inputs (read, not restated) | [signed audit](../tmp/audit-365.md) (§3 seams, §5 index/settings/docs, §6 environment, §7 tests, §9 contradictions) · [plan 95](95-complete-chart-results-and-input-benchmark.md) §11 + split rationale · [342 §4.4, §4.6](../research/342-complete-chart-results-and-capacity.md) · [commands](../context/commands.md) · [migration-index-policy](../../docs/09-database/migration-index-policy.md) · [configuration standard](../../docs/06-backend/configuration-management-standard.md) |

This plan extends plan 95 §11 for `365` only. `95`'s discharged items (`343`'s label work, `OI-1`/`OI-2`, the frontend
and ordinary-branch gates, `357`/`360`) are not restated here. It carries no task status, no milestone state and no
row-level progress; where it and the task file disagree, the task file wins on what must be proven and the registry wins
on what the milestone accepts. Audit finding ids (`F-*`) and clauses (`§3.1`, `§9`) are anchors; their line numbers are
evidence, never targets.

## 1. What the three lanes deliver

`365` is one acceptance with two independent axes — a cost axis (AC1) and a truthfulness axis (AC2) — plus a
re-derivation obligation (AC3), a change-accounting obligation (AC4), an environment obligation (AC5) and a residual
obligation (AC6). The audit (`§2`, F-3) shows these are three deliveries with different risk and different gates, so the
plan runs three lanes and holds one acceptance.

- **Lane A — campaign and attribution.** No production change. Pinned stack, harness, two-axis workload, per-family
  `EXPLAIN (ANALYZE, BUFFERS)`, census and assembly cost, resolution of the two contradictions.
- **Lane B — measured change set.** Candidates ranked from Lane A's attribution, applied one at a time, each kept only
  if repetition at the same scope and scale reproduces it; then AC1 and AC2 re-run, and the refusal-census outcome
  attempted.
- **Lane C — documentation and record.** The measured envelope, index inventory and cardinality boundary; the research
  report; the task move and the scoped commit.

Two hard serializations:

1. **The campaign precedes every change.** A change set measured before attribution is forbidden: AC4 makes selection
   the object of the evidence, so a change applied first would define the dominant term it is then "validated" against,
   its own before/after would be unfalsifiable, and the baseline would silently become a measurement of the change. It
   also inverts the audit's ordering (`§9`, 342 §4.4): an index designed before the `2.9 M`-candidate census count is
   resolved is the withdrawn "~800 k per chart" attribution reintroduced as a plan.
2. **The refusal census follows the capacity changes.** Attaching `metric_coverage` on the five omitting branches costs
   ~6.95 s (G09) and ~45.3 s (G10) today on a read already at the wall (`refusal_payload_correction.measured_basis`);
   its affordability is a function of what B1–B4 actually recovered, so it cannot be ordered beside them.

```
Lane A (campaign + attribution) ──G-A──▶ Lane B (measured change set, AC1/AC2) ──G-B──▶ Lane C (docs + record) ──G-C──▶ close
```

## 2. Fixed choices (recorded, not reopened)

**D-1 — AC1's scale axis is satisfied without amending the criterion.** AC1's own text defines the multiplier as *stored
rows and facts multiplied, with the dashboard's real series and period distribution preserved*. That is a volume axis,
not a growth axis. Multiplying stored rows is therefore a legal constructor — for example replication on a dimension no
chart groups by (`dims.advertiser`) — subject to three obligations:

- **Re-derive and declare, never copy.** Lane A publishes `.ai/tmp/365/scale-declaration.md` stating, per multiplier,
  what it reproduces and does not reproduce for: row volume, fact volume, display cardinality, chart-relevant series
  count, period count, advertiser vocabulary, source mix, cache state, and the `dims` GIN index.
- **Manipulation check.** For every chart-relevant `(series, period)` key, the 10× aggregate equals `k` × the 1×
  aggregate, proving "no row and no fact lost relative to the same scope at 1×" rather than assuming it.
- **Claim ceiling.** A green 10× tick claims **only** the volume-axis time cost. It is never reported as evidence about
  real growth or cardinality safety; AC2 is the growth axis and must run. `extra_context`'s "green tick alone"
  disqualifier is discharged by running both axes, not by changing the fixture. Optional budget-conditional
  cross-check: the 35-archive corpus (`data_old`, 3.2754× rows / 2.4293× eligible facts) may serve as a *real-growth*
  observation point if its ingest fits the campaign budget, and is labelled as such; if it does not fit, the plan
  records the cross-check as skipped and why. It is never a substitute for the 10× volume point.

**D-2 — AC2's refusal payload stays exactly as written; the refusal census is an outcome to attempt, with the task's
own authorised fallback.** Lane B works to make a refusal-path census cheap enough to attach `metric_coverage` on all
five currently-omitting branches (`_annual_chart` shares, `_annual_chart` totals, `_weekly_chart`, `_profile_chart`,
`_scatter_chart`) and to attach it on the cardinality axis. If measurement shows it cannot be done inside
`managed_query_timeout_seconds`, that is reported as residual evidence under AC6 and the task returns
`IMPLEMENTATION_BLOCKED` on AC2 — never a silent pass, never a demand pushed back onto `343`. `_scatter_chart` has no
chart in the shipped package (audit §3.1): Lane B measures and states the census cost of that branch and records that
no shipped chart can evidence its refusal payload; it is not scored as a green branch.

**D-3 — Three implementor lanes, one plan.** Lanes as in §1. Handoff contract — each lane passes forward by absolute
path, and owns the gate named:

| From | Artifact (absolute path) | To | Gate owner |
| --- | --- | --- | --- |
| A | `.ai/tmp/365/environment-manifest.json` (limits, `SHOW` settings, settings sources, HEAD) | B, C | A owns **G-A** |
| A | `.ai/tmp/365/workloads/` + `.ai/tmp/365/scale-declaration.md` (two axes, manipulation check) | B, C | A owns **G-A** |
| A | `.ai/tmp/365/attribution/attribution-table.md`, `attribution/candidates.json`, `attribution/explain/` | B, C | A owns **G-A** |
| B | `.ai/tmp/365/changes/index.md` (ranked plan + applied changes + rejected list) and `.ai/tmp/365/changes/out/` (per-change before/after run sets); `.ai/tmp/365/changes/RUN-PROVENANCE.json` names the content every post-change run executed | C | B owns **G-B** |
| B | `.ai/tmp/365/changes/out/retake-{1x,10x,10x-503}/` (whole-read sets), `.ai/tmp/365/changes/out/card-{1x,3x,10x}/` (refusal payloads + per-branch latency), `.ai/tmp/365/changes/floor.md`, `.ai/tmp/365/attribution/residual.json` | C | B owns **G-B** |
| C | `docs/02-dashboards/dashboards-managed-query-api.md`, `docs/09-database/indexes.md`, `.ai/research/365-managed-read-path-capacity.md` | close | C owns **G-C** |

**D-4 — The environment is the acceptance baseline and is not redefined.** Measurements come only from this worktree's
own stack (`.\Makefile.ps1 up`; project `mkobi-gentle-planet-f484d788`; app `23912`, db `23913`), never from
`mkobi-db-1` in the main checkout (2 CPU / 2 GiB — F-2). The seven PostgreSQL settings are **image defaults verified by
`SHOW`**, not a repository pin (F-5); the manifest records each value with `pg_settings.source`. Any experiment with more
resources or different settings is a separately labelled non-acceptance run and never redefines the baseline. The app
container mounts `../src` and runs `uvicorn --reload`, so a code change needs no image rebuild — but reload time is never
inside a measured interval.

Measurement protocol, binding on Lanes A–B:

| # | Rule |
| --- | --- |
| P-1 | **Run counts.** ≥3 runs per whole-read point (1×/3×/10×, both axes), reporting median and spread, never a best run. Single-run matrices are allowed only where the criterion is shape, not time (plans, per-relation execution counts, census cost attribution). |
| P-2 | **Cache protocol.** State the protocol once and keep it across every before/after pair. A cold run is produced by a stack restart (`.\Makefile.ps1 restart` or `down`+`up`) and recorded. A warm before may never be compared with a cold after, or vice versa. |
| P-3 | **Pinning the code under measurement.** Every measurement record names HEAD and the exact dirty paths present (a `--reload` cycle changes code under a running measurement). A measurement whose HEAD or dirty set is not recorded is not evidence. |
| P-4 | **Identical scope in a pair.** A before/after pair must share dashboard, applied filters, chart set, package/publication revision, scale and cache protocol. A pair that changes scope is two measurements, not a pair. |

**D-5 — Gates.** The task's declared `tests_to_run`, plus the two plan-shape gates the audit found missing (F-4):
`tests/dashboard_packages/test_dashboard_query_generic_plan.py`, `tests/dashboard_packages/test_theiss_witness_oracle.py`,
and `tests/test_aggregate_row_caps.py::test_all_graphs_aggregate_statements_are_fixed` kept explicit.
`migration-check` is required only if an index or other schema change is applied. `roadmap-check` runs at close.

## 3. Lane A — campaign and attribution

Semantic order; each task names the artifact that proves it. Nothing here changes production code, tests or docs.

| # | Task | Proving artifact |
| --- | --- | --- |
| A1 | **Environment.** Bring up the worktree stack; record `docker inspect` limits for app and db, the five read-path settings from config, the seven PostgreSQL values with `SHOW … ; pg_settings.source`, image digests, project/ports, HEAD and clean tree. | `.ai/tmp/365/environment-manifest.json` |
| A2 | **Harness.** Build the campaign driver in `.ai/tmp/365/harness/` on the three committed seams — `BatchApi` (`theiss_v2_managed_batch_rehearsal.py`), `capture_query_reads`/`QueryRead` (`tests/dashboard_packages/query_fixtures.py`), `_explain_executed` (`test_dashboard_query_generic_plan.py`). Resolve or disclose `create_batch`'s `extension: "csv"` defect before any `.csv.gz` replay (F-7). No committed fixture is added. | harness sources + `.ai/tmp/365/harness/manifest.json` (versions, invocation, defect disposition) |
| A3 | **Workloads and scale program.** Publish the 1× real baseline; construct the volume axis (1×/3×/10×) per D-1 with its declaration and manipulation check; construct the cardinality axis that crosses `max_rows_per_graph` at 1×/3×/10× source volume (AC2's "realistic growth, not a separate 1× synthetic dashboard"). Record rebuild cost separately (ingest 548 s + copies 355 s + 62 s, 342 §4.2) as provenance, excluded from read-path accounting. | `.ai/tmp/365/workloads/` (definitions, regeneration commands, row/fact/group counts), `.ai/tmp/365/scale-declaration.md`, manipulation-check results |
| A4 | **Capture.** Per family (all eleven charts, plus `_scatter_chart` even though unbound): the executed statements, `EXPLAIN (ANALYZE, BUFFERS)` at each scale, rows examined vs kept, sort/hash strategy and spill, executions of each relation (the count-then-fetch doubling), every census statement with its cost — including `duration_family_totals` (G05), `comparable_ytd_bounds` (G03), `weekly_prior` (G04), `observed_range`, `group_missing_dimension_facts` (audit §3.4/F-9) — and application-side assembly time. | `.ai/tmp/365/attribution/explain/`, `census-cost.json`, `assembly-time.json` |
| A5 | **Attribution and contradictions.** Publish the per-family attribution table; resolve or explicitly report as unresolved §9-C1 (scan uniformity across families) and §9-C2 (the 2.9 M census candidate count), stating the plan-shape explanation tested and the result. Rank candidate optimizations by measured effect and by write-path/operational cost with a pre-registered expected effect and the budget line each is meant to recover. State plainly that 342's "~800 k rows per chart" is not established. | `.ai/tmp/365/attribution/attribution-table.md`, `attribution/candidates.json` |

`G-A` (Tech Lead) is ready only when A4 covers every family and every pass (including the three extra passes and the
untracked ones), A5 has a disposition — resolved or unresolved with the test that failed to resolve it — for both
contradictions, and `candidates.json` carries an expected effect per candidate. A campaign with no plan artifacts is not
`G-A`-ready (F-6: nothing from `.ai/tmp/342/` survives).

## 4. Lane B — measured change set

Ordered as the attribution is expected to point (`342` §4.4; `evidence_correction.ordering_consequence`), but each row is
a **candidate behind a decision gate**, not a prescribed solution. Before applying any candidate, Lane B records in
`candidates.json`: the pre-registered expected effect, the budget line it recovers, and the measurement that would reject
it. "Apply, measure, keep only if repetition at the same scope and scale reproduces the effect" applies to every row.

| # | Candidate family | Obligations before it is kept |
| --- | --- | --- |
| B0 | **Decision gate (pre-registration)** | Emit the ranked plan with expected effects and rejection criteria; Tech Lead confirms the order. No candidate is applied before this record exists. |
| B1 | **Census path: plan and count.** Make the per-graph census reach a graph-scoped plan instead of a dashboard-wide scan; eliminate the second execution of a reduced relation (`_count_and_fetch`'s count-then-fetch); merge or prune census statements (the annual graph is aggregated four times per read). The count-then-fetch pair exists so a refusal can be detected and its `true_row_count` stated exactly without materialising the payload, so eliminating the second execution must preserve the exact count and the refusal semantics — a single statement deriving the exact total (e.g. a window count over the grouped relation) is the shape to measure, not an assumed equivalent. | Before/after with saved plans showing the plan change; executions-per-relation before/after; completeness unchanged at the same scope; `test_dashboard_query_generic_plan.py` and `test_all_graphs_aggregate_statements_are_fixed` green or consciously re-pinned under the measured contract. |
| B2 | **Composite/expression indexing** for the scope predicate (`dashboard, graph, audience` is covered; the `(dashboard, graph, audience, category)` pair and the date expression are not). Only if B1's evidence names planner access-path as the cause. | Migration under [migration-index-policy](../../docs/09-database/migration-index-policy.md) (`CREATE INDEX IF NOT EXISTS`, in-transaction revision — `CONCURRENTLY` is not expressible in a revision, §1); **out-of-band `CREATE INDEX CONCURRENTLY` on the populated table first** (§5.1/§8.1), revision records state only; a write-path note in the report (the write path belongs to `357`/`360`, this is a note, not a campaign); a decision-register row, because a new index on a 6.7 M-row table constrains future write and migration work — the Tech Lead/owner approves it before acceptance; `migration-check` green. |
| B3 | **Memory.** Statement-local tuning on the read path (e.g. `SET LOCAL work_mem` inside the managed read transaction) if spill is the measured term. A server-level or `postgresql.conf` change is **not** an acceptance path: it is a separately labelled non-acceptance experiment (AC5/D-4). | Before/after with the same scope and cache protocol; confirmation the setting change is statement-local and not a server configuration change; documented in the environment manifest as acceptance-safe. |
| B4 | **Application-level processing.** Assembly and post-processing only where A4 shows a first-order share; the skip-set suggests it is not the driver at 2,000-row pages, so a null result is a legitimate outcome and is reported. | Before/after; if null, the measurement that rejected it in the rejected list. |
| B5 | **Refusal-path census outcome (D-2).** Attach `metric_coverage` on the five omitting branches and on the cardinality axis, without pushing a refusal past `managed_query_timeout_seconds`. Ordered after B1–B4. `_scatter_chart`: measure and report the branch cost; record that no shipped chart evidences it. | Per-branch refusal payload with coverage present and refusal latency inside the budget at the cardinality axis's 1×/3×/10×; a branch that cannot meet the budget is recorded as a residual under AC6 and the task is reported `IMPLEMENTATION_BLOCKED` on AC2 with its owner and missing input. |
| B6 | **Re-run AC1 and AC2.** Volume axis: full-dashboard read at 10× inside the budget, every chart complete, no `output_limit`, coverage counters as AC1 requires, plus the matching 1× completeness comparison and the manipulation check. Cardinality axis: truthful refusal at 1×/3×/10× with exact counters. | `.ai/tmp/365/volume/`, `.ai/tmp/365/cardinality/` run sets (≥3 runs, median, spread, refusal count) |

`G-B` is ready when every applied change has a before/after record with its plan change, every rejected candidate has the
measurement that rejected it, AC1 and AC2 outcomes exist as defined (or the AC2 contingent branch is invoked explicitly
per D-2), and the change set contains nothing the measurement did not justify.

## 5. Lane C — documentation and record

| # | Task | Constraint |
| --- | --- | --- |
| C1 | **Managed read envelope** in `docs/02-dashboards/dashboards-managed-query-api.md`. | May claim only what was measured: the volume-axis 10× time result, the measured refusal boundary, and the residual list. May **not** advertise a supported growth scale the benchmark did not demonstrate, and must state that real cardinality growth is refused by the chart cap rather than completed. The completeness rule's existing wording is preserved (audit §5.3). |
| C2 | **Index inventory and cardinality boundary** in `docs/09-database/indexes.md`. | Add the per-predicate access-path section the audit found missing (§5.3): map `(dashboard, graph, audience, date, category)` to the index each family reaches; add the new index to the "Additional Indexes" table only if B2 landed; state the cardinality boundary. |
| C3 | **Research report** `.ai/research/365-managed-read-path-capacity.md`. | Required sections: (a) attribution per family with the resolution or non-resolution of both contradictions; (b) per-change before/after with the plan change; (c) rejected candidates and the measurement that rejected them; (d) residual list (AC6); (e) environment manifest of the acceptance runs and any separate non-acceptance run; (f) a missing-artifact statement for `342` — nothing from `.ai/tmp/342/` survives, so this report is a re-measurement, never a re-derivation of 342. |
| C4 | **Task move and commit.** | Move `365` to `.ai/tasks/done/365-…_DONE.yaml` only when AC1–AC6 are discharged; the move records *implementation with passing evidence*, so a blocked verdict never moves the task — it stays in `todo/` and is reported blocked with its owner and missing input. The move leaves the task file's bytes unchanged (no status write). The commit subject names `365` and `TRR-02`; the body carries the decision taken or the rejected alternative. Scratch under `.ai/tmp/365/` is deleted at milestone acceptance and never linked from `docs/`. |

`G-C` is ready when the two docs and the report agree with the measured artifacts, no doc advertises an unmeasured
scale, and `roadmap-check` is green.

## 6. Acceptance-gate mapping

| Criterion | Artifact that proves it (Lane) | Command / check that discharges it |
| --- | --- | --- |
| **AC1** — volume-axis 10× inside 30 s, complete, nothing lost vs 1× | `.ai/tmp/365/volume/` run set + `.ai/tmp/365/scale-declaration.md` + manipulation-check results (A produces; B re-runs after changes; C records) | Harness run (≥3 runs) with statuses, per-chart `metric_coverage`, durations, median, spread; 1× comparison; D-1 declaration and manipulation check; `.\Makefile.ps1 test-select tests/dashboard_packages/test_dashboard_query_coverage.py tests/test_aggregate_row_caps.py tests/dashboard_packages/test_batch_null_aggregates.py` |
| **AC2** — cardinality-axis truthful refusal at 1×/3×/10× | `.ai/tmp/365/cardinality/` payloads (B); refusal-census per-branch artifacts (B) | Payload assertion: `status: output_limit`, exact `true_row_count`, `returned_row_count` 0, `unavailable_reason`, coverage presence, no partial payload. **Explicit branch:** if B5 shows attachment cannot fit `managed_query_timeout_seconds`, AC2 is reported `IMPLEMENTATION_BLOCKED` with the residual evidence under AC6 — not a pass, not a demand on `343`. `_scatter_chart` is reported as measured but unevidenced by any shipped chart. |
| **AC3** — dominant term re-derived before optimisation | `.ai/tmp/365/attribution/` (A) | Attribution table with per-family `EXPLAIN (ANALYZE, BUFFERS)` at three scales, per-relation execution counts, every census statement with its cost, assembly time, and the resolved/unresolved statement for §9-C1 and §9-C2 |
| **AC4** — every change selected from measurement, before/after at same scope, rejected list | `.ai/tmp/365/changes/` + `attribution/candidates.json` (B) | One before/after record per applied change with the plan change; P-1..P-4 satisfied; rejected-candidate list with the rejecting measurement; `.\Makefile.ps1 test-select tests/dashboard_packages/test_dashboard_query_generic_plan.py tests/dashboard_packages/test_theiss_witness_oracle.py tests/test_aggregate_row_caps.py::test_all_graphs_aggregate_statements_are_fixed`; `.\Makefile.ps1 migration-check` if B2 landed |
| **AC5** — measured on the pinned environment | `.ai/tmp/365/environment-manifest.json` + any non-acceptance run manifest (A, C) | `docker inspect` limits + `SHOW` values with sources + HEAD; every non-acceptance experiment separately labelled with its own manifest and result |
| **AC6** — no forbidden substitute; residual reported | `.ai/tmp/365/attribution/residual.json` + the report (C) | Residual list naming every component still consuming budget at 10× with its measured share; confirmation the timeout, caps, completeness and supported scope are unchanged; the report exists at `.ai/research/365-managed-read-path-capacity.md` |

## 7. Exit criteria and blocked reporting

The batch ends when one of these holds:

1. **Delivered.** AC1–AC6 discharged with the artifacts above; `G-A`, `G-B`, `G-C` recorded; the docs and report updated;
   all gates green (`tests_to_run` + F-4 additions, `migration-check` if an index landed, `roadmap-check` at close);
   `365` moved to `done/` with a commit naming `365` and `TRR-02`.
2. **Blocked, stated with owner and missing input.** The AC2 contingent branch (D-2) failing inside the budget is
   reported as `IMPLEMENTATION_BLOCKED` with the residual evidence, owner and the measurement that failed; a
   contradiction that cannot be resolved is reported unresolved with the test that failed, never closed by assertion; a
   candidate that cannot be repeated is reported rejected, never kept as plausible.

**No scale is advertised that was not measured.** A volume-axis 10× result is not a growth claim; a cardinality-axis
refusal is not a capacity failure; neither axis substitutes for the other, and no result is reported passed by omission.

## 8. Limits

| Limit | Value |
| --- | --- |
| Host disk | `C:` **81 GB free**; 10× table ≈ **11 GB** (heap 7,606 MB + indexes 3,685 MB). Disposable volumes are reclaimed in the same session. |
| Docker VM | **3.83 GiB** total; host free RAM **2.5 GB**. The pinned environment is not enlarged for acceptance. |
| Fixture rebuild | ingest 548 s, copies 355 s + 62 s per scale point (342 §4.2) — planning input, excluded from read-path accounting. |
| Architecture | One lane measuring at a time; no test stack, `config-check`, or frontend build inside a measurement interval (P-1..P-4). |
| Evidence home | `.ai/tmp/365/` only; deleted at milestone acceptance, never linked from `docs/`. |
