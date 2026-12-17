# 91 — Theiss row reduction and additive APPEND

The current APPEND policy follows TRR-R13 and TRR-R15. Tasks 451 and 452 use the [PO audit instructions](../research/po-append-and-managed-read-audits.md).

## Header

| Field | Value |
| --- | --- |
| Plan | 91 (next free number; `.ai/plans/` holds 85, the two `86-*` plans, 87, 88, 89 and 90) |
| Worktree / revision | `C:\py_dev\mkobi\.worktrees\witty-engine`, authored 2026-12-09; revised after the set review recorded in `.ai/tmp/theiss-row-reduction/plan-validation.md` |
| Milestone | `TRR-01` — track `trr`, registered on the maintainer's authorisation on 2026-12-10, after the batch was delivered; every task in the batch carries `roadmap_milestone: TRR-01`. The row is in `.ai/roadmap.yaml`, the track document is [r-04 Theiss row reduction](../../docs/roadmap/r-04-theiss-row-reduction.md), and §8 records what the registration replaced. It must not be folded into task 309 or 308. |
| Inputs (read, not restated) | `.ai/tmp/theiss-row-reduction/direction.md` (validated findings TRR-1…TRR-17), `.ai/tmp/theiss-row-reduction/append-additive-merge.md` (dependency matrix, merge rules, overlap grain, API/UI/RFC 9457 contract, document list), `.ai/tmp/theiss-row-reduction/plan-validation.md` (the review this revision answers) |
| Owner rulings | Eight rulings issued 2026-12-09; restated as constraints in §2 with their provenance, never reopened |
| Dispatched in this batch | `319`–`337` (nineteen tasks); `323`, `335` and `337` are authored blocked on their environment inputs, and `336` inherits them |
| Authoring contract | [development-process.md › Plan authoring](../../docs/00-overview/development-process.md#plan-authoring) |

This plan carries no task status, no per-row state and no milestone state. Task state lives in the task files; milestone state lives only in `.ai/roadmap.yaml`, which this plan does not touch.

---

## 1. Order and dependencies

### 1.1 Dependency edges, and why each one exists

**Contract and design roots**

| Edge | Reason |
| --- | --- |
| `319 → 322`, `319 → 324`, `319 → 327` | The specification and the decision register must state the ruled contract before code, fixtures or a merge depend on it. `319` is documentation only and lands first. |
| `320 → 325` | The shared-graph identity, its fingerprint exclusion and the replacement invariant must exist before a package declares a shared graph; otherwise the apply is refused by the very guard being replaced. |

**The dimension drop and what realises it**

| Edge | Reason |
| --- | --- |
| `322 → 323` | The development reset and re-import realise the amended definition; there is nothing to reset until the definition ships. |
| `322 → 324` | The design-v2 fixture, its constants and the grain inventory are regenerated from the amended package. |
| `324 → 325` | Shared files: the collapse touches `fixtures/theiss_design_v2/charts.json`, `test_resource_contracts.py` and `test_package_provisioning_api.py`, all owned by `324`. Task 324 also fixes the fixture baseline the collapse then rebases on. |
| `322 → 325` | Shared file: both edit `src/mkobi/dashboard_packages/theiss/charts.json`. The drop lands first and the collapse adds only its identity declaration. |
| `322 → 328` | Detection classifies against the post-drop key sets. |

**The collapse, its dedupe and its apply**

| Edge | Reason |
| --- | --- |
| `325 → 326` | Duplicate incoming keys only become reachable once a graph id is shared; the dedupe cannot be proved against a shape the tree does not have. |
| `325 → 335` | The apply needs the declared identity; task 325 authors the definition, the fixture diff and the pre-flight statements that task 335 executes. |
| `326 → 335` | The apply must follow the dedupe deployment: a shared graph id published before the dedupe can stage duplicate `(graph_id, dims)` records, which PostgreSQL refuses. This edge is what makes the release gate dispatchable instead of circular. |
| `335 → 323` | The Reset presupposes an applied amended definition: it is the apply that turns reads and uploads into the refusals task 323 records. Both act on the same development dashboard, so they are ordered rather than concurrent. |
| `323 → 336` | The post-reset verification reads the state only the reset and re-import produce: `COMPATIBLE`, the re-imported rows and the chart parity. |
| `335 → 336` | The verification also checks the release order — dedupe deployed before the apply, apply before the reset — so it needs the apply's own record. |

**The merge, the gate and the proofs**

| Edge | Reason |
| --- | --- |
| `328 → 327` | Shared file: both edit `src/mkobi/workers/ingestion_batch_worker.py`. Detection owns the `publish_prepared` call site and lands first; the merge edits `store_prepared`. |
| `326 → 327` | A merge statement must never see the same `(graph_id, dims)` twice; the per-graph reduction lands first. |
| `327 → 329` | The gate may not be narrowed to Level 2 before publication adds: under replace-by-key a Level 2 top-up that matches the base key would overwrite a published partial total. |
| `328 → 329` | The report's levels, counts and digest are the detection's output. |
| `329 → 330` | The three-level gate and digest contract must exist before idempotency is proved against it; `test_batch_publication.py` is shared. |
| `330 → 331` | Shared files: `test_batch_publication.py` and `test_batch_recovery.py`. Idempotency is proved before freshness. |
| `331 → 332` | Shared file: `test_batch_publication.py`. The freshness fence lands before the reset/overwrite proof. |
| `330 → 333`, `331 → 333`, `332 → 333` | The consumer review dispositions the changes those three tasks deliver, and shares `test_storage_manager.py` with `327`/`332` and `test_data_service.py`/`test_data_worker.py` with `327`. |
| `329 → 334` | The documents describe the contract as task 329 shipped it and verify the artefacts it generated. |
| `333 → 334` | The documents state the final consumer disposition, which task 333 is the only place to establish. |
| `323 → 334` | `docs/03-processing/processing-api.md` is edited by `323` (the reset procedure) and by `334` (the load contract). Task 323 edits no test module, so it does not serialize against `328`–`332`. |

**The independent APPEND gate**

| Edge | Reason |
| --- | --- |
| `327 → 337`, `328 → 337`, `329 → 337`, `330 → 337`, `331 → 337`, `332 → 337` | The owner requires one independent end-to-end gate over the delivered APPEND path: it can only run when every part of that path exists, and it changes no file so it cannot be folded into any of them without losing its independence. |

### 1.2 Dispatch order (dependency-safe; the tail is deliberately serial)

| Wave | Tasks | Note |
| --- | --- | --- |
| 1 | `319`, `320`, `321` | Three roots with disjoint files: the specification/register, the graph-identity design and code, the generic-state design. `321` is deliberately not a gate for `327`. |
| 2 | `322` | The dimension drop. It owns the definition's grain and gates the data, fixture and detection work. |
| 3 | `324`, `328` | Fixture and fingerprint lockstep; behaviour-neutral overlap detection. (`323` is also ready here but is blocked on its inputs.) |
| 4 | `325` | The collapse declaration, fixture diff, preview proof and authored pre-flight statements, on top of `324`'s fixture baseline. It does not apply the definition. |
| 5 | `326` | The per-graph dedupe, proved against the shared-graph shape `325` creates. |
| 6 | `335` | The apply and the assertion of the expected invalidation, after the dedupe deploys. No chart is read. |
| — | `323`, `336` | `323` resets and re-imports once its blockers clear; `336` verifies the reduced graph set, the parity and the release order after it. Neither gates anything else. |
| 7 | `327` | The additive merge, behind the conservative gate `328` keeps. |
| 8 | `329` | The typed report, the digest and the narrowed gate. |
| 9 | `330` | The idempotency proof. |
| 10 | `331` | Freshness and atomicity under the lock. |
| 11 | `332` | Reset and OVERWRITE replacement. |
| 12 | `333` | The consumer review, once every delivered consumer exists. |
| 13 | `334` | The documents and the verification of the generated contracts. |
| 14 | `337` | The independent end-to-end APPEND gate, authored blocked on a disposable dashboard. It edits no file and depends only on the delivered path, so it may run alongside `334`; it is scheduled last because it gates the batch's exit criteria. |
| — | `323`, `336` | `323` is dispatchable as soon as `335` has applied the definition **and** its `blockers` are discharged; `336` follows `323` immediately. They form a two-step tail on the same dashboard and gate only `334` through `323`'s shared operator document. |

Waves 9–12 are a chain, not planned parallelism: one module
(`tests/dashboard_packages/test_batch_publication.py`) owns the publication assertions that
four tasks extend. Splitting it into four new modules was rejected — the new modules would
have to rebuild that module's fixtures, which is churn without independent acceptance. `335`
and `327` are independent and may run concurrently: they share no file.

### 1.3 Release gates, and the edges that make them dispatchable

1. **Code before package apply.** The dimension drop and the collapse are separate releases.
   The deployed code must tolerate the old distinct graph ids until the collapse apply runs
   — that tolerance is `320`'s acceptance, and the apply is `335`.
2. **`326` before the collapse is applied.** The dedupe that tolerates shared graph ids must
   be deployed *before* the definition that creates them is applied; otherwise a publication
   into the shared graph can stage duplicate `(graph_id, dims)` records and PostgreSQL
   refuses the statement. This is carried by the edge `326 → 335`, not by prose, and no
   Theiss publication runs in the window between the two.
3. **`327` before `329` narrows the gate.** Until publication adds, every overlapping batch
   keeps today's confirmation. Narrowing the gate to Level 3 is a separate release step in
   `329`, never a same-commit consequence of the merge.

The development order is therefore: deploy `320`/`322`/`326`, apply the composed definition in
`335` (which leaves the dashboard `REUPLOAD_REQUIRED`), Reset and re-import in `323`, verify in
`336`, then ship `327` and finally `329`. Rollback is a re-import with the prior definition
plus a pre-change dump or image, never an `alembic downgrade`.

---

## 2. Fixed decisions and their provenance

These are owner rulings of 2026-12-09. They were issued after the design intake was signed,
so the intake's own "Still open" list is stale on exactly two points and must not be re-read
as open:

- **Scope of additive APPEND** — the intake lists "managed-only now or product-wide" as open
  (its §7 item 1). Ruling: **managed-only now**, with additive APPEND documented as the
  universal target semantics and the generic mergeable state owned by task `321`.
- **Concurrency mechanism** — the intake lists "A keep the existing lock or B optimistic
  CAS" as open (its §7 item 5 and §3.2). Ruling: **A**, keep the existing short-lived
  transaction-scoped per-dashboard advisory lock, no optimistic CAS, no new lock, no new
  product-level upload restriction.

The rulings themselves:

1. `source_channel` leaves the stored aggregate grain; `channel` stays as the display derivation and G10 keeps it.
2. The four BAR base graphs collapse onto one stored graph; G11 stays separate; 5→1 is out of scope.
3. Development dashboards are disposable: reset and re-import, no legacy migration and no backfill.
4. Time-grain coarsening and a coarse serving layer are out of scope; this is a standalone initiative.
5. APPEND adds (new key inserts, existing key merges additively); RESET + LOAD replaces. Partial batches are valid, there is no channel-completeness rule, and overlap is reported in three levels with confirmation only at Level 3.
6. Non-additive and derived metrics are combined from their underlying components, never by summing finished values.
7. The shipped merge is scoped to the managed write contract; additive APPEND is the universal target semantics documented in the contract; the generic metric state is designed separately by `321`.
8. The existing short-lived per-dashboard transaction-scoped advisory lock stays; it is never held during upload, preparation or the waiting-for-confirmation window; no optimistic compare-and-set and no new product-level upload restriction.

Rulings 7 and 8 are recorded in the decision register by task `319`, and `331` is
dispatchable on ruling 8 rather than on an open question.

Bound (not tasks): the program/creative half of the premise is already closed (TRR-1); G10's
redundancy is subsumed by the drop (TRR-10); the 308 date index stays (TRR-14);
`max_aggregate_rows` keeps its 250,000 default and each re-import records the widened value it
used (TRR-15).

No-go and advisory (not tasks): 5→1 (TRR-9, out by owner), time-grain coarsening (TRR-11), the
coarse serving layer (TRR-12), the GIN index (TRR-13 — advisory, measurement after the
reduction; it needs an owner decision before it becomes work), and the research corrections
(TRR-17 — the planner must not encode the superseded claims).

---

## 3. Constraints for every task in the batch

- **Production behaviour is authoritative.** A test that pins replaced behaviour is re-derived in the same commit with its intent preserved; never deleted or relaxed to make a run green.
- **Semantic anchors only.** Tasks name modules, classes, functions, routes, protocols, configuration keys, storage keys and existing test functions. No task may name a line.
- **Runtime identity is not contract.** The stored-graph declaration task `320` adds is excluded from both `definition_fingerprints` documents, exactly as runtime ids already are. No task may let it enter the data contract: doing so would invalidate every managed dashboard's retained data.
- **The historical value oracle is not a gate.** `tests/dashboard_packages/theiss_v2_value_oracle.py` refuses current payloads; `322` builds the parity harness that replaces it as evidence.
- **Dimension-count labels are descriptive only.** The intake's "6-dimension base / 7-dimension segment" counts describe the pre-drop grain. After the drop the base grain declares five dimensions and a segment graph six. `328` therefore keys on the identity of the declared dimension set and the graph family, never on a literal count.
- **The key match is a risk signal, not proof.** No task may claim that a matching aggregate key proves duplication; corrections that change a dimension are Level 2 and must be routed to RESET + LOAD by the contract.
- **A gate never narrows before the semantics it assumes exist.** Until `327` ships, an overlapping batch always confirms; until `326` ships, no shared-graph definition is applied.
- **Float sums are order-sensitive.** Every value comparison states its tolerance (the existing convention is 1e-6) and its relative/absolute reading; counts are exact and never tolerated.
- **No unregistered marker, no new endpoint, no hand-edited generated artefact.** `.ai/context/openapi.json` and the TypeScript module are regenerated only by the task that changes the wire shape (`329`) and verified by `334`.
- **Preserve unrelated work.** No task reformats, renames or tidies outside its listed files.
- **A measured claim is recorded with its fixture.** Row counts, relation sizes, wall-clock, buffer counts and lock durations name the archive set and the environment they came from; an extrapolation is labelled as one.

---

## 4. Evidence the batch must produce

The task files own their criteria and evidence; this section names the batch-level artefacts a
reviewer will look for.

| Phase | Artefact |
| --- | --- |
| Contract and design | The amended specification and register rows; the graph-identity ADR with its fingerprint-exclusion proof; the generic mergeable-state ADR |
| Drop | The parity harness output with a recorded red run, and byte-identical fingerprints for unchanged definitions |
| Collapse | The collapse pre-flight returning zero; the fixture and identity assertions; the preview diff against a post-drop baseline (graph REMOVEs only, no DASHBOARD change, unchanged fingerprints, `definition_revision` +1); the apply's expected `REUPLOAD_REQUIRED`; graph rows 11 → 8 and the chart parity after the reset |
| Detection | Level 1/2/3 classification with the retained confirmation, `EXPLAIN (ANALYZE, BUFFERS)` and wall-clock against the pre-registered bound |
| Merge and gate | Per-component merge tests; sequential-append versus full-load comparison; three-level status captures; the stale-digest refusal |
| Proofs | Idempotency, freshness/two-worker, reset/overwrite interleavings |
| Review and documents | The consumer disposition table with the policy contract test; the phrase search; `config-check --offline`/`--contracts`, `api-inventory -Check`, `npm --prefix frontend run check` |
| Independent APPEND gate | The Level 1 / Level 2 / Level 3 / cancel / stale-digest status captures and digests, the stored-value deltas, the appended-versus-full-load comparison over all 11 charts, and the redelivery, moved-revision and reset captures |

---

## 5. Exit criteria for the batch

1. The retained-grain specification, the decision register, the operator, storage, schema, enum, index, data-flow, frontend and reference documents all state APPEND = add and RESET + LOAD = replace, with the three overlap levels and no channel-completeness rule.
2. The shipped Theiss definition stores no `source_channel` and publishes one base graph for G01–G04 after its apply; no **additional** re-upload is required for the collapse — the source-channel drop's one reset and re-import is task 323 — and every chart returns the same values as before at the documented tolerance once task 336 verifies it.
3. Managed APPEND merges additively with per-component proof; legacy and generic APPEND still replace and a test pins the asymmetry.
4. Overlap detection is set-based at the segment-graph grain, its plan is recorded, and its wall-clock meets the pre-registered bound or the batch reports that it does not.
5. Level 3 stops in `AWAITING_CONFIRMATION`, requires the digest, and re-confirms when the revision moved; a stale digest returns the refreshed report as problem+json; Level 2 auto-proceed exists only after the merge.
6. Idempotency, atomicity, freshness and reset/overwrite are proved by tests, not asserted in prose.
7. `test-all`, `check`, `migration-check`, `config-check --offline`, `api-inventory -Check` and the frontend build are clean at the pinned revision.
8. The APPEND path is verified end to end by task 337: every level loads, duplication never permanently blocks, `Append anyway` completes an additive load, and the appended totals equal a single full load.

---

## 6. Split rationale

**Why nineteen tasks.** Each task has one acceptance a reviewer can accept or reject on its own evidence, and each split is justified by one of the four permitted reasons:

- **Risk containment** separates the definition change (`322`) from the development data realisation (`323`), the merge (`327`) from the gate that narrows it (`329`) and from its idempotency, freshness and reset proofs (`330`–`332`), and the generic state design (`321`) from the managed merge it does not gate. A rollback of any one of these strands nothing else.
- **Independent reviewability** separates the specification amendment (`319`) and the two design records (`320`, `321`) from every code change: a reader who rejects the invariant can reject `320` without rejecting the collapse that depends on it.
- **Dependency isolation** separates detection (`328`) from the merge (`327`): detection is behaviour-neutral and ships first, so the classification can be reviewed without the merge and the merge can ship behind the gate detection retained. It also separates the collapse into three cards that cannot be merged without losing an approval: the **declaration** (`325`, no apply), the **dedupe** (`326`, a publisher change), and the **apply** (`335`, a live mutation that must follow the dedupe). Because the applied definition also carries the `source_channel` drop, the apply necessarily invalidates the dashboard, so the post-apply **verification** of the reduced graph set and the chart parity is its own card (`336`) after the reset (`323`). Bundling them would put a declaration review, a publisher review, a live mutation and a value parity into one decision, and the "dedupe before apply" gate would go back to being circular.
- **Shared-file serialization** explains the `322 → 324 → 325`, `328 → 327 → 329 → 330 → 331 → 332 → 333` and `323 → 334` chains: those tasks edit the same package definition, the same worker module, the same test modules or the same operator document, so they are ordered rather than merged or dispatched in parallel. Each shared file is named in every task that touches it.

**What was deliberately not split.** The five additive-merge guarantees (merge, idempotency, freshness, reset, equivalence) are separately testable but not separately shippable, so they are four tasks that depend on the merge and one comparison that lives inside it. The three-level contract is one task (`329`) because the API model, the digest compare-and-set, the gate and the UI are one acceptance: a status field nobody renders is not deliverable.

**Two rejected alternatives, recorded.**

1. *One serialized contract field for the graph identity.* Simplest to declare, but it changes the complete-definition fingerprint of every package, which would report a spurious change and bump `definition_revision` for every managed dashboard. Rejected in favour of the exclusion proven in `320`.
2. *Splitting `test_batch_publication.py` into per-task modules to regain parallelism in waves 8–11.* Rejected: the new modules would duplicate that module's fixtures, and a duplicated publication fixture is a worse risk than a serial tail.

**Duplicate test against the existing queue.** `309` verifies the shipped 308 date index and states that no grain field changes; `322` changes the grain and builds a value oracle that `309` explicitly records as absent. They are not duplicates: different objective, disjoint symbols, different change. `301`, `302`, `306`, `310`–`316` and `303` touch presentation, coverage accounting and read scope; none names a package definition grain, an APPEND merge, a graph identity or an overlap report. `216` verifies read and filter changes. No open task names `manager.py`'s conflict action, `publish_prepared`'s overlap step, `_graph_projection`'s identity key or the package `base_grain`. Nothing is reopened; nothing is refused; no dependent is withdrawn.

**Not created, by ruling.** 5→1 (TRR-9) is out; coarsening (TRR-11) and the serving layer (TRR-12) are no-gos; the GIN index (TRR-13) stays advisory until an owner decision. The binds TRR-1, TRR-10, TRR-14 and TRR-15 are encoded as constraints in the tasks that would otherwise violate them.

**No separate verification tasks were created for the implementing cards.** Every high-risk task carries its own failing-before or measured evidence inside its acceptance, so a read-only verification card would restate the implementation rather than add a check. The two exceptions are the ones the work itself requires: `336` verifies the collapse after the reset (its evidence only exists once the data is re-imported) and `337` is the owner-required independent gate over the whole APPEND path. `337` is separate for a stated reason — a self-check inside `327`–`332` cannot be independent of the code it would be checking, and the owner asked for one gate that walks Level 1, Level 2, Level 3, cancel, equivalence, idempotency, freshness and reset as a user does.

---

## 7. Task graph

```mermaid
flowchart LR
    R["Owner rulings 2026-12-09<br/>direction.md §2 provenance"]:::gate
    F["Measured fixture, live DEV stack, archives,<br/>widened max_aggregate_rows, pre-change dump"]:::gate

    T319["319 · DeepSeek · pending"]:::task
    T320["320 · DeepSeek · pending"]:::task
    T321["321 · DeepSeek · pending"]:::task
    T322["322 · DeepSeek · pending"]:::task
    T323["323 · DeepSeek · blocked"]:::task
    T324["324 · DeepSeek · pending"]:::task
    T325["325 · DeepSeek · pending"]:::task
    T326["326 · DeepSeek · pending"]:::task
    T327["327 · DeepSeek · pending"]:::task
    T328["328 · DeepSeek · pending"]:::task
    T329["329 · DeepSeek · pending"]:::task
    T330["330 · DeepSeek · pending"]:::task
    T331["331 · DeepSeek · pending"]:::task
    T332["332 · DeepSeek · pending"]:::task
    T333["333 · DeepSeek · pending"]:::task
    T334["334 · DeepSeek · pending"]:::task
    T335["335 · DeepSeek · blocked"]:::task
    T336["336 · DeepSeek · pending"]:::task
    T337["337 · DeepSeek · blocked"]:::task

    R -.-> T319
    R -.-> T327
    R -.-> T331
    F -.-> T323
    F -.-> T328

    T319 --> T322
    T319 --> T324
    T319 --> T327
    T320 --> T325
    T322 --> T323
    T322 --> T324
    T322 --> T325
    T322 --> T328
    T324 --> T325
    T325 --> T326
    T326 --> T327
    T328 --> T327
    T325 --> T335
    T326 --> T335
    T335 --> T323
    T323 --> T336
    T335 --> T336
    T327 --> T329
    T328 --> T329
    T329 --> T330
    T330 --> T331
    T331 --> T332
    T330 --> T333
    T331 --> T333
    T332 --> T333
    T323 --> T334
    T329 --> T334
    T333 --> T334
    T327 --> T337
    T328 --> T337
    T329 --> T337
    T330 --> T337
    T331 --> T337
    T332 --> T337

    classDef task fill:#cfe8ff,stroke:#2f6f9f,stroke-width:1px,color:#000000
    classDef gate fill:#ffffff,stroke:#2f6f9f,stroke-width:1px,stroke-dasharray:4 3,color:#000000
```

Legend: light-blue bubbles are tasks labelled `id · owner · status`; white dashed boxes are
prerequisites that are not tasks; solid arrows are `depends_on`; dashed arrows are non-task
prerequisites. The `F` gate is dashed into `323` (its named blockers) and `328` (the measured
fixture its plan gate needs); `R` is dashed into the tasks whose acceptance asserts a ruling.

---

## 8. What is still missing before dispatch

1. **The milestone decision — taken 2026-12-10.** The batch was authored under the outside-milestone convention. On the maintainer's authorisation it is now registered as `TRR-01` (track `trr`, `docs/roadmap/r-04-theiss-row-reduction.md`, a heading whose slug is `trr-01`), and all nineteen task files carry `roadmap_milestone: TRR-01`. The `accepts_when` list is the exit criteria of §5. Registration does not accept the work: acceptance needs the consolidated validation report in `.ai/tasks/validation/`, the archive row and the purge, and remains the maintainer's gate.
2. **An executor assignment.** Every task is written for `DeepSeek V4.1 Flash` with Codex verification, matching the current queue. Three file sets are single-writer by construction — `charts.json` (`322` → `324` → `325`), `ingestion_batch_worker.py` (`328` → `327` → `329`) and `test_batch_publication.py` (`327` → `329` → `330` → `331` → `332`) — so a second implementor must respect those edges rather than the wave number. `335` and `336` edit no file; `335` is concurrent-safe with `327`.
3. **`335`'s two inputs**, machine-visible as `blockers`: a running development stack with a dashboard imported under the **current pre-drop definition** — `source_channel` still stored, pre-change fingerprints on its binding — holding rows in all four base graphs, plus the pre-change dump or image the rollback rule names. A post-drop target would not move a fingerprint and could not produce the expected `REUPLOAD_REQUIRED`. **`323`'s four inputs** are blocked the same way (the stack, the `data_old` archives, a widened `MANAGED_BATCH__MAX_AGGREGATE_ROWS`, and the snapshot). `323` gates only `334`; `336` inherits both and gates nothing.
4. **The measured fixture for `322`, `325` and `328`.** The parity arm, the collapse pre-flight's target dashboard and the overlap plan gate all name the archive set and environment they measured on. `328` is bounded by this but not blocked: `322` produces the fixture it measures on. `325` only authors the pre-flight statements and proves the diff against the design-v2 baseline, so it needs no live target; `335` executes the statements and `336` re-runs the parity afterwards.
5. **A disposable dashboard for `337`**, now machine-visible as its `blockers` entry: the APPEND gate uploads real batches at all three levels, so it needs the running stack and one dashboard it may freely modify, and it resets that dashboard for the replacement arm. It edits no file and blocks nothing.
6. **No research gate is outstanding.** The design is validated, and the two decisions the intake left open were ruled on 2026-12-09 (§2). `321` and TRR-13 are follow-ups and advisories, not blockers.
