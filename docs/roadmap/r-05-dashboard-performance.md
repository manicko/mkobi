---
id: roadmap-dashboard-performance
domain: overview
tags:
  - roadmap
  - performance
  - single-pass
  - dashboard
related:
  - roadmap
  - roadmap-theiss-row-reduction
  - decision-register
  - backend-architecture
  - create-dashboard
---

# Dashboard performance and single-pass architecture (PERF)

## Purpose

The PERF track carries the rule that a dashboard's work is proportional to the data it holds,
not to the number of charts it draws: a member's canonical transformation executes once, and a
chart's completeness is derived from the reduction that produced it. The rule binds **every
dashboard template, existing and future**, across both stages it touches — **T1** (ingestion and
publication) and **T2** (dashboard retrieval) — and this page carries the one milestone that
proves it.

The rulings are the rows `PERF-R1` to `PERF-R3` of
[the decision register](../00-overview/decision-register.md#performance-and-single-pass-processing).
The normative architecture statement, with the memory escape hatch and the exactness gate, is
[Backend Architecture → Single-pass transformation and derived completeness](../06-backend/architecture.md#single-pass-transformation-and-derived-completeness-perf-r1-perf-r2);
the checklist a new dashboard, template or package must satisfy is
[Create Dashboard → Plan the processing path](../11-guides/create-dashboard.md#plan-the-processing-path).

What the shipped product does is owned by the domain documents and is not restated here:
[processing API](../03-processing/processing-api.md#aggregation-architecture),
[data flow](../00-overview/data-flow.md#aggregation-architecture),
[managed package-query API](../02-dashboards/dashboards-managed-query-api.md) and
[processing schema](../09-database/schema-processing.md).

**Theiss is the reference implementation and the benchmark, not the boundary of the rule.** The
Theiss pipeline executed its canonical transformation once per aggregate graph instead of once
per member, and its read path recomputed a population it already held; both were measured as
material shares of their stage. That is why the rule exists and what a future template must not
repeat — not a licence for other templates to behave differently. The `PERF-01` batch removed
both defects; what the code does now, and the history of what it replaced, are owned by
[Backend Architecture → Single-pass transformation and derived completeness](../06-backend/architecture.md#single-pass-transformation-and-derived-completeness-perf-r1-perf-r2).

## PERF-01

| ID | Milestone | Status | Owner | Accepts when | Evidence | Reviewed |
| --- | --- | --- | --- | --- | --- | --- |
| PERF-01 | Dashboard performance and single-pass architecture | accepted | tech-lead | 9 conditions, listed below | pending | pending |

Track `perf`. The row above mirrors `.ai/roadmap.yaml` (id, title, status and owner); the
registry wins on any disagreement.

**Accepts when** all of the following hold:

- D1 (single canonical transformation) and D2 (derived completeness) are recorded as mandatory
  rules for every existing and future dashboard template, with the rejected alternative and the
  memory escape hatch stated, and every conflicting document superseded rather than silently
  rewritten.
- Aggregate-row budget accounting compares the admitted ceiling against the aggregate rows the
  batch will publish, not against the sum of its member and merged passes, intermediate work
  stays bounded by the existing intermediate budget, a regression test pins it, and an
  already-admitted batch keeps its outcome.
- The canonical transformation executes exactly once per upload member and its materialised
  result is reused across every aggregate reduction, with numerical parity at the documented
  tolerance and peak worker resident memory measured under the shipped 512 MiB worker memory
  limit; an admission budget raised to admit the corpus is recorded separately and is never the
  remedy, and the chunked bounded-memory variant must be proven if the whole-member frame does
  not fit.
- Blank-value diagnostics are vectorised with byte-identical counters and samples.
- A measured full-import baseline separates preparation from publication on the unmodified
  implementation under a recorded execution policy and resource limits, and every later
  comparison reuses that recorded environment.
- Publication performs no stored-row probe for a graph that provably has no stored rows, per-row
  additive value-and-count validation stays in force because it is store-independent and the only
  write-time enforcement of that invariant, and the improvement is measured independently rather
  than asserted.
- The read path counts each reduction exactly once and derives the completeness census and
  missing-dimension counts from that same result, holding the G01/G07 witnesses, exact
  observed-equals-applicable semantics and one bounded refusal-path query, and every chart that
  keeps a separate population statement carries a stated reason why exact derivation is not
  provable.
- Cross-template compliance with D1/D2 is audited on every shipped template and the generic
  path, and every violation is either tasked or accepted with a recorded rationale.
- T1 and T2 are compared before and after under identical conditions, reporting absolute
  timings, percentage improvements, peak memory and residual bottlenecks, with measured
  improvements distinguished from estimates.

The accounting condition compares the admitted ceiling with what the batch will publish rather
than summing its passes, and the memory condition is measured under the worker container's limit,
which is a separate setting from the admission budgets that can refuse a corpus before memory is
the binding constraint.

The read-path qualifier mirrors `PERF-R2`: a second population statement is permitted where exact
equivalence cannot be proven, so the condition asks for the stated reason rather than forbidding
the statement.

### Plan

The plan that sequenced this batch, the T1/T2 baseline record and the independent verification
report were purged at acceptance and are recoverable from git history at the accepting commit
`df0d98c9`. Task state lived in the task files and joined this milestone through
`roadmap_milestone`. No measurement is copied onto this page, and nothing here is an acceptance
claim; [Status](#status) owns that boundary.

### Scope

| Stage | What it covers |
| --- | --- |
| **T1** | Ingestion and publication — the upload member's canonical transformation, the aggregate reductions that follow it, and the single publication transaction. |
| **T2** | Dashboard retrieval — the read path that reduces stored rows for the requested charts and reports their completeness. |

The rules bind **every existing and future dashboard template**, managed package or ordinary,
and the generic path as well as the shipped Theiss package. Theiss is the reference
implementation and the benchmark: it shows the defect, it does not delimit where the rule
applies. A template's own definition may choose a different overlap grain, a different chart
set or a different reduction shape — those choices are the template's, and none of them removes
the single-transformation or derived-completeness obligation.

### Status

The status above mirrors `.ai/roadmap.yaml`, which wins on any disagreement. Registration is not
acceptance: acceptance needs the consolidated validation report proving each condition at a
pinned revision, the row in [the 2026 archive](archive/2026.md) and the purge of the batch's
artefacts, and remains the maintainer's gate. No measurement is recorded on this page — the
measured baseline is an acceptance condition, not a claim to be restated here.

## PERF-02

| ID | Milestone | Status | Owner | Accepts when | Evidence | Reviewed |
| --- | --- | --- | --- | --- | --- | --- |
| PERF-02 | Publication phase capacity | planned | tech-lead | 6 conditions, listed below | pending | pending |

Track `perf`. The row above mirrors `.ai/roadmap.yaml` (id, title, status and owner); the registry
wins on any disagreement. The milestone carries no `review_by` yet: the date is set at the
`planned → in-progress` transition.

**Accepts when** all of the following hold:

- The publication phase's dominant term is re-derived from measurement: the internal split of
  `publication_committed.store_ms` into document assembly, the upsert itself and index maintenance,
  with the statement and index evidence at the recorded scale
- Every applied change is selected from that measurement and carries its own before/after at the
  same scope, policy and container envelope, with the rejected candidates named and the measurement
  that rejected each
- No forbidden substitute is used: completeness, exactness, atomicity, idempotency and the APPEND
  additive semantics keep their meaning, and no timeout, cap, CPU, memory or budget increase is
  offered as the remedy
- The T1 effect is reported absolutely and in percent with the run-to-run spread as the significance
  threshold, and whatever is not accelerated is listed with its measured share of the budget
- The publication bimodality recorded at fixture scale is either explained at corpus scale or
  recorded as not reproduced there, with the observation attached
- The PERF-01 measurement environment is reused verbatim, or a re-pin records why it moved and keeps
  every before/after inside one environment

### Plan

[The publication capacity and test environment plan](../../.ai/plans/97-publication-capacity-and-test-environment.md)
carries the lane order and the dependency edges that fix it, the decisions settled before dispatch,
the gates that judge the capacity lane and the exit criteria this milestone is accepted against. Task
state lives in the task files and is joined to this milestone through `roadmap_milestone`, so this
page carries no task status, no count of what remains and no evidence link. Acceptance is the
maintainer's gate and is decided at a pinned revision, not by registration.

### Acceptance

Accepted by the maintainer on 2026-12-14 at **`83c89a17`**. Judged against that tree; later work
does not reopen it.

| Accepts-when bullet | Closed by, at `83c89a17` |
| --- | --- |
| Dominant term re-derived, with statement and index evidence at the recorded scale | The `386` split (§6.3) reconciled to `store_ms` with an explicit residual; `390`'s two-path profile; the live delivery-store presence measurement in `388` (`PERF-R10`, `PERF-R11`) |
| Every applied change from that measurement, own before/after, rejected candidates named | `L1` shipped (span 8.85–10.91 s, output identity over 677,349 rows); `L2` built, measured at 5.05–5.75 s and rejected on the one-authoritative-schema principle; `L3`/`L4` unspent with cumulative reopening conditions |
| No forbidden substitute | Nothing in the product moved; the only ceilings moved are the test stack (`PERF-R5`) and the host VM, both labelled and neither a product envelope |
| T1 effect reported with the spread as the threshold, and what was not accelerated listed | `L1`'s phase delta is reported as lying inside the window's spread and is **not** claimed; the untouched shares and the untimed remainder are recorded in the licence record |
| Bimodality explained or recorded as not reproduced | `386` §6.5: not reproduced as two discrete modes at corpus scale, with the flush distribution and the negative correlation attached |
| Environment reused, or a re-pin with its cause | The D0 re-pin plus `390`'s duty-cycle measurement (26.8–33.0 % of wall time lost) |

What the milestone produced: `L1` shipped; `L2` rejected after being proved; `L3`/`L4` left unspent;
the corpus-scale `APPEND` found unstartable and restored (`389`); the test gate found broken by a
leaked environment key and restored (`383`, `392`); and the reference profile plus the index ruling
that any later capacity work must be measured against.

### Scope

`PERF-02` owns the **publication phase** `PERF-01` measured: the finalization transaction that writes
a batch's stored rows, taken apart into its internal split — document assembly, the upsert itself and
index maintenance. The stage contract around that transaction, the marker written before it and the
atomicity of the single commit, is owned by
[Processing API → Managed batch stage and timing](../03-processing/processing-api.md#managed-batch-stage-and-timing)
and is not redefined here.

It inherits `PERF-01`'s environment rule verbatim from [that milestone](#perf-01): one recorded
execution policy, resource limits and comparison rule govern every before/after, and a re-pin
records why it moved. Nothing here redefines what a published row means — the row set, its
completeness and its additive semantics are product contracts owned outside this track.
