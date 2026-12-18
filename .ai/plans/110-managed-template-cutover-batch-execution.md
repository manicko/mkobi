# 110 - Managed template cutover batch execution (selected non-Codex set)

This session plan serves the selected non-Codex batch - the batch-`486` entry chain `487`, `488`, `489`, `490`, `491`, `492`, `493`, the three independent read-only audits `365`, `451` and `452`, and the held record `252`. It fixes the serialized dispatch order, the dependency edges, the choices already fixed by the signed audits and owners, the limits the work must respect and the criteria that end the session. Lifecycle, retention, closure and task-schema rules stay with [Development Process - Plan authoring](../../docs/00-overview/development-process.md#plan-authoring), `#execution-batches`, `#closure` and `#gates`; this document carries no task state and no milestone state.

- **Milestones served (every one registered in [`.ai/roadmap.yaml`](../roadmap.yaml)):** `MD-01` (`486`, `487`, `488`, `489`, `490`, `491`, `492`, `493`), `TRR-01` (`451`, `452`) and `TRR-02` (`365`). Each join is the record's own `roadmap_milestone`; no milestone row is quoted or changed here. `M03` is named only as the blocked-owner milestone of `252` (`owner: maintainer`), which is not dispatched.
- **Objectives served:** `OBJ-027` (`486`, `487`, `488`, `489`, `490`, `491`, `492`, `493`), `OBJ-006` (`451`, `452`), `OBJ-007` and `OBJ-011` (`365`). `OBJ-005` is named only as the blocked-owner objective of `252`. No objective disposition is authored.
- **Owner plan for batch `486`:** [109-managed-dashboard-template-cutover.md](109-managed-dashboard-template-cutover.md) is the approved delivery plan for `486`-`494` - its goal, delivery table, acceptance criteria `C1`-`C4`, evidence and independent-audit requests are linked, not copied. This session plan adds only the cross-batch dispatch order, the fixed per-task constraints drawn from the signed audits, the held work and the session exit criteria; it does not edit plan 109.
- **Owner inputs for the independent audits:** [`.ai/research/po-append-and-managed-read-audits.md`](../research/po-append-and-managed-read-audits.md), [ADR-009](../../docs/90-adr/adr-009-dashboard-template-package.md), decision register [`TRR-R10`-`TRR-R15`](../../docs/00-overview/decision-register.md#ingestion-and-publication) and the development-process sections above.
- **Source and evidence base:** signed audits observed at `c6e8a64b87b318da44f37f9047d150625e93123a` on 2026-12-18 - [audit-batch-486.md](../tmp/audit-batch-486.md), per-task `audit-487.md` through `audit-494.md`, [audit-batch-independent.md](../tmp/audit-batch-independent.md), and `audit-252.md`, `audit-365.md`, `audit-451.md`, `audit-452.md` under `.ai/tmp/`.
- **Date and revision:** 2026-12-18 at `c6e8a64b87b318da44f37f9047d150625e93123a` (branch `worktree/mkobi-tidy-squid-5ef10521`).
- **Write scope of this plan:** this file only. `.ai/tasks/`, `.ai/roadmap.yaml`, `.ai/objectives.yaml`, `.ai/research/`, `.ai/plans/109-*.md`, `src/`, `tests/`, `frontend/`, `docs/` and git state are outside this planning write; scratch notes, if any, stay under `.ai/tmp/`.

## 1. Order and dependencies

### 1.1 Serialized dispatch order

One Implementor lane runs at a time in the order below. No task is dispatched concurrently: the batch chain is dependency-ordered, and the three independent audits are read-only observations of the baseline source before the cutover mutations. A table row carries order and reason only - no status column and no per-row state.

| Order | Task | What the work is | Why this position |
| --- | --- | --- | --- |
| 1 | **`487`** | Batch `486` entry research: pin cutover seams, direct writes, deployment sequence and disposable seed identity in `.ai/research/487-template-cutover-preflight.md`. | First dependency edge in batch `486` (`487` is the only sibling ready when the parent starts) and the design input for `488`, `491` and `492`. Its report is the only write, so the baseline source stays intact for the audits that follow. |
| 2 | **`365`** | Independent read-only audit `.ai/research/365-managed-read-architecture-audit.md`: Managed read vs Single Pass and delivered `PERF-01`, architecture and throughput verdicts. | Independent, no dependency edge; placed while the tree is still the baseline `c6e8a64b` source, and first among the audits so its PO capacity disposition (for `OBJ-011` and blocked `362`) surfaces earliest. |
| 3 | **`451`** | Independent read-only audit `.ai/research/451-append-overlap-stages.md`: initial/confirmed overlap stages, confirmation fences and historical profile accounting. | Independent, no dependency edge; audits the shipped Theiss segment/key overlap path that `490` replaces, so it must observe the pre-cutover code. It precedes `452` because it traces the end-to-end worker/confirmation path whose storage probe and merge `452` examines. |
| 4 | **`452`** | Independent read-only audit `.ai/research/452-append-probe-and-merge-audit.md`: probe, validation, transformation and merge batching for APPEND and the Fresh control. | Independent, no dependency edge; also observes the pre-cutover storage/merge path. Placed before `488` so both APPEND audits read baseline code rather than a mixture of pre- and post-`490` behavior. |
| 5 | **`488`** | Typed template package contract, trusted registry admission, release identity and shared resource inclusion. | First implementation edge after `487`; establishes the contract and hook seam that `489`, `490` and later members consume. |
| 6 | **`489`** | Deterministic scaffold CLI and the distinct registered Managed demo package/fixture. | Follows `488`; supplies the demo fixture that `491` uses to replace the disposable seed. |
| 7 | **`490`** | Theiss date-only APPEND policy through the existing overlap/report/confirmation path. | Follows `488`; sibling of `489` with no edge between them (serialized as `489` then `490` by the graph's depth/id ordering). Must land before `491` because the date-mode classification is part of the cutover behavior. |
| 8 | **`491`** | Immutable PostgreSQL release projection, required template FK, release-backed first write, fail-closed disposable cutover. | Follows `487` (identity rule), `489` (demo fixture) and `490` (date-mode ingestion); holds the schema, migration and first-write transaction correctness. |
| 9 | **`492`** | Admin required-template selection, Generic dashboard route/UI/fallback retirement and regenerated contracts. | Follows `487` and `491`; needs the release-bound service and database before routes and public contracts are retired. |
| 10 | **`493`** | One mandatory Template Compliance entry point wired into existing PR CI. | Follows `492`; the cutover surface must be stable before compliance tests become a required existing CI lane. |

`494` is the batch's Codex verification member and is **excluded by the user's non-Codex filter**; it appears in the dependency chain only as the dependent of `493` and is not dispatched this session.

### 1.2 Dependency edges

Edges are taken from the task records (`depends_on`) and verified in the audit reports at `c6e8a64b`:

- **Batch `486` members (siblings, `batch_parent: '486'`):** `487 -> 488`, `487 -> 491`, `487 -> 492`, `488 -> 489`, `488 -> 490`, `489 -> 491`, `490 -> 491`, `491 -> 492`, `492 -> 493`, `493 -> 494`. Parent `486` has `depends_on: []`.
- **Independent audits:** `365`, `451`, `452` each have `depends_on: []`, no `batch_parent` and no edge to batch `486`. Their order in §1.1 is schedule order only, not a dependency edge.
- **No external prerequisite of any batch member:** every member prerequisite is a sibling in batch `486`. No edge connects the selected set to `252`, `210` or any Codex-excluded record.
- **Held record:** `252` has `depends_on: ['208', '210']` and `blocked_by: ['210']`; `208` is terminal; `210` is a blocked Codex-executor record. `252` is not dispatched.

```mermaid
flowchart LR
    T487["487 - cutover preflight - DeepSeek"]
    T488["488 - contract / registry / wheel - DeepSeek"]
    T489["489 - scaffold / Managed demo - DeepSeek"]
    T490["490 - Theiss date-only APPEND - DeepSeek"]
    T491["491 - release projection / enforcement - DeepSeek"]
    T492["492 - Admin / Generic retirement - DeepSeek"]
    T493["493 - required CI compliance - DeepSeek"]
    T494["494 - integrated acceptance - Codex - excluded"]
    T365["365 - read architecture audit - DeepSeek"]
    T451["451 - overlap stages audit - DeepSeek"]
    T452["452 - probe and merge audit - DeepSeek"]
    T252["252 - release qualification - blocked - maintainer owner"]
    T210["210 - hosted CI checks - Codex - blocked"]

    T487 --> T488
    T487 --> T491
    T487 --> T492
    T488 --> T489
    T488 --> T490
    T489 --> T491
    T490 --> T491
    T491 --> T492
    T492 --> T493
    T493 --> T494
    T210 --> T252

    T487 -. serial order .-> T365
    T365 -. serial order .-> T451
    T451 -. serial order .-> T452
    T452 -. serial order .-> T488

    classDef task fill:#cfe8ff,stroke:#2f6f9f,stroke-width:1px,color:#000000
    classDef excluded fill:#ffffff,stroke:#999999,stroke-width:1px,stroke-dasharray:4 3,color:#000000
    classDef held fill:#ffffff,stroke:#2f6f9f,stroke-width:1px,color:#000000

    class T487,T488,T489,T490,T491,T492,T493,T365,T451,T452 task
    class T494 excluded
    class T252,T210 held
```

Legend: solid arrow = task dependency (`depends_on`); dashed arrow = serial schedule order of §1.1 only, not a dependency; filled = dispatchable selected task; outlined = excluded or held record. No node carries a status, readiness or state label.

### 1.3 Held and excluded work (no dispatch)

| Task | Owner / reason recorded | What removes the hold |
| --- | --- | --- |
| **`252`** | Blocked record, `blocked_by: ['210']`; `210` is Codex-executed and blocked; milestone `M03` is blocked; recorded blocker `release_registry_and_rollback` owned by `Repository maintainer`. | Maintainer supplies `hosted_ci_inputs` and `release_registry_and_rollback`, then `210` is executed by Codex. Exact missing inputs are in §6. |
| **`210`, `316`, `362`, `382`, `414`, `435`, `494`** | Excluded by the user's non-Codex executor filter (`executor: Codex`). | A later session whose filter includes Codex-executed tasks. None is edited or dispatched here. |

## 2. Fixed decisions

Conditions on the work, settled by the signed audits, the task records, plan 109 and the register; none is reopened by this batch.

| ID | Decision | Where it binds |
| --- | --- | --- |
| **F1** | **One Implementor lane, strictly serialized.** All twelve selected records plus the lifecycle-only parent entry run one at a time in the §1.1 order; no two writers share the tree. | §1.1, §4 `E1` |
| **F2** | **Batch `486` enters `in-progress` at execution start and stays open.** An Implementor writes the lifecycle-only `486.status` change from `pending` to `in-progress` when execution starts (no closure block; Tech Lead and Auditor write no task status). Parent `486` is not closed this session: member `494` is Codex-excluded and its durable validation report `.ai/tasks/validation/494-managed-template-cutover.md` is absent; closure is refused by `BATCH-MEMBER-OPEN`, `BATCH-SELF-ACCEPTANCE` (acceptor may not be the batch executor `tech-lead`), `BATCH-VALIDATION-ARTEFACT-MISSING` and `BATCH-MEMBER-UNDISPOSED`. | §1.1, §4 `E4`, §6 |
| **F3** | **Direct Managed-only cutover, no compatibility path.** ADR-009 and `TRR-R14` govern: a trusted registered template release is mandatory from the first persisted dashboard write; an empty database or the single approved disposable seed (even if already Managed) may cut over; any other retained dashboard or pending Generic job fails closed before mutation; no backfill or Generic compatibility route. Full-key checking/storage and aggregate-state redesign remain outside this batch. | `491`, `492`, §3 |
| **F4** | **The three independent audits are read-only and do not gate delivery.** `365`, `451` and `452` have no dependency edge to batch `486`; they observe the baseline source before the cutover mutations (placed after `487`, whose only write is its report, and before `488`). Findings requiring implementation return to the Product Owner; no audit edits production code, tests, docs or runs a load campaign. | §1.1, §3, §4 `E2` |
| **F5** | **Scope is exactly the selected non-Codex set, with only authorised lifecycle mutations.** `486` parent entry plus `487`-`493`, `365`, `451`, `452` are dispatched; `252` is reported held; Codex records `210`, `316`, `362`, `382`, `414`, `435`, `494` remain untouched. No new task is authored and no task's requirements are changed, except for the authorised lifecycle mutations (parent `486` status entry and evidence-backed closures) and attributed amendments required by the closure or research-gate rules; Codex-excluded records are never amended. | §1.3, §2 `F2`, §3, §6 |
| **F6** | **Installed-wheel evidence is conditional on operator inputs.** With `MKOBI_RELEASE_WHEELHOUSE` and `MKOBI_RELEASE_ARTIFACT_ID` unset and default `pytest` deselecting the `release` marker, the real isolated wheel result demanded by `488`, `489` and `493` cannot be produced. It is recorded as blocker `B2` with owner and missing input, never reported as passed; the runnable non-wheel evidence in each record is still delivered. | `488`, `489`, `493`, §4, §6 |
| **F7** | **Disposable identity is supplied by `487`, not assumed.** Only the name `test_media_dash` exists today; no immutable ID or provenance record is present. `491` implements fail-closed matching only if `487` pins an authoritative identity method; otherwise `487` records an operator check/unresolved finding and `491` refuses deletion by inference. | `487`, `491`, §6 `B3` |
| **F8** | **No milestone or objective state is authored.** The batch writes no `achieved`, `accepted`, `rejected`, `deferred` or `superseded` state on any objective or milestone; state remains what the registry and lifecycle owners hold. | §4 `E7` |
| **F9** | **Evidence is truthful at a pinned revision.** No run is reported as passed unless executed at the stated revision; environment gaps are named, not worked around in production or tests; read-only audits do not start Docker, PostgreSQL, the application or a timed load campaign. | §3, §4, §5.2 |

## 3. Per-task fixed constraints

The constraints below bind the implementor or auditor of each record in addition to the record's own acceptance criteria and plan 109's `C1`-`C4`. They introduce no new requirement beyond the signed audits and cited records.

### `487` - cutover preflight (research, `.ai/research/487-template-cutover-preflight.md`)

- Read-only report; no source, schema, route or test change. Inventory every reachable dashboard creation path and direct write (`ensure_test_media_dash` / `pg_insert(Dashboard)`, `DashboardPackageService.apply` temporary `config={"graph_types": [GraphType.BAR]}` then update, `DashboardService.create_dashboard`, `DashboardRepository.create`, HTTP `create_dashboard_endpoint`), the Generic route/helper dependencies (`dashboards_crud`, `dashboards_graphs`, `dashboards_filters`, `dashboards_access`, `dashboards`, `layouts`, `graphs`, `filters`, `processing_configs`, `processing_logs`, `upload`; Admin `CreateDashboardDialog` blank default; `UnmanagedDashboardView` fallback), and migration/exported-schema dependencies (`alembic/versions/` head, `.ai/context/openapi.json`, `.ai/context/api-inventory.json`, generated TS contracts).
- Pin the exact disposable seed identity. The audit found only the name string `test_media_dash` and seeded rows, with no immutable ID or provenance marker: the report must name a fail-closed method that admits an empty database or identifies only the approved disposable seed regardless of previous mode, and must record an operator check/unresolved finding when ownership cannot be proven. Never delete by inference.
- Name the single deployment sequence that applies the migration with its compatible callers. Record `GO`, `GO WITH CHANGES` or `NO GO` with one disposition per material finding.
- Closure must record `research_verdict` and `residual_items` covering source findings `TRR-R14`; `tests_to_run: []`. `residual_items` dispositions must be values of the closed-set `disposition` vocabulary defined in [Development Process - Closure](../../docs/00-overview/development-process.md#closure), not any other non-empty string.
- If the research verdict is `go-with-changes`, the closing record carries an attributed `amendments` entry (`actor`, `date`, `rationale`, `field`), and every open dependent (`488`, `491`, `492`) must carry an attributed amendment for the named field(s) before or at that closure; otherwise the closure helper refuses the close with `GO-WITH-CHANGES-UNAMMENDED` and `_unamended_dependents`. Plan the amendments into the `487` closure step rather than discovering them at the queue move.

### `488` - typed template contract, registry admission and release identity

- Make the existing loader the complete admission gate: explicit registered keys only, complete declared resources, typed supported capabilities and resolvable reviewed hooks, attributable errors on malformed/missing/conflicting or Theiss-coupled shared declarations. Replace the remaining Theiss-shaped validators (`PackageProcessingDefinition.validate_fields`, `PackageMetricsDefinition.validate_measures`, chart/definition references) with template-declared validation.
- Keep exact release identity distinct from the existing definition and data-contract fingerprints (`DashboardPackageBinding.definition_fingerprints` / `canonical_fingerprint`); a `stored_graph` mapping edit must affect the release digest. Preserve the existing definition-change and reset fences.
- Replace the Theiss imports in shared `src/mkobi/data/processing/package_batch.py` (`mkobi.dashboard_packages.theiss.numeric_input`, `...preprocessing.metrics_definition`) with a common hook boundary; bind catalog eligibility to a validated release; add one shared resource inclusion rule for every registered package (only Theiss JSON is declared in `pyproject.toml` today).
- Add architecture dependency-direction tests proving package imports do not reach route/ORM/repository/queue/worker entry points. Update [ADR-009](../../docs/90-adr/adr-009-dashboard-template-package.md) with the manifest, approved hooks, compatibility fingerprint and immutable release identity.
- Evidence: negative admission cases, fingerprint expectations, and the real isolated wheel result with full release digest. The wheel evidence is subject to `B2` (§5, §6); if the wheelhouse/artifact inputs are unavailable it is recorded as blocked, not passed. Commands: `.\Makefile.ps1 test-select tests/dashboard_packages/test_resource_contracts.py`, `.\Makefile.ps1 lint`.

### `489` - deterministic scaffold and distinct Managed demo

- Extend the existing package CLI (`src/mkobi/dashboard_packages/__main__.py`) with a deterministic scaffold: validate the package key, refuse overwrite, emit the required resources, a synthetic sample and a short authoring checklist, leave registration explicit, and work for an absent destination from a clean checkout.
- Author one distinct registered Managed demo package with its own fields, measures and identity, two simple charts and deterministic synthetic values; it loads from the real wheel, publishes and queries its expected values through core callable flows, and its selection obeys the declared development/test scope. It must not replace the disposable seed (`491` owns the seed replacement) and must not depend on Theiss fields.
- Update [ADR-009](../../docs/90-adr/adr-009-dashboard-template-package.md) to link the scaffold and state explicit registration/validation. Evidence: two scaffold runs produce matching file contents; overwrite refuses; installed demo fixture publishes and queries through the shared path (wheel reliance subject to `B2`). Commands: `.\Makefile.ps1 test-select tests/dashboard_packages/test_resource_contracts.py tests/dashboard_packages/test_agent_parity_scenarios.py`.

### `490` - Theiss date-only APPEND warnings

- Declare Theiss's date-only APPEND policy through the trusted template policy (not a per-row hard-coded exception) and route `detect_append_overlap` / the existing report, confirmation, cancel and digest path through it. Bounds first, then exact represented dates inside the intersection; disjoint ranges exit before exact-date evaluation; intersecting bounds with no represented date in common proceed normally; a common represented date yields a distinct typed possible-duplication warning. In date mode no full-key, segment or hash probe runs (`segment_key_overlap`/`represented_dates_for_graph` key work is not invoked beyond date evidence).
- Warning copy tells the user that some dates already exist and appending may duplicate data; **Cancel upload** stops publication, and **Append anyway** requires confirmation bound to the current overlap evidence and publication revision. Preserve the existing advisory lock, lease, revision/digest fences (`overlap_report_digest`, `await_confirmation`, `confirm_load`) and atomic publication; cover programmatic entry point, stale confirmation and cancel.
- **Corrected upload UI seam (`B5`):** edit `frontend/src/features/upload/ui` and `frontend/src/features/upload/model` (controller, state, warning tests). The task file's `files` target `frontend/src/features/dashboards/ui` is inaccurate for managed upload warnings and is not edited for this warning. Update `docs/07-frontend/upload-ui.md`.
- Test names must match the selection `.\Makefile.ps1 test-select -k 'append and (overlap or confirm)'`; run `.\Makefile.ps1 fe-test`. Full-key checking and its persistence remain out of scope.

### `491` - release projection, required template FK and fail-closed cutover

- Add the immutable PostgreSQL release projection (`dashboard_template_releases`) and the required FK `dashboards.template_release_id` as a projection of the validated repository registry, through a versioned Alembic migration covering fresh, empty-current and upgrade paths. Direct SQL rejects missing, null and unknown release references; removing a referenced release or mutating immutable release metadata through ordinary application writes fails.
- `DashboardPackageService.apply` inserts the trusted release on first write (removing the temporary unbound config then update pattern) and rolls back dashboard, access and owned resources together on failure. Preserve authorized metadata/access edits and existing Managed reset behavior; remove the unbound apply/update path.
- Implement the fail-closed disposable cutover preflight using `487`'s identity rule: proceed only for an empty database or the exact approved disposable seed (even if already Managed); fail before any mutation when any other retained dashboard or pending Generic job exists; no backfill or compatibility route. Replace the seed through the new demo fixture via package apply and managed publication; align `tests/test_dev_seeders.py` with the replacement seed path.
- The pre-existing Generic HTTP route (`dashboards_crud.create_dashboard_endpoint`) stays importable until `492`, and executes the service's typed refusal without mutating state, with focused proof. Update [ADR-009](../../docs/90-adr/adr-009-dashboard-template-package.md) with deployment ordering, registration authority and direct-cutover preflight.
- Evidence on scoped PostgreSQL: `.\Makefile.ps1 test-select tests/dashboard_packages/test_package_provisioning_api.py`, `.\Makefile.ps1 migration-check`.

### `492` - Admin template selection and Generic path retirement

- Admin (`CreateDashboardDialog`, `dashboardCreation.ts`, `DashboardManagement`) requires a trusted template selection with unavailable/empty/error/retry/success states; missing, unknown, retired and unauthorized template create requests refuse without mutation. Remove the Blank default and Generic creation mode.
- Remove Generic-only routes, edit forms, `UnmanagedDashboardView` fallback and writable clients while preserving shared access, list/delete/metadata operations and managed view, query, filter, chart PNG/PDF paths.
- Regenerate `.ai/context/api-inventory.json`, `.ai/context/openapi.json` and `frontend/src/shared/api/generated/api.ts`/`constraints.ts` only through the documented generation/check lanes (`api-inventory`, `config-check --contracts`, OpenAPI export and frontend `generate`/`check`); never hand-edit generated artifacts; prove drift-free.
- Update `docs/11-guides/create-dashboard.md` and [ADR-009](../../docs/90-adr/adr-009-dashboard-template-package.md). Commands: `.\Makefile.ps1 test-select tests/dashboard_packages/test_package_provisioning_api.py`, `.\Makefile.ps1 fe-test`, `.\Makefile.ps1 check`, plus the contract drift checks.

### `493` - required Template Compliance entry point in existing PR CI

- Define one mandatory Template Compliance entry point and command/target name once (repeatable local invocation in `Makefile.ps1`), and wire the same command into the existing `.github/workflows/ci.yml` PR workflow preserving existing job names and `permissions: contents: read`. No remote publish or GitHub branch-rule edit.
- Structural coverage of every publishable registry release; negative controls for missing/malformed installed resources, unsupported hooks/capabilities, forbidden package dependencies on route/ORM/queue/worker entry points and unbound provisioning; bounded shared behavior matrix covering managed publication/query, scaffold, required-template enforcement and date mode, reusing focused fixtures without long corpus replays.
- Evidence: local positive and deliberate-negative command exit codes, actual wheel result (subject to `B2`) and workflow syntax evidence. Record the required invocation in [ADR-009](../../docs/90-adr/adr-009-dashboard-template-package.md) (the task's own `documentation_impact`) and keep authoring guidance aligned. Commands: `.\Makefile.ps1 test-select tests/dashboard_packages`, `.\Makefile.ps1 check`.

### `365` - Managed read architecture audit (`.ai/research/365-managed-read-architecture-audit.md`)

- Read-only audit; deliverable `.ai/research/365-managed-read-architecture-audit.md`. Trace the current Managed read against Single Pass and the delivered `PERF-01` work; map transformations, reduction executions, coverage and missing-dimension queries across applicable chart families and `output_limit` paths; attribute each separate census to an exactness need or a demonstrated duplicate.
- Reproducible bounded local unit witnesses with stubs/spies for statement shape, count, sequence and result, including one refusal case. Preserve existing timeout, limits, chart completeness and null/zero semantics; **no Docker, PostgreSQL, application or load campaign**, and the 30 s ceiling is not a benchmark target.
- Do not inherit the historical report `.ai/research/365-managed-read-path-capacity.md` claims (current `_census_coverage` and `scope_census_with_missing` have no caller; refusal branches omit `metric_coverage` per current tests) and do not revive the superseded plan 96.
- Separate architecture and throughput verdicts; recommend a cheap structural regression guard only if sound on a shared host, otherwise request PO disposition of the still-unmet 10x/30 s capacity programme (historical 70.36 s best / 90.76 s median, `503` in 3/3 at the budget; 10x unverified; `362` remains the capacity verification task). Closure records `research_verdict` and `residual_items` covering source findings `PERF-01`, `OI-3`, `F-11`, `V-3`, `V-4`, `V-9`; every `residual_items` entry uses a closed-set `disposition` value from [Development Process - Closure](../../docs/00-overview/development-process.md#closure).

### `451` - APPEND overlap stages audit (`.ai/research/451-append-overlap-stages.md`)

- Read-only audit; deliverable `.ai/research/451-append-overlap-stages.md`. Trace the first and confirmed overlap attempts through worker, service and repository query shapes; map the bounds/disjoint fast exit and the second-phase identity/storage probe; compare the shipped code with `TRR-R13` (Theiss exact shared represented dates; full-key future) and `TRR-R15`, including intersecting bounds with no represented date in common; distinguish the two computational phases from the report's result classifications (`none`/`date_overlap`/`key_overlap`).
- Explain why the confirmed attempt repeats each phase (`confirm_load` opens a new generation; `publish_prepared` re-evaluates overlap before checking stored revision/digest) and how the digest, published revision, advisory lock and lease fence confirmation and publication; preserve Cancel upload / Append anyway semantics and existing budgets.
- Account historically for the `390` profile (roughly 192 s per pass, ~385 s combined, 956 s wall) separately from any current observation; name unmeasured stages. Present keep/reuse/rework options and a go/go-with-changes/no-go verdict; closure records `research_verdict` and `residual_items` for `TRR-R15`, `TRR-R13`, with each `residual_items` entry using a closed-set `disposition` value from [Development Process - Closure](../../docs/00-overview/development-process.md#closure).
- No implementation, no Docker/PostgreSQL/app, no timing campaign. Host libmagic gap (`ingestion_batch_worker`/`ingestion_batch_service` import failure on Windows) is handled with a transient `sys.modules` `magic` stub or lower-level modules in the bounded witness; never start Docker for this audit.

### `452` - APPEND probe and merge audit (`.ai/research/452-append-probe-and-merge-audit.md`)

- Read-only audit; deliverable `.ai/research/452-append-probe-and-merge-audit.md`. Trace probe, validation, transformation and merge for APPEND and the Fresh control (`graphs_empty_at_start` skip path); distinguish per-part, per-graph and per-row operations, batch sizes, SQL round trips, copies, repeated scans and skip conditions across `package_batch.py`, `ingestion_batch_worker.py` and `StorageManager` additive merge.
- Small local isolated test/script with stubs or spies distinguishing per-part/per-graph/per-row work and proving outcome stability for existing and new keys, including additive value/count validation; no Docker, PostgreSQL or app; host libmagic gap handled as for `451`.
- Cite the historical 449 probe delta of approximately 247 s and the overlapping 36.2%, 68.0% and 0.95% shares as overlapping, not additive; do not infer current query plans, latency or causal shares from call counts. Compare keeping the existing path with the simplest viable batching using existing SQL/Polars seams; return a verdict and one disposition per material finding. Closure records `research_verdict` and `residual_items` for `TRR-R15`, `P5`, with each `residual_items` entry using a closed-set `disposition` value from [Development Process - Closure](../../docs/00-overview/development-process.md#closure).

## 4. Environment and evidence constraints

1. **Installed-wheel evidence (`B2`).** `MKOBI_RELEASE_WHEELHOUSE` and `MKOBI_RELEASE_ARTIFACT_ID` are unset and default `pytest` deselects the `release` marker; no real isolated wheel can be built or loaded without the operator supplying those inputs or an approved equivalent isolated build/install invocation. `488`, `489` and `493` still deliver their runnable source/test/CI evidence, but any wheel-dependent acceptance line is reported as blocked with `B2` and never claimed as passed.
2. **Disposable seed identity (`B3`).** Only the name `test_media_dash` is recorded; `487` pins the method or records an operator check/unresolved finding; `491` fails closed and never deletes by inference.
3. **Upload UI seam correction (`B5`).** `490`'s actual warning/control seam is `frontend/src/features/upload/ui` and `frontend/src/features/upload/model`, not the task's `frontend/src/features/dashboards/ui` entry; the correction is recorded here and no requirement is weakened.
4. **Host libmagic gap.** `mkobi.workers.ingestion_batch_worker`, `mkobi.services.ingestion_batch_service` and `mkobi.services.file_processing` fail to import on Windows without libmagic. The read-only audits `451` and `452` use a transient `sys.modules` `magic` stub or lower-level modules in their bounded witnesses; no Docker is started for any audit.
5. **Do not use Docker-backed targets for read-only audits.** `test-select`, `test`, `test-all`, `test-fresh`, `migration-check` and `check` drive the Compose test stack and are out of scope for `365`, `451`, `452`; `tests/conftest.py` creates per-run PostgreSQL databases, so audit witnesses stay standalone with stubs/spies and no DB fixtures.
6. **Planning check baseline.** `python .ai/tools/roadmap.py check` is host read-only and currently reports `exit 0`, `0 fail, 49 warn`. The 49 warnings are pre-existing and are not repaired as part of this batch.
7. **Check integrity.** Each task runs its own declared `tests_to_run` and the checks named in its record; generated contracts are never hand-edited; `migration-check` needs the worktree test stack, which is available, while audits must not use it.

## 5. Documentation obligations

Every selected record carries its own `documentation_impact` declaration (none is missing in the selected set); the table records each obligation so a closure cannot omit it. If a record's declaration were found absent at closure, the obligation would be carried by this plan rather than dropped.

### 5.1 Per-task obligations (from each record's own declaration)

| Task | Documentation obligation | Declared in record |
| --- | --- | --- |
| `486` | [ADR-009](../../docs/90-adr/adr-009-dashboard-template-package.md): package authoring, registry admission and release obligations; `docs/11-guides/create-dashboard.md`: required template selection and new demo data path; `docs/07-frontend/upload-ui.md`: date-mode APPEND decisions and copy. | Yes; objective-level obligations of `OBJ-027` are discharged by the member records and this plan's closure. |
| `487` | Create `.ai/research/487-template-cutover-preflight.md` with the preflight and residual dispositions. | Yes. |
| `488` | Update [ADR-009](../../docs/90-adr/adr-009-dashboard-template-package.md): manifest, approved hooks, compatibility fingerprint and immutable release identity. | Yes. |
| `489` | Update [ADR-009](../../docs/90-adr/adr-009-dashboard-template-package.md): link the development scaffold and explicit registration/validation. | Yes. |
| `490` | Update `docs/07-frontend/upload-ui.md`: exact-date possible-duplication warnings and both actions. | Yes. |
| `491` | Update [ADR-009](../../docs/90-adr/adr-009-dashboard-template-package.md): deployment sequencing, release registration authority and direct-cutover preflight. | Yes. |
| `492` | Replace blank/generic dashboard instructions in `docs/11-guides/create-dashboard.md`; align API/frontend enforcement table in [ADR-009](../../docs/90-adr/adr-009-dashboard-template-package.md). | Yes. |
| `493` | Record the mandatory local and PR Template Compliance invocation in [ADR-009](../../docs/90-adr/adr-009-dashboard-template-package.md). | Yes. |
| `365` | Create `.ai/research/365-managed-read-architecture-audit.md` with architecture and capacity verdicts and the PO decision request. | Yes. |
| `451` | Create `.ai/research/451-append-overlap-stages.md` with the evidence-based audit. | Yes. |
| `452` | Create `.ai/research/452-append-probe-and-merge-audit.md` with architecture, call evidence and historical `P5` reference. | Yes. |
| `252` | [docs/10-deployment/dependency-maintenance.md](../../docs/10-deployment/dependency-maintenance.md) and `.github/workflows/release-qualification.yml` remain held with the record; not discharged here. | Declared in record; held. |

### 5.2 Missing declarations

None in the selected set. Every dispatchable record names an affected path and action; the plan lists them in §5.1 so a closure write cannot silently omit a documentation update. No separate attributed amendment is owed for a missing `documentation_impact` this session.

## 6. Handoff, blockers and excluded work

| Item | Owner | Missing input / condition | What it blocks or removes the hold |
| --- | --- | --- | --- |
| Parent `486` closure | Independent Validator (not the batch executor `tech-lead`); Codex for `494`; session user/Tech Lead for dispatch | Member `494` execution (Codex-excluded this session), durable report `.ai/tasks/validation/494-managed-template-cutover.md`, and independent Validator acceptance of `C1`-`C4` evidence. | Parent `486` stays open at session end (`BATCH-MEMBER-OPEN`, `BATCH-VALIDATION-ARTEFACT-MISSING`, `BATCH-SELF-ACCEPTANCE`, `BATCH-MEMBER-UNDISPOSED` until `494` and the report exist). |
| `252` held | Repository maintainer (inputs); Codex (executor of `210`) | Prerequisite `210` accepted and its blockers cleared: `hosted_ci_inputs` - target branch and `ubuntu-24.04` runner confirmation, reviewed PR workflow published, passing and deliberate-failing hosted pilot receipts with tested SHA/runner/tool versions, observed check names, separate branch-rule evidence, read-only `GH_READ_TOKEN` or sanitized local receipt; `release_registry_and_rollback` - registry namespace with enforced immutable tags, approved publish/pull identity, isolated previously qualified digest set or first-pilot rollback baseline. | `252` stays blocked and `M03` stays blocked (`owner: maintainer`); no implementation, local digest substitute or Docker workaround in this batch. |
| `B2` installed-wheel evidence | Operator / Tech Lead / Implementor | `MKOBI_RELEASE_WHEELHOUSE` and `MKOBI_RELEASE_ARTIFACT_ID` or an approved equivalent isolated wheel build/install invocation; default `pytest` deselects the `release` marker. | Real isolated wheel evidence for `488`, `489`, `493` (and the demo-from-wheel reliance in `491`/`494`) is reported blocked, never passed. |
| `B3` disposable seed identity | `487` researcher, then `491` implementor | Authoritative identity record for the approved disposable seed beyond the name `test_media_dash`; if unprovable, an operator check/unresolved finding. | `491`'s fail-closed cutover may only match by the proven identity; never delete by inference. |
| `B5` upload seam correction | Tech Lead / `490` implementor | Corrected seam is `frontend/src/features/upload/ui` and `frontend/src/features/upload/model`; task `files` mention of `frontend/src/features/dashboards/ui` is inaccurate. | `490` edits the real upload UI/model and `docs/07-frontend/upload-ui.md`; no requirement weakened. |
| Host libmagic gap | Environment (host); `451`/`452` auditors | `libmagic` unavailable on Windows without Docker; audits use a transient `sys.modules` `magic` stub or lower-level modules. | Bounded audit witnesses run without Docker/PostgreSQL/app; not a production change request. |
| `362` capacity verification (not selected) | Codex / Product Owner | `depends_on: 365` and Product Owner decision on the capacity verification method after audit `365`. | `362` stays blocked; `365`'s report supplies the PO disposition request; no capacity work is started here. |
| Codex-excluded records `210`, `316`, `362`, `382`, `414`, `435`, `494` | Session user / Tech Lead for later dispatch | Non-Codex user filter excludes them this session. | No dispatch, edit or status change by this batch. |

## 7. Exit criteria for the session

The session ends when all of the following hold at one pinned revision, and no earlier.

- **E1 - batch `486` implementation chain delivered or reported blocked.** `487` delivers `.ai/research/487-template-cutover-preflight.md` with its GO/GO WITH CHANGES/NO GO verdict; `488` through `493` each carry a delivery commit naming the task and the evidence its own acceptance criteria and plan 109 `C1`-`C4` require. A wheel-dependent acceptance item blocked by `B2` is reported with owner and missing input, never as passed; the remaining source/test/CI evidence is delivered.
- **E2 - the three independent audits close on evidence.** `365`, `451` and `452` each produce their `.ai/research/` deliverable and a closure recording `research_verdict` and `residual_items` (with closed-set dispositions) covering their named source findings (`PERF-01`, `OI-3`, `F-11`, `V-3`, `V-4`, `V-9` for `365`; `TRR-R15`, `TRR-R13` for `451`; `TRR-R15`, `P5` for `452`). They remain read-only at a pinned revision with bounded witnesses, no Docker/PostgreSQL/app/load campaign.
- **E3 - closures follow the closure contract.** Every closed record carries an evidence-backed closure block written by the actor the closure rule names; where a queue move changes the generated roadmap, the move, the render and the `LIVE_REGION_SHA256` re-pin land in the same commit; `python .ai/tools/roadmap.py check` reports `0 fail` at the closing revision, with the pre-existing 49 warnings unchanged.
- **E4 - parent `486` stays open by rule.** The Implementor has written only the lifecycle-only `pending -> in-progress` status start on `486` at execution start; `486` is not closed because member `494` is Codex-excluded, its validation report is absent and independent Validator acceptance is not available this session.
- **E5 - held and excluded records are reported, not implemented.** `252` remains held with owner `Repository maintainer`, prerequisite `210` (Codex) and the exact missing inputs in §6; `M03` is not changed; Codex-excluded records `210`, `316`, `362`, `382`, `414`, `435`, `494` are untouched.
- **E6 - documentation obligations are discharged or carried.** Each §5.1 obligation is landed at its declared target or, where held/blocked, remains recorded with its owner; no obligation becomes an untracked future task.
- **E7 - no milestone or objective state is authored.** No objective is marked achieved, rejected, deferred or superseded and no milestone state is written by this batch; `OBJ-027`, `OBJ-006`, `OBJ-007`, `OBJ-011` and `OBJ-005` remain what their owners hold.
- **E8 - environment honesty.** No run is reported as passed unless executed at the stated revision; `B2`, `B3` and `B5` are recorded; host libmagic limits are stated; pre-existing roadmap warnings are not claimed as fixed.

## 8. Order and split rationale

- **One batch, one dependency chain, no new tasks.** Batch `486` is a single integrated product transition whose members are already split into independently executable, reviewable units: `487` preflight research; `488` contract/registry/release identity; `489` scaffold/demo; `490` Theiss date-mode; `491` schema/enforcement; `492` routes/Admin/contracts; `493` CI compliance. Each has its own oracle and reviewer; no member is merged or split further. The selected set needs no `plan-tasks` PLAN or EXTEND: plan 109 covers the batch and no gap was found in the selected records.
- **Why `487` is first.** It is the only ready sibling when the parent starts and the design input for `488`, `491` and `492`; it also pins the `B3` identity rule before any schema work. Its only write is a report, so the baseline source remains available to the audits that follow.
- **Why the audits sit between `487` and `488`.** `365`, `451` and `452` are read-only independent audits whose observations are of the shipped baseline `c6e8a64b` source; `490` replaces the Theiss key-based overlap path and `491`/`492` change the backend/route surface. Running them before `488` keeps them on one unmodified revision, while serialization keeps one writer at a time. They carry no dependency edge and do not gate the batch; their reports feed a later Product Owner change proposal.
- **Why `365` precedes `451`, then `452`.** `365`'s capacity disposition informs `OBJ-011` and unblocks the decision request behind `362`, so it is surfaced first; `451` traces the end-to-end worker/confirmation fences within which `452`'s probe-and-merge stage sits, so `451` before `452`.
- **Why `489` before `490`, and why both before `491`.** `489` and `490` are independent siblings after `488`; the graph's depth/id ordering places `489` first. `491` needs both: the demo fixture from `489` for seed replacement, and the date-mode overlap behavior from `490` for the integrated cutover.
- **Why `491 -> 492 -> 493` last.** `492` removes Generic routes only after `491` supplies the release-bound service and typed refusal; `493` wires common compliance into CI only once the cutover surface is stable, and its lane is the last step before the excluded Codex verification `494`.
- **Why `252` is held and `494` excluded.** Both are outside the dispatchable set by explicit rule: `252` on missing maintainer inputs and blocked `210`/`M03`; `494` on the user's non-Codex filter. Neither blocks the selected work; the parent `486` stays open as a consequence of `494`.
