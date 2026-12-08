# Plan 61 — Admin packaged-dashboard creation rollout (170 → 174)

Owner: Tech Lead. Planner: `planner` subagent (READ-ONLY outside `.ai/plans`, `.ai/tasks`).
Baseline HEAD: `aa0d4e5a` (same commit the audit verified).
Source plan: `.ai/plans/codex/71-admin-package-creation.md` (Codex-owned; unchanged by this plan).
Authoritative audit: `.ai/tmp/audit-170-174.md` (per-task verdicts, P1–P28, corrected order, env commands, top risks).
Canonical task location: `.ai/tasks/todo/170…174-*.yaml` → `.ai/tasks/done/*_DONE.yaml`.
Template: `.ai/tasks/templates/task_template.yaml`. Rules: `AGENTS.md`, `.kilo/rules/project.md`, `.kilo/rules/commands.md`.

## 1. Objective and framing

Ship the **A01 / `G-ADMIN-CREATE`** outcome: an admin can create a *configured* dashboard from
**Admin → Dashboard Management → Create Dashboard** (Blank or From package) without Swagger, while
generic creation is untouched and a large catalog stays searchable without downloading full definitions.

This plan only sequences the five already-settled tasks. **Codex owns live acceptance**: this plan
delivers a truthful `status: done` implementation; `validate_gate: pending` stays until Codex runs
`G-ADMIN-CREATE`. Developer completion is **not** Codex acceptance. No task may label a mocked form
test as live acceptance, or close the A01 gate.

## 2. Execution graph (ordered)

```
170 ─┐
     ├─(serial, 1 implementor)→ 172 ─→ 173 ─┐
171 ─┘                                       ├─→ 174
        (171 ──────────────────────────────┘)
```

- **Order: 170 → 171 → 172 → 173 → 174.** 170 and 171 touch **disjoint files** (170: `registry.py`,
  new catalog module/model/route, `dashboards.py` inclusion; 171: `models/dashboard_package.py`,
  service, `dashboard_packages.py` route, package tests) and are each **independently shippable**, but
  `.kilo/rules/commands.md` caps **one implementor at a time**, so they are **serialized**. Order
  between 170 and 171 is free; this plan runs 170 first (172 needs the 170 catalog shape first).
- **Backend → frontend handoff:** 170+171 finalize the HTTP contracts; 172 encodes them as typed
  clients; 173 builds the picker on 172; 174 integrates and consumes the 171 apply semantics.
- **Why no order change:** the one latent hazard — 172 sending `description` before 171 accepts it
  (`extra="forbid"` → 422) — is already eliminated by 172's `depends_on: ['170','171']`. No risk
  register item forces a reorder.

## 3. Per-task blocks

Each block: the task's own `architectural_decision` keys are **quoted once in §4's contract table and
in the task YAML**; this section references them by key rather than restating.

### 170 — Trusted registry and bounded manifest catalog
- Contract keys: `registry`, `catalog`, `boundary` (`.ai/tasks/todo/170-*.yaml`).
- Files/symbols: `dashboard_packages/registry.py` (`load_dashboard_package` — keep signature/error
  semantics); new `dashboard_packages/catalog.py`; new `models/dashboard_package_catalog.py`; new
  `api/routes/dashboard_package_catalog.py` (`AdminUser`-gated `GET /api/v1/dashboards/packages`);
  `api/routes/dashboards.py` (include the static catalog router **before** `crud_router` — safety
  relies on ordering, `dashboards.py:22` vs `:23`, not on the UUID-conversion 422 path).
- Depends: none. **New seam**: no key→anchor map exists today (only `_PROCESSORS` + hardcoded
  `"theiss"`); build the explicit map; do **not** route listing through the full loader.
- Risks from audit that apply: §8.4 registry blast radius (`load_dashboard_package` is imported by
  the service and test helpers — keep signature), §8.9 `/packages` vs UUID (pin with an API test),
  §8.12 mixed auth styles in one router file (catalog = `AdminUser`; document it).
- Interaction/contract tests required (behaviour level):
  - `test_package_catalog.py`: **fails before / passes after** — empty query matches all; mixed-case
    + whitespace + key/title substring; duplicate titles tie-break by key; multiple pages; beyond-end
    offset → empty; invalid bounds (q>200, offset<0, limit 0/101) rejected; synthetic 10000-entry
    catalog returns ≤limit rows with complete-relation `total_count`; manifest-only reads (instrument
    that no full definition loads on repeated searches); unknown/path-like key fails before resource
    access; invalid trusted manifest → visible failure, not silent omission.
  - `test_package_catalog_api.py`: admin 200; anonymous 401; non-admin 403; RFC 9457 422 body;
    `/dashboards/packages` returns the catalog (not a UUID-parse 422).
  - Interaction: `test_resource_contracts.py` unknown-key/resource-identity guards still pass.
