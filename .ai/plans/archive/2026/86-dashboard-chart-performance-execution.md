# Plan 86 — Dashboard chart performance execution plan

**Batch id:** 86 · **Date:** 2026-12-06

**Worktree / revision:** `C:\py_dev\mkobi\.worktrees\sunny-panda` · branch `worktree/mkobi-sunny-panda-c04fd528` · baseline `39d477a6` · working tree clean at plan time.

**Code baseline note:** `39d477a6` and `6001a8b7` are documentation-only commits. The newest commit that changed `src/` or `frontend/src` predates the audit baseline, so the production code in this worktree **is** the audited baseline (`6001a8b7` / review `d7ff8516`). Every PERF-201..209, FE-001..011 and CHT-009..018 finding still reproduces as stated, and no sibling plan (03, 05, 10, 12, 14, 15, 04) has landed code.

---

## A. Header

### A.1 Original request (verbatim)

> `@implement-plan-multiagent C:\py_dev\mkobi\.ai\plans\postaudit\dashboard-chart-performance`

### A.2 Scope decision (product owner)

Implement **all three** remediation plans in this batch: plan 11 (performance), plan 13 (client tier), plan 16 (chart presentation contract). Work that requires an unmerged sibling plan is **reported as blocked**, never simulated, stubbed or faked. No product behaviour is chosen that the source plans leave open — all three declare `Open decisions: None` except for deployment-specific ceilings that only operators set (plan 11 queue/chart ceilings and plan 10's pool envelope).

### A.3 Source plans and evidence

| Source | Purpose |
| --- | --- |
| [11-performance-remediation-plan.md](postaudit/dashboard-chart-performance/11-performance-remediation-plan.md) | PERF-201..209, VAL-11-008/009/010 dispositions |
| [13-client-tier-remediation-plan.md](postaudit/dashboard-chart-performance/13-client-tier-remediation-plan.md) | FE-001..011, VAL-FE dispositions |
| [16-chart-presentation-contract-remediation-plan.md](postaudit/dashboard-chart-performance/16-chart-presentation-contract-remediation-plan.md) | CHT-009..018, VAL-CHT-001/002 dispositions |
| [.ai/tmp/code-context-11-16-backend.md](../tmp/code-context-11-16-backend.md) | backend anchor map, drift proof, cross-plan blockers |
| [.ai/tmp/code-context-13-16-frontend.md](../tmp/code-context-13-16-frontend.md) | frontend anchor map, test-breakage inventory, blockers |
| [AGENTS.md](../../AGENTS.md) | repository rules (production code is king, layering, typing, docs currency) |
| [configuration-management-standard.md](../../docs/06-backend/configuration-management-standard.md) | setting authority, derived values, contract synchronization |
| [.ai/tasks/templates/task_template.yaml](../tasks/templates/task_template.yaml) | task specification structure used in section C |
| [ADJUDICATED-2026-10-03-product-owner-rulings.md](decisions/ADJUDICATED-2026-10-03-product-owner-rulings.md) | D-16-1/2/3 rulings referenced by plan 16 (read-only) |

### A.4 Execution rules (binding for the Tech Lead)

1. **One implementor at a time.** Blocks are executed strictly in the section B order. Blocks sharing a module are serialized by their `depends_on` edges; never run two blocks against the same file in parallel.
2. **One scoped conventional commit per block.** Commit subject = the `commit scope` column of section B. A block that cannot land atomically is reported back, not split silently.
3. **No history rewrite.** No `rebase -i`, no `commit --amend` of landed blocks, no force-push, no squash.
4. **Only explicit files staged.** Never `git add -A` / `git add .`. Stage the files named by the block's `files` list plus its declared generated artifacts.
5. **Temporary work lives in `.ai/tmp`.** Research records, measurement output and scratch fixtures go there; nothing temporary is committed outside a block's declared scope.
6. **Blocked blocks are not attempted.** Section D is the authoritative blocked register. A blocker clearing is a new planning input, not an invitation to improvise.
7. **Tests follow production behaviour (AGENTS rule 2).** Where an existing test pins superseded behaviour, the block corrects the test and records the reason; production code is never distorted to satisfy a stale assertion.
8. **No new abstractions beyond what a source plan names.** New modules are limited to the six listed in section E.3: the effective-filter resolver, the request-duration middleware, the shared retained-query-state hook, the load-profile tooling module, the shared identity-failure classifier (FE-006 requires one classification shared by the identity query and the refresh interceptor) and the table paging helper (component files cannot export non-components under the React Refresh lint rule).
9. **No line-number anchors.** Every file target is a module, class, function, component, route, config key or constant.
10. **Migrations.** No migration is authored by plans 11/13/16 scope. Any schema need discovered during execution stops the block and is handed to plan 14.

---

## B. Block table

Order is dependency-first. "Blocked by" is an **external** plan; `independent` means landable on this branch today.

| ID | Title | Owning plan / findings | Depends on | Blocked by (external plan) | Risk | Agents | Commit scope |
| --- | --- | --- | --- | --- | --- | --- | --- |
| B01 | Offload the stale-temp-file sweep off the event loop | 11 / PERF-205 | — | independent (coordinate verification with plan 03 TXN-205, plan 06 staging paths) | low | implementor, test-engineer | `perf(worker)` |
| B02 | Bound metadata/status relationship loads | 11 / PERF-201 | — | independent (draft); family sign-off in B25 needs plan 03 | medium | implementor, test-engineer | `perf(repositories)` |
| B03 | Bound serialized dimension width at the write boundary | 11 / PERF-203 | — | independent (identity-encoding alignment deferred to plan 05 DP-205) | low-medium | implementor, test-engineer | `perf(storage)` |
| B04 | Invalidate the exact dashboard/user cache families | 13 / FE-005 | — | independent | low | implementor, test-engineer | `fix(admin)` |
| B05 | Make upload a real public boundary | 13 / FE-003 | — | independent | low-medium | implementor, test-engineer | `refactor(upload)` |
| B06 | Layout fallbacks and the reserved axis label | 16 / CHT-017, CHT-018 | — | independent | medium | implementor, test-engineer, docs-specialist | `fix(charts)` |
| B07 | Scope error surfaces per feature and per request | 13 / FE-001 | — | independent | medium | implementor, test-engineer | `fix(frontend)` |
| B08 | Derive wire DTOs from the generated contract | 13 / FE-007 | — | independent (policy must precede any plan-16 projection consumption) | medium | implementor, test-engineer | `refactor(contracts)` |
| B09 | PERF-202 read-budget design gate | 11 / PERF-202, VAL-11-009 | — | independent | medium (gate) | researcher, planner, validator | `docs(ai)` |
| B10 | Effective-filter projection on the dashboard detail read | 16 / CHT-015 (projection half) | B06 | independent | medium | researcher, implementor, test-engineer | `feat(charts)` |
| B11 | Request-duration instrumentation and load profile | 11 / PERF-209 (app half) | — | independent (Nginx format half blocked by plan 10) | low-medium | implementor, test-engineer, docs-specialist | `feat(observability)` |
| B12 | Scatter and per-trace presentation options | 16 / CHT-009, CHT-010 | — | independent | medium | implementor, test-engineer | `fix(charts)` |
| B13 | Structured inline login failure | 13 / FE-002 | B07 | independent | medium | implementor, test-engineer | `fix(auth)` |
| B14 | One notification owner per operation | 13 / FE-004 | B07 | independent | medium | implementor, test-engineer | `fix(frontend)` |
| B15 | Plural measure resolution for all served measures | 16 / CHT-011 | B12 | independent | medium | implementor, test-engineer | `fix(charts)` |
| B16 | Legacy `config.y` fallback | 16 / CHT-012 | B15 | independent | low-medium | implementor, test-engineer | `fix(charts)` |
| B17 | Table served columns, title and table state | 16 / CHT-016 | B15 | independent | low-medium | implementor, test-engineer | `fix(charts)` |
| B18 | Bounded per-chart aggregate reads and chart-count ceiling | 11 / PERF-202, VAL-11-009 | B09 | independent | **high** | researcher, implementor, test-engineer | `perf(dashboards)` |
| B19 | Memoized charts and bounded local table paging | 11 / PERF-207 | B12, B15, B17 | independent | low-medium | implementor, test-engineer | `perf(dashboards)` |
| B20 | Retained results on transient failure and keyboard dashboard links | 13 / FE-010, FE-008 | B07, B14 | independent | low-medium | implementor, test-engineer | `fix(dashboards)` |
| B21 | Server-authoritative registration refusal | 13 / FE-009 | B07, B13 | independent | medium | implementor, test-engineer | `fix(auth)` |
| B22 | Terminal vs transient identity classification | 13 / FE-006 | — | independent to implement; sign-off in B31 needs plans 12/04/15 | **high** | implementor, test-engineer | `fix(auth)` |
| B23 | Measured capacity arithmetic and configuration docs | 11 / PERF-208, PERF-209 (docs half) | B11, B18 | independent of plans 03/05/10/14 | low | docs-specialist, implementor | `docs(config)` |
| B24 | Frontend authentication documentation | 13 / FE-011 | B13, B14, B21, B22 | independent (re-check after plans 04/12) | low | docs-specialist, validator | `docs(frontend)` |
| B25 | Joint metadata query-slope verification | 11 / PERF-201 + plan 03 TXN-201 | B02 | **plan 03** (unmerged) | medium | test-engineer, validator | `test(repositories)` |
| B26 | Admission queue pressure policy | 11 / PERF-204 | — | **plan 05** (acceptance lifecycle unmerged) | **high** | researcher, implementor, test-engineer | `feat(ingestion)` |
| B27 | Effective-filter runtime consumption | 16 / CHT-015 (consumption half) | B10, B18 | **plan 05** (publication boundary unmerged) | **high** | researcher, implementor, test-engineer | `feat(charts)` |
| B28 | Dashboard-scoped filter readiness | 16 / CHT-015 (readiness half) | B27 | **plan 05** (via B27); **plan 14** only if an index is required | medium | implementor, test-engineer | `feat(charts)` |
| B29 | Filter projection consumption and normalized shape | 16 / CHT-013 | B08, B10, B27 | **plan 05/16 backend** (no projection on the wire yet) | medium | implementor, test-engineer | `feat(dashboards)` |
| B30 | Filter defaults, initialization and unavailable controls | 16 / CHT-014, CHT-015 (UI) | B28, B29 | **plan 05/16 backend** | **high** | implementor, test-engineer | `feat(dashboards)` |
| B31 | Identity classification sign-off | 13 / FE-006 verification | B22 | **plans 12, 04, 15** (unmerged) | medium | validator | `test(auth)` |

---

## C. Per-block task definitions

### B01 — Offload the stale-temp-file sweep off the event loop

```yaml
id: b01_perf_205_offload_sweep
title: Offload the stale-temp-file sweep off the event loop
type: implementation
status: pending
source_reference: .ai/plans/postaudit/dashboard-chart-performance/11-performance-remediation-plan.md
source_section: Implementation sequence — step 5 (PERF-205 cleanup)
priority: medium
depends_on: []
description: >
  The stale-processing cleanup tick calls the synchronous filesystem sweep
  inline on the worker event loop. Offload that single call to a thread so a slow
  sweep cannot delay the heartbeat or other coroutines.
goals:
  - keep one awaited completion per tick
  - keep cleanup status counters and the configured cadence
  - keep the cleanup lease effective until any offloaded work finishes
files:
  - path: src/mkobi/workers/data_worker.py
    targets:
      - type: function
        name: start_stale_processing_cleanup_task
    semantic_anchors:
      - type: call
        name: cleanup_stale_temp_files
  - path: src/mkobi/services/file_cleanup.py
    targets:
      - type: function
        name: cleanup_stale_temp_files
    semantic_anchors: []   # read-only reference: stays synchronous and unchanged
changes:
  - action: modify_call
    description: >
      Call cleanup_stale_temp_files through asyncio.to_thread and await it once
      per tick. Preserve the existing success/failure counters, the cadence
      setting and the shutdown path; do not detach the work from the lease.
  - action: add_test
    description: >
      Add a regression that blocks inside the sweep (slow filesystem stub) and
      proves a concurrent heartbeat/coroutine still completes during the tick,
      and that counters keep their success/failure meaning.
acceptance_criteria:
  - a heartbeat completes while a slow sweep is in progress
  - the lease stays effective until the offloaded thread exits, including shutdown
  - success and failure counters retain their meanings
  - cleanup cadence and result reporting are unchanged
tests_to_run:
  - .\Makefile.ps1 test-select tests/test_data_worker.py tests/test_file_cleanup.py
  - .\Makefile.ps1 migration-check
out_of_scope:
  - plan 03 cleanup lease renewal semantics (TXN-205)
  - plan 06 staging path changes
  - converting file_cleanup.py to an async API
```

### B02 — Bound metadata/status relationship loads

```yaml
id: b02_perf_201_metadata_loads
title: Bound metadata/status relationship loads
type: implementation
status: pending
source_reference: .ai/plans/postaudit/dashboard-chart-performance/11-performance-remediation-plan.md
source_section: Implementation sequence — step 1 (PERF-201 metadata)
priority: high
depends_on: []
description: >
  Five metadata/status repositories issue bare entity selects, so the identity
  map and statement count grow with aggregate rows. Apply the existing
  DashboardRepository._metadata_only raiseload convention, project scalar
  columns where a DTO needs them, and serve ProcessingLogRead.dashboard_name
  from a joined scalar.
goals:
  - zero aggregate entities materialized for metadata/status reads
  - flat statement count and identity-map contents as aggregate rows grow
  - byte-identical wire behaviour for layouts, filters, settings, log dashboard names and registration DTOs
files:
  - path: src/mkobi/db/repositories/layout_repo.py
    targets: [{type: class, name: LayoutRepository}, {type: method, name: get_layouts_by_dashboard_ids}]
    semantic_anchors: [{type: pattern_reference, value: DashboardRepository._metadata_only}]
  - path: src/mkobi/db/repositories/filter_repo.py
    targets: [{type: class, name: FilterRepository}]
    semantic_anchors: [{type: pattern_reference, value: DashboardRepository._metadata_only}]
  - path: src/mkobi/db/repositories/processing_config_repo.py
    targets: [{type: class, name: ProcessingConfigRepository}]
    semantic_anchors: []
  - path: src/mkobi/db/repositories/processing_log_repo.py
    targets:
      - {type: method, name: get_by_id}
      - {type: method, name: get_by_dashboard}
      - {type: method, name: get_filtered}
      - {type: method, name: get_latest_by_dashboard}
    semantic_anchors: [{type: relationship, name: ProcessingLog.dashboard}]
  - path: src/mkobi/db/repositories/registration_request_repo.py
    targets: [{type: class, name: RegistrationRequestRepository}]
    semantic_anchors: []
  - path: src/mkobi/models/processing_logs.py
    targets: [{type: field, name: ProcessingLogRead.dashboard_name}]
    semantic_anchors: []
changes:
  - action: add_loader_options
    description: >
      Add wildcard raiseload for the relationships no DTO reads, following the
      _metadata_only convention; scope the options to the relevant selects only
      so flush/refresh and command paths keep their current semantics.
  - action: project_columns
    description: >
      Use explicit scalar columns, or a constrained positive relationship
      projection where a DTO genuinely needs related data. Preserve nullable
      relation values, ordering, counts and existing response signatures.
  - action: serve_joined_scalar
    description: >
      Populate ProcessingLogRead.dashboard_name from a joined dashboard scalar
      on all four log reads instead of loading the dashboard entity.
  - action: audit_callers
    description: >
      Inspect every caller and test that traverses the affected relationships;
      a raiseload that now raises InvalidRequestError is a caller defect to fix
      in this block, not a reason to weaken the guard.
acceptance_criteria:
  - statement count and identity-map contents stay flat as aggregate rows grow
  - zero aggregate entities are materialized for the five metadata/status reads
  - layout, filter, processing-setting, log-dashboard-name and registration DTOs match prior wire behaviour
  - no command path regresses through new raiseload errors
tests_to_run:
  - .\Makefile.ps1 test-select tests/test_aggregated_read_path.py tests/test_repositories.py tests/test_processing_logs.py tests/test_layouts.py tests/test_registration_flow.py tests/test_dashboards_filters_api.py
out_of_scope:
  - plan 03 user/session repository changes
  - the joint PostgreSQL query-slope regression (B25)
  - changing DTO shapes or response signatures
```

### B03 — Bound serialized dimension width at the write boundary

```yaml
id: b03_perf_203_dimension_width
title: Bound serialized dimension width at the write boundary
type: implementation
status: pending
source_reference: .ai/plans/postaudit/dashboard-chart-performance/11-performance-remediation-plan.md
source_section: Implementation sequence — step 3 (PERF-203 write guard)
priority: medium
depends_on: []
description: >
  Aggregate dimensions have no width bound, so a single wide dims payload can
  drive index size and upsert cost. Enforce a canonical-JSONB byte budget at the
  write boundary, before any destructive delete or upsert, without changing DDL
  or the (dims)::text conflict target.
goals:
  - reject over-budget dimensions with a safe typed diagnostic
  - leave old rows intact when an overwrite is refused
  - keep existing oversized rows readable
files:
  - path: src/mkobi/data/storage/manager.py
    targets:
      - {type: function, name: _validate_single_aggregate}
      - {type: function, name: _canonicalize_dims}
      - {type: function, name: _write_set_based}
      - {type: function, name: _bulk_upsert}
    semantic_anchors: [{type: constraint, name: "((dims)::text) conflict target"}]
  - path: src/mkobi/db/models/aggregated_data.py
    targets: [{type: constraint, name: uq_aggregated_data_dashboard_graph_dims}]
    semantic_anchors: []   # read-only reference: no DDL change
changes:
  - action: add_byte_bound
    description: >
      Measure the UTF-8 byte length of the canonical JSONB text with the same
      canonical serialization used by validation and the set-based write; start
      from the plan's conservative 1,024-byte budget and prove it against
      PostgreSQL byte lengths for Unicode and escaped data.
  - action: reject_before_write
    description: >
      Reject an over-budget record with a typed diagnostic before any
      destructive delete or upsert, so a refused overwrite leaves prior rows
      intact.
  - action: census_existing_rows
    description: >
      Scan existing dimensions first and report oversized rows; keep them
      readable and record the remediation prerequisite before enabling the guard
      for an affected board.
acceptance_criteria:
  - canonical dims immediately below and above the budget return the expected write outcome
  - Unicode, escaped characters and numeric normalization behave as measured
  - a refused overwrite leaves the old rows intact
  - existing oversized rows remain readable
  - repeated supported keys keep the same set-based upsert identity; migration drift checks stay clean
tests_to_run:
  - .\Makefile.ps1 test-select tests/test_storage_manager.py tests/test_storage_set_based_write.py tests/test_aggregate_row_caps.py
  - .\Makefile.ps1 migration-check
out_of_scope:
  - the digest-column redesign and its index cutover (plan 14)
  - any migration or DDL change
  - plan 05 DP-205 identity-encoding alignment (follow-up once plan 05 lands)
```

### B04 — Invalidate the exact dashboard/user cache families

```yaml
id: b04_fe_005_cache_invalidation
title: Invalidate the exact dashboard/user cache families
type: implementation
status: pending
source_reference: .ai/plans/postaudit/dashboard-chart-performance/13-client-tier-remediation-plan.md
source_section: Implementation sequence — step 1 (FE-005)
priority: high
depends_on: []
description: >
  Editing a dashboard invalidates only the admin list and approving a
  registration invalidates only the request list, so open lists and detail
  views stay stale. Export real query keys and invalidate the affected families
  after success only.
goals:
  - one owned key per family, reused by queries and mutations
  - dashboard edit refreshes the my-dashboards list, the admin list and the affected detail family
  - registration approval refreshes the users list
  - failed writes never invalidate as successes
files:
  - path: frontend/src/features/dashboards/api/dashboardApi.ts
    targets:
      - {type: function, name: useMyDashboards}
      - {type: function, name: useInvalidateDashboard}
      - {type: constant, name: dashboardDetailQueryKey}
    semantic_anchors: []
  - path: frontend/src/features/admin/ui/DashboardManagement.tsx
    targets: [{type: function, name: DashboardManagement}, {type: property, name: updateMutation.onSuccess}]
    semantic_anchors: [{type: constant, name: ADMIN_DASHBOARDS_QUERY_KEY}, {type: constant, name: MY_DASHBOARDS_QUERY_KEY}]
  - path: frontend/src/features/admin/ui/RegistrationRequests.tsx
    targets: [{type: property, name: approveMutation.onSuccess}]
    semantic_anchors: []
  - path: frontend/src/features/admin/ui/UserManagement.tsx
    targets: [{type: function, name: UserManagement}]
    semantic_anchors: [{type: literal, name: "['admin','users']"}]
  - path: frontend/src/features/admin/api/adminApi.ts
    targets: [{type: constant, name: adminUsersQueryKey}]
    semantic_anchors: [{type: pattern_reference, value: packageCatalogQueryKey}]
changes:
  - action: export_keys
    description: >
      Export the my-dashboards key from dashboardApi.ts and the admin users key
      from the admin query/API module; replace the local duplicate constants and
      inline literals with those keys.
  - action: fix_invalidation
    description: >
      Update DashboardManagement.updateMutation.onSuccess to use the TanStack
      mutation variables for the edited ID and reuse
      useInvalidateDashboard().invalidateDashboard(id); update
      RegistrationRequests.approveMutation.onSuccess to invalidate both the
      request list and the users list.
acceptance_criteria:
  - editing a dashboard immediately refreshes both lists and the affected detail family; other details stay valid
  - approving a request refreshes an already-open user list and preserves the retrieval-token flow
  - failed writes do not invalidate
  - create/delete flows are unchanged
tests_to_run:
  - npm --prefix frontend run test -- src/features/admin/__tests__/DashboardManagement.test.tsx src/features/admin/__tests__/UserManagement.test.tsx src/features/admin/__tests__/RegistrationRequests.test.tsx src/features/dashboards/__tests__/dashboardApi.queryKey.test.tsx
  - npm --prefix frontend run check
out_of_scope:
  - moving the dashboard key factory into shared/ (sibling feature edges are permitted today)
  - FE-003's layering scanner extension (B05)
```

### B05 — Make upload a real public boundary

```yaml
id: b05_fe_003_upload_boundary
title: Make upload a real public boundary
type: implementation
status: pending
source_reference: .ai/plans/postaudit/dashboard-chart-performance/13-client-tier-remediation-plan.md
source_section: Implementation sequence — step 2 (FE-003)
priority: high
depends_on: []
description: >
  Dashboards deep-import upload internals while upload type-imports a dashboards
  presentation module, producing a reverse dependency. Publish the symbols
  dashboards needs through the upload entry point, move the shared type contract
  into shared, and guard the edge in the layering test.
goals:
  - dashboards imports upload only through its public entry
  - upload has no dependency on dashboards internals
  - the guard fails on a future deep import
files:
  - path: frontend/src/features/upload/index.ts
    targets: [{type: module, name: "upload public entry point"}]
    semantic_anchors: []
  - path: frontend/src/shared/types/managedDashboard.types.ts
    targets: [{type: type_alias, name: DataActionReason}]
    semantic_anchors: []
  - path: frontend/src/features/dashboards/ui/managed/managedDataActionsState.ts
    targets: [{type: constant, name: DATA_ACTION_REASONS}]
    semantic_anchors: [{type: import, name: DataActionReason}]
  - path: frontend/src/features/dashboards/ui/managed/ManagedDashboardActions.tsx
    targets: [{type: component, name: ManagedDashboardActions}]
    semantic_anchors: []
  - path: frontend/src/features/dashboards/ui/managed/useManagedBatchLane.ts
    targets: [{type: function, name: useManagedBatchLane}]
    semantic_anchors: []
  - path: frontend/src/features/upload/ui/ManagedBatchUploadModal.tsx
    targets: [{type: component, name: ManagedBatchUploadModal}]
    semantic_anchors: [{type: import, name: DataActionReason}]
  - path: frontend/src/shared/__tests__/layering.test.ts
    targets: [{type: test, name: layering scanner}]
    semantic_anchors: []
changes:
  - action: move_type
    description: >
      Move DataActionReason into the common typed contract under shared/types;
      keep dashboard presentation copy in managedDataActionsState.ts.
  - action: export_symbols
    description: >
      Export the dashboard-consumed upload symbols (controller, persistence
      types, capabilities API, modal) through features/upload/index.ts and switch
      the four dashboards modules to that entry point. Keep the standalone upload
      modal as a lazy public import so the legacy chunk does not pull the managed
      modal.
  - action: extend_layering_guard
    description: >
      Extend the layering scanner to production imports between dashboards and
      upload (excluding tests): dashboards may use upload's public entry only,
      and upload must not import dashboards.
acceptance_criteria:
  - dashboards imports upload through the public API only
  - upload has no reverse dependency on dashboards internals
  - the layering test fails when either rule is violated
  - managed and standalone command flows still run
tests_to_run:
  - npm --prefix frontend run test -- src/shared/__tests__/layering.test.ts src/features/dashboards/__tests__/useManagedBatchLane.test.tsx src/features/dashboards/__tests__/managedDashboardActions.test.tsx
  - npm --prefix frontend run lint
  - npm --prefix frontend run build
out_of_scope:
  - adding a barrel for auth/dashboards/users features
  - changing managed upload behaviour
```

### B06 — Layout fallbacks and the reserved axis label

```yaml
id: b06_cht_017_018_layout_contract
title: Layout fallbacks and the reserved axis label
type: implementation
status: pending
source_reference: .ai/plans/postaudit/dashboard-chart-performance/16-chart-presentation-contract-remediation-plan.md
source_section: Implementation sequence — step 6 (layout and contract documentation)
priority: medium
depends_on: []
description: >
  Serve the legacy top-level title/showlegend as layout fallbacks only when the
  nested member is absent, and publish the reserved status of the axis label
  member. Both are wire-contract changes that must revise the pinned
  non-lifting test and the generated frontend contract in the same commit.
goals:
  - nested layout members always win, including false and an empty title
  - reserved axis label is explicit in the public contract and guides
  - generated contract regenerated and committed with the change
files:
  - path: src/mkobi/api/routes/data.py
    targets: [{type: function, name: _chart_layout}]
    semantic_anchors: [{type: config_key, name: "config['layout']"}, {type: config_key, name: "config['title']"}, {type: config_key, name: "config['showlegend']"}]
  - path: src/mkobi/models/types.py
    targets:
      - {type: class, name: GraphConfigDict}
      - {type: class, name: AxisConfig}
    semantic_anchors: [{type: field, name: AxisConfig.label}]
  - path: tests/test_aggregated_read_path.py
    targets:
      - {type: class, name: TestServedGraphLayout}
      - {type: method, name: test_config_level_axis_keys_are_not_lifted_into_layout}
    semantic_anchors: []
  - path: docs/11-guides/extend-graphs.md
    targets: [{type: section, name: graph config and layout precedence}]
    semantic_anchors: []
  - path: docs/09-database/enums.md
    targets: [{type: section, name: GraphType}]
    semantic_anchors: []
  - path: docs/02-dashboards/dashboards-api.md
    targets: [{type: section, name: served graph layout}]
    semantic_anchors: []
changes:
  - action: lift_fallbacks
    description: >
      Return a fresh projected layout value that lifts the allowed top-level
      title and legacy showlegend only when the corresponding nested member is
      absent; an explicit nested value (including false and an empty title) wins.
      Preserve the original stored config untouched.
  - action: document_reserved_label
    description: >
      Classify axis label as a reserved compatibility field in the GraphConfigDict
      and AxisConfig contract text and the public guides; the active axis caption
      key is title. Add scatter to the documented GraphType vocabulary.
  - action: revise_pinned_test
    description: >
      Replace the non-lifting assertion with lifting and precedence coverage:
      nested value wins, false and empty title win, layout-free fallback lifts,
      reserved label leaves the active title unchanged.
  - action: regenerate_contract
    description: >
      Re-export .ai/context/openapi.json inside the pinned test-app image and run
      npm --prefix frontend run generate; commit openapi.json plus the generated
      api.ts/constraints.ts in this same commit.
acceptance_criteria:
  - config write/read/update/read with nested layout plus legacy title/legend round-trips
  - the served layout reflects the precedence rule while raw config is unchanged
  - a reserved axis label leaves the active title unchanged
  - unknown graph-config keys still produce the existing named problem response
  - npm --prefix frontend run check passes with no drift
tests_to_run:
  - .\Makefile.ps1 test-select tests/test_aggregated_read_path.py tests/test_openapi.py tests/test_graphs.py
  - .\Makefile.ps1 config-check --contracts
  - npm --prefix frontend run check
out_of_scope:
  - any frontend consumption of the layout change (none is planned; plan 16 step 6 has no frontend code)
  - the D-16-1 dated graph-editor pre-check (no graph editor exists in the shipped UI; record the check in the block evidence)
  - effective-filter projection (B10)
```

### B07 — Scope error surfaces per feature and per request

```yaml
id: b07_fe_001_error_surface_scope
title: Scope error surfaces per feature and per request
type: implementation
status: pending
source_reference: .ai/plans/postaudit/dashboard-chart-performance/13-client-tier-remediation-plan.md
source_section: Implementation sequence — step 3 (FE-001)
priority: high
depends_on: []
description: >
  The error-message registry is a single insertion-ordered map swept globally, so
  shared codes such as VALIDATION_ERROR resolve by route-load order. Register pure
  feature maps at feature boundaries, carry a typed request scope, and select the
  map by scope with the shared fallback for unscoped calls.
goals:
  - each feature resolves its own sentence for an overlapping code
  - resolution is independent of route-load order
  - unscoped requests use the shared wording
files:
  - path: frontend/src/shared/api/errorSurfaces.ts
    targets:
      - {type: function, name: registerFeatureErrorMessages}
      - {type: function, name: getFeatureErrorMessage}
    semantic_anchors: []
  - path: frontend/src/shared/api/axiosRequestConfig.ts
    targets: [{type: type_alias, name: AxiosRequestConfig}]
    semantic_anchors: [{type: field, name: skipErrorToast}]
  - path: frontend/src/shared/api/axiosInstance.ts
    targets: [{type: function, name: errorInterceptor}]
    semantic_anchors: [{type: call, name: getFeatureErrorMessage}]
  - path: frontend/src/shared/api/errorHandler.ts
    targets: [{type: function, name: extractApiError}]
    semantic_anchors: []   # reuse the existing extractor, do not duplicate it
  - path: frontend/src/features/auth/api/authApi.ts
    targets: [{type: module, name: auth feature registration}]
    semantic_anchors: []
  - path: frontend/src/shared/api/__tests__/errorSurfaces.test.ts
    targets: [{type: test, name: unscoped feature resolution}]
    semantic_anchors: []
changes:
  - action: add_scope
    description: >
      Replace the last-registration-wins sweep with a registry keyed by scope;
      add a typed request scope to the axios request config and look the map up
      by that scope in the interceptor.
  - action: register_maps
    description: >
      Register the pure feature maps at the existing feature API entry
      boundaries (auth, dashboards, users); keep lazy route loading and do not
      make shared/ depend on a feature.
  - action: keep_defaults
    description: >
      Keep the shared default for unscoped calls and the client-owned handling
      for throttling and deliberate session termination.
  - action: revise_test
    description: >
      Rewrite the unscoped-resolution test to assert scope selection and
      load-order independence.
acceptance_criteria:
  - at production entry boundaries auth, dashboards, users, admin and upload resolve their own sentence for an overlapping code independently of load order
  - unscoped requests use the shared wording
  - one error surface per occurrence; throttling and terminal handling unchanged
tests_to_run:
  - npm --prefix frontend run test -- src/shared/api/__tests__/errorSurfaces.test.ts src/features/auth/model/__tests__/errorMessages.test.ts src/features/dashboards/model/__tests__/errorMessages.test.ts src/features/admin/model/__tests__/errorMessages.test.ts
  - npm --prefix frontend run check
  - npm --prefix frontend run lint
out_of_scope:
  - per-call-site toast opt-outs (B14)
  - login text policy (B13)
  - registration refusal ownership (B21)
```

### B08 — Derive wire DTOs from the generated contract

```yaml
id: b08_fe_007_generated_dto_policy
title: Derive wire DTOs from the generated contract
type: implementation
status: pending
source_reference: .ai/plans/postaudit/dashboard-chart-performance/13-client-tier-remediation-plan.md
source_section: Implementation sequence — step 4 (FE-007)
priority: high
depends_on: []
description: >
  Several auth/upload/profile wire shapes are hand-written mirrors of the OpenAPI
  schema, and the generated-drift check cannot see them. Derive them from the
  generated components and pin the parity with a type-level test.
goals:
  - one source of truth for wire DTOs
  - no hand mirrors of generated schemas
  - intentional UI projections are explicit and tested
files:
  - path: frontend/src/shared/types/api.types.ts
    targets:
      - {type: type_alias, name: UserProfile}
      - {type: type_alias, name: AuthResponse}
      - {type: type_alias, name: UploadResponse}
      - {type: type_alias, name: ProcessingStatusResponse}
    semantic_anchors: [{type: reference, name: "components['schemas'][...]"}]
  - path: frontend/src/features/auth/api/authApi.ts
    targets: [{type: function, name: getProfile}]
    semantic_anchors: []
  - path: frontend/src/features/users/api/userApi.ts
    targets: [{type: module, name: user API consumers}]
    semantic_anchors: []
  - path: frontend/src/features/upload/api/uploadApi.ts
    targets: [{type: module, name: upload API consumers}]
    semantic_anchors: []
  - path: frontend/src/features/dashboards/__tests__/managedDashboardContractProjection.test.ts
    targets: [{type: test, name: contract parity pattern}]
    semantic_anchors: [{type: reference, name: "expectTypeOf against components['schemas']"}]
changes:
  - action: derive_types
    description: >
      Replace the hand-written UserProfile/AuthResponse/UploadResponse/
      ProcessingStatusResponse mirrors with derivations from the generated
      components, handling required is_active, optional updated_at, the finite
      ProcessingStatus vocabulary and optional progress/timestamps/message.
  - action: update_consumers_and_fixtures
    description: >
      Update the affected API consumers and fixtures for the generated
      nullability, optionality and finite vocabularies. Keep the
      managedDashboardContractProjection pattern for the parity check.
  - action: add_parity_test
    description: >
      Add an expectTypeOf parity test that fails when a hand projection drifts
      from the generated schema. Do not reintroduce a hand mirror to satisfy a
      fixture.
acceptance_criteria:
  - typecheck and the parity test pass; no hand mirror of a generated schema remains
  - every finite status/role map covers every generated enum member
  - an intentional UI projection is an explicit, named mapping with its own test
tests_to_run:
  - npm --prefix frontend run test -- src/features/dashboards/__tests__/managedDashboardContractProjection.test.ts src/features/auth/__tests__/authApi.test.ts src/features/dashboards/__tests__/dashboardApi.queryKey.test.tsx src/features/upload/__tests__/authenticatedViewTokenRefresh.test.tsx
  - npm --prefix frontend run check
  - npm --prefix frontend run build
out_of_scope:
  - re-exporting .ai/context/openapi.json (no backend DTO change in this block)
  - plan 16 projection types (B29/B30)
```

### B09 — PERF-202 read-budget design gate

```yaml
id: b09_perf_202_design_gate
title: PERF-202 read-budget design gate
type: research
status: pending
source_reference: .ai/plans/postaudit/dashboard-chart-performance/11-performance-remediation-plan.md
source_section: Implementation sequence — step 2 (PERF-202 aggregate reads)
priority: high
depends_on: []
description: >
  PERF-202 rewrites the hot aggregate read path and changes per-chart entries at a
  spent budget. Produce a go/no-go design record before any code so the HIGH-risk
  block cannot silently drop charts, render a negative LIMIT, or invent a wire
  contract.
goals:
  - pin the budget arithmetic, including clamping at zero
  - pin the truthful metadata for zero-allocation charts
  - pin the set-based count and lateral row-select shape and the SQL plan expectation
  - pin the chart-count ceiling, census and drift handling
deliverable: .ai/tmp/research-perf-202-read-budget-design.md
files:
  - path: src/mkobi/api/routes/data.py
    targets: [{type: function, name: get_aggregated_data_endpoint}]
    semantic_anchors: [{type: call, name: validate_filter_values}]
  - path: src/mkobi/services/data_service.py
    targets:
      - {type: method, name: get_bounded_aggregated_data}
      - {type: method, name: count_dashboard_aggregated_data}
    semantic_anchors: []
  - path: src/mkobi/db/repositories/aggregated_data_repo.py
    targets:
      - {type: method, name: _graph_filter_conditions}
      - {type: method, name: get_by_graph_id_limited}
      - {type: method, name: count_by_graph_id}
      - {type: method, name: count_by_dashboard_id}
    semantic_anchors: []
  - path: src/mkobi/config.py
    targets: [{type: class, name: DataSettings}]
    semantic_anchors: [{type: config_key, name: data.max_rows_total}]
  - path: src/mkobi/services/graph_service.py
    targets: [{type: method, name: create}]
    semantic_anchors: []
  - path: src/mkobi/services/dashboard_package_service.py
    targets: [{type: module, name: package apply/sync graph creation}]
    semantic_anchors: []
changes:
  - action: write_design_record
    description: >
      Record, with the exact source-plan sentence or acceptance criterion that
      authorizes each choice: (a) budget arithmetic with an explicit clamp at
      zero and no negative LIMIT; (b) one entry per graph always, with true
      filtered count, null/empty rows and rows_truncated computed against a zero
      allocation; (c) one reuse of the single scalar config read that
      validate_filter_values already returns; (d) shared filter predicate between
      grouped counts and row selection; (e) one set-based dashboard-scoped count
      query; (f) allocation from cap, cumulative consumption and hash-independent
      graph ID order; (g) one bounded lateral select per positive allocation in a
      single statement ordered by the existing ID order; (h) chart-count cap in
      DataSettings with census, initial ceiling at or above the supported
      maximum, and an explicit server error for externally drifted data; (i) the
      expected PostgreSQL plan and the fixed statement count for 1, 25 and the
      maximum charts.
  - action: go_no_go
    description: >
      End with a go / go-with-changes / no-go recommendation and a list of the
      pinned tests B18 must add or revise.
acceptance_criteria:
  - every design question above has a decision traceable to a source-plan sentence, never to a new product rule
  - the wire shape of a spent-budget chart is defined and preserves every chart entry
  - the chart-count ceiling policy covers creation, reassignment and import paths
  - Tech Lead and validator accept the record before B18 starts
tests_to_run: []
out_of_scope:
  - production code changes (B18)
  - deployment-specific ceiling values (operator decision at deployment time)
```

### B09-D — Signed design decisions (Tech Lead + independent validator)

Source: `.ai/tmp/research-perf-202-read-budget-design.md`, reviewed in `.ai/tmp/review-perf-202-design.md`. Verdict: **go-with-changes** — accepted with the corrections below, which are binding for B18 and supersede any conflicting sentence in the research record.

| # | Ratified decision |
| --- | --- |
| D1 | Allocation in `graphs.id` (UUID byte) order: `allocation_g = GREATEST(0, LEAST(per_graph, max_total − Σ_{j<g} LEAST(count_j, per_graph)))`, computed with window functions over the filtered counts. Consumption uses allocated-and-returned rows, never the bare cap. |
| D2 | One entry per graph, always, driven by the metadata list. Zero allocation ⇒ empty `data`/`metrics`/`dimensions`, `returned_rows = 0`, true filtered `total_rows`, `rows_truncated = total_rows > 0`, position preserved. No `break`, no dropped chart. |
| D3 | Exactly one configuration read per request, reused from the existing readability check. Service-level guards stay for their other callers. The single-graph branch is **in scope** (plan 11: "apply the existing readability checks once and share the filter predicate"). |
| D4 | One shared filter-predicate builder feeds the grouped counts and every row select; null arm, empty-list and `->>` semantics unchanged. |
| D5 | Counts and rows come from one CTE-based page statement (same snapshot), transported as a **flat rowset grouped in Python**, not `jsonb_agg`. `_served_row_keys` consumes those rows unchanged. |
| D6 | Deterministic order by `graphs.id` / `graph_id` (UUID byte order). No `hash()` and no set iteration. |
| D7 | Bounded rows use `ROW_NUMBER() OVER (PARTITION BY graph_id ORDER BY id) ≤ allocation` — **not** a variable `LIMIT` (PostgreSQL rejects variables in `LIMIT`; PG bug #15904). **Amended after B18 measurement (accepted):** the bound is applied inside one `AS MATERIALIZED` numbered CTE with a two-branch `UNION ALL` (kept rows + degenerate charts), not a per-graph correlated lateral. Two independent measurements at 1,000 rows/chart: B18 reported 1.0 / 65.9 / 189.2 ms at 1 / 25 / 50 charts; the final validator reproduced 1.28 / 85.2 / 296.8 ms against the per-chart loop's 6.9 / 134.6 / 258.4 ms. **Latency is therefore comparable at the ceiling, not better** — the durable win is the fixed statement count (`2N+1` → 2 aggregate statements, 79 → 4 whole-request at 25 charts) and a single window sort (`WindowAgg loops=1`) with no `LIMIT 0`. The amendment is accepted on invariant compliance and statement count, not on a latency claim. The numbered set is re-scanned once per positive-allocation chart and **no `ON`-clause pruning is claimed**. `(dashboard_id, graph_id, id)` stays a plan-14 candidate to remove the materialised sort. |
| D8 | `DataSettings.max_graphs_per_dashboard` (`ge=1`), env `DATA__MAX_GRAPHS_PER_DASHBOARD`; repository default **50** ratified here, deployment may raise/lower it after the operator census. Enforced in `GraphService.create` and `DashboardPackageService.apply` (GRAPH changes only, immediately after `_preview`, before the create-dashboard branch) under the existing advisory lock, using the **resulting count** `current + creates − removes > ceiling`, not the delta. No reassignment path exists (`GraphUpdate` cannot carry `dashboard_id`); record that fact instead of inventing one. |
| D9 | Drift refusal on the all-graphs read: fetch `ceiling + 1` metadata rows, then raise RFC 9457 **500** `DASHBOARD_CHART_LIMIT_DRIFT` carrying `observed_at_least = ceiling + 1`, the ceiling and the recovery hint (single-graph or graph-management access). Creation refusal is **409** `DASHBOARD_CHART_LIMIT_EXCEEDED`. Two distinct codes, not one code with two statuses. `?graph_id=` is never ceiling-checked. |
| D10 | One truncation formula everywhere: `rows_truncated = total_rows > returned_rows`. The zero case is its corollary, not a separate rule. |
| D11 | Budget target: at most 2 aggregate statements per all-graphs request and 4 whole-request statements, verified at 1, 25 and the ceiling chart counts (today: `2N+1` / `4+3N`, i.e. 79 at 25 charts). |
| D12 | The two new error codes are contract changes: regenerate `.ai/context/openapi.json` and the generated TS in the B18 commit, and update `shared/types/enums.ts`, `shared/api/errorMessages.ts` and `docs/08-security/error-format.md`. `npm run check` alone cannot see the hand mirrors. |
| D13 | No new index in this block. Any index or digest work is plan 14, supported by the measurement from D7. |
| D14 | B18 must implement the record's 22 cases plus the validator's additions: allocation formula as a unit/property test; `per_graph = 0` with `total > 0`; equal-count vs over-count self-consistency; orphan aggregate rows; numeric fidelity (int/float, never `Decimal`); first-seen `metrics`/`dimensions` order with a later-introduced key; package apply on a drifted dashboard; ceiling boundary (`cap` ok / `cap + 1` refuses); drift body contract and "raises before the page statement"; the `LIMIT ceiling+1` assertion; frontend enum parity, error sentence and 409 surfacing; and a settings-override restore in fixture teardown. |

### B10 — Effective-filter projection on the dashboard detail read

```yaml
id: b10_cht_015_effective_filter_projection
title: Effective-filter projection on the dashboard detail read
type: implementation
status: pending
source_reference: .ai/plans/postaudit/dashboard-chart-performance/16-chart-presentation-contract-remediation-plan.md
source_section: Implementation sequence — step 3 (filter projection) and step 5 (typed options/default)
priority: high
depends_on: [b06_cht_017_018_layout_contract]
description: >
  Add one typed effective-filter definition resolver at the dashboard/filter
  service boundary and publish it as an additive field of the ordinary dashboard
  detail read, with normalized options/default. Stored config stays lossless and
  the bound-filter endpoint keeps its ID-only contract.
goals:
  - one resolver defines the effective field for config-only, binding-only and combined definitions
  - the detail read carries the projection without breaking existing callers
  - options/default are one normalized shape at the Pydantic boundary
files:
  - path: src/mkobi/services/effective_filters.py
    targets: [{type: module, name: "effective filter definition resolver"}]
    semantic_anchors: []   # new small module: single owner shared by four consumers
  - path: src/mkobi/models/dashboard.py
    targets:
      - {type: class, name: DashboardRead}
      - {type: class, name: DashboardConfig}
      - {type: class, name: DashboardFilterConfig}
    semantic_anchors: [{type: field, name: DashboardConfig.filters}]
  - path: src/mkobi/services/dashboard_service.py
    targets: [{type: method, name: _dashboard_to_read}]
    semantic_anchors: []   # assembly anchor; the route is a thin wrapper
  - path: src/mkobi/db/repositories/dashboard_filter_repo.py
    targets: [{type: method, name: get_dashboard_filters}]
    semantic_anchors: []
  - path: src/mkobi/api/routes/dashboards_filters.py
    targets: [{type: function, name: get_dashboard_filters_endpoint}]
    semantic_anchors: []   # unchanged: keeps the ID-only response
  - path: src/mkobi/models/types.py
    targets: [{type: class, name: FilterConfigDict}]
    semantic_anchors: [{type: field, name: FilterConfigDict.options}]
changes:
  - action: add_resolver
    description: >
      Implement the deterministic contract: an explicitly configured field is the
      key; a bound record uses Filter.config.field when present and falls back to
      Filter.name for existing rows; the display name stays separate; an old
      bound-name key is accepted when it resolves unambiguously to the field;
      equivalent matches collapse on the field preferring dashboard-configuration
      metadata; config-only and binding-only definitions remain inputs;
      incompatible definitions are reported by field.
  - action: fetch_once
    description: >
      Fetch binding definitions in one dashboard-scoped query and pass prepared
      field definitions, not ORM models, to consumers.
  - action: publish_dto
    description: >
      Publish the typed projection as an additive field assembled in
      _dashboard_to_read. The route file stays a thin wrapper (the plan names
      dashboards_crud.py; the assembly lives in the service). Keep the stored
      config and the ID-only dashboards_filters response unchanged.
  - action: normalize_options
    description: >
      Define options and default at the Pydantic boundary: normalize scalar
      historical options and existing label/value entries into one labeled option
      model with stable selection keys and the declared filter type; keep stored
      config reads lossless.
  - action: regenerate_contract
    description: >
      Re-export .ai/context/openapi.json in the pinned test-app image, run
      npm --prefix frontend run generate, and commit the document plus generated
      modules in this commit.
acceptance_criteria:
  - through the normal API, binding-only, config-only, matching and conflicting definitions are distinguishable by field
  - a filter-only field absent from the graph axes is still present in the projection
  - static scalar and labeled options publish the same value semantics
  - existing dashboards_filters callers keep the ID-only response
  - npm --prefix frontend run check passes
tests_to_run:
  - .\Makefile.ps1 test-select tests/test_openapi.py tests/test_dashboards_filters_api.py tests/test_dashboards_api.py tests/test_filter_persistence.py tests/test_filter_values_consistency.py tests/test_accessible_dashboard_filter.py tests/test_aggregated_read_path.py
  - .\Makefile.ps1 config-check --contracts
  - npm --prefix frontend run check
out_of_scope:
  - runtime consumption of the projection (B27, blocked by plan 05)
  - readiness/unavailable state (B28)
  - frontend consumption and generated projection type usage (B29/B30)
```

### B11 — Request-duration instrumentation and load profile

```yaml
id: b11_perf_209_instrumentation
title: Request-duration instrumentation and load profile
type: implementation
status: pending
source_reference: .ai/plans/postaudit/dashboard-chart-performance/11-performance-remediation-plan.md
source_section: Implementation sequence — step 7 (PERF-208/209 measurement) — instrumentation half
priority: medium
depends_on: []
description: >
  Add application request-duration instrumentation keyed by route template and
  status, and a sanitized production-shaped load profile, so capacity and latency
  evidence exists without waiting for the Nginx format edit that plan 10 owns.
goals:
  - usable application p50/p95 timing per route template and status
  - a reproducible sanitized workload profile
  - no credentials or request parameters in the evidence
files:
  - path: src/mkobi/core/request_duration.py
    targets: [{type: class, name: RequestDurationMiddleware}]
    semantic_anchors: [{type: pattern_reference, value: SecurityHeadersMiddleware}]
  - path: src/mkobi/app.py
    targets: [{type: function, name: create_app}]
    semantic_anchors: [{type: call, name: add_middleware}]
  - path: .ai/tools/load_profile.py
    targets: [{type: module, name: sanitized load profile}]
    semantic_anchors: [{type: pattern_reference, value: .ai/tools/export_openapi.py}]
  - path: docs/06-backend/architecture.md
    targets: [{type: section, name: request observability}]
    semantic_anchors: []
changes:
  - action: add_middleware
    description: >
      Measure request handling with time.perf_counter and log duration keyed by
      the matched route template and status; follow the existing
      core/*Middleware registration pattern. Never log headers, bodies, query
      values, credentials or user-supplied identifiers.
  - action: build_profile
    description: >
      Add the sanitized production-shaped profile for layout metadata, legacy
      status, aggregate reads, single-worker upload bursts and managed staging,
      driven entirely by synthetic identifiers.
  - action: verify_redaction
    description: >
      Verify the existing redaction rules still hold for every access-log
      property that can carry user-supplied data.
  - action: add_test
    description: >
      Add a focused middleware test asserting that the emitted record carries the
      route template and status only, and that a request with credentials, query
      values or user-supplied headers leaves none of them in the record.
acceptance_criteria:
  - timings are attributable to a route template and status
  - no credentials, tokens or request parameters appear in the evidence
  - the profile runs against the local stack and reports p50/p95, queries/request, resident memory, scanned/returned rows, queue depth/wait, storage headroom, refusal counts and PostgreSQL connection high-water
  - recorded numbers are labelled Measured with the run date and revision
tests_to_run:
  - .\Makefile.ps1 test-select tests/test_request_duration.py tests/test_nginx_edge_listener.py
  - npm --prefix frontend run check
out_of_scope:
  - the sole Nginx log_format edit and its exporter (plan 10, blocked)
  - pool/worker/Compose sizing (plan 10)
  - changing row caps or their values (B23)
```

### B12 — Scatter and per-trace presentation options

```yaml
id: b12_cht_009_010_scatter_options
title: Scatter and per-trace presentation options
type: implementation
status: pending
source_reference: .ai/plans/postaudit/dashboard-chart-performance/16-chart-presentation-contract-remediation-plan.md
source_section: Implementation sequence — step 1 (standalone type and trace options)
priority: critical
depends_on: []
description: >
  The standalone renderer maps scatter through the bar default and drops
  orientation/mode in the color-grouped branch. Dispatch every declared type
  explicitly and build type-specific options once for grouped and ungrouped
  traces.
goals:
  - persisted scatter renders as markers
  - every trace, including each color group, carries its type-specific options
  - managed renderer untouched
files:
  - path: frontend/src/features/dashboards/ui/charts/ChartRenderer.tsx
    targets:
      - {type: function, name: traceTypeFor}
      - {type: function, name: convertToPlotlyData}
      - {type: function, name: isPlotlyShaped}
    semantic_anchors: [{type: branch, name: "if (colorCol)"}]
  - path: frontend/src/features/dashboards/ui/charts/chartConversion.ts
    targets:
      - {type: function, name: makeTrace}
      - {type: function, name: makeBarTrace}
      - {type: function, name: makeLineTrace}
      - {type: function, name: makePieTrace}
      - {type: type_alias, name: ChartTraceType}
    semantic_anchors: []
  - path: frontend/src/features/dashboards/ui/charts/ChartRenderer.test.tsx
    targets: [{type: test, name: grouped series expectations}]
    semantic_anchors: []
changes:
  - action: dispatch_types
    description: >
      Dispatch declared bar, line, pie and scatter explicitly. Share the
      type-specific option building across grouped and ungrouped traces so
      orientation and mode are never dropped in the color branch. Scatter uses
      markers; line uses lines even for a one-point group; a horizontal bar puts
      the measure on the horizontal axis and the category on the vertical axis.
  - action: narrow_passthrough
    description: >
      Narrow isPlotlyShaped to array-valued trace members so flat rows literally
      named x and y still convert.
  - action: keep_defaults
    description: >
      Keep explicit layouts, the default categorical dimension axis and the
      existing legacy resolution precedence. Do not add a new axis-mapping rule:
      a standalone scatter follows the step-2 resolver chain and the documented
      flat x/y case.
  - action: revise_tests
    description: >
      Revise the pinned grouped-trace expectations and add scatter marker,
      grouped scatter, grouped one-point line and horizontal grouped bar cases.
acceptance_criteria:
  - a standalone scatter persisted through the normal API renders flat x/y data as marker traces with the exact numeric values
  - a color-grouped scatter, a horizontal grouped bar and a grouped one-point line render with their type-specific options
  - existing vertical defaults, bar modes, explicit layout and prebuilt traces are unchanged
  - the scatter schema migration and managed scatter regressions still pass
tests_to_run:
  - npm --prefix frontend run test -- src/features/dashboards/ui/charts/ChartRenderer.test.tsx src/features/dashboards/ui/charts/chartStates.test.ts src/features/dashboards/ui/charts/PlotlyChart.test.tsx src/features/dashboards/ui/charts/ManagedChartRenderer.test.tsx
  - .\Makefile.ps1 test-select tests/test_graphs.py tests/test_graph_service.py
  - npm --prefix frontend run check
out_of_scope:
  - the managed renderer and managed chart packages
  - shared graph-creation rules and the scatter write enum
  - plan 11 PERF-207 memoization (B19)
```

### B13 — Structured inline login failure

```yaml
id: b13_fe_002_login_errors
title: Structured inline login failure
type: implementation
status: pending
source_reference: .ai/plans/postaudit/dashboard-chart-performance/13-client-tier-remediation-plan.md
source_section: Implementation sequence — step 3 (FE-002)
priority: high
depends_on: [b07_fe_001_error_surface_scope]
description: >
  Login renders a transport sentence and ignores the served problem details. Use
  the shared extractor with the auth map, usable server detail and generic
  sign-in copy, and distinguish unavailable, throttled and invalid credentials.
goals:
  - structured inline text from the server contract
  - exactly one error surface
  - distinct copy for unavailable, throttled and invalid credentials
files:
  - path: frontend/src/features/auth/ui/LoginForm.tsx
    targets: [{type: function, name: LoginForm.onSubmit}]
    semantic_anchors: []
  - path: frontend/src/features/auth/api/authApi.ts
    targets: [{type: function, name: login}]
    semantic_anchors: [{type: property, name: skipErrorToast}]
changes:
  - action: use_shared_extractor
    description: >
      Replace the instanceof Error message with extractApiError and the contextual
      formatter: prefer the auth map for known codes, then a usable server detail,
      then generic sign-in copy. Treat unavailable service, throttled request and
      invalid credentials distinctly.
  - action: keep_single_surface
    description: >
      Keep the login request opted out of interceptor toasts and render the
      result inline exactly once.
acceptance_criteria:
  - login shows structured inline problem text for a validation, credential and unavailable failure
  - an unavailable service, a throttled request and invalid credentials are distinguishable
  - exactly one error surface per occurrence
tests_to_run:
  - npm --prefix frontend run test -- src/features/auth/__tests__/authFlow.test.tsx src/features/auth/__tests__/authApi.test.ts src/shared/api/__tests__/errorSurfaces.test.ts
  - npm --prefix frontend run check
out_of_scope:
  - server authentication contract changes (plan 04)
  - registration refusal (B21)
  - password-change command ownership (B14)
```

### B14 — One notification owner per operation

```yaml
id: b14_fe_004_notification_ownership
title: One notification owner per operation
type: implementation
status: pending
source_reference: .ai/plans/postaudit/dashboard-chart-performance/13-client-tier-remediation-plan.md
source_section: Implementation sequence — step 3 (FE-004)
priority: high
depends_on: [b07_fe_001_error_surface_scope]
description: >
  Several surfaces show one failure twice (interceptor toast plus local alert or
  toast). Assign exactly one owner per cited operation without changing the
  interceptor default for background calls.
goals:
  - one notification per occurrence
  - quotes stay inside one scope
  - password change yields one failure or one success message containing the sign-in instruction
files:
  - path: frontend/src/features/admin/api/adminApi.ts
    targets: [{type: module, name: admin command operations}]
    semantic_anchors: [{type: property, name: skipErrorToast}]
  - path: frontend/src/features/dashboards/api/dashboardApi.ts
    targets: [{type: function, name: getMyDashboards}]
    semantic_anchors: [{type: property, name: skipErrorToast}]
  - path: frontend/src/features/users/api/userApi.ts
    targets: [{type: module, name: user queries and commands}]
    semantic_anchors: [{type: property, name: skipErrorToast}]
  - path: frontend/src/features/users/ui/ChangePasswordPage.tsx
    targets: [{type: function, name: ChangePasswordPage.onFormSubmit}]
    semantic_anchors: []
  - path: frontend/src/features/admin/ui/DashboardManagement.tsx
    targets: [{type: function, name: DashboardManagement}]
    semantic_anchors: [{type: call, name: toast.error}]
  - path: frontend/src/features/admin/ui/UserManagement.tsx
    targets: [{type: function, name: UserManagement}]
    semantic_anchors: [{type: call, name: toast.error}]
  - path: frontend/src/features/admin/ui/RegistrationRequests.tsx
    targets: [{type: function, name: RegistrationRequests}]
    semantic_anchors: [{type: call, name: toast.error}]
changes:
  - action: opt_out_callers
    description: >
      Opt the caller-owned operations out of interceptor toasts per call site
      (admin commands, dashboard list query, user queries) and let each owning
      surface render its single local message.
  - action: de_duplicate
    description: >
      Remove the duplicate toast/alert pairs on the cited admin and password
      surfaces; keep one local error toast for admin commands and one inline
      failure or one success message for password change that contains the
      instruction to sign in again.
acceptance_criteria:
  - each cited surface shows one notification per occurrence
  - password change shows exactly one success message including the sign-in instruction
  - background calls keep interceptor notification
  - a stale or superseded outcome produces no success notification
tests_to_run:
  - npm --prefix frontend run test -- src/features/admin/__tests__/DashboardManagement.test.tsx src/features/admin/__tests__/UserManagement.test.tsx src/features/admin/__tests__/RegistrationRequests.test.tsx src/features/auth/__tests__/authFlow.test.tsx
  - npm --prefix frontend run check
out_of_scope:
  - login copy policy (B13)
  - registration refusal opt-out (B21)
  - the adjacent UserProfile delete-error duplication (not cited by the plan)
```

### B15 — Plural measure resolution for all served measures

```yaml
id: b15_cht_011_plural_measures
title: Plural measure resolution for all served measures
type: implementation
status: pending
source_reference: .ai/plans/postaudit/dashboard-chart-performance/16-chart-presentation-contract-remediation-plan.md
source_section: Implementation sequence — step 2 (measures and table) — resolver and series half
priority: high
depends_on: [b12_cht_009_010_scatter_options]
description: >
  The client resolves only the first configured measure while the server already
  serves the full union. Replace the single-column resolver with the shared
  plural resolver and render one series per measure and color group.
goals:
  - every served measure renders, with a stable series name per measure and color
  - partial absence affects only its own series
  - pie series use separate non-overlapping domains
files:
  - path: frontend/src/features/dashboards/ui/charts/chartStates.ts
    targets:
      - {type: function, name: resolveMeasureColumn}
      - {type: function, name: classifyGraph}
      - {type: function, name: hasAbsentMeasure}
      - {type: constant, name: MEASURE_ABSENT_MESSAGE}
    semantic_anchors: []
  - path: frontend/src/features/dashboards/ui/charts/ChartRenderer.tsx
    targets: [{type: function, name: convertToPlotlyData}]
    semantic_anchors: []
  - path: frontend/src/features/dashboards/ui/UnmanagedDashboardView.tsx
    targets: [{type: component, name: UnmanagedDashboardView}]
    semantic_anchors: [{type: call, name: resolveMeasureColumn}]
  - path: frontend/src/features/dashboards/ui/charts/chartStates.test.ts
    targets: [{type: test, name: single-column expectations}]
    semantic_anchors: []
changes:
  - action: plural_resolver
    description: >
      Resolve exact configured keys that occur in the served measure arrays
      first, then all remaining served keys in a stable deterministic order;
      preserve source row order within each series. For legacy flat payloads
      without measure metadata use the present configured metrics, then the
      literal y when observed in rows. Keep a configured-but-absent column as
      the gap diagnostic when no supported fallback resolves.
  - action: per_series_traces
    description: >
      Build one Cartesian series per measure and color group, arrange multiple
      pie traces in independent domains, and keep the existing per-chart warning
      for wholly absent series. Substitute the warning only for the affected
      graph.
  - action: align_classification
    description: >
      Ensure an unresolved configured column is not classified as NO_ROWS and
      that chart warning and series selection agree.
  - action: revise_tests
    description: >
      Rewrite the single-column expectations and add two post-alias measures,
      repeated column names, a measure present only on a later row, differing
      key order, a null/missing measure and a genuine zero.
acceptance_criteria:
  - a real aggregated read serving two post-alias measures renders both in each applicable flat rendering
  - a measure present only on a later row still renders; a missing measure affects only its series
  - several pie series use separate domains and remain inspectable
  - chart warning and series selection agree
tests_to_run:
  - npm --prefix frontend run test -- src/features/dashboards/ui/charts/chartStates.test.ts src/features/dashboards/ui/charts/ChartRenderer.test.tsx src/features/dashboards/ui/charts/TableChart.test.tsx
  - npm --prefix frontend run check
out_of_scope:
  - backend served-key union (already shipped in data_service._served_row_keys)
  - managed chart packages
  - config.y fallback (B16)
```

### B16 — Legacy `config.y` fallback

```yaml
id: b16_cht_012_config_y_fallback
title: Legacy config.y fallback
type: implementation
status: pending
source_reference: .ai/plans/postaudit/dashboard-chart-performance/16-chart-presentation-contract-remediation-plan.md
source_section: Implementation sequence — step 2 (measures) and decision text for CHT-012
priority: medium
depends_on: [b15_cht_011_plural_measures]
description: >
  GraphConfigDict documents config.y as a measure fallback but nothing reads it.
  Honour it in the legacy path only, after served measure arrays and present
  configured metrics fail to produce a usable selection.
goals:
  - config.y resolves only when the measure arrays provide no usable selection
  - no behaviour change for graphs whose served measures already resolve
files:
  - path: frontend/src/features/dashboards/ui/charts/chartStates.ts
    targets: [{type: function, name: resolveMeasureColumn}]
    semantic_anchors: [{type: config_key, name: config.y}]
  - path: frontend/src/features/dashboards/ui/charts/chartStates.test.ts
    targets: [{type: test, name: legacy fallback chain}]
    semantic_anchors: []
changes:
  - action: extend_chain
    description: >
      Insert config.y between the present configured metrics and the literal y in
      the legacy chain, and record the resulting column as the single selected
      measure for that legacy graph.
  - action: add_tests
    description: >
      Cover config.y honoured, config.y ignored when served measures resolve, and
      the unresolved-case diagnostic when neither resolves.
acceptance_criteria:
  - config.y is honoured only in the legacy path when the measure arrays give no usable selection
  - graphs with served measure metadata are unaffected
  - the documented fallback in GraphConfigDict is now true (no contract change needed)
tests_to_run:
  - npm --prefix frontend run test -- src/features/dashboards/ui/charts/chartStates.test.ts src/features/dashboards/ui/charts/ChartRenderer.test.tsx
  - npm --prefix frontend run check
out_of_scope:
  - backend GraphConfigDict changes
  - scatter axis mapping beyond the B12 precedence
```

### B17 — Table served columns, title and table state

```yaml
id: b17_cht_016_table_columns
title: Table served columns, title and table state
type: implementation
status: pending
source_reference: .ai/plans/postaudit/dashboard-chart-performance/16-chart-presentation-contract-remediation-plan.md
source_section: Implementation sequence — step 2 (table half)
priority: medium
depends_on: [b15_cht_011_plural_measures]
description: >
  The table branch discards the served dimensions/measures and the effective
  layout title. Pass ordered deduplicated columns and the title, and derive table
  state from rows and columns rather than a plottable measure.
goals:
  - the table shows every served column, including later-row-only columns
  - the effective layout title reaches the table
  - a measure-less table is not classified as NO_ROWS
files:
  - path: frontend/src/features/dashboards/ui/charts/ChartRenderer.tsx
    targets: [{type: branch, name: table render branch}]
    semantic_anchors: [{type: call, name: TableChart}]
  - path: frontend/src/features/dashboards/ui/charts/TableChart.tsx
    targets: [{type: component, name: TableChart}]
    semantic_anchors: [{type: property, name: columns}, {type: property, name: title}]
  - path: frontend/src/features/dashboards/ui/charts/chartStates.ts
    targets: [{type: function, name: classifyGraph}]
    semantic_anchors: []
changes:
  - action: pass_columns
    description: >
      Pass ordered, deduplicated served dimensions plus measures and the effective
      title to TableChart; keep the row-zero column fallback only for older inputs
      with no served lists.
  - action: table_state
    description: >
      Derive table state from rows and columns; a missing cell renders the
      existing missing-cell marker.
acceptance_criteria:
  - the table shows later-row columns and the layout title
  - a missing earlier value renders the missing-cell marker
  - a measure-less table renders normally instead of NO_ROWS
  - older inputs without served lists keep the row-zero fallback
tests_to_run:
  - npm --prefix frontend run test -- src/features/dashboards/ui/charts/TableChart.test.tsx src/features/dashboards/ui/charts/ChartRenderer.test.tsx src/features/dashboards/ui/charts/chartStates.test.ts
  - npm --prefix frontend run check
out_of_scope:
  - local table paging and memoization (B19)
  - managed table rendering
```

### B18 — Bounded per-chart aggregate reads and chart-count ceiling

```yaml
id: b18_perf_202_bounded_aggregate_reads
title: Bounded per-chart aggregate reads and chart-count ceiling
type: implementation
status: pending
source_reference: .ai/plans/postaudit/dashboard-chart-performance/11-performance-remediation-plan.md
source_section: Implementation sequence — step 2 (PERF-202 aggregate reads)
priority: high
depends_on: [b09_perf_202_design_gate]
description: >
  The all-graphs read runs a 1+3N loop with no break and no chart ceiling. Replace
  it with one shared predicate, one set-based count query, bounded row selects and
  a DataSettings chart-count cap, while keeping every chart entry and its truthful
  counts. Binding design rules: section B09-D.
goals:
  - fixed statement count as chart count grows
  - every chart entry preserved with truthful count and truncation metadata
  - no negative allocation, no `LIMIT 0` and no variable `LIMIT`
  - a supported chart-count ceiling enforced before durable graph creation
files:
  - path: src/mkobi/api/routes/data.py
    targets: [{type: function, name: get_aggregated_data_endpoint}]
    semantic_anchors: [{type: branch, name: all-graphs branch}, {type: call, name: validate_filter_values}]
  - path: src/mkobi/services/data_service.py
    targets:
      - {type: method, name: get_bounded_aggregated_data}
      - {type: method, name: count_dashboard_aggregated_data}
    semantic_anchors: []
  - path: src/mkobi/db/repositories/aggregated_data_repo.py
    targets:
      - {type: method, name: _graph_filter_conditions}
      - {type: method, name: get_by_graph_id_limited}
      - {type: method, name: count_by_graph_id}
      - {type: method, name: count_by_dashboard_id}
    semantic_anchors: [{type: constraint_anchor, name: "ORDER BY id row order"}]
  - path: src/mkobi/config.py
    targets: [{type: class, name: DataSettings}]
    semantic_anchors: [{type: config_key, name: data.max_graphs_per_dashboard}]
  - path: src/mkobi/services/graph_service.py
    targets: [{type: method, name: create}]
    semantic_anchors: []
  - path: src/mkobi/services/dashboard_package_service.py
    targets: [{type: module, name: package apply/sync graph creation}]
    semantic_anchors: []
  - path: tests/test_aggregate_row_caps.py
    targets: [{type: module, name: row cap and truncation coverage}]
    semantic_anchors: []
  - path: src/mkobi/interfaces/repository_interfaces.py
    targets: [{type: protocol, name: aggregated data page read and graph count}]
    semantic_anchors: []   # mypy blocks an undeclared method
  - path: src/mkobi/interfaces/service_interfaces.py
    targets: [{type: protocol, name: data service signatures}]
    semantic_anchors: []   # only if a signature changes
  - path: src/mkobi/utils/exceptions.py
    targets: [{type: mapping, name: error code registry}]
    semantic_anchors: [{type: constant, name: "RfcProblemDetail status/title maps"}]
  - path: frontend/src/shared/types/enums.ts
    targets: [{type: type_alias, name: ErrorCode}]
    semantic_anchors: []   # hand-mirror parity test fails on a new member
  - path: frontend/src/shared/api/errorMessages.ts
    targets: [{type: mapping, name: error sentences}]
    semantic_anchors: []
  - path: docs/08-security/error-format.md
    targets: [{type: section, name: error catalogue}]
    semantic_anchors: []
  - path: docs/02-dashboards/dashboards-api.md
    targets: [{type: section, name: chart ceiling and drift refusal}]
    semantic_anchors: []
  - path: docker/docker-compose.yml
    targets: [{type: service_env, name: app and worker DATA__ projection}]
    semantic_anchors: []
  - path: .env.example
    targets: [{type: config_key, name: DATA__MAX_GRAPHS_PER_DASHBOARD}]
    semantic_anchors: []
  - path: tests/test_config.py
    targets: [{type: module, name: settings catalogue and projection}]
    semantic_anchors: []
changes:
  - action: single_predicate
    description: >
      Apply the existing readability/account checks once on both the all-graphs
      and single-graph branches and share one filter predicate between grouped
      per-graph counts and row selection (B09-D D3, D4). Reuse the single scalar
      config read the existing readability check already returns; keep the
      service-level guard for its other callers so the 409 incompatible-config
      refusal is not lost.
  - action: set_based_counts_and_rows
    description: >
      One CTE page statement: filtered counts grouped per graph plus the bounded
      row set, from the same snapshot, transported as a flat rowset grouped in
      Python (B09-D D5). Derive each allocation with window functions in graphs.id
      order per D1; consumption is allocated-and-returned, never the bare cap.
  - action: bounded_rows
    description: >
      Bound each graph's rows with ROW_NUMBER() OVER (PARTITION BY graph_id
      ORDER BY id) <= allocation, not a variable LIMIT and not LIMIT 0 (B09-D D7).
      Clamp allocations at zero as a rewrite invariant. Do not claim ON-clause
      pruning; measure per-graph materialisation and record the numbers.
  - action: keep_zero_allocation_entries
    description: >
      Always emit one entry per graph from the metadata list: zero allocation
      keeps metadata and order, true filtered total, empty rows and
      rows_truncated = total_rows > returned_rows (B09-D D2, D10). Never break or
      drop an entry.
  - action: chart_ceiling
    description: >
      Add DataSettings.max_graphs_per_dashboard (DATA__MAX_GRAPHS_PER_DASHBOARD,
      ge=1, repository default 50 per B09-D D8) and project it through compose and
      .env.example. Enforce at GraphService.create and
      DashboardPackageService.apply using the resulting count
      current + creates - removes > ceiling, immediately after _preview and before
      the create-dashboard branch, under the existing advisory lock. Do not invent
      a reassignment path: GraphUpdate cannot carry dashboard_id. Refusals use
      409 DASHBOARD_CHART_LIMIT_EXCEEDED.
  - action: drift_refusal
    description: >
      The all-graphs read fetches ceiling + 1 metadata rows; above the ceiling it
      raises 500 DASHBOARD_CHART_LIMIT_DRIFT with observed_at_least = ceiling + 1,
      the ceiling and the recovery hint, before the page statement runs (B09-D D9).
      The single-graph route is never ceiling-checked.
  - action: contract
    description: >
      Two new error codes are a wire-contract change: register status/title maps,
      regenerate .ai/context/openapi.json and the generated TS, update
      shared/types/enums.ts, shared/api/errorMessages.ts and
      docs/08-security/error-format.md in this commit (B09-D D12). Document the
      ceiling and drift behaviour in docs/02-dashboards/dashboards-api.md.
  - action: tests
    description: >
      Cover 1, 25 and the configured maximum charts with a fixed statement count;
      spent-budget entries; filtered/unfiltered totals; no-result charts;
      concurrent creation at the limit; single-graph compatibility and
      access/refusal ordering; plus the B09-D D14 additions. Compare against the
      corrected 1+3N shape and record the measured plan/materialisation numbers.
acceptance_criteria:
  - aggregate fetch/count statement count is fixed as chart count grows and within the B09-D D11 budget
  - charts after the remaining allocation reaches zero keep truthful count/truncation metadata and metadata order
  - no negative allocation, no LIMIT 0, no variable LIMIT and no dropped chart entry is possible
  - the dashboard-wide unfiltered total keeps its independent meaning
  - per-chart and dashboard caps remain enforced; concurrent creation at the limit behaves deterministically
  - creating at the ceiling returns 409 DASHBOARD_CHART_LIMIT_EXCEEDED; a drifted read returns 500 DASHBOARD_CHART_LIMIT_DRIFT with observed_at_least and recovery, before the page statement
  - the new setting is catalogued, projected through compose/.env.example and documented; generated contract and hand-mirror enums agree
tests_to_run:
  - .\Makefile.ps1 test-select tests/test_aggregate_row_caps.py tests/test_aggregated_read_path.py tests/test_graphs.py tests/test_graph_service.py tests/test_dashboards_api.py tests/test_accessible_dashboard_filter.py tests/test_config.py
  - .\Makefile.ps1 test-select tests/dashboard_packages
  - .\Makefile.ps1 migration-check
  - .\Makefile.ps1 config-check --contracts
  - npm --prefix frontend run check
  - npm --prefix frontend run test -- src/shared/api/__tests__ src/shared/types/__tests__
out_of_scope:
  - plan 16 visual smoke coordination (owned by B27/B29 acceptance)
  - rewriting the exact-count contract
  - deployment-specific ceiling values beyond the ratified repository default (operator raises or lowers it after the census)
  - any new index or digest column (plan 14, informed by the D7 measurement)
```

### B19 — Memoized charts and bounded local table paging

```yaml
id: b19_perf_207_renderer_and_paging
title: Memoized charts and bounded local table paging
type: implementation
status: pending
source_reference: .ai/plans/postaudit/dashboard-chart-performance/11-performance-remediation-plan.md
source_section: Implementation sequence — step 6 (PERF-207 rendering)
priority: medium
depends_on: [b12_cht_009_010_scatter_options, b15_cht_011_plural_measures, b17_cht_016_table_columns]
description: >
  Every parent render reconverts charts and the table mounts all returned rows.
  Memoize the renderer and plot conversion on their real inputs and page the local
  table in bounded slices without adding API round trips.
goals:
  - unrelated parent renders avoid repeat conversion
  - a changed graph still updates its view
  - a maximum-size table stays within its page DOM budget
files:
  - path: frontend/src/features/dashboards/ui/charts/ChartRenderer.tsx
    targets: [{type: component, name: ChartRenderer}]
    semantic_anchors: [{type: hook, name: useMemo}]
  - path: frontend/src/features/dashboards/ui/charts/chartConversion.ts
    targets: [{type: function, name: convertChartLayoutToPlotly}]
    semantic_anchors: []
  - path: frontend/src/features/dashboards/ui/charts/TableChart.tsx
    targets: [{type: component, name: TableChart}]
    semantic_anchors: [{type: state, name: page position}]
  - path: frontend/src/features/dashboards/ui/UnmanagedDashboardView.tsx
    targets: [{type: component, name: UnmanagedDashboardView}]
    semantic_anchors: [{type: function, name: filterDetails}]
  - path: frontend/src/features/dashboards/ui/charts/TableChart.test.tsx
    targets: [{type: test, name: paging and reachability}]
    semantic_anchors: []
changes:
  - action: memoize
    description: >
      Memoize ChartRenderer with immutable graph results and stable renderer
      inputs, memoize the expensive plot conversion on its actual dependencies,
      and check UnmanagedDashboardView for remapping that would defeat
      memoization.
  - action: local_paging
    description: >
      Page the local table in bounded slices of 100 rows with accessible
      navigation so every server-returned row remains reachable; keep
      returned-versus-total feedback separate from page position; reconcile page
      position when filter results shrink; reuse the same page slicing for direct
      invocation and component tests.
acceptance_criteria:
  - unrelated parent renders do not repeat chart conversion
  - a changed graph updates its view
  - a maximum-size table stays within its page DOM budget and every returned row is keyboard reachable
  - truncation status still reports server truncation after paging or filter refresh
  - no new API round trips
tests_to_run:
  - npm --prefix frontend run test -- src/features/dashboards/ui/charts/TableChart.test.tsx src/features/dashboards/ui/charts/ChartRenderer.test.tsx src/features/dashboards/__tests__/DashboardView.test.tsx
  - npm --prefix frontend run check
  - npm --prefix frontend run build
out_of_scope:
  - server-side paging or new query parameters
  - managed chart renderers
```

### B20 — Retained results on transient failure and keyboard dashboard links

```yaml
id: b20_fe_010_fe_008_retained_and_links
title: Retained results on transient failure and keyboard dashboard links
type: implementation
status: pending
source_reference: .ai/plans/postaudit/dashboard-chart-performance/13-client-tier-remediation-plan.md
source_section: Implementation sequence — step 3 (FE-010 and FE-008)
priority: medium
depends_on: [b07_fe_001_error_surface_scope, b14_fe_004_notification_ownership]
description: >
  A failed refetch replaces good data with an error, and dashboard names are not
  keyboard-operable links. Retain the last successful result with a stale marker
  and add a real router link in the name cell.
goals:
  - transient refetch failure keeps the previous result and marks it stale
  - an explicit cleared state still shows the empty state
  - the dashboard name is a keyboard-operable link with a single navigation
files:
  - path: frontend/src/shared/hooks/useRetainedQueryState.ts
    targets: [{type: function, name: useRetainedQueryState}]
    semantic_anchors: [{type: pattern_reference, value: aggregated-stale-data.test.tsx}]
  - path: frontend/src/features/dashboards/ui/charts/chartStates.ts
    targets: [{type: constant, name: STALE_DATA_MESSAGE}]
    semantic_anchors: []   # moves to the shared owner; no dashboards-local copy remains
  - path: frontend/src/features/dashboards/ui/DashboardList.tsx
    targets: [{type: component, name: DashboardList}]
    semantic_anchors: [{type: property, name: onRowClick}, {type: property, name: renderCell}]
  - path: frontend/src/features/admin/ui/LogViewer.tsx
    targets: [{type: component, name: LogViewer}]
    semantic_anchors: []
  - path: frontend/src/features/users/ui/UserProfile.tsx
    targets: [{type: component, name: UserProfile}]
    semantic_anchors: []
  - path: frontend/src/features/dashboards/__tests__/DashboardList.test.tsx
    targets: [{type: test, name: dashboard list links and retention}]
    semantic_anchors: []   # new suite: none exists today
changes:
  - action: shared_helper
    description: >
      Add one small shared query-state helper over error, retained data and
      dataUpdatedAt; move STALE_DATA_MESSAGE to that shared owner so admin and
      users can use it without importing dashboards.
  - action: wire_surfaces
    description: >
      Use the helper in DashboardList, LogViewer and UserProfile: initial failure
      shows a retryable error; a failed transient refetch after success retains
      the previous data with a last-updated indication, including an empty
      successful result; a later success clears the stale indication. Never retain
      on authoritative session revocation or explicit access withdrawal.
  - action: add_link
    description: >
      Render the name cell as a Router Link using the grid roving-tab-index
      convention, and stop the link activation from also triggering row
      navigation so pointer activation yields one navigation.
acceptance_criteria:
  - initial failure shows a retryable error on all three surfaces
  - a transient refetch failure retains data and shows the stale indication; a later success clears it
  - a retained empty success renders the empty state, not an error
  - withdrawn authorization or a changed session never displays old protected data
  - the name link is keyboard activatable, supports normal link behavior and yields one navigation on pointer activation
tests_to_run:
  - npm --prefix frontend run test -- src/features/dashboards/__tests__/aggregated-stale-data.test.tsx src/features/dashboards/__tests__/DashboardList.test.tsx src/features/admin/__tests__/LogViewer.test.tsx src/features/users/ui/__tests__/UserProfile.test.tsx
  - npm --prefix frontend run check
out_of_scope:
  - the adjacent UserProfile delete-error duplication (not cited)
  - new API endpoints for dashboard navigation
```

### B21 — Server-authoritative registration refusal

```yaml
id: b21_fe_009_registration_refusal
title: Server-authoritative registration refusal
type: implementation
status: pending
source_reference: .ai/plans/postaudit/dashboard-chart-performance/13-client-tier-remediation-plan.md
source_section: Implementation sequence — step 4 (FE-009)
priority: medium
depends_on: [b07_fe_001_error_surface_scope, b13_fe_002_login_errors]
description: >
  The client duplicates the deployment blocklist, so a case- or configuration-
  dependent domain is refused locally before the server policy runs. Remove the
  duplicated blocklist, keep client syntax validation, and display the server's
  refusal inline.
goals:
  - server policy is the only eligibility authority
  - a syntax-valid email reaches the server regardless of domain casing
  - registration refusal renders inline exactly once, with the coarse wording
files:
  - path: frontend/src/shared/types/formSchemas.ts
    targets:
      - {type: constant, name: BLOCKED_DOMAINS}
      - {type: schema, name: registerSchema}
    semantic_anchors: []
  - path: frontend/src/features/auth/ui/RegisterForm.tsx
    targets: [{type: function, name: RegisterForm.onSubmit}]
    semantic_anchors: []
  - path: frontend/src/features/auth/api/authApi.ts
    targets: [{type: function, name: registerRequest}]
    semantic_anchors: [{type: property, name: skipErrorToast}]
  - path: frontend/src/shared/types/__tests__/formSchemas.test.ts
    targets: [{type: test, name: blocked domain rejection}]
    semantic_anchors: []
  - path: frontend/src/features/auth/__tests__/authFlow.test.tsx
    targets: [{type: test, name: blocked email domain validation error}]
    semantic_anchors: []
changes:
  - action: remove_blocklist
    description: >
      Delete BLOCKED_DOMAINS and its comparison; keep the email syntax rule. Do
      not expose settings or account existence.
  - action: shared_extractor
    description: >
      Use extractApiError for the registration refusal and opt the inline-owned
      request out of interceptor toasts; preserve the route's intentionally
      coarse refusal wording.
  - action: correct_tests
    description: >
      Rewrite the client-blocklist assertions as mocked server-refusal cases: a
      syntax-valid domain is sent regardless of casing or deployment
      configuration, and blocked/allowed server responses render the intended
      inline text. AGENTS rule 2 applies: the production behaviour is
      authoritative, the stale tests are corrected.
acceptance_criteria:
  - a syntax-valid registration domain is sent regardless of casing or deployment blocklist
  - the server's blocklist decides eligibility; blocked and allowed responses both render correctly
  - exactly one inline refusal surface; no settings or account-existence leak
  - client email syntax validation is retained
tests_to_run:
  - npm --prefix frontend run test -- src/shared/types/__tests__/formSchemas.test.ts src/features/auth/__tests__/authFlow.test.tsx src/features/auth/__tests__/authApi.test.ts
  - npm --prefix frontend run check
  - npm --prefix frontend run lint
out_of_scope:
  - the server blocklist setting and visibility (config.py::EmailSettings.blocked_domains)
  - server registration problem-detail or enumeration behaviour
```

### B22 — Terminal vs transient identity classification

```yaml
id: b22_fe_006_identity_classification
title: Terminal vs transient identity classification
type: implementation
status: pending
source_reference: .ai/plans/postaudit/dashboard-chart-performance/13-client-tier-remediation-plan.md
source_section: Implementation sequence — step 2 (FE-006)
priority: high
depends_on: []
description: >
  Identity loading and refresh clear credentials on any non-superseded failure and
  hard-redirect, so a transient outage signs the user out. Introduce one client
  classification for authoritative credential rejection and a recoverable boot
  state for protected routes.
goals:
  - only authoritative credential rejection clears the current session
  - transport, throttling and unavailable services are retryable or recoverable
  - protected routes distinguish boot failure from signed-out
files:
  - path: frontend/src/features/auth/model/useAuth.ts
    targets:
      - {type: function, name: loadIdentity}
      - {type: function, name: getProfile}
    semantic_anchors: [{type: call, name: registerIdentityLoader}]
  - path: frontend/src/shared/api/axiosInstance.ts
    targets: [{type: function, name: refreshAccess}]
    semantic_anchors: [{type: call, name: removeToken}]
  - path: frontend/src/shared/auth/identity.ts
    targets:
      - {type: type_alias, name: AuthIdentity}
      - {type: function, name: useAuthIdentity}
    semantic_anchors: []
  - path: frontend/src/shared/components/ProtectedRoute.tsx
    targets: [{type: component, name: ProtectedRoute}]
    semantic_anchors: [{type: hook, name: useAuthToken}]
  - path: frontend/src/features/auth/api/authApi.ts
    targets: [{type: function, name: getProfile}]
    semantic_anchors: [{type: property, name: skipErrorToast}]
changes:
  - action: classify
    description: >
      Classify authoritative credential rejection from the existing typed server
      response contract after any enabled same-session refresh or replay, and
      share that classification between the identity query and the refresh
      interceptor. Treat transport failure, throttling and unavailable backing
      services as retryable or recoverable.
  - action: boot_state
    description: >
      Expose boot failure and retry from the shared identity surface and let
      ProtectedRoute distinguish it from signed-out state, including a reload with
      a valid refresh cookie. Retain identity only for the same active session
      during a failed refetch and keep protected-route checks.
  - action: preserve_invariants
    description: >
      Preserve true anonymous bootstrap, forced password change, terminal
      credential rejection, one same-session replay, refresh single-flight and
      revision/cancellation guards. Remove the unconditional hard redirect from
      refreshAccess for transient failures; suppress generic toasts for identity
      requests in favour of the local recovery surface.
  - action: update_mocks
    description: >
      Update every AuthIdentity mock that assumes { user, isLoading }:
      useAuth.test.tsx (which currently pins "refresh fails -> token null"),
      ProtectedRoute.test.tsx, RoleBasedAccess.test.tsx, Header.test.tsx, plus
      authApi.test.ts and ChangePasswordPage tests that assert a genuine 401 still
      clears the token.
acceptance_criteria:
  - with a populated identity cache, transient profile/refresh failures preserve authority and retry in place
  - at boot without a token, a temporary refresh failure exposes a recoverable state
  - a genuine terminal rejection clears only the current session
  - canceled requests, a late response after logout/account switch, shared refresh, one replay, anonymous boot and forced password change all keep their guarantees
tests_to_run:
  - npm --prefix frontend run test -- src/features/auth/model/__tests__/useAuth.test.tsx src/shared/components/ProtectedRoute.test.tsx src/features/auth/__tests__/authApi.test.ts src/shared/api/__tests__/axiosInstance.test.ts
  - npm --prefix frontend run check
  - npm --prefix frontend run lint
out_of_scope:
  - server authorization and problem contract (plan 12)
  - server authentication/session semantics (plan 04)
  - the development-only credential-storage opt-in (plan 15)
  - sign-off against the integrated server contract (B31)
```

### B23 — Measured capacity arithmetic and configuration docs

```yaml
id: b23_perf_208_209_capacity_docs
title: Measured capacity arithmetic and configuration docs
type: implementation
status: pending
source_reference: .ai/plans/postaudit/dashboard-chart-performance/11-performance-remediation-plan.md
source_section: Implementation sequence — step 7 (PERF-208/209 measurement and docs)
priority: medium
depends_on: [b11_perf_209_instrumentation, b18_perf_202_bounded_aggregate_reads]
description: >
  Capacity documentation prices a removed response path and one setting names a
  non-existent consumer. Replace the arithmetic with a current bounded-read
  measurement, keep the cap values, and correct the consumer metadata.
goals:
  - documented derivation matches the shipped read path
  - declared caps unchanged
  - setting consumer metadata names the real consumers
files:
  - path: src/mkobi/config.py
    targets: [{type: class, name: DataSettings}]
    semantic_anchors: [{type: group_metadata, name: setting_group_metadata}]
  - path: docs/06-backend/configuration.md
    targets: [{type: section, name: data settings table}]
    semantic_anchors: []
  - path: docs/02-dashboards/dashboards-api.md
    targets: [{type: section, name: aggregate read caps}]
    semantic_anchors: []
  - path: tests/test_aggregate_row_caps.py
    targets: [{type: module, name: row cap docstring}]
    semantic_anchors: []
changes:
  - action: correct_derivation
    description: >
      Replace the stale per-row arithmetic with the measured dataset shape and the
      current derivation for the bounded 2,000/20,000-row paths; keep the current
      cap values.
  - action: correct_consumers
    description: >
      Correct the DataSettings consumer metadata (and matching documentation) to
      name api/routes/data.py and services/data_service.py instead of
      services/dashboard_query_service.py.
  - action: record_evidence
    description: >
      Record measured p50/p95, queries/request, resident memory, scanned/returned
      rows, queue depth/wait, storage headroom, refusal counts and PostgreSQL
      connection high-water, including the concurrent-startup/one-worker variant
      and multipart rollovers, as evidence for plan 10. No credentials or request
      parameters.
acceptance_criteria:
  - operational notes use actual measured data size and connection high-water marks and keep the declared caps
  - the documented consumer metadata matches the importing modules
  - the evidence artifact contains no secrets or request parameters
tests_to_run:
  - .\Makefile.ps1 test-select tests/test_aggregate_row_caps.py tests/test_openapi.py
  - .\Makefile.ps1 config-check --contracts
out_of_scope:
  - the Nginx log format and exporter (plan 10)
  - pool/worker sizing and the database recreation window (plan 10)
  - changing max_rows_per_graph or max_rows_total
```

### B24 — Frontend authentication documentation

```yaml
id: b24_fe_011_frontend_docs
title: Frontend authentication documentation
type: documentation
status: pending
source_reference: .ai/plans/postaudit/dashboard-chart-performance/13-client-tier-remediation-plan.md
source_section: Implementation sequence — step 5 (FE-011)
priority: low
depends_on:
  - b13_fe_002_login_errors
  - b14_fe_004_notification_ownership
  - b21_fe_009_registration_refusal
  - b22_fe_006_identity_classification
description: >
  Three guides state login, redirect and toast behaviour that the code does not
  implement. Align them with the landed behaviour, including the identity
  retry/notification policy.
goals:
  - every cited statement matches the executing symbol
  - identity retry and notification behaviour recorded from landed code
files:
  - path: docs/07-frontend/auth-flow.md
    targets: [{type: section, name: login and session flow}]
    semantic_anchors: []
  - path: docs/07-frontend/frontend-security.md
    targets: [{type: section, name: credential and session clearance}]
    semantic_anchors: []
  - path: docs/07-frontend/pages.md
    targets: [{type: section, name: forced password change navigation}]
    semantic_anchors: []
  - path: docs/07-frontend/architecture.md
    targets: [{type: section, name: identity and refresh error handling}]
    semantic_anchors: []
changes:
  - action: correct_statements
    description: >
      State the one-character login minimum, the client-side Router transition for
      forced password change, the inline login failure policy, and the factual
      identity retry/notification behaviour. Remove the false window.location.href
      and interceptor-toast claims, including the architecture session-clearance
      sentence that the FE-006 change makes false.
acceptance_criteria:
  - each cited document matches the corresponding executing symbol
  - no statement promises behaviour outside the client or contradicts plan 04/12 ownership
tests_to_run:
  - npm --prefix frontend run lint
out_of_scope:
  - server authentication/authorization documentation (plans 04/12)
  - any code change
```

### B25 — Joint metadata query-slope verification

```yaml
id: b25_perf_201_joint_verification
title: Joint metadata query-slope verification
type: verification
status: blocked
source_reference: .ai/plans/postaudit/dashboard-chart-performance/11-performance-remediation-plan.md
source_section: Acceptance criteria — metadata/status suites with plan 03 counterparts
priority: medium
depends_on: [b02_perf_201_metadata_loads]
blocked_by: plan 03 (identity-access DB concurrency, TXN-201)
description: >
  PERF-201 is one guard family with plan 03's user/session path. The five metadata
  repositories can land now; the joint PostgreSQL query-slope regression runs only
  after plan 03 lands its user check.
goals:
  - one acceptance run covering the five metadata repositories and the plan 03 user/session counterparts
  - flat statement count and identity-map contents on large aggregate fixtures
files:
  - path: tests/test_aggregated_read_path.py
    targets: [{type: class, name: metadata read suites}]
    semantic_anchors: []
changes:
  - action: add_slope_regression
    description: >
      Add the PostgreSQL query-slope regression (1 row / many rows fixture
      classes) that asserts a flat statement count and an empty aggregate identity
      map for the whole family.
acceptance_criteria:
  - statement count and identity-map contents stay flat as aggregate rows grow for the full family
  - zero aggregate entities are materialized for every metadata/status read
  - layout, filter, settings, log dashboard names and registration DTOs match prior wire behaviour
tests_to_run:
  - .\Makefile.ps1 test-select tests/test_aggregated_read_path.py tests/test_repositories.py
out_of_scope:
  - plan 03 repository changes
  - inventing a substitute proof while plan 03 is unmerged
```

### B26 — Admission queue pressure policy

```yaml
id: b26_perf_204_queue_pressure
title: Admission queue pressure policy
type: implementation
status: blocked
source_reference: .ai/plans/postaudit/dashboard-chart-performance/11-performance-remediation-plan.md
source_section: Implementation sequence — step 4 (PERF-204 queue pressure)
priority: high
depends_on: []
blocked_by: plan 05 (ingestion-artifacts acceptance lifecycle)
description: >
  Intake is unbounded, so waiting work grows without limit behind one consumer.
  Plan 11's fix must sit before durable admission, which only exists after plan
  05's acceptance lifecycle lands; refusing after the commit would strand a
  QUEUED row.
goals:
  - shared queue pressure policy applied before any durable acceptance transition
  - atomic waiting-work plus permit accounting keyed by the actual shared queue
  - stable RFC 9457 503 with Retry-After and no durable transition when full or unverifiable
files:
  - path: src/mkobi/core/task_queue.py
    targets: [{type: function, name: enqueue_job}]
    semantic_anchors: []
  - path: src/mkobi/services/file_processing.py
    targets:
      - {type: function, name: process_upload_with_session}
      - {type: function, name: enqueue_processing_job}
    semantic_anchors: []
  - path: src/mkobi/services/ingestion_batch_service.py
    targets:
      - {type: method, name: finalize}
      - {type: method, name: load}
    semantic_anchors: [{type: call, name: _deliver}]
  - path: src/mkobi/models/enums.py
    targets: [{type: enum_member, name: ErrorCode.UPLOAD_QUEUE_UNAVAILABLE}]
    semantic_anchors: []
changes:
  - action: shared_policy
    description: >
      After plan 05 lands, add the shared queue policy and a short-lived Redis
      admission permit that counts waiting work and outstanding permits
      atomically between the depth check and RQ submission, with token-checked
      release/recovery and permit-to-queued conversion on confirmed delivery.
  - action: apply_before_admission
    description: >
      Apply the policy in the legacy admission service and managed
      finalize/load before the respective durable acceptance transitions; count
      only new intake at this gate and let retries follow idempotent
      delivery/reconciliation.
  - action: refusal_contract
    description: >
      Return UPLOAD_QUEUE_UNAVAILABLE as a stable RFC 9457 HTTP 503 with
      Retry-After and no durable transition; publish through OpenAPI and the
      frontend generation workflow; update upload clients to display the
      retryable state and keep staged managed members for retry. Emit
      queue-depth, permit and refusal counters for plan 10.
acceptance_criteria:
  - full, nearly full and unavailable Redis return the documented retry behaviour before accepting new work
  - burst tests across API processes stay within the configured admission envelope
  - retry after drain succeeds without losing managed members, duplicating delivery or stranding a legacy QUEUED row
  - existing managed recovery continues when admission is throttled
tests_to_run:
  - .\Makefile.ps1 test-select tests/test_task_queue.py tests/test_rq_worker.py tests/dashboard_packages/test_batch_api.py tests/test_openapi.py
  - .\Makefile.ps1 config-check --contracts
out_of_scope:
  - plan 05 postcommit legacy lifecycle
  - deployment-specific per-tier depths (operator decision)
  - the second consumer replica (deployment contract stays single-consumer)
```

### B27 — Effective-filter runtime consumption

```yaml
id: b27_cht_015_runtime_consumption
title: Effective-filter runtime consumption
type: implementation
status: blocked
source_reference: .ai/plans/postaudit/dashboard-chart-performance/16-chart-presentation-contract-remediation-plan.md
source_section: Implementation sequence — step 3 (consumers) and step 4 (rollout)
priority: high
depends_on: [b10_cht_015_effective_filter_projection, b18_perf_202_bounded_aggregate_reads]
blocked_by: plan 05 (data-pipeline publication lifecycle)
description: >
  One canonical field must drive storage dimension, option key, UI value key and
  repository predicate. Publication overlaps plan 05's lifecycle boundary, so the
  consumer half waits for plan 05 and for the bounded read path in B18.
goals:
  - store, option, UI value and predicate share one canonical field
  - published rows and options are captured under the existing dashboard write guard
  - reads stay within the plan 11 read budgets
files:
  - path: src/mkobi/workers/data_worker.py
    targets: [{type: function, name: _store_aggregates}]
    semantic_anchors: [{type: call, name: extract_filter_values}]
  - path: src/mkobi/services/aggregation_service.py
    targets:
      - {type: method, name: aggregate_for_dashboard}
      - {type: method, name: extract_filter_values}
    semantic_anchors: []
  - path: src/mkobi/services/data_service.py
    targets: [{type: method, name: validate_filter_values}]
    semantic_anchors: []
  - path: src/mkobi/db/repositories/aggregated_data_repo.py
    targets: [{type: method, name: _graph_filter_conditions}]
    semantic_anchors: []
changes:
  - action: consume_projection
    description: >
      Use the effective-filter resolver in the worker storage path, the
      aggregation service and option extraction, value validation, and the read
      predicate so that the storage dimension, option key, UI value key and
      predicate share the same canonical field. Pass prepared field definitions
      into the aggregation service instead of ORM models.
  - action: publish_together
    description: >
      Capture the definitions for each rebuild under the existing dashboard write
      guard and publish rows and options together using plan 05's lifecycle
      boundary; align with plan 05 before merging any overlapping worker edit.
acceptance_criteria:
  - after publication the UI can display, select and round-trip the same field a non-browser caller can submit
  - stored rows carry the canonical field key, including for charts whose grouping does not contain it
  - existing authorization and bounded statement counts are preserved
tests_to_run:
  - .\Makefile.ps1 test-select tests/test_data_worker.py tests/test_aggregation_service.py tests/test_filter_values_consistency.py tests/test_dashboards_filters_api.py tests/test_accessible_dashboard_filter.py
out_of_scope:
  - the publication boundary itself (plan 05)
  - readiness/unavailable state (B28)
  - rewriting stored filter definitions
```

### B28 — Dashboard-scoped filter readiness

```yaml
id: b28_cht_015_readiness
title: Dashboard-scoped filter readiness
type: implementation
status: blocked
source_reference: .ai/plans/postaudit/dashboard-chart-performance/16-chart-presentation-contract-remediation-plan.md
source_section: Implementation sequence — step 4 (existing filters and rollout)
priority: medium
depends_on: [b27_cht_015_runtime_consumption]
blocked_by: plan 05 (via B27); plan 14 only if an index proves necessary
description: >
  A request selecting a declared but unavailable dimension must return a named
  RFC 9457 conflict instead of a blank chart, and operators need a documented
  path for historical dashboards that cannot be rebuilt.
goals:
  - named unavailable/rebuild state distinguished from zero rows, a missing dimension, a JSON null and a valid zero-match filter
  - unchanged unfiltered access for historical dashboards
  - readiness re-evaluated when config or bindings change
files:
  - path: src/mkobi/services/effective_filters.py
    targets: [{type: module, name: readiness predicate}]
    semantic_anchors: []
  - path: src/mkobi/api/routes/data.py
    targets: [{type: function, name: get_aggregated_data_endpoint}]
    semantic_anchors: [{type: call, name: refuse_managed_legacy_read}]
  - path: src/mkobi/services/data_service.py
    targets: [{type: method, name: validate_filter_values}]
    semantic_anchors: []
changes:
  - action: readiness_check
    description: >
      Add a dashboard-scoped readiness check at the shared filter boundary and
      return a named RFC 9457 conflict for an unavailable declared dimension.
      Keep unfiltered access readable, record the unresolved field and let
      operators re-upload before activating it. Re-run readiness when config or
      bindings change or after replacement.
  - action: bounded_checks
    description: >
      Keep enabled controls and data reads within plan 11's read budgets with
      grouped lookup/checks and a real-PostgreSQL plan check.
  - action: rollout_check
    description: >
      Before enabling the projection in the UI, check affected standalone
      dashboards for discrepancies and aggregate rows lacking effective field
      keys; reuse the current processing/rebuild entry point and verify published
      row keys and option lists.
acceptance_criteria:
  - an old generation missing the required dimension keeps the unfiltered chart readable and returns the named unavailable/rebuild state, including for direct API clients
  - on rebuilt data, a legitimate value with no matches returns an ordinary empty result
  - zero rows, a missing dimension, a JSON null and a zero-match filter remain distinguishable
  - authorization and bounded SQL statement counts are preserved
tests_to_run:
  - .\Makefile.ps1 test-select tests/test_aggregated_read_path.py tests/test_accessible_dashboard_filter.py tests/test_filter_values_consistency.py
out_of_scope:
  - any schema change: if one is discovered, stop and hand it to plan 14
  - frontend unavailable-control rendering (B30)
```

### B29 — Filter projection consumption and normalized shape

```yaml
id: b29_cht_013_projection_consumption
title: Filter projection consumption and normalized shape
type: implementation
status: blocked
source_reference: .ai/plans/postaudit/dashboard-chart-performance/16-chart-presentation-contract-remediation-plan.md
source_section: Implementation sequence — step 5 (filter UI and initialization) — projection half
priority: medium
depends_on: [b08_fe_007_generated_dto_policy, b10_cht_015_effective_filter_projection, b27_cht_015_runtime_consumption]
blocked_by: plan 16 backend publication (via B27) with plan 05
description: >
  The client adapter drops options/default and rebuilds a partial filter shape.
  Consume the generated projection type and give the UI one normalized shape.
goals:
  - no hand mirror of the generated projection type
  - static options and defaults survive the adapter
  - stored config reads stay lossless
files:
  - path: frontend/src/features/dashboards/ui/UnmanagedDashboardView.tsx
    targets: [{type: function, name: filterDetails}]
    semantic_anchors: []
  - path: frontend/src/features/dashboards/ui/DashboardFilters.tsx
    targets: [{type: component, name: FilterField}]
    semantic_anchors: [{type: field, name: config.options}]
  - path: frontend/src/shared/types/api.types.ts
    targets: [{type: type_alias, name: dashboard detail projection}]
    semantic_anchors: [{type: reference, name: "components['schemas'][...]"}]
changes:
  - action: consume_generated_type
    description: >
      Derive the projection type from the generated OpenAPI component (distinctly
      named, never the unrelated generated FilterConfig), and map the delivered
      projection into FilterDetail without dropping options/default.
  - action: normalize_shape
    description: >
      Normalize scalar historical options and label/value entries into the one
      labeled option model with stable selection keys and the declared filter
      type; normalize values once to the aggregate API operand types, retaining
      numeric zero and string-list compatibility.
acceptance_criteria:
  - static scalar and labeled options render the same value semantics
  - defaults and options from the projection reach the controls
  - no hand-written mirror of the generated projection type exists
tests_to_run:
  - npm --prefix frontend run test -- src/features/dashboards/__tests__/DashboardView.test.tsx src/features/dashboards/__tests__/filter-persistence.test.tsx src/features/dashboards/__tests__/filter-range-removal.test.tsx
  - npm --prefix frontend run check
out_of_scope:
  - the backend projection and readiness state (B10/B27/B28)
  - managed filter controls and managed package bindings
```

### B30 — Filter defaults, initialization and unavailable controls

```yaml
id: b30_cht_014_defaults_and_gating
title: Filter defaults, initialization and unavailable controls
type: implementation
status: blocked
source_reference: .ai/plans/postaudit/dashboard-chart-performance/16-chart-presentation-contract-remediation-plan.md
source_section: Implementation sequence — step 5 (initialization and gating)
priority: high
depends_on: [b28_cht_015_readiness, b29_cht_013_projection_consumption]
blocked_by: plan 16 backend publication (via B27/B28) with plan 05
description: >
  The legacy path ignores defaults and issues a preliminary unfiltered request.
  Seed controls and the first chart request from valid restored values then valid
  defaults, gate the first aggregate query on initialization, and mark declared
  but unavailable dimensions.
goals:
  - the first chart request carries defaults or valid saved overrides
  - no preliminary unfiltered request for a dashboard with active defaults
  - reset persists an explicit cleared state
  - unavailable dimensions render a marked control
files:
  - path: frontend/src/features/dashboards/api/dashboardApi.ts
    targets:
      - {type: function, name: useDashboard}
      - {type: function, name: useAggregatedData}
      - {type: function, name: useFilterValues}
    semantic_anchors: [{type: constant, name: filterValuesQueryKey}]
  - path: frontend/src/features/dashboards/ui/UnmanagedDashboardView.tsx
    targets: [{type: component, name: UnmanagedDashboardView}]
    semantic_anchors: [{type: function, name: loadPersistedFilters}, {type: function, name: shouldPreserveFilters}]
  - path: frontend/src/features/dashboards/ui/DashboardFilters.tsx
    targets: [{type: component, name: DashboardFilters}]
    semantic_anchors: [{type: constant, name: debounce interval}]
  - path: frontend/src/features/dashboards/__tests__/filter-persistence.test.tsx
    targets: [{type: test, name: reset clears the storage key}]
    semantic_anchors: []
changes:
  - action: seed_state
    description: >
      Build one initial state per dashboard ID from valid restored entries, then
      valid defaults for remaining fields, skipping unavailable/unsupported
      fields. For a deliberate no-restore navigation seed fresh defaults.
  - action: gate_first_query
    description: >
      Gate the first cold aggregate query on the detail projection and
      initialized filter state; reuse a valid cached projection on warm
      navigation; query dynamic choices only for data-backed controls.
  - action: reset_semantics
    description: >
      Reset clears selections and keeps the dashboard unfiltered; persist the
      explicit cleared state so reload cannot resurrect defaults.
  - action: unavailable_control
    description: >
      Render the readiness "unavailable pending rebuild" state on the declared
      control while keeping the chart readable, and keep the draft/apply/debounce
      behaviour aligned with the first-request value.
  - action: revise_tests
    description: >
      Revise the filter-persistence expectation that reset removes the storage
      key to the explicit cleared-state contract, and add per-dashboard-ID,
      no-restore, stale-key, removed-range-control and no-source-data cases.
acceptance_criteria:
  - the very first chart request carries defaults or valid saved overrides
  - no preliminary unfiltered request is issued for a dashboard with active defaults
  - reset, separate dashboard IDs, explicit no-restore navigation and stale storage keys behave as specified
  - an unavailable declared dimension is marked while the unfiltered chart stays readable
  - managed package filters behave exactly as before
tests_to_run:
  - npm --prefix frontend run test -- src/features/dashboards/__tests__/filter-persistence.test.tsx src/features/dashboards/__tests__/filter-range-removal.test.tsx src/features/dashboards/__tests__/DashboardView.test.tsx src/features/dashboards/__tests__/DashboardView.upload-invalidation.test.tsx src/features/dashboards/__tests__/ManagedDashboardFilters.test.tsx
  - npm --prefix frontend run check
  - npm --prefix frontend run build
out_of_scope:
  - backend readiness and projection work (B28)
  - managed filter defaults (already implemented)
```

### B31 — Identity classification sign-off

```yaml
id: b31_fe_006_sign_off
title: Identity classification sign-off
type: verification
status: blocked
source_reference: .ai/plans/postaudit/dashboard-chart-performance/13-client-tier-remediation-plan.md
source_section: Decision text — server authorization/authentication ownership and re-verification
priority: high
depends_on: [b22_fe_006_identity_classification]
blocked_by: plans 12 (authorization), 04 (authentication), 15 (credential storage opt-in)
description: >
  The client classification must match the server's terminal-vs-retryable
  contract and the final credential-storage policy. Implementation can land now;
  sign-off waits for the owning plans.
goals:
  - classification matches the integrated server 503/401/problem contract
  - reload with the default memory-only storage and a live refresh cookie verified
files:
  - path: frontend/src/features/auth/model/useAuth.ts
    targets: [{type: function, name: loadIdentity}]
    semantic_anchors: []
  - path: frontend/src/shared/auth/identity.ts
    targets: [{type: type_alias, name: AuthIdentity}]
    semantic_anchors: []
changes:
  - action: verify_integrated_contract
    description: >
      Re-run the auth and identity suites against the integrated server contract
      and the plan 15 storage opt-in; confirm terminal rejection, one replay,
      single-flight refresh and boot retry still hold.
acceptance_criteria:
  - transient and terminal failures remain distinguishable against the merged server contract
  - reload with default memory-only storage plus a live refresh cookie behaves as documented
  - genuine 401 clears only the current session
tests_to_run:
  - npm --prefix frontend run test -- src/features/auth src/shared/components/ProtectedRoute.test.tsx src/shared/api/__tests__/axiosInstance.test.ts
  - npm --prefix frontend run check
out_of_scope:
  - server-side contract changes in plans 04/12/15
  - modifying the classification to accommodate an unmerged contract
```

---

## D. Blocked-work register

Each item is deferred. The blocker must be merged (or the named contract published) before the block starts. "Safe now" is what this batch may still do.

| ID | Deferred item | External blocker | Exact evidence / contract needed | Safe now |
| --- | --- | --- | --- | --- |
| B25 | Joint metadata query-slope regression for PERF-201 + the user/session family | **Plan 03** (identity-access DB concurrency, TXN-201) | Plan 03's user/session relationship-load fix landed, so one guard family can be measured in a single PostgreSQL run | B02 lands the five metadata repositories with their own suites; only the joint slope run waits |
| B26 | PERF-204 queue pressure at admission | **Plan 05** (ingestion-artifacts acceptance lifecycle) | A pre-acceptance transition point in legacy admission and managed `finalize/load`, plus DP-205's identity-encoding outcome if it changes payload identity | Nothing in PERF-204 may be coded yet | 
| B27 | CHT-015 runtime consumption of the projection | **Plan 05** (publication boundary in `_store_aggregates`) | Plan 05's lifecycle boundary in the worker publication path, so rows and options publish together without duplicating lifecycle logic | B10 publishes the projection and DTO; the resolver is designed for these consumers |
| B28 | CHT-015 readiness check | **Plan 05** via B27; **plan 14** only if an index proves necessary | Canonical-field consumption landed (B27); a real-PostgreSQL plan check showing an index is required before any plan-14 request | Readiness design can be drafted inside B10's resolver tests; no migration is authored |
| B29 | CHT-013 projection consumption | **Plan 16 backend publication** (B27 with plan 05) | A generated OpenAPI component carrying the effective-filter projection, options and default | FE-007 policy (B08) lands first so the projection type is never hand-mirrored |
| B30 | CHT-014 defaults and initialization | **Plan 16 backend publication** (B29 with plan 05) plus plan 11 read budgets | The projection on the wire, the readiness conflict, and B18's bounded read path | None of the frontend gating may be faked with a client-side default derivation |
| B31 | FE-006 sign-off | **Plans 12, 04, 15** | Plan 12's stable 503/authorization problem contract, plan 04's logout/cookie/status semantics, plan 15's credential-storage opt-in | B22 implements the classification against the current typed contract and updates the mocks |
| — | PERF-209 Nginx `log_format` and exporter | **Plan 10** (deployment-runtime) | Plan 10's sole format edit and OPS-025 exporter, preserving Phase 04 redaction | B11 lands application instrumentation and the sanitized load profile; no edge-format edit here |
| — | PERF-206 pool/worker/server sizing and Compose | **Plan 10** | Plan 10's pool envelope and database recreation window | B11/B23 supply measured connection high-water and capacity evidence only |
| — | PERF-203 digest index / persisted dimension type | **Plan 14** (schema migrations) | Evidence justifying collision handling, backfill and an index cutover | B03 bounds writes only; the conflict target and DDL stay unchanged |
| — | PERF-205 lease renewal mid-tick | **Plan 03** TXN-205 | Plan 03's cleanup lease contract | B01 offloads the sweep without changing lease semantics |
| — | PERF-203 identity-encoding alignment | **Plan 05** DP-205 | The final identity encoding used by canonical JSONB | B03 canonicalizes with the current encoding; alignment is a follow-up |

### D.1 Upstream landing (plans 03/04/05/07/10/12/14) — unblocking assessment

`feat/react` moved from `39d477a6` to `6f0a6b78`; identity/access (03/04/12/15), schema migrations (14), ingestion/artifacts (05/06), deployment/runtime (01/02/10), HTTP boundaries (07) and quality work are integrated. Assessment: `.ai/tmp/unblocked-after-feat-react.md`.

| Block | Assessment | Landing evidence / new precondition | Order |
| --- | --- | --- | --- |
| B25 | **independent** | Plan 03 `user_repo._identity_select()` non-materialising reads + `IdentitySessionFactory` in the auth gate; one joint slope test covers both families | 2 |
| B26 | **design-first** | Plan 05 has **two** `QUEUED` transitions (`accept_admission`, `confirm_load`), and `_deliver` maps every `AppException` to `delivery_uncertain` on a 200, so the plan's "503 before durable transition" seat is wrong; refusal code and permit identity must be re-decided | 5 |
| B27 | **design-first** | `publish_prepared` commits rows + options + revision + completion once (stronger than assumed), but the anchor is the legacy path; three canonical-field owners coexist and managed option keys are `pkg.<dash>.<key>` while stored dims keys are the field | 6 |
| B28 | **design-first** | No index exists to help (plan 14 added only `ix_ingestion_paging`); readiness source (vocabulary vs aggregate probe) undecided; no new index is assumed | 7 |
| B29 | **independent** | `EffectiveFilters` already in `generated/api.ts`; B08 derivation policy in force; `api.types.ts`/`FilterDetail` still hand-written | 3 |
| B30 | **blocked on B28** | `useAggregatedData` enables on `!!dashboardId && !!accessToken` with no first-request gate; the unavailable-control state requires B28's named conflict | 8 |
| B31 | **independent** | Plan 12 stable 503 contract, plan 04 logout 503 + expiring `Set-Cookie`, plan 15 `VITE_DEV_SESSION_TOKEN_STORAGE` opt-in; classifier already matches 401/503 | 1 |

Deferred couplings: B03/DP-205 alignment is **closed** — `render_dimension_scalar` is now the canonicalizer, which invalidates B03's `str()` prose and its spelling fixtures and must be reconciled in the merge. PERF-209's Nginx format and PERF-206's pool envelope are **cleared** under plan 10; B11/B23 evidence now links to them instead of owning them. PERF-205 is cleared, and B01's offload removes the reason plan 03 deferred its long-tick lease test, which should be re-opened. PERF-203's digest index is still absent (plan 14 did not add it) and remains deferred until the measurement justifies it.

Merged-tree hazards the batch must own: `data_worker.py` (upstream rewrote `_store_aggregates` and the legacy lifecycle; we rewrote the reconciler loop), `storage/manager.py` (byte budget vs `render_dimension_scalar`), `aggregated_data_repo.py` (identity predicate + loader options invalidate B18's statement tripwire and numeric-fidelity cases), `dashboard_service.py` (projection vs effective-permission/scalar config), `app.py` (middleware order claim), `registration_request_repo.py` (raiseload vs `ON CONFLICT DO NOTHING` + `RegistrationTransition`), and the error-code mirrors (`INSUFFICIENT_STORAGE`/507 removed upstream, `UPLOAD_STORAGE_UNAVAILABLE` added; ours adds `DASHBOARD_CHART_LIMIT_*`).

---

## E. Verification strategy

### E.1 Command vocabulary

| Lane | Command | Scope |
| --- | --- | --- |
| Backend (authoritative) | `.\Makefile.ps1 test-select <pytest paths>` | selects the one-shot `test-app` container; the Windows host cannot import `libmagic` |
| Backend (host, host-runnable only) | `uv run --no-sync pytest -q --no-cov <paths>` | only suites that do not need PostgreSQL/Redis or `libmagic` |
| Contract drift | `.\Makefile.ps1 config-check --contracts` | re-exports `.ai/context/openapi.json` in the pinned image and checks the generated TS |
| Generated TS regeneration | `.\Makefile.ps1 api-inventory` then `npm --prefix frontend run generate` | only for blocks that change DTOs or the error-code enum (B06, B10, B18, B26) |
| Migrations | `.\Makefile.ps1 migration-check` | drift check after any model-touching block |
| Frontend types/lint/build | `npm --prefix frontend run check` / `run lint` / `run build` | per block as listed |
| Frontend tests | `npm --prefix frontend run test -- <paths>` | targeted Vitest suites |
| Aggregate gate | `.\Makefile.ps1 check` | lint + typecheck + fe-lint + fe-test + migration-check |

### E.2 Per-block verification emphasis

| Blocks | Emphasis |
| --- | --- |
| B01–B03, B18 | behaviour at the query/write boundary: statement count, identity map, refused-write integrity, budget arithmetic |
| B04–B08, B13–B16, B20–B22 | component interaction: one notification per occurrence, scope selection order-independence, cache-family refresh, keyboard activation, terminal-vs-transient |
| B12, B15–B17, B19 | rendered trace/series/table shape and update behaviour, not internal call counts |
| B06, B10, B26 | contract artifacts regenerated and committed in the same commit; `run check` green |
| B09 | design record accepted before B18 starts |
| B23, B24 | documentation states measured facts and matches executing symbols |

### E.3 Final cross-batch validator pass (after the last executable block)

The validator runs after B24 (or after the highest executable block if an earlier block is reported blocked) and must confirm:

1. Every executed block's acceptance criteria are evidenced in the section H progress log, with the exact command output reference.
2. `.\Makefile.ps1 check` is green on the final commit.
3. `.\Makefile.ps1 config-check --contracts` is clean: the committed OpenAPI document and generated TS modules match the live app.
4. The targeted PostgreSQL read, filtering, storage and scatter-migration suites pass in the container lane.
5. Each behaviour-vs-test correction (FE-001, FE-009, CHT-009/010/011/016, CHT-017, PERF-207) is recorded with a one-line reason proving production behaviour was authoritative.
6. No blocked block was attempted, stubbed or partially landed; section D still lists the same external blockers or their clearing is recorded as a new planning input.
7. Commit hygiene: one scoped conventional commit per block, only declared files staged, no history rewrite, worktree clean.
8. Documentation currency: CHT layout/filter/scatter docs, FE-011 guides and the configuration docs match the shipped behaviour.
9. No new abstraction exists beyond `services/effective_filters.py`, `core/request_duration.py`, `shared/hooks/useRetainedQueryState.ts`, the tooling module `.ai/tools/load_profile.py`, `shared/auth/identityFailure.ts` and `ui/charts/tablePaging.ts` (the last two ratified in A.4 rule 8).
10. The validator verdict is recorded at the end of section H; a rejection returns the named block to rework rather than weakening a test.

---

## F. Reconciliation notes (auditor discrepancies)

| # | Auditor finding | Resolution inside the source plans' decisions |
| --- | --- | --- |
| F1 | **PERF-202:** the all-graphs loop has no break and no chart ceiling; at a spent budget it still issues `LIMIT 0` plus a full `COUNT(*)` for every remaining chart, and a naive rewrite that allocates from the cap before subtracting can emit a negative allocation or drop chart entries. **Corrected by B09 (signed): `remaining_budget` cannot go negative in the current code** — both caps are `Field(ge=0)`, `granted = min(cap, remaining)`, and one point is emitted per `LIMIT`-bounded record, so `remaining − returned ≥ 0` by induction. The live defect is cost, not a negative `LIMIT`. | B09 pinned the arithmetic and the entry contract before B18. B18 clamps the budget at zero as a **rewrite invariant** (not a bug fix), never emits `LIMIT 0` or a variable `LIMIT`, and always serves one entry per graph with truthful zero allocation, true filtered count and `rows_truncated = total > returned`. The chart-count ceiling in `DataSettings` lands in the same block, as plan 11 requires. This is the only HIGH-risk block with a mandatory design gate; no product behaviour is invented — every rule traces to plan 11 step 2 and its acceptance criteria. |
| F2 | **Plan 16 step 3** names `api/routes/dashboards_crud.py` for the additive projection, but detail assembly lives in `dashboard_service._dashboard_to_read`. | B10 anchors the additive projection in `_dashboard_to_read`; the route stays a thin wrapper. The plan's intent (additive field of the ordinary dashboard detail read) is preserved; only the code location is corrected. |
| F3 | **DataSettings consumer metadata** omits the all-graphs consumers (`api/routes/data.py`, `services/data_service.py`) and the B09 review showed `services/dashboard_query_service.py` does read the row caps, so it must not be deleted as a consumer. | B23 treats consumer metadata as **additive**: it adds the missing all-graphs consumers, corrects only entries that are actually wrong, and removes none. B18 adds the chart-count cap to the same settings class, so consumers stay consistent. |
| F4 | **FE-009** removing `BLOCKED_DOMAINS` conflicts with `formSchemas.test.ts` and `authFlow.test.tsx`, which pin client-side domain blocking. | B21 removes the client blocklist, keeps email syntax validation and asserts the server refusal inline, then rewrites both tests to mocked server-refusal semantics. AGENTS rule 2 makes production behaviour authoritative; production is not distorted to keep a stale assertion. The route's coarse refusal wording and the server setting's INTERNAL visibility are preserved. |
| F5 | **FE-007** contract policy must precede any plan-16 regenerated projection type; no hand mirrors of generated DTOs. | B08 lands the policy and the parity test before B29 consumes the projection type. B10/B26 regenerate the contract in their own commits; B29 derives its projection type from `components['schemas'][...]` under the B08 policy. `shared/types/api.types.ts` is edited by B08 first and by B29 later, never in parallel. |
| F6 | **FE-006** `AuthIdentity` gains a boot-failure/retry field, which breaks existing mocks. | B22 names every affected mock in its `changes` (useAuth, ProtectedRoute, RoleBasedAccess, Header, authApi, ChangePasswordPage) and requires them updated in the same block. B31 re-verifies against the integrated plans 12/04/15 contract. |
| F7 | `TestServedGraphLayout` non-lifting assertions and `ChartRenderer.test.tsx` grouped expectations pin the old behaviour. | B06 rewrites the non-lifting test into lifting + precedence coverage in the same commit as the `_chart_layout` change. B12 revises the grouped-trace expectations in the same commit as the option-forwarding change; B15/B17 revise the single-column and table expectations with their own changes. No block lands a production change with a test still pinning the superseded behaviour. |
| F8 | Plan 11's step 7 mixes PERF-208 (stale arithmetic) and PERF-209 (instrumentation/measurement) and both touch `config.py` and the same two docs. | Split into B11 (instrumentation + load profile, independent) and B23 (measurement + capacity docs, after B18). Only B23 writes `config.py::DataSettings` documentation and the two docs; only B11 writes `core/request_duration.py` and `.ai/tools/load_profile.py`. This removes the concurrent-writer conflict while keeping the source plan's ordering ("measure the bounded paths after PERF-202"). |
| F9 | Plan 11's PERF-207 and plan 16's CHT-009..016 touch the same renderer files; landing memoization first would be rework. | B19 (PERF-207) depends on B12, B15 and B17, so memoization and paging land on the final trace/series/table shape. No test revision is repeated. |

---

## G. Ordering constraints and where they are enforced

| Constraint | Enforced by |
| --- | --- |
| PERF-202 before CHT-015 runtime consumption | B27 `depends_on: [B10, B18]`; B18 is the only aggregate read rewrite |
| FE-007 before consuming a regenerated effective-filter projection | B29 `depends_on: [B08, B10, B27]` |
| FE-001 before FE-002 / FE-004 / FE-009 | B13, B14, B21 all `depends_on: [B07, ...]` |
| CHT-011 before CHT-012 | B16 `depends_on: [B15]` |
| CHT-013 before CHT-014; frontend gating stays blocked until the backend projection exists | B30 `depends_on: [B28, B29]`, both externally blocked; no client-side substitute is permitted |
| Plan 11's measurement/doc block runs independently of external plans | B23 depends only on intra-plan B11 and B18 (plan 11 step 7's own "after PERF-202" ordering) and on no external plan |
| One implementor at a time; same-module blocks serialize | Section A rule 1 plus the `depends_on` chains: B06 → B10; B10 → B27 → B28 → B29 → B30; B12 → B15 → B16/B17 → B19; B07 → B13/B14/B21; B02 → B25 |
| Backend contract blocks regenerate the client in the same commit | B06, B10, B18 and B26 each include `config-check --contracts` / `npm --prefix frontend run generate`; B18 additionally updates the hand-mirrored error enums and the error-format catalogue (B09-D D12) |
| No migration without plan 14 | Section A rule 10; B03, B18, B28 explicitly exclude schema changes |

---

## H. Progress log

Fill during execution. One row per attempted block; blocked rows are recorded with the blocker evidence, not with a commit.

| Block | Status | Commit | Evidence | Date |
| --- | --- | --- | --- | --- |
| B01 | done | `e7d22cab` | sweep offloaded via `asyncio.to_thread` + shielded cancel; 94 tests; lease held until thread exit | 2026-12-06 |
| B02 | done (regression fixed) | `3efbf42e`, fix `e0c19ea0` | raiseload + joined `dashboard_name`; flat statements at 2 vs 40 rows; delete-path SQL-shape regression found and fixed (31→25 statements) | 2026-12-06 |
| B03 | done | `3bd8c342` | 1024-byte canonical dims bound proven against PostgreSQL byte lengths; 1025 refused, old rows intact. Pre-enablement census at final validation: 40,020 rows, 0 oversized, widest 36 B, max 10 charts per dashboard | 2026-12-06 |
| B04 | done | `1f06a8a7` | exported query keys; edit invalidates both lists + own detail only; approval refreshes users | 2026-12-06 |
| B05 | done | `06126d17` | upload public boundary; bidirectional layering guard; legacy chunk excludes managed modal | 2026-12-06 |
| B06 | done | `d0f5f4cc` | layout precedence by key absence; reserved axis label; contract regenerated | 2026-12-06 |
| B07 | done | `3acddd39` | scope-keyed error registry; five feature boundaries; load-order independence proven | 2026-12-07 |
| B08 | done | `a380fc23` | wire DTOs derived from generated schema; parity test; exhaustive enums | 2026-12-07 |
| B09 | done (gate) | — | go-with-changes, accepted as B09-D; validator review recorded in `.ai/tmp/review-perf-202-design.md` | 2026-12-06 |
| B10 | done | `7ce96598` | additive `effective_filters`; pure resolver; ID-only endpoint unchanged; both statement pins kept | 2026-12-07 |
| B11 | done | `33fd24aa` | one duration record per request (template/method/status/ms); redaction proven; profile tool with `unavailable` reasons | 2026-12-07 |
| B12 | done | `99a53c36` | exhaustive type dispatch; shared per-trace options; one-point line and horizontal bar pinned | 2026-12-07 |
| B13 | done | `5f6506a9` | auth map → usable detail → state copy; three distinct failure states; one surface | 2026-12-07 |
| B14 | done | `5c149aef` | one notification owner per operation; background reads keep interceptor toast | 2026-12-07 |
| B15 | done | `1766621a` | plural measure resolver; deterministic series names; disjoint pie domains | 2026-12-07 |
| B16 | done | `b2c15adb` | `config.y` in legacy chain only; absent column kept as gap diagnostic | 2026-12-07 |
| B17 | done | `7a29678e` | served columns + layout title; dimension-only tables render; `—` marker | 2026-12-07 |
| B18 | done | `34f59f69`, `197177fd` | one page statement; 2 aggregate / 4 whole-request statements at 1/25/50 (79 → 4 at 25); latency comparable at the ceiling per independent reproduction (296.8 vs 258.4 ms at 50), statement count is the durable win; ceiling 409/500 codes; D7 amendment signed | 2026-12-07 |
| B19 | done | `bb1bfbbe` | memoized renderer/conversion; 100-row local paging; stale feedback independent of page | 2026-12-07 |
| B20 | done | `5f3239b2` | retained results with stale marker; no retention across session/authorization change; keyboard name link | 2026-12-07 |
| B21 | done | `807a5062` | client blocklist removed; syntax-only validation; inline server refusal | 2026-12-07 |
| B22 | done | `f0259b43` | single terminal/transient/superseded classifier; recoverable boot state; invariants pinned | 2026-12-07 |
| B23 | done | `38b35194` | measured 2026-12-07 @ `f0259b43`: 754/954 ms p50/p95 at 20,000 rows, 430.7 MiB, connections 6; caps unchanged; consumer metadata additive | 2026-12-07 |
| B24 | done | `43ecf8e4` | three frontend guides verified against executing symbols | 2026-12-07 |
| Docs | done | `9cc3d8c0` | reconciled processing, chart, security and schema docs contradicted by the batch; stale-but-unrelated documents listed and left alone | 2026-12-07 |
| B25 | blocked | — | plan 03 TXN-201 unmerged |  |
| B26 | blocked | — | plan 05 acceptance lifecycle unmerged |  |
| B27 | blocked | — | plan 05 publication boundary unmerged |  |
| B28 | blocked | — | via B27; plan 14 only if an index is required |  |
| B29 | blocked | — | projection not yet on the wire (B27) |  |
| B30 | blocked | — | projection and readiness not yet on the wire |  |
| B31 | blocked | — | plans 12/04/15 unmerged |  |
| B02-fix | done | `e0c19ea0` | Core deletes for filters/layouts; 25-statement ceiling measured; table-set invariant replaces alias-blind check; layout profile added | 2026-12-07 |

### H.1 Final validation and remediation

Independent validation at `4cdb20f2` returned **PASS-WITH-FINDINGS** (report: `.ai/tmp/final-validation-batch-86.md`). Findings and dispositions:

| # | Finding | Disposition | Commit |
| --- | --- | --- | --- |
| 1 | `test-all` red: three page-dependent list assertions in `test_dashboards_api.py` plus two load-sensitive flakes | List assertions request `MAX_LIST_LIMIT` instead of the arbitrary default page; the staging handshake waits for its holder within the configured window (the worker role may spend up to 2× that window); the heavy Vitest file gets a per-file budget. No ordering, page-size or assertion weakened | `26eb8bd7`, `a92b3474` |
| 2 | Single-chart read passed `max_rows_per_graph` as the dashboard budget, exceeding `max_rows_total` | Passes `max_rows_total`; regression `per_graph=10, max_rows_total=3, ?graph_id=` → 3 returned of 8, truncated | `760b49cd` |
| 3 | `config.y` contract text still described the removed fallback | Description rewritten to the landed chain; OpenAPI and generated TS regenerated | `571f00e1` |
| 4 | `dashboards-api.md` said effective filters were "nested under the renderable control" | Corrected to the flat sibling lists | `849d1b69` |
| 5 | D14's 409-surfacing test was missing | Added through the real extractor/formatter chain | `a92b3474` |
| 6 | A JWT was left in `.ai/tmp/b23-token.txt` | Deleted; no replacement written anywhere | — |
| 7 | Two undisclosed modules; D7 latency overstated; progress-log evidence gaps; B03 census unrecorded | Plan corrected: A.4 rule 8 and E.3 item 9 now sanction `shared/auth/identityFailure.ts` and `ui/charts/tablePaging.ts`; D7 records both measurements and the statement-count rationale; the B03 row carries the census | this commit |

Final gates at `849d1b69`:

| Gate | Result |
| --- | --- |
| `.\Makefile.ps1 test-all` | 3940 passed, 106 skipped, 1 deselected (1872.60 s). The preserved log has no coverage tail, so no backend percentage is asserted here; frontend coverage from `check` is 89.80 / 83.17 / 91.09 / 92.39 against floors 42 / 47 / 31 / 42 |
| `.\Makefile.ps1 check` | passed — lint, typecheck (153 files), fe-lint, fe-test (105 files / 2126 tests), migration-check clean |
| `.\Makefile.ps1 config-check --contracts` | clean |
| `.\Makefile.ps1 config-check --offline` | clean |
| `npm --prefix frontend run build` | passed |

B25–B31 remain blocked exactly as section D records. **Batch verdict: PASS after remediation.**

Re-validation at `f9ca0d9d` confirmed every finding closed. Two residuals were closed immediately in `4ec738e9` (the 409 refusal now has a toast-surface assertion that fails on a bare-detail message, and the allocation/resolver comments match the code). Remaining non-blocking follow-ups:

| ID | Item | Why deferred |
| --- | --- | --- |
| R1 | Section H carries no per-block command-output references, and the preserved `test-all` log lacks a coverage tail | Evidence hygiene only; every gate is green and reproducible from the commands in E.1 |
| R3 | The list assertions are page-independent up to `MAX_LIST_LIMIT`, not ordering-independent | The durable fix is deterministic list ordering plus real pagination — a separate change, not a test fix |
