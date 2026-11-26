# Theiss dashboard implementation execution

**Current disposition at `798d7dc9` (2026-11-26):** [Review 69](69-dashboard-weekly-budget-validation.md) accepts 156/DV2-3C. 168 fixes the ordinary weekly capture but still ignores wider numeric/missing total labels; its existing criterion is reopened. MVP is 12/16 (75%). Codex completed production/development replay and artifact inspections; remaining visual/export/final gates wait on this single DeepSeek correction. No source-data reimport.

Date: 2026-10-26. Source: [agreed specification](../../problems/01_theiss_real_data_dashboard_spec.md), committed in `1dc285d`. Workflow: `.agents/skills/implement-plan-multiagent/references/workflow.md`. All business rules are resolved. Parent is orchestrator only, implementation is delegated, and communication is English.

Use the [Theiss roadmap](theiss-roadmap.md) for current milestones, blockers and task alignment. This plan holds the ingestion, reset, B06 workflow and real-data acceptance contracts.

The [batch 2 acceptance review](41-theiss-batch-2-acceptance.md) records current presentation, export, bootstrap and rollback evidence and the next tasks. Historical acceptance statements below retain their original candidate scope.

**Design update on 2026-11-05.** [Plan 26](26-theiss-dashboard-design-v2-execution.md) owns the revised managed query, chart presentation and export. The [confirmed design rules](../../problems/02_theiss_dashboard_design_v2_spec.md) supersede this plan's incompatible B04/B05 requirements, including the G03 annual slice and G11's two-year comparison. Carry compatible B05 regression evidence into the new browser gate. Refresh the batch and dashboard integration slices of B06 and B07 against the accepted V2 host and query contract.

## Controlling context

[Initial independent audit](../_code-context/theiss-dashboard-implementation-code-context.md) was returned as text and preserved by the coordinator. Static observations are not runtime acceptance. The existing DB entity remains the dashboard identity. Preserve actual installed React19/MUI9 dependencies. Test database/Redis are running on5434/6381. Do not restore unrelated deleted audits/plans or change user task files/.gitignore/.kilo.

Use existing APPEND UPSERT once per merged multi-file batch: replace matching exact keys, insert new keys, retain absent old keys. Only date-period overlap produces Load/Cancel. No tuple ledgers, source/hash conflicts, completeness audit, preview-token workflow or automatic partition replacement. Keep exact raw channel in aggregate identity and merge display-channel suffixes at query time. One shared year controls G05-G10. All11 charts and confirmed formulas/summary edge cases remain required.

## Handoff review and remediation, 2026-10-28

The received code at `0161fa35` completes C/B04 and B05 implementation commits, but B05's required actual-browser acceptance was explicitly outstanding. Independent review reproduced G11's global-date leakage and missing-prior-week53 exception, and found first-load/control/pagination/presentation defects. Existing103 backend query tests and368 frontend tests still pass; test counts alone do not accept the missing scenarios.

The handoff review reopened B04/B05 acceptance. **B04 repairs and documentation are now accepted; B05 remains reopened.** Historical GO ledger entries below are retained as history, not current authorization to advance B06. See the [separate quality assessment](../_code-context/theiss-handoff-quality-review-2026-10-28.md), [selected backend remediation](../_code-context/theiss-handoff-backend-remediation-research.md), [accepted B04 repair contract](../_code-context/completed-task-contracts/THEISS-B04-REPAIR.yaml) and [accepted B05 repair scope](../_code-context/completed-task-contracts/THEISS-B05-REPAIR-accepted.yaml).

Preserve useful boundaries: fresh Repeatable Read snapshot, SQL full-relation aggregation, typed managed UI and capability dispatch. SQL aggregation with bounded Python derived arithmetic is an intentional maintainability choice; bound result transfer/assembly and correct inaccurate SQL-only descriptions. Repair explicit scope/ownership/payload/deadline/metadata contracts, then actual UI interactions and annotations. No speculative replacement or business-rule reopening.

Each high-risk repair requires independent preimplementation GO, one Implementor, exact-file commits and independent revalidation. B05 still owes compatible real synthetic browser evidence at desktop/narrow sizes before the batch slices of B06. No real-data/deployment acceptance is claimed.

Current backend: R1 (`a8c39376`), R2 (`40017a69`) and R3 (`893d9097`) have independent GO, with 25 focused and 445 integrated checks passing. Wire handoff and API documentation are accepted (`289eac00`). See the [repair evidence](../_code-context/theiss-handoff-repair-verification.md).

Current producer: the historical acceptance gap is now resolved by independent validation. Checks include 50 integrated and 302 boundary/legacy cases, cross-platform namespace proof, Ruff/mypy and CLI validation, plus all 15 recovery cases with the three controlled interruption scenarios. The configured-count refusal fix (`cf13d778`) and recovery proofs (`f63d13a8`) are accepted. VERIFY-THEISS-B03 is complete. The batch slices of B06 still require repaired B05/browser acceptance.

Current frontend: implementation repairs 1 (`aa710b32`), 2 (`9b9b1909`), 3 (`5f92506c`) and 4 (`c672b6f7`) have independent source GO. All 435 frontend tests and coverage thresholds passed with the documented two-worker bound. Actual browser/overall B05 and final operational acceptance remain pending.

Actual browser discovery additionally found label/date/accessibility defects; their narrow source repair is accepted at `a235c20c` after four new and 106 regression checks plus lint/build. Its actual desktop/narrow recheck and final coverage are pending while the owned fixture is restored after test-environment removal.
## Execution order and progress

Historical snapshot from the 2026-11-08 audit. Use the [roadmap](theiss-roadmap.md) and [active YAML queue](../../tasks/todo/) for new dispatch and current gates.

| Block | Deliverable | Dependencies | Risk / agents | Status |
|---|---|---|---|---|
| B01 | Trusted resource contracts, Theiss definitions, package-data inclusion and pure canonical preparation | Initial audit | Moderate: initial Auditor + Planner, then Implementor | Accepted, `85b21f11` |
| B02 | Activated binding/state, stable IDs, atomic provisioning and managed-write guards | B01 | High: Auditor -> Researcher -> Planner -> Validator -> Implementor | Accepted `61908b58` + repair `1f78cbd3` |
| B03 | Durable multi-file batch, period-only warning, atomic APPEND publication, progress/cleanup and data-only reset | B02 | High: all five agents sequentially | Accepted independent validation with cf13d778/f63d13a8; producer gap resolved |
| B04 | Server-side chart queries, filtering/folding/regrouping and all11 calculations | B03 | High: all five agents sequentially | Accepted repair a8c39376/40017a69/893d9097; wire and docs accepted 289eac00 |
| B05 | Preserved V1 and shared managed dashboard behavior | B04 | Accepted source repairs, independent V1/common browser gate | Scoped browser verification pending. DV2-3-VERIFY owns V2 visuals |
| B06-A0 | Shared authority revision, revoke/cleanup, logout/login ordering and replay fencing | Independent B06-A0-GATE | High: focused shared auth preflight and independent acceptance | Accepted `83ba630e` |
| B06 | Batch upload UI, Load/Cancel warning, truthful progress and clear-data action | B06-A0 and the Plan 26 `G-BATCH` and `G-BATCH-ACCEPT` gates | DeepSeek implementation and Codex acceptance | Code delivered in 012–024. Acceptance blocked on B05 and DV2-3-VERIFY. |
| B07 | Installed packaging/API-worker compatibility, deployment and real-data UI acceptance | B02–B06 and accepted DV2-5 | DeepSeek repairs and Codex verification | Empty wheel and incomplete installed-artifact evidence. 028 awaits approved sizing. |
| D01 | Affected documentation, separate commit | B07 | docs-specialist | Pending |
| V01 | Independent final validation; fixes and revalidation if needed | D01 | Validator | Pending |