- Verification: `.\Makefile.ps1 test-up` then `.\Makefile.ps1 test-select -k package_catalog -v`;
  `.\Makefile.ps1 lint`; `.\Makefile.ps1 typecheck`.
- **First question the implementor must resolve from code:** how to build a process-lifetime
  immutable manifest-only snapshot from an explicit key→anchor map without touching the full-load
  path, and how the second test-only registration is added without API conditionals.

### 171 — Description + atomic name-conflict reporting
- Contract keys: `description`, `compatibility`, `conflicts` (`.ai/tasks/todo/171-*.yaml`).
- Files/symbols: `models/dashboard_package.py` (`DashboardPackageApplyRequest` — add optional
  `description ≤200`); `services/dashboard_package_service.py` (`apply` creation branch —
  persist description); `api/routes/dashboard_packages.py` (`apply_dashboard_package_endpoint` —
  the only commit/rollback boundary); `tests/…/test_package_provisioning_api.py`,
  `tests/…/test_package_lifecycle.py`.
- Depends: none.
- Risks from audit that apply: **§8.1/§8.2 (HIGH)** structured unique-violation inspection does not
  exist — inspect `sqlstate == '23505'` **and** `constraint_name == 'idx_dashboards_name'` (never a
  string match, never precheck-only), roll back **before** returning 409 (avoid `PendingRollbackError`);
  §8.3 `description` + `dashboard_id` refusal needs `model_fields_set`/`exclude_unset`, not a bare
  Pydantic default, because `extra="forbid"` changes existing validation behaviour.
- Interaction/contract tests required (behaviour level):
  - **fails before / passes after**: duplicate name → 409 `DUPLICATE_RESOURCE` (today = 500) with no
    orphan rows; `{}`/omitted description still compatible; explicit description + `dashboard_id`
    (incl. null) refused with a named validation error; Unicode name accepted; overlong description
    → RFC 9457 422; description persisted in the same transaction; deliberately late failure rolls
    all new owned artifacts back; **an unrelated integrity error is NOT mislabeled** as a name
    conflict; exercise real flush/rollback (do not mock the whole service).
- Verification: `.\Makefile.ps1 test-select -k "package_lifecycle or package_provisioning" -v`;
  `.\Makefile.ps1 lint`; `.\Makefile.ps1 typecheck`.
- **First question:** how to read only the `idx_dashboards_name` unique violation from the
  asyncpg/SQLAlchemy `IntegrityError` at the route rollback boundary while preserving the
  rollback-before-response contract, and whether `DashboardRepository.create` persists `description`.

### 172 — Callable clients and pure form model
- Contract keys: `clients`, `form_model` (`.ai/tasks/todo/172-*.yaml`).
- Files/symbols (net-new): `features/admin/api/dashboardPackageApi.ts`,
  `features/admin/model/dashboardCreation.ts`, `features/admin/model/dashboardPackage.types.ts`,
  `__tests__/dashboardPackageApi.test.ts`, `__tests__/dashboardCreation.test.ts`.
- Depends: **170, 171**.
- Risks from audit that apply: §8.5 generic `createDashboardSchema` is **ASCII-only**
  (`formSchemas.ts:28`) — package mode must use a **distinct** Unicode-compatible rule set; §8.8
  package apply must set `skipAuthRefresh: true` so the single-refresh interceptor cannot replay a
  mutation. Do **not** edit `shared/types/formSchemas.ts` unless a small documented reuse is
  unavoidable (174 depends on it).
- Interaction/contract tests required (behaviour level):
  - **fails before / passes after**: exact path `/dashboards/packages/{encoded key}/apply` called
    **once** with `{name, description?}` and **no** `dashboard_id`/layout/config/acknowledgment;
    AbortSignal propagated on GET; structured `extractApiError` handling; additive response fields
    tolerated; **real shared interceptor** proves a 401 on apply triggers **no refresh/replay**
    (must not mock the interceptor); stale session authority before dispatch or at response ⇒ no
    usable success; both modes; missing selection rejected; Unicode names accepted; description
    bounds; hidden generic `layout` never projected; dirty name preserved on mode change.
- Verification: `.\Makefile.ps1 fe-test-fast <file…>` (2 files); `.\Makefile.ps1 fe-lint`;
  `npm --prefix frontend run build` (tsc -b) — run at 172 close to catch type regressions early.
- **First question:** how to represent the discriminated Blank/Package model so generic vs package
  name rules never mix, and how to send the apply POST with `skipAuthRefresh` so 401 yields no
  replay while 409/422 settle as definite refusals.

