# Plan 96 — Dashboard interaction architecture and filter performance

| Field | Value |
| --- | --- |
| Plan | `96` — `.ai/plans/96-dashboard-interaction-and-render-isolation.md` |
| Milestone | `DAI-01` — *Dashboard interaction architecture and filter performance* · track `dai` · owner `tech-lead` · `review_by: 2027-01-15` · registered in `.ai/roadmap.yaml` with eight `accepts_when` conditions; this plan serves it and performs no milestone transition |
| Track document | [R-05 Dashboard interaction architecture](../../docs/roadmap/r-05-dashboard-interaction-architecture.md#dai-01) |
| Rulings | `DIA-1`…`DIA-4`, [decision register → Dashboard interaction and rendering](../../docs/00-overview/decision-register.md#dashboard-interaction-and-rendering), maintainer ruling 2026-12-11 |
| Inputs (read, not restated) | [Audit 17](../../.ai/audit/17-filter-interaction-latency.md) · [dashboard-filter-interaction-performance](../../.ai/research/dashboard-filter-interaction-performance.md) · task files `369`–`382` under `.ai/tasks/todo/` |
| Batch | 14 tasks, ids `369`–`382`; assigned set, no id reused or renumbered |
| Authoring contract | [development-process.md → Plan authoring](../../docs/00-overview/development-process.md#plan-authoring) |

This plan carries no task status, no per-task progress, no roadmap table and no milestone state. Task state
lives only in the task files and milestone state only in `.ai/roadmap.yaml`. Where this plan and a task file
disagree, the task file wins on what must be proven and the registry wins on what the milestone accepts. The
audit's and the note's numeric references are evidence, never targets; tasks point at symbols.

## 1. Source and evidence

Two artefacts carry this batch, and they must not be read as alternatives.

[Audit 17](../../.ai/audit/17-filter-interaction-latency.md) traces one checkbox click end to end on the
running dev stack and produces the plans and timings; its claim verdicts are `confirmed`, `partially
refuted (attribution)` and `confirmed, worse than stated`. It corrects the provenance of the freeze: the
fresh figure object does not come from `figureFor` alone but from `pairFramesFor`, and the universal leak is
`resolveFigureCaptions` plus `exportCapture` returning fresh literals; it also finds a *third* full scan on
the options-only path (`_observed_bounds`, index-defeated by a redundant cast) that the earlier note missed.

[dashboard-filter-interaction-performance](../../.ai/research/dashboard-filter-interaction-performance.md)
supplies the target model: a per-control authority slot, a backend-published `context_slots` declaration, and
the analysis of what an options-only response may omit. Its §11 records eight reconciliation rows against the
audit plus two contribution notes, rather than absorbing the corrections silently.

What the pair establishes: the freeze is *both* rendering (~1–2 s of plot work per commit, and the measured
click path completes three passes — 33 = 11 × 3) and authority (the whole-store gate and a heavier read than
the edit earns). What it does not
establish: production-build numbers, the render cost after the identity fix, the reconciled cost of the three
option statements, the cause of the third plot pass, and the period-control read-free claim (§8 of the note).
Those gaps are what tasks `370`,
`371`, `377`, `378` and `382` exist to close.

## 2. Approved decisions

The four rulings are registered rows; the batch implements them and does not re-litigate them.

| Ruling | Ruling statement (one line) | Consequence for this batch |
| --- | --- | --- |
| `DIA-1` | A draft edit MUST NOT reach chart data or chart rendering; chart components are isolated from unrelated parent state by stable inputs. | `369` restores the identity discipline and exposes a plot counter; `377` protects it; `376` extends it to surfaces that bypass the shared path. |
| `DIA-2` | Filter dependencies MUST be declared by the backend on the option-control contract (`context_slots`) and consumed by the client; an edit revalidates only the controls whose declared context changed. | `371` makes the declaration true by aligning the grouping key with the predicate; `374` publishes and consumes the field; `380` documents its encoding. |
| `DIA-3` | Apply availability depends on established selection validity, not on a pending request; evidence stays reusable while its context and generation are unchanged. | `373` establishes per-control authority and writes the typed validity record; `374` narrows the gate rule; `379` states it normatively. |
| `DIA-4` | An options-only read MUST NOT perform chart calculation or full-relation coverage calculation; bounds are index-supported and coverage is explicitly uncomputed. | `370` makes the bounds index-supported; `372` declares the uncomputed state; `378` pins the discriminator and measures the target. |

Maintainer constraints binding every task in the batch:

- **Not substitutes for the fix:** debounce alone, artificial delays, raised timeouts, relaxed validation,
  unnecessary client-side caching, template-specific workarounds, or an additional layer without demonstrated
  necessity.
- **Preserved:** generation fencing, complete-relation validity, applied-only chart reads, no narrowing of
  the supported scope, no silent truncation.
- A ruled requirement is implemented as ruled: a task that finds the ruling unimplementable returns it to the
  maintainer with evidence rather than shipping the nearest thing.

### Approved stage set

The approved decomposition names the stages below. The scope column is authoritative: it states which task
carries the stage and which ruling it answers, so a reader who knows only the labels can still audit the set.

| Approved stage | One-line scope | Owning task(s) | Ruling(s) |
| --- | --- | --- | --- |
| A | Render identity and chart isolation: a draft edit reaches no figure and no plot render | `369`, protected by `377` | `DIA-1` |
| C1a | Per-control option authority and the typed validity record the model requires | `373` | `DIA-3` |
| C1b | Backend-declared filter dependencies and the evidence-based Apply gate | `374` | `DIA-2`, `DIA-3` |
| C2 | Options-only computation boundary and the explicit uncomputed coverage state | `372` | `DIA-4` |
| B-lite | Index-supported observed date bounds for the period control | `370` | `DIA-4` |
| B/D | Row-predicate identity of the option context — the key any declaration rests on | `371` | `DIA-2` |
| cross-template | Compliance audit of every surface and shared-infrastructure remediation of its gaps | `375`, `376` | `DIA-1`…`DIA-4` |
| documentation | Normative standard, managed query contract and authoring guidance | `379`, `380`, `381` | `DIA-1`…`DIA-4` |
| verification | Protection suites, the latency benchmark and the integrated gate | `377`, `378`, `382` | `DIA-1`…`DIA-4` |

**Why the dispatch order is not the lettered order.** The encoded `depends_on` graph runs
`370 → 371 → 372` before `373 → 374`, i.e. the B stages before the C stages, and that is deliberate: `372`
consumes the bounds `370` produces and the grouping `371` settles, and `374` publishes a declaration whose
truth depends on `371`. A declaration mirrored from the unrestructured key would be false — it would claim
that a brand toggle invalidates a vocabulary it cannot touch — so `371` must land before `374` rather than
beside it. The lettered mapping above therefore stays authoritative for **scope**, while the task graph is
authoritative for **order**; where the two readings differ, the difference is this B-before-C constraint and
nothing else.

## 3. Scope and non-goals

In scope: the fourteen tasks `369`–`382`, the shared managed surface and the two backend modules the option
read runs through, the contract regeneration they force, the protection suites and the benchmark, the four
documentation surfaces and one integrated verification lane.

Out of scope, with the owner named where one exists:

- Chart-read capacity, census arithmetic and any index decision on `aggregated_data` — task `365`; the `dims`
  GIN disposition — task `339`.
- **Open tasks `365` (TRR-02) and `339` (TRR-01) are live while this batch runs.** `365` writes the same two
  backend modules (`dashboard_query_service.py`, `dashboard_query_repo.py`), the same contract document
  (`docs/02-dashboards/dashboards-managed-query-api.md`) and `tests/dashboard_packages/test_dashboard_query_coverage.py`,
  so `DAI-01` is sequenced against `365` before either is dispatched: whichever dispatches first owns the
  shared surface for its batch and the other re-reads it before its first commit. Both of their task files
  carry the same additive `coordination:` block naming the shared modules and the `chart_ids` guard `372`
  introduces.
- Read admission policy: the per-`(actor, session, dashboard)` lease has no priority by design and no task
  here changes it (residual 1).
- Server-side abort behaviour after a client cancellation (residual 2).
- A materialised facet vocabulary (projection table, write hook, rebuild on publication) — deferred by the
  note's R7, not rejected; per-control scoping makes it unnecessary for the toggle path.
- A browser test layer or Playwright dependency — forbidden by the repository's evidence rule; rendered
  checks stay manual and advisory.
- Any template-specific fix, any widened supported scope, any raised budget.

## 4. Execution order

Waves are the batch's *dispatch* order. Within a wave, tasks may run in parallel only when their file sets are
disjoint.

1. **Wave 1 — the two independent roots.** `369` (frontend render identity) and `370` (backend bounds
   expression) start together: different layers, different files, no shared module.
2. **Wave 2 — serialised on the backend read.** `371` (option-context key) follows `370` because both edit
   `dashboard_query_repo.py`'s option read path and `371`'s grouping must be measured on the statement `370`
   leaves behind.
3. **Wave 3 — serialised on both.** `372` (coverage boundary) follows `370`, `371` and `369`: it edits
   `dashboard_query_service.py` and `dashboard_query_repo.py`, the two modules the first two tasks touch,
   consumes the cheap bounds `370` produces, and also writes `ManagedChartCard.tsx` on the render path `369`
   reworks.
4. **Wave 4 — the frontend authority.** `373` (per-control validity) follows `369`, `371` and `372`: `369`
   writes the host it edits, `372` also writes `ManagedChartCard.tsx` on the same render path, and `371` is
   the key its records are typed by. It no longer runs beside `372`; the order is `369 → 372 → 373`.
5. **Wave 5 — the contract change.** `374` (declaration and gate) follows `372` and `373`: it edits
   `dashboard_query_service.py` (shared with `372`) and the frontend model and host (shared with `373`).
   The order `370 → 371 → 372 → 374` and `369/372/373 → 374` is the shared-file rule, not a preference.
6. **Wave 6 — reach, protection, documentation, in parallel.** `375` (audit) may start at any time — it is
   read-only — and `376` needs it plus `369`, `373`, `374`. `377` needs `369`, `373`, `374`. `378` needs
   `370`, `371`, `372`, `374`. `379` needs `369`, `373`, `374` and edits `docs/07-frontend/architecture.md`,
   which `374` also edits, so it is dispatched after `374`. `380` needs `371`, `372`, `374`. `381` needs `379`
   and `380`, because it must link the normative text they settle rather than paraphrase it.
7. **Wave 7 — the gate.** `382` verifies its direct dependencies `376`–`381`. The behavioural conditions
   owned by `369`, `372`, `373` and `374` are re-measured here as well, but those tasks are transitive
   prerequisites reached through `377` and `378`, not `verifies` targets: a failing condition returns the
   owning task to rework rather than being re-accepted in `382`'s name. It is dispatched last and judges no
   work of its own.

Two implementors never write one module concurrently: the shared host `ManagedDashboardView.tsx` is written by
`369`, then `373`, then `374`, then `376`; `ManagedChartCard.tsx` is written by `369` and then `372`; `379` is
a markdown task and writes no host file; the backend service is written by `371`, then `372`, then `374`; the
repository module is written by `370`, then `372`.

## 5. Design boundaries by stage

Each boundary below is one sentence, a trade-off, its compatibility impact and one acceptance check — the
four facts the decomposition rules require before splitting a change that moves a seam. The letters A–F here
label these *boundary sections*; they are not the approved stage labels of §2 (A, B-lite, B/D, C1a, C1b, C2),
which name tasks and rulings.

### A. Render isolation (`369`, protected by `377`)

- **Boundary:** *the chart card owns its figure, and the figure is a value whose identity changes only when a
  legitimate chart input changes.*
- **Trade-off:** `memo` plus stable identities costs every future card prop a discipline — a new prop must be
  either stable or genuinely part of the figure — against a deep-equality gate inside the wrapper, which needs
  no discipline but spends a structural comparison per plot per render and contradicts the identity convention
  the wrapper documents.
- **Compatibility:** no wire change, no visual change; the weekly zoom window keeps the identity change it
  relies on, and the dev tooling gains an inert-in-production counter.
- **Acceptance check:** one draft edit on a mounted dashboard produces 0 `Plotly.react` against the measured
  33, and a genuine input change still produces exactly 1.

### B. Server read shape (`370`, `371`, `372`)

- **Boundary:** *an option read costs exactly the statements its own predicate and the declared computation
  boundary require; its bounds come from an index and its coverage states whether it was computed.*
- **Trade-off:** expressing bounds on the stored text key keeps ISO-ordering equivalence as an explicit,
  tested property instead of a silent assumption; paying one extra enum member and one contract regeneration
  buys an omission that cannot be misread as a zero, against leaving a `2.0 s` statement and an `8 258 ms`
  scan on a path whose answer the client discards.
- **Compatibility:** `observed_range`'s typing and `CoverageMetadata`'s shape become contract-visible; both
  generated artefacts are regenerated, never hand-edited, and chart reads keep their exact numbers.
- **Acceptance check:** the bounds statement's plan uses `idx_aggregated_data_dashboard_graph_date` with no
  sequential scan, and an options-only payload's coverage state is distinguishable from an observed zero
  without seeing the other variant.

### C. Option authority and the gate (`373`, `374`)

- **Boundary:** *one control's accepted page is authority for that control only, and an edit invalidates only
  the controls whose declared context it changed.*
- **Trade-off:** per-control records and a backend-declared dependency set cost a contract field and a state
  model change; the alternative — the client deriving which slots feed which control — duplicates SQL
  semantics in TypeScript, and this round already found one case where that reasoning is wrong
  (`entity_ids` looks like a predicate and is not).
- **Compatibility:** the request body does not change; the response gains an additive field; the documented
  promotion rule changes and is rewritten in the same commit; the fail-safe keeps an undeclared control on the
  slow-but-correct path.
- **Acceptance check:** a brand toggle revalidates no control and leaves Apply available, while a category
  toggle revalidates exactly its declared dependents and blocks only while their affected values are unknown.

### D. Cross-template reach (`375`, `376`)

- **Boundary:** *a rule holds for every surface that renders filtered dashboard data, and a surface complies by
  using the shared implementation, never by re-implementing the rule.*
- **Trade-off:** an audit plus a shared-infrastructure remediation costs a review round before any template
  benefit appears; the alternative is to declare the platform-wide rule satisfied because one dashboard was
  measured, which is exactly the claim the ruling forbids.
- **Compatibility:** no contract change; a gap that cannot be closed in shared infrastructure is escalated
  rather than absorbed into a template.
- **Acceptance check:** every blocking audit finding is closed with the shared module named, or explicitly
  accepted by the maintainer.

### E. Protection (`377`, `378`)

- **Boundary:** *each rule fails an automated check when reintroduced, on the shared surface rather than on a
  fixture.*
- **Trade-off:** a template-agnostic suite is slower to write than a Theiss fixture and needs a mocked
  transport; the fixture would pass while the platform regressed, which is the failure the criterion names.
- **Compatibility:** tests only, plus the inert counter from `369`; the backend harness commits a dataset
  recipe and an environment manifest rather than a number in prose.
- **Acceptance check:** a deliberate mutation per rule turns the suite red before it is reverted.

### F. Documentation and the gate (`379`, `380`, `381`, `382`)

- **Boundary:** *each rule has one owning section, and every statement says whether it is approved, shipped,
  a known gap, planned remediation or verified.*
- **Trade-off:** reconciling an existing normative section costs an edit pass and forces the supersession of
  sentences that were accurate a week ago; a second, fresher account would read better and guarantee two
  truths.
- **Compatibility:** documents only, except the changed architecture rule that `374` writes with its own
  commit; the verification report is the only artefact allowed to claim compliance.
- **Acceptance check:** a reader can answer "is this shipped?" from the label alone, and the playbook step
  fails a reintroduced draft-driven render.

## 6. Acceptance criteria

The milestone is accepted against its eight registered conditions, not against this list; the list states what
the batch must be able to prove, and `382` is the lane that proves it.

1. A draft filter edit dispatches no chart data read, reconstructs no chart figure and produces no plot render
   while the applied selection and every legitimate chart input are unchanged; a local control responds
   within 100 ms and no draft-attributable long task exceeds 150 ms (`369`, `377`).
2. Options-only reads perform no chart and no full-relation coverage calculation, bounds come from
   index-supportable predicates, and an uncomputed coverage value is explicitly distinguishable and never
   reported as zero (`370`, `372`, `378`).
3. Dependencies are declared by the backend and consumed without local inference; an edit revalidates only
   the declared controls; evidence is reused while context and generation are unchanged (`371`, `374`).
4. Apply availability follows established validity; an invalid or not-yet-established affected value blocks,
   a pending unaffected request does not (`373`, `374`).
5. Generation fencing, complete-relation validity and applied-only chart reads are preserved; no stale or
   out-of-order response can overwrite newer state or evidence (`373`, `374`, `377`).
6. The rules are normative in the register, the frontend architecture, the managed query contract and the
   template guidance, each separating approved requirement, current behaviour, known gap and planned
   remediation (`379`, `380`, `381`).
7. Automated regression protection fails on a reintroduced draft-driven read, draft-driven render, whole-store
   invalidation or pending-request Apply block, on every template (`377`, `376`).
8. Integrated verification reports before/after evidence per condition and evaluates the 200 ms p95
   options-only target reproducibly (`378`, `382`).

Batch exit conditions beyond the eight: no task ships a forbidden substitute (§2); every task's
`acceptance_evidence` exists as an artefact; the generated contract and its TypeScript projection are clean;
and no documentation statement claims a compliance the gate has not produced.

## 7. Measured baseline

Portable facts are the plan shapes, the statement counts and the call counts. Absolute times are one dev
box's, measured on the dataset named in the last column, and are not a promise about another machine.

| Measurement | Value | Establishes |
| --- | --- | --- |
| Click-handler main-thread block, one checkbox, dev build | 1.1–5.9 s | the freeze is synchronous and attributed to the click |
| `Plotly.react` calls per click | 33 (11 charts × 3) — measured | three plot passes on eleven charts. The audit predicted 22 from a two-commit model and left the third unexplained (§7.2 of the audit); its cause is an open question, not an established second render pass on response arrival |
| DOM mutations inside plot subtrees | 220 764 | the plot work is the dominant render term |
| Long tasks / idle baseline | up to 15.5 s / 0 mutations | an idle dashboard is quiet; the edit is the cost |
| Options requests per click | 1 (`chart_ids: []`), 7 controls asked, 1 changed | the read is shaped by the draft key, not by the edit |
| Option vocabulary scan | 1.54–1.59 s on 269 892 rows | one full scan on the toggle path |
| `observed_range` distinct-date count | 2.0 s | a second scan whose result the client discards |
| `_observed_bounds`, typed vs text key | 8 258 ms vs 2.5 ms, `Buffers 87 669` vs `8`, `Parallel Seq Scan` vs `Index Scan` | the cast, not the data, defeats `idx_aggregated_data_dashboard_graph_date` |
| Full option store, before / after predicate-accurate key | 5 statements / 4 — expected until `371` measures it | the key partitions finer than the predicate |
| Options-only p95 target | 200 ms | the envelope `378` evaluates and `382` re-evaluates |

## 8. Risks and rejected alternatives

| Item | Kind | Disposition |
| --- | --- | --- |
| Debounce alone | rejected alternative | Insufficient: after the last click the gate waits for the whole read, and a dropped trailing state would apply a draft nobody validated. No task introduces one; the fix is a smaller read and a smaller render. |
| Deep-equality gate inside the Plotly wrapper | rejected alternative | Cheaper to write, but spends a structural comparison per plot per render and contradicts the identity convention the wrapper documents. `369` fixes identities instead. |
| Client-side dependency table with no oracle | rejected alternative | Duplicates SQL semantics in TypeScript; this round found a case where the obvious reasoning is wrong. `374` takes the declaration; a client rule would need a parity oracle and is not chosen. |
| Materialised facet vocabulary | deferred | The only lever that makes the SQL sub-100 ms regardless of context count, but it needs a table, a write hook, a rebuild on publication and its own fencing. Per-control scoping makes it unnecessary for the toggle path. |
| Dropping coverage silently | rejected alternative | An omitted block serialises as "zero dates observed", a false statement about the data. `372` pays one enum member instead. |
| Relaxing the gate to make Apply instant | rejected alternative | Enabling the button without writing evidence makes `apply()` refuse with `pending_validity` — a cosmetic or dishonest change. `373` writes the record; `374` narrows the rule. |
| Template-specific workaround for a compliance gap | forbidden | `376` closes gaps in shared infrastructure or escalates to the maintainer with evidence. |
| A contract-visible key change taken as a silent refactor | risk | `371` changes the number of statements the contract describes; `380` corrects the published sentence, and `371` states it in its own out-of-scope. |
| Coalescing or debounce window (research §5.4, §9.4) | rejected | Once one scoped read is one statement a burst is already cheap, and a window that can drop a trailing state would apply a draft nobody validated. No task introduces one; the fix is a smaller read and a smaller render. |
| "No read at all" from the accepted page's candidate list (research §5.5 third tier) | rejected | A candidate list is evidence of eligibility, not established validity, and the model's own rule is that a page is never a validity authority. Evidence must be established; slow-but-correct is the fallback, which is why `373` writes the typed record instead of trusting the page. |
| Two writers in one module | risk | Contained by the wave order in §4; the frontend host and the two backend modules each have a single writer at a time. |
| Green interaction numbers masking a server regression | risk | `382` reports per condition; a render pass cannot stand in for the p95 evaluation and vice versa. |
| Benchmark fixture weaker than the acceptance data | risk | `378` asserts the access path rather than a weak proxy: where a fixture cannot make the planner choose the index, the test records a named skip instead of a softer assertion. |

## 9. Open residuals

Recorded so no lane rediscovers them as defects and no task silently absorbs them.

1. **Read admission serialisation.** One lease per `(actor, session, dashboard)` with no priority and no
   dedupe, so an option read queued behind a market then structure read still waits. The module documents the
   omission deliberately; making the option read cheap shortens the queue as a side effect, and adding
   priority is not proposed by any task here.
2. **Server-side abort behaviour.** The client's last-observer abort releases the client's lease, but whether
   the service observes the disconnect and stops the statement is unverified. A fast burst can therefore leave
   server work running after the client moved on.
3. **Dev-build and StrictMode inflation.** Every render number in this batch was taken on a dev build with
   `React.StrictMode` mounted; update effects are not doubled, but render-phase computation runs twice and the
   profiler adds overhead. Acceptance numbers must come from a production build.
4. **The 0.72 s POST against the summed SQL.** A `1.54–1.59 s` vocabulary statement plus a `2.0 s`
   coverage statement cannot both fit inside the observed `0.72 s` POST. The plausible reconciliation is
   that the options body carries the draft audience, which bounds every scan; the reconciliation is
   unmeasured, so no task's acceptance rests on the *share* attributed to coverage, only on the statement
   being removable.
5. **Retained-search disclosure (audit `R10`, second half).** `373` scopes the re-issue to the control whose
   context changed, which removes the fan-out for unrelated panels, but no task adds an affordance that tells
   the user which panel is refreshing. The remaining disclosure need is recorded here rather than absorbed:
   it is a UI decision, not a correctness one, and it has no owner in this batch.

## 10. Source-item disposition

Every source item the batch does not turn into a task is dispositioned here, so none is silently dropped and
none is reopened by a later reader as an unnoticed gap.

| Source item | Disposition | Owner or reason |
| --- | --- | --- |
| Audit `R7` — `observed_range`'s docstring claims the audience is `None` only for an options-only request | adopted | `372` (`correct_stale_docstring`), in the same commit as the guard it explains |
| Audit `R10`, second half — surface which panels are refreshing | deferred | residual 5; no owner in this batch, and `373` removes the unrelated fan-out the disclosure would have described |
| Audit `R11` — record `contentWidths` during the click | adopted | `369`'s production-build trace records every `acceptContentWidth` write, so the resize-loop hypothesis is settled rather than left open |
| Audit amplifier 3 — `fetchOptions` bypasses the cache policy (`staleTime: 0`) | rejected | no change: the policy does not refetch on remount (`refetchOnMount: false`), and the page re-issue that does happen is what `373` scopes to one control |
| Research §5.4 / §9.4 — request coalescing window | rejected | §8 row: once a scoped read is one statement a burst is cheap, and a window that can drop a trailing state would apply an unvalidated draft |
| Research §5.5, third tier — prove a toggle valid from the accepted page with no read | rejected | §8 row: a candidate list is not established validity; evidence must be established and slow-but-correct is the fallback |

## Split rationale

The batch is split for four reasons, and never to make it look smaller.

**Independent reviewability.** Rendering and authority are two different acceptance surfaces with two different
reviewers. `369` changes what a click costs on the main thread and is reviewable from a plot counter and a
trace; `373` and `374` change what a click costs the server and what it may apply, and are reviewable from a
request log and an Apply trace. Merging them would let a render fix ride on an unmeasured gate change.

**Dependency isolation.** `370`, `371` and `372` are three separable statements about the same read: the bounds
expression, the grouping key and the computation boundary. Each has its own measurable outcome (`8 258 → 2.5 ms`,
`5 → 4` statements, an uncomputed state), and `374` needs all three settled before it can publish a declaration
that is *true*. `371` is kept separate from `374` because `371` is what makes the declaration truthful; folding
it into the contract task would hide a backend correctness fix inside a wire change.

**Risk containment.** `374` is the only task that changes a documented product rule, and it edits a document in
the same commit so the rule cannot diverge from the code. `375`/`376` are split because an audit that also
fixes what it finds cannot be reviewed: the audit's value is an independent verdict, and the remediation's
value is a shared fix with no template branches. `377` is separate from the work it protects because a test
written by the lane that wrote the behaviour tends to assert the behaviour's shape rather than its contract.

**Parallel execution.** `369` and `370` share no file and start together; `377`, `378`, `379` and `380` split
by file set. Where two tasks must edit one module, the order is stated in both files:
`370 → 371 → 372 → 374` on the backend read path, `369 → 372 → 373` and `369/372/373 → 374` on the frontend
host and its card. A later re-plan that reorders them would put two writers in one module, which is why each
task names the shared module in its own text.

Two tasks are deliberately *not* split further. `373` carries both the per-control record and the typed
validity record for the promoted draft, because a per-control authority that cannot produce a record makes
`apply()` refuse and would ship a disabled-looking feature; the two halves have one acceptance and one
revert. `382` carries the whole gate, because splitting verification by condition would let each lane see only
its own evidence, which is the aggregation the milestone forbids.

## Task graph

```mermaid
flowchart LR
    T369["369 · implementor · pending"]
    T370["370 · implementor · pending"]
    T371["371 · implementor · pending"]
    T372["372 · implementor · pending"]
    T373["373 · implementor · pending"]
    T374["374 · implementor · pending"]
    T375["375 · research · pending"]
    T376["376 · implementor · pending"]
    T377["377 · implementor · pending"]
    T378["378 · implementor · pending"]
    T379["379 · docs-specialist · pending"]
    T380["380 · docs-specialist · pending"]
    T381["381 · docs-specialist · pending"]
    T382["382 · verifier · pending"]

    T370 --> T371
    T369 --> T372
    T370 --> T372
    T371 --> T372
    T369 --> T373
    T371 --> T373
    T372 --> T373
    T372 --> T374
    T373 --> T374

    T369 --> T376
    T375 --> T376
    T373 --> T376
    T374 --> T376

    T369 --> T377
    T373 --> T377
    T374 --> T377

    T370 --> T378
    T371 --> T378
    T372 --> T378
    T374 --> T378

    T369 --> T379
    T373 --> T379
    T374 --> T379

    T372 --> T380
    T371 --> T380
    T374 --> T380

    T379 --> T381
    T380 --> T381

    T376 --> T382
    T377 --> T382
    T378 --> T382
    T379 --> T382
    T380 --> T382
    T381 --> T382

    RUL["DIA-1…DIA-4 · decision register · registered"] -.-> T369
    RUL -.-> T373
    RUL -.-> T374
    RUL -.-> T375
    BASE["measured baseline · audit 17 + research note · recorded"] -.-> T369
    BASE -.-> T370

    classDef task fill:#cfe8ff,stroke:#2f6f9f,stroke-width:1px,color:#000000
    classDef gate fill:#ffffff,stroke:#2f6f9f,stroke-width:1px,stroke-dasharray:4 3,color:#000000
    class T369,T370,T371,T372,T373,T374,T375,T376,T377,T378,T379,T380,T381,T382 task
    class RUL,BASE gate
```

Solid = `depends_on` (a task, including the research task `375`): **34** edges in total. Dashed = a
prerequisite that is not a task: the registered rulings the specification rests on, and the measured baseline
whose numbers the acceptance re-states. The two dash-drawn boxes are inputs, never gates that can be dispatched.
`382` verifies its direct dependencies `376`–`381` only; the behavioural conditions of `369`, `372`, `373` and
`374` are re-measured by that gate and a failing condition returns the owning task to rework, but those tasks
are transitive prerequisites through `377` and `378` and are therefore not `verifies` targets and need no edge.

## Replan after the 486 audit

[Audit findings](../tasks/validation/486-implementation-validation.md) at `373f4d335437d429f5bd3f55bbe7aeb992d55d79` record an immediate chart read on the Demo non-entity filter path (R7) and p95 506.8 ms against the approved 200 ms options-only target (R8). DIA-1–5 and AW-1–AW-8 remain intact.

Task 502 corrects the non-entity template workflow inside batch 486. Task 504 is an independent DeepSeek correction that isolates the observed vocabulary cost after 378. It has a bounded options-only evidence oracle and preserves the option contract. This slice can run independently of 486 and therefore sits outside that batch. Gate 382 waits for 504 and for 502 through integrated acceptance of batch 486. Batch gate 494 does not depend on 382.

Objective documentation obligation: 502 updates the frontend interaction standard and prior V1 known-gap premise. Task 504 preserves the documented contract and target, and records the measured result or named residual in its evidence. Gate 382 reports any outstanding production trace, real-template or latency criterion without inferring acceptance.