Maximum two active subagents; one implementor at a time. Parent performs exact-file commits because Implementor has read-only Git access. Before each high-risk implementation, independent Validator reviews the Planner's task. Later paths remain research gates: composable provisioning transactions, shared filter identity/field mapping, persisted scatter migration, durable batch/RQ recovery, grouped query boundaries and measured import limits. Do not implement speculative alternatives in B01.

## Historical task index

These references record the earlier planning state. Use the [active YAML queue](../../tasks/todo/) for current contracts. Read the original semantic tasks with `git show 3429f433:.ai/tasks/<filename>`.

Reconciled 2026-10-29 at the user's request to keep only unfinished work in `.ai/tasks`. At reconciliation the queue contained **17 unique records in five YAML files**. Twenty-three completed or superseded records were preserved in five archived contracts under `./_code-context/completed-task-contracts/`, with their original statuses and historical approval limitations. The current B06 authority extraction adds two records to the existing B06 task file.

| Phase | Detailed task | Remaining execution structure |
|---|---|---|
| B05 repair | [V1 and shared managed regressions](../_code-context/completed-task-contracts/THEISS-B05-REPAIR-accepted.yaml) | Accepted source and recorded coverage. V1/common actual desktop and narrow browser checks pending |
| B06-A0 | [Shared session authority](../_code-context/theiss-b06-a0-cookie-handoff-2026-11-05.md) | Accepted `83ba630e`. [Browser evidence](../_code-context/theiss-b06-a0-browser-verification-2026-11-06.md) |
| B06 | [Managed batch UI](../_code-context/theiss-b06-contract-refresh.md) | Compatible B05 repair and V2 presentation verification, accepted C interface refresh and independent Validator gate before A/B/C implementation |
| B07 | [Packaging, measured deployment and real UI acceptance](29-theiss-b07-sizing-gate.md) | After DV2-5, refresh the B07 gate for installed/deployed compatibility, bounded all35 sizing, representative/full UI import and independent verification |
| D01 | [Documentation gate](26-theiss-dashboard-design-v2-execution.md#codex-gate-register) | Update affected reference docs after accepted B07 evidence in a separate commit |
| V01 | [Final independent acceptance](26-theiss-dashboard-design-v2-execution.md#codex-gate-register) | Complete the evidence matrix, scope any repairs and revalidate |

Current C/B03 producer acceptance (`5e242e11` + `cf13d778` + `f63d13a8`) and B04 repairs (`a8c39376` / `40017a69` / `893d9097`, docs `289eac00`) are explicit accepted prerequisites. B05 slices 1/2/3 and the annotation refresh are archived accepted prerequisites. Slice 4 has scoped browser checks pending. `VERIFY-THEISS-B05-REPAIR` supersedes the original verification for preserved V1 and shared behavior. The original G11 two-year scatter and threshold visual matrix is historical. Actual V2 visuals belong to DV2-3-VERIFY in [Plan 26](26-theiss-dashboard-design-v2-execution.md).

See the [current reconciliation and exact task graph](../_code-context/theiss-task-reconciliation-2026-10-29.md), [current independent producer acceptance](../_code-context/theiss-b03-independent-validation-2026-10-29.md), and [earlier cleanup history](../_code-context/theiss-task-cleanup.md). Historical GO assertions do not establish a missing original preimplementation approval. Every remaining interface refresh, risk-selected agent and independent approval/measurement gate remains mandatory.

## B01 semantic task

Planner's bounded handoff; first block changes no existing HTTP/database/worker/frontend behavior. Implementation agent owns only the files below. Actual verification and commit must be recorded before acceptance.

```yaml
id: THEISS-B01
title: Add dashboard resource contracts and Theiss canonical preparation
status: complete
priority: high
depends_on: []
source_reference: .ai/plans/codex/23-theiss-dashboard-implementation-execution.md
source_section: B01 resource and canonical-source foundations
description: >
  Add isolated, validated packaged dashboard definitions and trusted pure
  Theiss preprocessing. Do not activate dashboards or change existing
  HTTP, database, worker, upload or frontend behavior.
goals:
  - Load trusted packaged definitions independently of working directory.
  - Validate stable identities, references, measure bindings and scopes.
  - Define all11 charts without claiming current host support.
  - Prepare eligible canonical Polars data without losing source identity.
files:
  - path: src/mkobi/dashboard_packages/__init__.py
  - path: src/mkobi/dashboard_packages/models.py
    targets:
      - {type: class, name: DashboardPackageDefinition}
      - {type: class, name: DashboardPackageManifest}
      - {type: class, name: PackageProcessingDefinition}
      - {type: class, name: PackageChartDefinition}
      - {type: class, name: PackageFilterDefinition}
      - {type: class, name: PackageLayoutDefinition}
  - path: src/mkobi/dashboard_packages/registry.py
    targets:
      - {type: function, name: load_dashboard_package}
      - {type: function, name: get_preprocessor}
  - path: src/mkobi/dashboard_packages/__main__.py
    targets:
      - {type: function, name: main}
  - path: src/mkobi/dashboard_packages/theiss/__init__.py
  - path: src/mkobi/dashboard_packages/theiss/preprocessing.py
    targets:
      - {type: function, name: prepare_source}
  - path: src/mkobi/dashboard_packages/theiss/manifest.json
  - path: src/mkobi/dashboard_packages/theiss/processing.json
  - path: src/mkobi/dashboard_packages/theiss/metrics.json
  - path: src/mkobi/dashboard_packages/theiss/charts.json
  - path: src/mkobi/dashboard_packages/theiss/filters.json
  - path: src/mkobi/dashboard_packages/theiss/layout.json
  - path: src/mkobi/models/enums.py
    targets:
      - {type: module, name: additive resource-specific StrEnum vocabulary}
  - path: pyproject.toml
    targets:
      - {type: config, name: tool.setuptools.package-data}
  - path: frontend/src/shared/types/enums.ts
    targets:
      - {type: constant, name: SERVER_ONLY_FAMILIES classification only}
  - path: tests/dashboard_packages/test_resource_contracts.py
  - path: tests/dashboard_packages/test_theiss_preprocessing.py
changes:
  - action: add_code
    description: >
      Strict Pydantic v2 resource models distinguish local identity, canonical
      field, label and scope. Validate duplicate IDs, dangling references and
      measure/source relationships. Use fixed trusted registry mappings and
      importlib.resources; reject unsafe paths/module requests. Preserve
      existing GraphType/FilterType values and database enums.
  - action: add_resource
    description: >
      Define Theiss G01-G11, the four confirmed measure labels/default, six
      pictured controls, numeric AWW threshold and one shared profile year.
      Encode Competitor eligibility, brand display folding, duration family
      ratio, ISO-YTD and displayed-group summary rules. Use p4 duration
      design beside ad type. No bank brands or historical example values.
  - action: add_code
    description: >
      Pure typed Polars preparation, preferably LazyFrame to LazyFrame.
      Verify required columns; retain normalized Competitor=yes only; use
      clean brand/category/advertiser; parse dates and decimal-comma ratings;
      preserve four supplied sums, duration zero and exact source_channel;
      derive display channel by first-space-parenthesis suffix removal.
      Keep audiences separate. QuantitySum is optional diagnostic data and
      never multiplies ratings. Fail explicitly on malformed retained values,
      rather than coercing to zero. Keep HTTP/DB out of preprocessing.
  - action: add_code
    description: >
      Read-only validation CLI python -m mkobi.dashboard_packages validate
      theiss; no provisioning. English diagnostics, no print(), pandas,
      eval or untrusted executable imports.
  - action: update_config
    description: >
      Explicit setuptools JSON package data. No dependency, Docker or startup
      changes. Installed wheel/API-worker verification belongs to B07.
acceptance_criteria:
  - Package loads independently of current working directory.
  - Exactly11 unique chart IDs and four confirmed measures; default RtgPerSum.
  - Unsafe/unknown resources and processors fail without code execution.
  - Duplicate IDs and dangling references fail validation.
  - Only yes rows survive; clean fields never fall back to raw fields.
  - Four decimal-comma measures parse independently without rescaling.
  - Raw channel variants remain distinct internally and merge in display labels.
  - Duration zero and zero standardized values survive.
  - Audiences remain separate; QuantitySum never multiplies ratings.
  - Invalid retained dates/numerics/required columns fail explicitly.
  - Valid zero-eligible input yields an empty result.
  - Existing upload/query/DB/frontend behavior remains unchanged.
tests_to_run:
  - uv run pytest tests/dashboard_packages/test_resource_contracts.py tests/dashboard_packages/test_theiss_preprocessing.py -q
  - uv run ruff check src/mkobi/dashboard_packages src/mkobi/models/enums.py tests/dashboard_packages
  - uv run mypy src/mkobi/dashboard_packages src/mkobi/models/enums.py
  - uv run python -m mkobi.dashboard_packages validate theiss
commit:
  type: feat
  scope: dashboard-resources
  description: add Theiss resource and canonical source contracts
```

Use independent synthetic fixtures with distinct ordinary/standardized/Sales values, excluded rows, zero duration, channel variants, malformed values and multiple audiences. No full real-file scan or query engine in B01. Report an actual Polars compatibility uncertainty rather than opportunistically changing pipeline scope.

## B02 preparation

Pending scoped audit, research, detailed task and independent validation. Ownership of this section may be delegated; source implementation remains B01-only until its handoff and commit.

### B02 context_a — scoped static audit

Auditor, 2026-10-26. Examined activation state, stable identities, provisioning transaction seams, shared ownership and managed mutation boundaries. Findings below are B02 acceptance gaps against the agreed lifecycle, not claims of runtime failures. No source changes, tests, real-data reads or B03 design work.

**B02-binding-state — HIGH, mandatory correctness, [SPEC-DEVIATION].**
- `src/mkobi/models/dashboard.py::_DashboardConfigBase` declares only graph_types, filters, aggregations, charts, title and description; DashboardConfig and DashboardWriteConfig share it. Undeclared binding/state is ignored.
- `src/mkobi/services/dashboard_service.py::DashboardService.create_dashboard` reconstructs DashboardConfig then persists `config_obj.model_dump()`; `_dashboard_to_read` reconstructs DashboardConfig again. Both seams require declared binding/state for reliable round trips.
- `DashboardService.update_dashboard` validates a config dict but passes the original data onward to the repository; read serialization can therefore conceal metadata still present in JSONB. Treat read/write preservation and activation authorization as separate checks.
- Ordinary DashboardCreate/Update must not forge, replace, detach or erase an activated binding when submitting a whole config. Preserve tolerant legacy filter reads; numeric package controls are not permission to restore the retired generic range filter.
- The existing `db/models/dashboard.py::Dashboard.config` JSONB is the storage seam. Required durable facts include activated definition identity/fingerprint/snapshot, runtime identity mappings and data compatibility state; future publication/reset consumers need explicit state contracts.
- Benefit: prevents silently unmanaged or semantically stale instances. Effort: medium; priority: required for B02 acceptance.

**B02-transaction — HIGH, mandatory atomicity, [SPEC-DEVIATION].**
- `GraphRepository`, `FilterRepository`, `LayoutRepository` and `DashboardRepository` expose create/update/delete with flush and no commit. `ProcessingConfigRepository.create/update/delete` does likewise; its key is dashboard_id.
- `DashboardFilterRepository.bind_filter/unbind_filter` flush without committing. `AccessRepository.grant_access` executes a conflict-tolerant upsert and reread without commit. These participate in a caller-owned transaction.
- Correction to stage0: `DashboardService.create_dashboard` itself does **not** commit; `api/routes/dashboards_crud.py::create_dashboard_endpoint` commits after the service returns. DashboardService.update_dashboard/delete_dashboard do commit.
- GraphService.create/update/delete, FilterService.create_filter/update_filter/delete_filter, LayoutService.create_layout/update_layout/delete_layout and ProcessingConfigService.upsert/delete commit internally. Existing aliases delegate to these methods.
- `db/session.py::get_session` and `get_db` do not commit on exit. Nested service commits cannot be undone by a later provisioning failure; preview must remain write-free.
- `db/advisory_lock.py::acquire_dashboard_rebuild_lock` owns no transaction and requires the caller's active transaction. Auth/read queries autobegin a session; blindly entering `db.begin()` afterward fails. Current DashboardService.delete_dashboard does not acquire this coordination lock.
- Benefit: prevents partially activated graphs/filters/layout/settings and deletion races. Effort: medium; priority: required for B02 acceptance. Researcher chooses transaction ownership without broad CRUD redesign.

**B02-stable-identities — HIGH, mandatory data preservation, [SPEC-DEVIATION].**
- `db/models/graphs.py::Graph` has random UUIDs and unique `(dashboard_id, name)`; it has no stable package-local key. `GraphRepository.get_by_name_and_dashboard` is a lookup by mutable name, not reconciliation identity.
- `Graph.aggregated_data` uses delete-orphan cascade. Delete/recreate on rename risks removing graph data and violates stable identity requirements.
- `Filter` has UUID plus globally unique name, while Layout names are globally unique and layouts can be shared. Persisted local-ID mappings/ownership are absent; repeated identical sync and rename behavior require explicit acceptance fixtures.
- No-op reapply must preserve IDs, access grants, owners and compatible data. Eligibility/mapping/grain/base changes must mark old data incompatible; presentation-only changes cannot indiscriminately clear it.
- Benefit: preserves saved references/data across definition updates. Effort: medium; priority: required for B02 acceptance.

**B02-managed-guards — HIGH, mandatory integrity, [SPEC-DEVIATION].**
- Dashboard mutation seam: `DashboardService.update_dashboard` (including config and layout_id), plus coordinated `delete_dashboard`. Authorization alone does not protect package-owned fields.
- Graph seams: `GraphService.create/update/delete`; both `api/routes/graphs.py` CRUD and `dashboards_graphs.py::create_dashboard_graph_endpoint` reach them. Legacy create_graph/update_graph/delete_graph aliases delegate here.
- Global filter seams: `FilterService.update_filter/delete_filter`; creation becomes relevant when attaching or claiming managed identity. A shared filter mutation must account for every bound managed dashboard.
- Additional service-bypassing seams: `api/routes/dashboards_filters.py::bind_filter_endpoint/unbind_filter_endpoint` invoke repositories and commit directly. Service-only guards miss these paths.
- Layout seams: `LayoutService.update_layout/delete_layout`, plus DashboardService layout reassignment. Layout creation alone does not alter an existing managed dashboard.
- Processing seams: `ProcessingConfigService.upsert/delete`; create_processing_config/update_processing_config/delete_processing_config delegate here. Existing HTTP edit permission is broader than package definition ownership.
- `DashboardFilterRepository.get_filter_dashboards` already enumerates every affected dashboard. `LayoutRepository.get_dashboard_id_for_layout` uses `.limit(1)` and is insufficient for guarding every shared layout reference.
- Benefit: prevents direct or indirect drift under an unchanged fingerprint, including system-admin CRUD. Effort: medium; priority: required for B02 acceptance. Preserve ordinary unmanaged CRUD.

**B02-filter-ownership — HIGH, mandatory correctness dependency, [SPEC-DEVIATION].**
- `db/models/filters.py::Filter` is explicitly global/reusable with unique name. `FilterService._validate_filter_config` requires config.field, but `services/aggregation_service.py::AggregationService.aggregate_for_dashboard` groups by `[f.name for f in dashboard_filters]`.
- `workers/data_worker.py::_store_aggregates` likewise obtains filter names for option extraction; options are stored/addressed by filter_name. Namespacing a filter name while only setting config.field will lose the intended dimension/options in existing paths.
- Ownership choices for Researcher: share globally canonical filters only when definitions are compatible, with cross-dashboard guards; or isolate package/instance names and explicitly resolve canonical fields wherever aggregation/options require them. Neither path is already complete.
- Package controls for measure, display-brand grouping, profile year and threshold cannot all become unconditional legacy row/grouping filters; their declared scope/binding must survive activation.
- Benefit: avoids cross-instance configuration changes and missing dimensions. Effort: medium; priority: resolve before provisioning implementation; defer query/batch algorithms to their blocks.

**B02-schema-authorization — HIGH, mandatory rollout correctness, [SPEC-DEVIATION].**
- `models/enums.py::GraphType` and initial PostgreSQL `graph_type` contain bar/line/pie/table only. All11 real graph rows include G11 scatter, so scatter must be supported by a forward migration before provisioning persists that row; B02 owns this if it promises complete activation. Do not modify the baseline or disguise scatter as a bar. Renderer support remains B05.
- `models/graph.py::GraphBase.config` uses GraphConfigDict; GraphCreate/Update reject unknown keys and GraphRead projects the declared type. Arbitrary package chart definitions cannot round-trip there unchanged; `models/types.py::GraphConfigDict` and GraphConfigModel are coupled contracts. A separate declared dashboard snapshot is an available existing JSONB seam, not an implemented solution.
- `api/deps.py::AdminUser` gates dashboard creation; the creator receives DashboardPermission.ADMIN in DashboardService.create_dashboard. `require_dashboard_admin_access` plus `core/permissions.py::check_dashboard_access` already support dashboard-admin rights and system-admin bypass for target updates.
- created_by is attribution, not the existing permission mechanism. A CLI requires explicit authenticated/administrative actor semantics; direct DB access must not silently bypass the new operation's access contract. No provisioning entry point currently exists.
- Benefit: prevents enum insertion failures and unauthorized activation. Effort: medium; priority: required before complete B02 activation.

Researcher handoff: select minimal transaction/ownership/state paths; decide exact scatter migration timing from B02 activation scope. Verification still needed: rollback after late child failure, concurrent sync/delete, no-op and rename identity, shared-object guard coverage, authorization, binding round trips and data compatibility transitions. Docker services were already healthy per coordinator; no new runtime verification was required for this static audit.

### B02 context_r - selected implementation path

Independent Researcher returned this selection after the scoped audit. Static research only; implementation and runtime checks are pending. Composing committing CRUD services fails atomicity; adding transaction switches throughout legacy CRUD is broader than needed. Select a dedicated commit-free provisioning service over existing flush-only repositories, retaining ordinary CRUD contracts.

1. Authenticated HTTP route owns one commit/rollback in its existing auth-autobegun session; no blind `db.begin()`, nested commits or savepoint substitution. Lock target dashboard, reload authoritative state and hold through commit. Coordinate deletion and ordinary managed-state writes with the same boundary.
2. Trusted registry HTTP preview/create/sync; B01 CLI remains validation-only. Creation requires system ADMIN; target preview/sync requires dashboard ADMIN with system bypass, rechecked in the service. Preview is write-free; apply recomputes its diff under lock. Preserve ACLs and creator attribution.
3. Declare optional typed binding and separate data state in dashboard schemas/serialization. Binding: definition/processor identity and version, validated full snapshot, full/data-contract fingerprints, definition revision and local/runtime UUID maps. Data state: published revision, reset epoch, published contract fingerprint and empty/compatible/reupload-required status. Serialize JSON mode and replace full JSONB config; prevent ordinary forged/erased state.
4. Verify runtime objects on no-op; preserve IDs, ACLs, revisions, epoch and data. Presentation changes preserve compatible data. Eligibility/mapping/processor/grain/base changes advance epoch and mark reupload-required after explicit invalidation acknowledgement; incompatible reads are refused. Actual reupload/reset belongs B03.
5. Persist local ID maps, initially UUID5 from dashboard/package/entity/local-key. Titles/versions are not identity. Dashboard-owned namespaced filter/layout objects isolate instances. Rename retained rows, never delete/recreate retained graphs. Preserve other dashboards' objects.
6. Dimension controls use supported legacy filter types with canonical-field resolution through the managed binding; runtime option keys remain Filter.name. Preserve unmanaged name-based behavior. Measure, display folding, profile year and threshold retain typed scope and are not unconditional row predicates; RANGE remains retired.
7. Cover direct/alias graph and processing writes, dashboard config/layout changes, shared filter/layout mutations and service-bypassing bind/unbind routes. Inspect all references, protect owned names and prevent cross-dashboard attachment. Reject managed ingestion through legacy admission/worker until B03, including generic jobs queued before activation.
8. B02 adds GraphType.SCATTER via forward Alembic migration without changing baseline, plus cross-tier parity. Persist all11 actual graph rows. Keep full semantics in typed snapshot and project only declared host graph/processing keys; coupled graph config schemas must remain aligned.

Required checks: late-child rollback from another session; authorization/autobegin; concurrent sync/delete/generic writes; no-op/rename/name swaps preserving data/access; JSON round trips and forgery prevention; all shared/direct/alias guard paths; canonical options; queued generic-job rejection; incompatible reads; forward migration on existing DB. Planner resolves exact B01 interface integration; Validator must accept before implementation.

### B02 pre-implementation validation

Independent Validator: **GO WITH CONCRETE CHANGES**, static review only. B01 accepted commit satisfies its prerequisite; B02 code remains gated until corrections are revalidated.

1. Own `api/routes/filter_values.py::get_filter_values_endpoint` and preserve AppException before the generic exception handler; prove incompatible options produce the intended RFC7807 response without stale values.
2. Specify request-scoped actor injection into guards through DI, preserve unmanaged permissions, recheck effective authorization after locks, and explicitly refresh identity-map state (`refresh`/`populate_existing`). Exercise objects loaded before waiting, then activation/authorization changes.
3. Managed deletion must capture verified ownership and remove only now-unreferenced mapped filters/layout in the same transaction. Preserve unrelated/shared objects; prove late-failure rollback.
4. Explicitly reuse existing ErrorCodes, or own both exception status/title maps and frontend parity for additions. The import-time vocabulary guard prevents unmapped members.

Use independent root database sessions for durable rollback/concurrency evidence; the ordinary savepoint fixture is insufficient. Planner incorporated all four corrections. Revalidation found one remaining semantic-anchor typo, corrected both occurrences to `_ERROR_CODE_TITLE_MAP`; the independent Validator then returned **GO**. B02 implementation started only after that GO and accepted B01 commit.

## B03 preparation

[Preparatory independent audit](../_code-context/theiss-b03-ingestion-context.md) records staging visibility, durable delivery/QUEUED gaps, one-publication correctness, progress attribution, bounded preparation, cleanup ownership, period warning and reset-epoch seams. [Selected research path](../_code-context/theiss-b03-ingestion-research.md): narrow batch/member tables with durable delivery and execution fencing, configured shared staging, bounded serial preparation outside the dashboard lock, one APPEND publication, date-only Load/Cancel and atomic epoch-reset cleanup. Exact B02 interfaces must be refreshed after its accepted commit before detailed planning/validation.

Representative sizing evidence (no CSV parsing):35 files total352,112,434 compressed bytes (335.8MiB); one representative gzip reaches EOF at116,349,395 expanded bytes (110.96MiB), exceeding the current100MiB ceiling. The bounded byte-only probe read no other file contents. Batch member count64 and compressed total512MiB accommodate observed inventory; expanded/intermediate/runtime capacities remain measured/configurable gates before real import. Do not extrapolate representative coverage or weaken gzip validation.

Compatibility boundary: reupload_required refuses managed APPEND until explicit clear-data removes incompatible bases and advances epoch. Clear-data follows the existing EDIT upload/OVERWRITE capability; B06 provides destructive confirmation. Installed RQ2.9.1 features, not unverified3.0-only documentation, control delivery implementation.

### B03 semantic execution tasks

Planner,2026-10-27. Accepted B02 dependency refresh and the appended accepted-B02 section of the research memo are controlling context. No new business questions. The missing historical `.ai/builders/build.bat` remains a stale command; test services were confirmed healthy by the coordinator. No tests or real-file processing were performed by Planner.

Execution DAG: accepted B02 -> **A durable foundations** -> **B checked preparation** -> **C lifecycle integration** -> **independent B03 verification** -> B04. One implementor at a time; every high-risk handoff requires independent Validator GO. Separate commits are permitted for each slice, but B03 remains incomplete until C and integrated verification pass.

[Independent dependency refresh](../_code-context/theiss-b03-dependency-refresh.md) was completed before the refreshed research. B03-A independent readiness review returned GO_WITH_CHANGES for explicit lifecycle/membership/deletion predicates and authoritative PostgreSQL expiry/lease fencing. Planner incorporated both corrections, including renewal/revocation race orders. Narrow independent revalidation returned **GO** on2026-10-27. One Implementor then started A; no runtime acceptance is implied by readiness approval.

- [THEISS-B03-A](../_code-context/completed-task-contracts/THEISS-B03-A.yaml) is the immediately executable handoff after Validator GO: typed frozen context; two durable tables/migration; commit-free fenced repository; finite settings; safe owned staging; unique delivery/inspection in the existing RQ transport boundary. No route/worker/reconciler activates unfinished ingestion. The task includes a lifecycle/operation matrix, PostgreSQL wall-clock expiry/lease guards, immutable accepted membership, deletion-safe ownership and both renewal/revocation race orders.
- [C and B03 verification contract, now archived](../_code-context/completed-task-contracts/THEISS-B03-C.yaml) preserve dependency boundaries. B owns checked lazy serial preparation, generation-owned bounded parts and globally unique exact-key merge; it publishes no dashboard data. C owns access-checked admission/decision/status/reset routes/service, worker heartbeat/publication and existing-loop recovery/cleanup integration. Refresh accepted preceding symbols and expand each exact handoff before its Validator review; these outlines do not authorize skipping that gate.
- The same remaining-task artifact defines `VERIFY-THEISS-B03`: independent rollback, crash-window, stale-worker, confirmation/reset, truthful-progress and cleanup verification. A partial accepted slice is not operational dashboard acceptance.

Selected configurable development refusal limits are64 members,512MiB compressed batch,100MiB expanded per member and total,128MiB intermediates,250000 aggregate rows,2000-row chunks,900-second job timeout,120-second admission/execution leases,20-second heartbeat,86400-second lifetime and3 attempts. These deliberately reject the measured110.96MiB representative. B07 must measure and record actual full-export overrides; no64-times-expanded capacity is inferred.

Revision contract for later integration: first nonempty publication starts at1, later publication increments; clear advances revision and reset_epoch, sets EMPTY and clears the published-contract fingerprint without rewinding revision to null. A zero-eligible APPEND publishes no data change. All public operations check dashboard access; VIEW reads status and EDIT admits/decides/cancels/clears. When both locks are needed, dashboard coordination precedes the batch row. All timing/fencing and identity predicates remain authoritative at the final database write.

### B03 refreshed research handoff, 2026-10-27

[Accepted-B02 seam and installed-runtime research](../_code-context/theiss-b03-ingestion-research.md#accepted-b02-refresh-and-executable-handoff-2026-10-27) confirms the existing selected design and records precise transport/Polars/freshness contracts. Implement B03 through three dependency-ordered semantic slices: B03a durable schema/repository/transport/settings/staging foundations; B03b checked bounded serial preparation and exact-key regrouping; B03c service/API/worker/reconciler/warning/reset integration. Each needs a Planner task and independent high-risk pre-implementation review; only one implementor runs at a time. Separate commits do not constitute B03 acceptance until independent complete cross-slice verification passes.

Keep real-export sizing and API-worker container visibility as B07 measured gates. Existing100MiB expanded-member defaults knowingly reject the measured representative until explicit measured overrides; finite development refusal limits are not an export-capacity promise. Parent must preserve missing historical builder command as an environment limitation, not an executed check.

### B03-B preparation handoff

The accepted B contract in [completed task history](../_code-context/completed-task-contracts/THEISS-B03-B.yaml) now specifies the checked lazy loader, minimal version-aware trusted processor lookup, immutable preparation metadata, serial per-graph daily reduction, cumulative subtotal-plus-merge budgets, globally unique exact-key Parquet merge and bounded publication-record iterator. It owns only those preparation/contract modules and focused tests; it writes no database data. Existing eager loader contracts and B01 validation barriers remain preserved.

A is accepted at `fbeb9eb4`. B signatures and adapters were refreshed from that implementation: `FrozenBatchContext(dashboard_id,uploader_id,binding,reset_epoch)`, ordered `BatchAdmission.members`, server-derived `BatchMemberDeclaration.original_reference`, `ExecutionClaim`, `BatchCounts`, `BatchPreparation`, `Settings.managed_batch` and `BatchStaging` flat generation/token paths. B returns per-member `BatchPreparation` projections for C's `record_prepared_member` call; its final graph chunks retain runtime UUIDs with JSON-safe dims/metrics for bounded storage adaptation. B is accepted at `96895c44` after independent verification. Installed Polars1.41.2 grouped streaming/Parquet behavior remains an Implementor runtime proof, not a static guarantee. No tests or real exports were run/read by Planner.

### B03-C lifecycle handoff

The C contract in [THEISS-B03-C, now archived](../_code-context/completed-task-contracts/THEISS-B03-C.yaml) defines concrete dashboard-scoped create/member-upload/finalize/status/Load/Cancel and data-only-clear operations, public contracts/service interfaces, DI and route exports, graph-scoped uncapped represented-date queries, one atomic publication and bounded recovery/cleanup. It follows the [C integration audit](../_code-context/theiss-b03-c-integration-context.md) and appended selected research decisions; it introduces no source ledger or extra conflict policy.

Publication keeps the external heartbeat through dashboard-lock acquisition, then stops/joins it before batch-row entry; the publication session renews its own still-live claim between bounded operations with statement/lock deadlines below lease margin. Cleanup uses a stable per-batch OS namespace mutex outside the removable root, actual-writer post-acquisition DB fencing, cooperative thread drain, bounded whole-namespace passes and cleanup-token renewal. Namespace lock metadata remains with retained batch history. All data/options/state/result/terminal writes commit once; broker/filesystem operations hold no SQL transaction.

A is accepted at `fbeb9eb4` and B at `96895c44`. C now cites accepted preparation callback/manifest/iterator/registry signatures; only independent C Validator GO remains before implementation. The task records finite timing/pass defaults and meaningful independent-session/process race tests; Planner ran no tests or real-file reads. B07 retains actual shared-volume mutex/visibility and full-export capacity/UI acceptance gates.

C readiness corrections require profile-year options derived from retained `dims.date`, with integrated two-year publication/options proof, rather than reading absent `dims.year`. `ManagedDashboardGuard.lock_dashboard` gains an optional explicit timeout forwarded to the existing `acquire_dashboard_rebuild_lock(timeout_ms=...)`; all C callers use the managed5s bound, while the legacy no-override default remains unchanged. Tests must verify the effective PostgreSQL setting after guard acquisition and a contended wait. These are narrow contract/timeout plumbing corrections, not changes to locking identity or publication semantics.

## B04 preparation

[Preparatory query audit](../_code-context/theiss-b04-query-context.md), [accepted-foundation refresh](../_code-context/theiss-b04-dependency-refresh.md) and [selected query research](../_code-context/theiss-b04-query-research.md) controlled [the original THEISS-B04 contract, now archived](../_code-context/completed-task-contracts/THEISS-B04.yaml). This historical readiness entry required C acceptance and exact producer-interface refresh before independent high-risk Validator GO; current accepted repairs are recorded above.

The detailed handoff owns a dedicated package-query route/service/scalar SQL repository, closed public contracts and error-map/frontend enum parity. One fresh Repeatable Read snapshot covers repeated VIEW authorization, binding/state/runtime ownership, all requested charts and contextual options. Expected-generation mismatch uses a distinct409 code; incompatibility retains its existing meaning. Legacy unmanaged query/filter behavior is preserved.

Complete SQL filtering/display folding/grouping/denominators and ISO/AWW summary calculations precede output bounds. True selected brand OTHERS and pooled OTHERS have distinct identities; missing values are nullable with explicit reasons. The shared profile year affects G05-G10 only; G11 uses an injected business clock, current ISO YTD/prior matching weeks and thresholded-week counts with all-period numerators. Contextual options come from one common-grain graph, exclude their own selection and validate selected values against complete relations across pages. Whole-chart output overflow returns no partial data/comparisons/annotations/summaries.

Independent literal fixtures cover all11 charts and all four measures, duration family invariance/zero duration, pooled weekly6+6, weekly5/20/8 =>AWW33, undefined AWW exclusion and mean75/active-weeks1. Snapshot races interleave publication/clear/provision; option/scope/cap/error tests and unmanaged regressions are explicit. Planner parsed the task YAML but ran no tests or real-data reads. B05 rendering, B06 upload UI and B07 deployment/import performance remain separate gates.
## B05 preparation

[Preparatory query audit](../_code-context/theiss-b05-code-context.md) and the [final gate decision record](../THEISS-B05-GATE-decisions.md) controlled [the original THEISS-B05 contract, now archived](../_code-context/completed-task-contracts/THEISS-B05.yaml). B05 is a generic, resource-driven managed React host: query arithmetic stays on the server; the client materializes typed capability-driven presentations, contextual controls and ordered layout. No business questions remain.

Accepted B04 exposes `POST /dashboards/{dashboard_id}/package-query` (VIEW re-checked inside the snapshot), closed request/generation/result unions, a fresh REPEATABLE READ snapshot per request, complete SQL reductions before output bounds, distinct pooled `others` vs real `brand:OTHERS` group identity, nullable values with explicit reasons, OBSERVED_ONLY coverage, and a 409 `DASHBOARD_PACKAGE_GENERATION_CONFLICT` separate from `DASHBOARD_PACKAGE_DATA_INCOMPATIBLE`. Accepted commits `ef225cb5` + `e496604c`, documented in `df73659f`. B05 consumes those exact interfaces and must replace all-chart results atomically per generation.

## B05 execution

THEISS-B05-GATE is **satisfiable**: accepted B04 commits, exact semantic interface evidence (`src/mkobi/models/dashboard_query.py`), and the controlling research decisions are recorded in the task. The gate opened no contract gap to parent. Layout/presentation metadata join rule: `ChartResult.chart_id` -> `PackageChartDefinition.id` within the SAME generation read, using `DashboardPackageBinding.snapshot.layout`; the response `generation.fingerprint` must equal the binding `fingerprint` or the response is discarded as a 409 conflict. Clock: server `business_timezone`/`reference_date` and `QueryScope` ISO fields only; the browser clock never defines the business date.

Dependency-aware blocks, each with one Implementor and locally checked before the parent's exact-file commit:

| Block | Deliverable | Depends on | Agent need | Commit scope |
|---|---|---|---|---|
| B05-A1 | Typed managed query types + client + generation-safe cache key (isolated additive) | GATE | Implementor only; no preimplementation Validator | `feat(dashboard-ui): add typed managed query client` |
| B05-A2 | Host routing + unmanaged extraction + shared invalidation seam (shared legacy edit) | A1 | Implementor + mandatory preimplementation Validator | `refactor(dashboards): route managed and unmanaged views` |
| B05-B | Resource layout + contextual controls (MUI v9, paged Select all) | A | Implementor only | `feat(dashboard-ui): render managed layout and controls` |
| B05-C1 | Conversion + renderer for G01-G10 (bar/stack/share/grouped/bar_line) | B | Implementor only | `feat(dashboard-ui): convert managed bar chart families` |
| B05-C2 | Scatter G11 + explicit chart states + independent literal fixtures | C1 | Implementor only | `feat(dashboard-ui): present managed scatter and chart states` |
| VERIFY-THEISS-B05 | Independent interaction/visual/compatibility verification | B05 | Validator | (no commit; verification record) |

Risks carried by this block: (1) the unmanaged path must stay byte-for-byte identical — only A2 edits the shared `DashboardView`/`useInvalidateDashboard`, which is why A2 alone is gated; (2) a managed query failure must never fall back to legacy capped rows or silently treat the dashboard as unmanaged; (3) an older API must yield an explicit unsupported/error state; (4) definition capability mismatch blocks rendering with a useful message until matching API/UI versions deploy; (5) enum-parity scope is deliberately bounded to `PackageControlKind` (A1) and `PackageChartKind` (C1) — the other package families stay server-only by decision, with the deferred hardening recorded in A1.

Large-slice decision: B05-A and B05-C were each too large for one safe commit and are split into A1/A2 and C1/C2 (see below). B05-B is kept whole (homogeneous, single control contract, no shared-legacy edit); if it exceeds one commit the natural cut is B1 = state model + top six controls + option pages, B2 = layout + section controls + responsive pairs. The gate's legacy-change condition resolves to A2 only: A1/B/C1/C2 do not modify shared legacy hooks or renderers (and reuse the `PlotlyComponent` wrapper without editing it).

## B06 shared authority and batch dependencies

The [B06-A0 handoff](../_code-context/theiss-b06-a0-cookie-handoff-2026-11-05.md) records the extracted shared auth contract. Independent B06-A0-GATE reviews logout/login, Axios replay, identity publication, prefix cleanup and `VAL-B06-02` before implementation. Accept A0 with headless race regressions independently of B05 and batch readiness. A0 gates DV2-3B and the B06-A controller. Its acceptance also gates V2 export and activation through [Plan 26](26-theiss-dashboard-design-v2-execution.md).

B06-GATE still refreshes the accepted C producer, compatible B05 browser evidence and accepted DV2-3 host before B06-A → B06-B → B06-C. B06-C owns the upload/reset transition barrier, epoch restoration and action mounting. The existing single batch controller consumes A0 and the accepted V2 host seams. Independent B06 acceptance and DV2-5 precede the B07 readiness gate.

## Verification ledger

- Stage0: independent static audit returned; context preserved in linked artifact.
- Initial execution plan and audit context committed as `370e452`.
- Environment: test-db/test-redis started successfully and healthy; no production data changed.
- B01 accepted and committed as `85b21f11`: 53 focused backend tests passed in2.01s; scoped Ruff and mypy passed (7files); CLI validated11charts/8controls/4measures; frontend enum parity26passed; git diff --check passed. Resource-only server classifications and the pre-existing missing HealthStatus classification were the only frontend edits. Null/value checks remain lazy until collection; schema errors are immediate. No real exports or runtime integration changed.
- B02: independent Auditor/Researcher/Planner completed; corrected [THEISS-B02.yaml](../_code-context/completed-task-contracts/THEISS-B02.yaml) received independent pre-implementation GO. Implementation committed as `61908b58` (34 owned files). Combined package/regression run passed440 tests (93 package and347 listed regressions); added preservation/shared-cleanup tests passed24. Frontend36 files/274 tests passed with coverage thresholds; frontend build/lint, required Ruff, package CLI and diff check passed. Required mypy retains one unchanged `services/file_processing.py` Any-return error, independently reproduced from HEAD source; no B02-owned type errors. Independent review passed49 focused tests and found one managed-guard API error-passthrough defect. Repair `1f78cbd3` passed57 focused tests, then14 final provisioning tests including successful ASGI serialization. Independent revalidation passed14 provisioning tests and scoped Ruff and returned GO with no unresolved blocking findings. [Verification record](../_code-context/theiss-b02-verification.md). No real data imported.
- B03-A accepted at `fbeb9eb4`: Implementor reported315 backend tests passed with3 Windows symlink skips covered by12 Linux checks; scoped mypy passed7 files; frontend274 tests passed with coverage, build and lint. Independent review passed35 focused tests with the same3 Windows skips, then12 Linux staging checks and scoped Ruff; no unresolved blocker. B/C integration and real-export/container capacity acceptance remain pending.
- B03-B accepted at `96895c44`: Implementor149 focused tests plus scoped Ruff/mypy4 and resource CLI passed. Independent verification177 tests passed with3 Windows symlink skips already covered by A Linux checks; no unresolved blocker. Checked bounded preparation is accepted; lifecycle integration and operational dashboard acceptance remain pending.
- Final validation and real-data acceptance have not run. Do not claim the dashboard operational until B07/V01 pass.

- B03-B readiness: independent Validator GO after accepted A signature refresh, explicit source/subtotal/final-row accounting and zero-eligible correction. One Implementor started B; no B runtime acceptance yet.

- B03-C readiness: independent GO after accepted B API refresh, calendar-year options derived from canonical dates and explicit C lock-timeout forwarding with legacy defaults preserved. One Implementor started C; complete B03 acceptance remains pending.

- C implementation scope addendum: Linux synthetic admission exposed the legacy MIME structural fallback's comma-only parsing of text/plain CSV. Authorize a narrow optional configured-delimiter extension in services/file_processing.py with comma default preserved; managed admission supplies the frozen trusted delimiter. Focused MIME tests may be updated. No weakening of content, size or gzip validation. Initial synthetic CSV refusal is a reproduced implementation gap, not acceptance.

- User-authorized task cleanup: .ai/tasks now contains only active C, B04-B07, D01, V01 and templates. Completed contracts are preserved under _code-context/completed-task-contracts; retired legacy task files were removed. Accepted prerequisites are metadata, not pending dependency nodes.

- Historical C acceptance assertion at `5e242e11` is unverified: the following independent entry covers B04 producer-interface consumption, not the complete integrated C/B03 gate. The 2026-10-29 evidence audit requires independent C validation before B06; see [the acceptance gap](../_code-context/theiss-b03-acceptance-gap-2026-10-29.md). Observed interface semantics remain one-commit publication of aggregates/options/state/revision/terminal result, unsuffixed metrics, string canonical dims, first revision1, clear advancing revision+epoch and zero-eligible APPEND preserving generation.

- B04 accepted after VALIDATE-THEISS-B04 independent review: **GO**. Implementation commits `ef225cb5` + `e496604c`; documented in `df73659f`. Evidence: 103 managed-query tests passed, 347 regression tests passed, ruff and mypy clean on all B04-listed files, frontend 276 tests passed with build and lint clean. Verified: REPEATABLE READ snapshot before first SQL with no global engine change and always closed; SQL reductions precede caps with no legacy capped reads; generation conflict 409 mapped in both backend maps plus frontend parity, distinct from data-incompatible; OTHERS identity collision preserved; whole-chart OUTPUT_LIMIT returns true count with no partial output; literal independent fixtures. No blocking findings. B05 gate may open.

- B05-GATE planning refresh complete (2026-10-28): THEISS-B05-GATE marked **satisfiable**; accepted B04 commits `ef225cb5` + `e496604c` (docs `df73659f`), audit evidence (`theiss-b05-code-context.md`) and the final decision record (`THEISS-B05-GATE-decisions.md`) recorded. Slices refreshed to A1/A2, B, C1/C2 with explicit contracts. Large-slice split recommended for A and C; B kept whole with a stated fallback cut. Validator preimplementation gate scoped to A2 only (shared legacy `DashboardView`/`useInvalidateDashboard` edit); A1/B/C1/C2 are isolated additive seams that reuse the `PlotlyComponent` wrapper without editing it. No contract gap returned to parent. Planner ran static reads only; no tests, builds or runtime checks.

- B05 implementation complete (2026-10-28), six commits: A1 `905cdb89` typed managed query client; A2 `fe5f15fc` managed/unmanaged host routing; B `2e3832d7` managed layout and controls; C1 `b40e4442` bar/stack/share/grouped/bar_line conversion + renderer (G01-G10); C2 `68b82d89` scatter G11 + explicit chart-state matrix + independent literal fixtures; repair `0161fa35` removed a duplicate JSDoc and stabilized the `applyValidity` effect deps (lint 0 errors/0 warnings). Process note: several Implementor sessions entered deliberation loops and had to be re-briefed; the B parent slice was finished by a mechanical completion pass over the existing WIP modules. A2 preimplementation Validator returned GO_WITH_CHANGES (blank-fingerprint, ExpectedGeneration, refreshGeneration, B06 seam) — all incorporated before A2 began.

- VERIFY-THEISS-B05 independent validation returned **GO**: 368 frontend tests (43 files) pass, 34 backend parity tests pass, build succeeds, lint 0 errors/0 warnings after repair `0161fa35`. All five B05 commits are frontend-only (no backend/resource/dependency changes). Verified: no Theiss-identity dispatch in generic components; server-only arithmetic and the managed view issuing no `/data/aggregated` or legacy filter-values request; generation-safe atomic replacement with distinct 409 generation-conflict vs data-incompatible; capability-driven G01-G11 presentation with null-as-gap and OUTPUT_LIMIT true-count/no-payload; unmanaged path preserved byte-for-byte; B06 header/action + `invalidateManagedCharts/Options` seams present. Adjudicated flags: the B bail-out setter, the `onState` observer seam, and the in-test literal fixtures are all valid; the effect-deps warning was fixed. **Remaining before acceptance:** the task's manual browser/visual synthetic-UI steps (paired/wide and narrow layout, Plotly stacks/annotations/arrows/summary boxes, long legends) were not performed by the automated Validator and remain owed. B06 and B07 remain separately gated; no real-data/deployment acceptance is claimed.

- Handoff repair R1 accepted at a8c39376 (2026-10-28): local121 query tests and374 compatibility checks passed, Ruff14/mypy7/focused parity26 passed. Independent review passed21 focused cases and returned GO. Exact typed annotation/scope and correctness fixes are recorded in the handoff repair verification file. R2 transfer bounds is active; R3 lifecycle design has independent readiness GO only. Overall B04/B05 acceptance remains reopened.

- Handoff repair R2 accepted at40017a69: parent observed151 query tests passed72.18s, scoped Ruff/mypy passed, independent source review GO. Exact count-before-fetch, SQL option pages, actual scatter populations and typed array binds are implemented. R3 owned deadline/cleanup implementation started after its design preflight GO; runtime acceptance remains pending.