### 173 — Accessible bounded package picker
- Contract keys: `interaction`, `boundedness`, `states` (`.ai/tasks/todo/173-*.yaml`).
- Files/symbols (net-new): `features/admin/ui/DashboardPackagePicker.tsx`;
  `features/admin/model/useDashboardPackageCatalog.ts`;
  `__tests__/DashboardPackagePicker.test.tsx`. Uses `useDebounce(value, 300)`, TanStack Query, and
  172's client. **MUI Autocomplete has zero in-repo precedent** (installed, unproven).
- Depends: **172**.
- Risks from audit that apply: §8.6 MUI Autocomplete is new-in-repo (a11y wiring from scratch,
  `filterOptions` disabled, `freeSolo` off, page buttons *outside* the listbox, no new dependency);
  §8.5 keep package-name rules distinct. No Theiss-specific conditional.
- Interaction/contract tests required (behaviour level):
  - **fails before / passes after**: debounced server-side search with **no local refiltering**;
    page replacement with accessible Previous/Next; selection survives page/search replacement;
    duplicate titles distinguished by key/version and independently selectable; synthetic
    10000-result relation keeps rendered options at **≤20 + selected descriptor** (assert request
    counts and option counts, not a mocked total); reversed order, aborted requests, session
    replacement, disable/unmount and read failure cannot replace options/selection with stale data
    or emit a create; keyboard focus, Enter, Escape, page nav; loading/empty/error+retry states;
    error never clears an accepted selection and never invents a fallback.
- Verification: `.\Makefile.ps1 fe-test-fast <picker file>`; `.\Makefile.ps1 fe-lint`.
- **First question:** how to keep rendered options bounded to one 20-row page + the selected
  descriptor (MUI `filterOptions` disabled, `freeSolo` off) while aborting superseded reads and
  surviving page/search replacement with no in-repo precedent.

### 174 — Form integration, completion and docs
- Contract keys: `form`, `submission`, `recovery`, `completion`, `docs`
  (`.ai/tasks/todo/174-*.yaml`).
- Files/symbols: `features/admin/ui/DashboardManagement.tsx` (create dialog, submission,
  completion); optional `ui/CreateDashboardDialog.tsx`; `__tests__/DashboardManagement.test.tsx`
  (+ optional `CreateDashboardDialog.test.tsx`); docs `11-guides/create-dashboard.md`,
  `07-frontend/architecture.md`, `02-dashboards/dashboards-api.md`,
  `99-reference/agent-verification-playbook.md` (correct obsolete **MG-1** "API-only … no UI
  provisioning screen" claim; retain callable/API recipes).
- Depends: **171, 172, 173**.
- Risks from audit that apply: §8.7 invalidate **exactly** `['admin','dashboards']` **and**
  `['dashboards','my']` (a bare `['dashboards']` over-invalidates detail/aggregated/query caches);
  §8.8 ambiguous-outcome UX — no retry, no navigation on transport failure, plus a **synchronous**
  double-submit guard (the dialog today only disables on `isPending`); §8.11 docs parity.
- Interaction/contract tests required (behaviour level):
  - **fails before / passes after**: package mode sends **one** apply POST (no generic create/PUT,
    no hidden layout/ack); generic payload/validation and management actions stay compatible;
    navigation to the returned `dashboard_id`; **both** list keys invalidated; duplicate
    clicks/Enter/re-render cannot send twice; validation/duplicate/auth failures retain state; lost
    response shows uncertainty without retry; stale authority cannot navigate or mutate the next
    session's cache; selecting another page/package never overwrites an edited name; loading/error/
    empty catalog does not disable independent Blank creation.
- Verification (once, after final edits): `.\Makefile.ps1 fe-test` (full suite) + `.\Makefile.ps1
  fe-lint` + `npm --prefix frontend run build`; **plus backend regressions** for 170/171:
  `.\Makefile.ps1 test-select -k "package_catalog or package_lifecycle or package_provisioning" -v`.
- **First question:** how to wire mode switch + picker + submission into the existing dialog so
  generic creation is byte-compatible, package success navigates to the returned id and invalidates
  both keys, and an ambiguous transport failure is surfaced without retry.

## 4. Cross-task contract table

| Contract element | Shape | Owner (produces) | Consumer | Note |
|---|---|---|---|---|
| Catalog item | `{key: string, title: string, version: string}` | **170** | 172, 173 | direct `DashboardPackageManifest` projection (`key/title/version`) |
| Catalog page | `{items: CatalogItem[], total_count, offset, limit}` | **170** | 172, 173 | `total_count` = matching relation before slicing; beyond-end → empty |
| Catalog query | `q` ≤200, `offset ≥0` def 0, `limit 1..100` def 20 | **170** | 172, 173 | trimmed/casefolded substring on title **or** key |
| Apply request | `{name: string, description?: string ≤200}` (no `dashboard_id`, no layout/config/ack) | **171** (field) / **172** (client) | 174 | `name` min 3/max 100, Unicode-tolerant at package boundary |
| Apply response | `dashboard_id: UUID` (project this only) + additive `changed/binding/data_state/preview` | **171** | 172, 174 | **172 must NOT assume a full binding DTO** — project `dashboard_id` and tolerate additive fields |
| Duplicate conflict | 409 `DUPLICATE_RESOURCE`, `application/problem+json` | **171** | 172, 174 | 174 must not assume 409 exists before 171 lands |
| Generic create (unchanged) | `{name, description?, layout?}` → `POST /dashboards/` | existing | 174 | 172 must keep `createDashboardSchema` untouched |

**Ordering flag:** 172 sending `description` is only valid **after 171** adds the field (else
`extra="forbid"` → 422); encoded by 172's `depends_on: ['170','171']`.

## 5. Risk register and mitigations

| # | Risk | Mitigation (owner) |
|---|---|---|
| a | 171 mislabels integrity errors (broad catch / string match) | Inspect `sqlstate == '23505'` **and** `constraint_name == 'idx_dashboards_name'` via `exc.orig`; re-raise everything else unchanged; never precheck-only. Roll back before the 409. **(171)** |
| b | ASCII-only generic name schema leaks into package mode | Package mode uses a **distinct** Unicode-compatible rule set in `dashboardCreation.ts`; do not reuse `createDashboardSchema` regex; 174 keeps the generic path's ASCII error green. **(172, 174)** |
| c | MUI Autocomplete has no in-repo precedent | Bounded options (≤20 + selected), `filterOptions` disabled, `freeSolo` off, selection survives page replacement, page buttons outside the listbox; author a11y from scratch. **(173)** |
| d | Invalidation over/under-reaches | Invalidate **exactly** `['admin','dashboards']` and `['dashboards','my']`; never a bare `['dashboards']` prefix. **(174)** |
| e | Interceptor replays a mutation; double submit | Set `skipAuthRefresh: true` on the package apply POST so a 401 cannot refresh/replay; add a **synchronous** in-flight guard, not only `isPending` disable. **(172, 174)** |
| f | 170 registry refactor blast radius | Keep `load_dashboard_package` signature/error semantics; add a separate anchor map + catalog reader; never list via the full loader. **(170)** |

## 6. Status table

| id | status | commit | notes |
|---|---|---|---|
| 170 | pending | — | backend registry + catalog |
| 171 | pending | — | backend description + 409 |
| 172 | pending | — | frontend clients + model |
| 173 | pending | — | frontend picker |
| 174 | pending | — | integration + docs |

## 7. Definition of done (mirrors each task's `acceptance_criteria`)

- **170:** focused catalog unit/API tests + existing resource-contract/provisioning regressions green;
  `lint`; `typecheck`; task moved to `done/170-*_DONE.yaml`; one scoped commit.
- **171:** focused request/route/lifecycle tests green (real flush/rollback); existing package
  provisioning/ownership regressions green; `lint`; `typecheck`; moved to `done/171-*_DONE.yaml`;
  one scoped commit.
- **172:** focused client/model + existing auth/interceptor/form-schema tests green; `fe-lint`; tsc.
- **173:** focused picker/query/client tests green; `fe-lint`.
- **174:** **full** frontend suite + `fe-lint` + build once after final edits; **backend regressions
  for 170/171**; moved to `done/174-*_DONE.yaml`; one scoped commit. Every task: leave
  `validate_gate: pending` until Codex accepts.

## 8. Agent assignments and rationale (decisive)

| Task | Agent | Research needed? |
|---|---|---|
| 170 | implementor (DeepSeek) | **Yes — research.** Key→anchor map shape, immutable snapshot, second test-only registration without API conditionals, and the static-route safety guarantee are non-trivial design. |
| 171 | implementor (DeepSeek) | **Yes — research.** Structured unique-violation handling (sqlstate + constraint name) and `description`/`dashboard_id` `model_fields_set` semantics have no existing pattern. |
| 172 | implementor (DeepSeek) | No — resolvable from code. Discriminated model + projection over existing `axiosInstance`/session primitives; folder layout is settled. |
| 173 | implementor (DeepSeek) | **Yes — research (highest).** MUI Autocomplete without precedent: a11y wiring, async bounding, stale-response fencing. |
| 174 | implementor (DeepSeek) | No — resolvable from code. Integration wiring, cache keys and docs are known; audit P16/P17/P25 give the exact seams. |

All four implementation findings land on **one implementor at a time**; research may run ahead of the
implementor it supports, but implementor concurrency is **1**.

Signed: planner
