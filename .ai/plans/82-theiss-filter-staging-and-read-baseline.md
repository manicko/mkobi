# Plan 82 — Theiss filter staging, options-first restore, and dashboard read baseline

**Status:** living roadmap for batch 214 → 215 → 216.

**2026-12-04 verification:** Codex returned 215 to rework after confirming that
an active brand search is dropped from the results when a checkbox changes
the draft context. Task 216 remains open for independent live checks and
comparable timings. [Verification report](../research/216-theiss-dashboard-read-and-filter-verification.md).

**Repository:** Tasks 214 and 215 are integrated into `feat/react` by `43f88e41`.
**Sources:** task 215 / 216 YAML (contract), `.ai/research/214-theiss-dashboard-read-and-filter-baseline.md` (§4–§10), `.ai/tmp/audit-214-215-216.md`, `.ai/tmp/214-backend-cost-attribution.md`, `AGENTS.md`, `docs/06-backend/configuration-management-standard.md`.
**Marking:** **[S]** specified by task/acceptance criteria, **[B]** evidenced in baseline/audit, **[A]** planning assumption (stated).

---

## 1. Scope and status

| Task | Type | Status | Contributes | Depends on |
|---|---|---|---|---|
| 214 | research | **done** (`4039118a`) | Reproducible before-baseline: per-stage decomposition, four proven UI defects, two proven cause classes (option discovery vs dispatch-on-edit), smallest supported fix, before/after scenarios A–J. | — |
| 215 | implementation | **rework** | The implementation is merged in `43f88e41`. Retain the active option search when a checkbox changes the draft context. | 214 |
| 216 | verification (Codex-owned) | **open** | Independent filter acceptance and comparable A–J timing. The current results are in the verification report above. | 214, 215 |

Task 215 returns to DeepSeek for the search fix. Codex owns the independent
acceptance gate in task 216.

### Scope boundaries of 215

- Backend change is **one** bounded item: one grouped option pass per request. Deadline (30 s), `max_rows_per_graph=2000`, `max_rows_total=20000`, option page size 100 and analytics/metric definitions are **frozen**. **[S]**
- Frontend change is the behaviour set in AC1–AC4: no dispatch on edit, Apply, scope isolation, options-first restore, retention, retry, searchable/checkbox panels, applied-result summaries/exports. **[S]**
- Non-goals carried from baseline §10.1 are in §6.

---

## 2. Ordered semantic units

Order is derived from *test invalidation*: each unit below changes the observable request shape that the previous unit's tests assert. Backend is independent of the frontend chain and lands first so the FE work is measured against a stable option latency. **[A]**

### U1 — Backend: one grouped option pass (backend implementor)

**Files/symbols:** `src/mkobi/services/dashboard_query_service.py` `_option_pages` / `_option_page`; `src/mkobi/db/repositories/dashboard_query_repo.py` `option_page` (+ new sibling method, e.g. `option_vocabularies`) and `RepositoryInterface` declaration in `src/mkobi/interfaces/repository_interfaces.py`; `src/mkobi/models/dashboard_query.py` `OptionPage`/`OptionControl` unchanged as the response contract.

- Replace the per-control `count(*)` + ordered page + validity probe with **one** scan over the one option graph (`graphs[layout.sections[0].chart_ids[0]]`, per attribution §2), computing every requested data-derived vocabulary; then slice `total_count`, the ordered page window, and validity in Python. **[B]**
- Keep `EXCLUDE own selection` semantics: selected values stay out of their own page; validity is computed against the **complete** distinct set, never the page (`test_each_option_excludes_own_selection_but_keeps_validity`, `test_literal_search_does_not_limit_selected_validity`, `test_page_bounds_total_and_offpage_value_validity` must stay green). **[B]**
- Keep `_option_page` static branches (`rating`, `dimension_mode`) SQL-free and keep `period`'s min/max shape (fold into the same pass only if parity holds; **[A]** treat folding as an in-unit sub-step, not a separate unit).
- **Contract unchanged:** same response fields, same counts, same ordering, same authoritative `validity.valid/invalid`, same page bounds. No schema, index, budget, row-cap or re-import change. **[S]**
- Statement-local `work_mem`: measured 1.31 s at 16 MB vs 4.1 s at 4 MB is the difference between grouped-pass win and loss. **[B]** Per the configuration standard this is an **internal technical constant** (algorithmic bound), so: one named typed constant in `dashboard_query_repo.py` with a documented safety-bound rationale, applied with `SET LOCAL` inside the read transaction, **no ENV override**. It is not a supported deployment-varying control. Requirement: the value must not be copied as a second default elsewhere; the connection-level default stays the deployment's. **[A]**
- Memory guard: distinct cardinalities are small (7/6/41/1023) so result sets are bounded; the risk is planner spill, not row explosion. Sub-step must be verified with `EXPLAIN (ANALYZE, BUFFERS)` on the fixture and must not introduce a dashboard-wide scan (attribution §2 measured 13.4 s / 997 k buffers — forbidden). **[B]**

**Why first:** no frontend file is touched, the response contract is preserved, and it independently removes ~5 s warm from every chart read that still sends the option block. It de-risks 216's A–E timings before the UI changes start. **[A]**

### U2 — Frontend: draft/applied split in the state model

**Files/symbols:** `frontend/src/features/dashboards/model/managedDashboardState.ts` — `useManagedV2DashboardControls`, its `selections` state, `commit`/`setSelection`, `applyValidity`, `ManagedV2DashboardControls` surface; consumer `ManagedDashboardView.tsx` `useManagedV2DashboardControls` call site.

- Introduce explicit `draft` and `applied` selections plus `dirty`/`apply()`/`discard()` on the controls surface. `draft` is what controls render and edit; `applied` is the only input to request construction, persistence and presentation. Today there is exactly one state. **[B]**
- Editing must not write the saved record; only a successful Apply commits storage. Storage scope (actor/session/dashboard/fingerprint/reset_epoch) is unchanged. **[S]**
- `applyValidity` must prune **draft** and only promote to `applied` after validity acceptance, so an invalid value never reaches a request. **[S]**
- Preserve `require_choice` default (`audience` default `null`), never default `All 18+`. **[S]**

**Why second:** every downstream unit (keys, Apply wiring, retention, summaries) reads `applied`; changing state shape after them would invalidate all their tests. Retained: `transitionManagedV2Selection`, `revalidateSelections`, `readManagedV2SavedControls`/`writeManagedV2Selections` signatures where possible. **[A]**

### U3 — Query key and request shaping

**Files/symbols:** `frontend/src/features/dashboards/api/managedDashboardApi.ts` — `buildManagedV2ChartRequest`, `buildManagedV2OptionsRequest`, `managedV2DashboardQueryKey`, `managedV2OptionPageQueryKey`, `managedDashboardContextSignature`, `MANAGED_V2_QUERY_POLICY`; `ManagedDashboardView.tsx` `chartRequest`/`marketRequest`/`marketKey`/`structureKey`/`structureQuery`.

- Chart read inputs come from `applied` only; draft edits derive no new chart key, so no dispatch. **[S]**
- Split the option payload off the chart request: the six global option pages are sent only when an option context actually changed (initial discovery, explicit option-context change), not on every chart read. `entity_scope`/`category_ids`/`entity_ids` from `applied` still ride the scoped requests. Market keeps omitting `profile_year`; structure keeps sending only its year control. **[B]**
- Apply touches only affected scopes: a `profile-year`-only change re-reads structure; a category/entity/audience change re-reads both; an unchanged applied selection re-reads nothing. **[S]**
- `MANAGED_V2_QUERY_POLICY` gains retention input (`placeholderData`/previous-data) — see U6; do not add debounce as a substitute for Apply. **[A]**

**Why third:** keys are the dispatch mechanism; they must consume `applied` before Apply can be wired without firing a request on every intermediate edit. **[A]**

### U4 — Apply action and control wiring

**Files/symbols:** `ManagedDashboardFilters.tsx` (`ManagedDashboardFilters`, `ManagedFilterControl`, `onChange`), `ManagedDashboardView.tsx` controls wiring, `managedDashboardState.ts` apply surface.

- One Apply affordance for the whole filter panel; global and local (profile-year) filters share it. Edits only mutate `draft`. **[S]**
- Apply with an unchanged draft performs no request and no storage write (idempotent). **[S]**
- Apply is blocked until the required audience exists (see U5) and surfaces pending/disabled state while a read is admitted. **[S]**
- Control `onChange` contract to the view remains `(controlId, value)` so the existing control tests keep their seam. **[A]**

**Why fourth:** requires U2 state and U3 keys; wiring Apply earlier would produce either dead state or a dispatch-on-edit leak. **[A]**

### U5 — Options-first restore

**Files/symbols:** `managedDashboardState.ts` `restoreManagedV2Selections`, `readManagedV2SavedControls`, `defaultControlValue`; `ManagedDashboardView.tsx` validity effect (the `applyValidity(...)` effect over `market`/`structure` options), `blocked` derivation, `structureQuery.enabled`.

- On mount a saved selection becomes `draft` (and `applied` only after acceptance), **not** a chart read. Before any chart read, the view issues the option-discovery request and evaluates the saved audience (and other committed values) against **authoritative** validity, which is page-independent. **[S]**
- Valid saved audience → auto-apply and load charts. Absent or invalid audience → audience field empty, explicit prompt, no chart query until the user chooses and clicks Apply. This holds when exactly one audience exists. **[S]**
- Reuse existing non-audience validity rules (`revalidateSelections`, off-page retention) unchanged; preserve the package's `require_choice`; never substitute a default audience. **[S]**
- Distinguish four states in copy/state: no published data, missing selection, pending validity check, options request failure. Replace the non-data `All` audience entry that renders as selected. **[B]**

**Why fifth:** depends on `applied` existing (U2) and on the request split (U3) that allows an options-only first request. It is the only unit that can reintroduce a pre-validity chart query, so it is placed after the key split so the guard is structural, not conditional. **[A]**

### U6 — Last-good retention, pending/error, retry

**Files/symbols:** `ManagedDashboardView.tsx` `results`, `market`/`structure` query results, `exportCapture`, `failed`/`currentProblem` rendering; `managedDashboardApi.ts` `MANAGED_V2_QUERY_POLICY`; keep `managedDashboardReadAdmission.ts` and the `fence`/`execute` generation+authority safeguards untouched.

- Retain the last accepted charts and label them with the **applied selection they belong to** until replacements are accepted; the visible caption must name the retained selection, not the draft. **[S]**
- Pending: charts stay, an "updating" indicator names the new draft. Error: retained charts remain, error is scoped to the failed Apply, draft edits preserved. Retry: re-runs exactly the failed scope set. **[S]**
- Superseded responses, authority loss, resets and replacement publications keep refusing through the existing fence/admission path — retention must not resurrect a stale generation. **[S]**

**Why sixth:** retention reads accepted results and applied selection, both introduced in U2/U5. **[A]**

### U7 — Option panel stays open, searchable, deselectable

**Files/symbols:** `ManagedV2MultiSelect.tsx`, `ManagedDashboardFilters.tsx` option rendering, `ManagedDashboardView.tsx` `fetchOptions` / `optionActions` / `optionCache`.

- Remove the `!market` early return so search and paging work while a chart read or an Apply is pending (options requests are separate from chart requests after U3). **[B]**
- Category renders a checkbox list; brand/active entity dimension renders a searchable checkbox panel; panel stays open across checks. Selected values and their labels survive search, paging and slow/failed chart responses. **[S]**
- Selected values remain visible and individually deselectable in their own panel. **[B]** **Assumption [A]:** solved client-side by merging the draft selection's retained labels into the rendered option list, keeping `exclude_own_selection_from_options` and the API array fields unchanged. No request field or package contract change. If a backend flag proves necessary it is a separate spec decision, not part of 215.
- Empty-selection semantics and API array fields unchanged; audience/measure/grouping mode remain single-select. **[S]**

**Why seventh:** search/paging safety depends on U3's options-only requests and on draft state (U2) so that paging cannot mutate applied. **[A]**

### U8 — Summaries and exports tied to the applied result

**Files/symbols:** `managedDashboardLayoutState.ts` `resolveV2DashboardPresentation` (`summary`), `ManagedDashboardView.tsx` `exportCapture`, PDF/PNG actions.

- Summary text and export capture derive from the **applied authorized** request/response pair, not the live draft. During the retained-chart window the caption must match the visible charts. **[B]**
- Export stays gated on both accepted responses and on the same generation the charts were accepted for. **[S]**

**Why last:** it consumes retention (U6) and applied selection (U2) and must not be built against a moving presentation contract. **[A]**

### Documentation (part of 215 delivery, one unit with U4/U5/U8)

- `docs/02-dashboards/**` and `docs/07-frontend/pages.md`: document draft/applied + Apply, retention rule, options-first restore and the four distinct empty/pending/error states. **[B audit §7.2]**
- `docs/02-dashboards/dashboards-managed-query-api.md`: no contract change expected; add one line only if the grouped pass changes statement ordering/`work_mem` documentation. **[A]**

---

## 3. Test strategy (mandatory)

### 3.1 Deliberate re-specification of existing assertions

Six assertions plus the retention test currently encode **dispatch-on-edit** and **no retention**. They are **re-specified, not deleted**; each keeps its purpose (scope correctness, year isolation, both ids sent, mounted controls) while inverting the trigger from "edit" to "Apply". **[S]**

| # | Assertion | Today | Becomes |
|---|---|---|---|
| 1 | `ManagedDashboardView.test.tsx` `:1240` — `post.mock.calls.slice(1).map(chart_ids)` = `[['annual'],['channels']]` | audience choice dispatches two reads | audience choice dispatches nothing; **after Apply** exactly the same two scoped reads |
| 2 | `:1240`-adjacent — `post.mock.calls[2][1]` has no `profile_year` | market body never carries year | unchanged invariant, asserted on the post-Apply market body |
| 3 | `:1250` — `toHaveBeenCalledTimes(4)` after a year click | year click dispatches immediately | year click dispatches nothing; Apply for a year-only draft adds exactly one structure read; call count asserted after Apply |
| 4 | `:1252` — `calls[3]` matches `{chart_ids:['channels'], profile_year:2025}` | third body is the year read | same body and scope, reached via Apply |
| 5 | `:1441` — `toHaveBeenCalledTimes(4)` after validity settles | validity prune re-dispatches | invalid draft value is never dispatched; corrected draft sends nothing until Apply, then two scoped reads |
| 6 | `:1443` — rebound requests carry `{dimension_mode, category_ids:['Retail'], entity_ids:['Named']}` | both ids on auto-redispatch | both ids on the post-Apply requests (unchanged payload invariant) |
| 7 | `:827` — "preserves mounted controls through loading and displays only the new audience result" | asserts old charts are **absent** during a read | asserts old charts **remain** until the new accepted result replaces them, and that the caption names the retained (applied) selection |

New invariant to state in the test names/comments: **zero chart requests between draft edits; each chart request is attributable to exactly one Apply or one auto-restore acceptance.** **[S]**

### 3.2 New focused tests (frontend, callable seams only — `post` mock / query hooks, no browser)

Per acceptance criterion:

| AC | Test (file → behaviour) |
|---|---|
| AC1 | `ManagedDashboardView.test.tsx`: N draft edits (category ×2, entity ×1, year ×1) → `post` call count unchanged; zero `chart_ids`-bearing calls. |
| AC1 | Apply with category A+B and entity X → one market + one structure call, both carry `category_ids:[A,B]` and `entity_ids:[X]`; `entity_scope` matches. |
| AC1 | Year-only Apply → exactly one call, `chart_ids` = structure set, `profile_year` set, **zero** market calls. |
| AC1 | Apply with unchanged draft → no `post` call and no storage write. |
| AC2 | Slow/failed response mid-Apply: draft edits still mutate, panel open, previously accepted charts present. |
| AC2 | Option search/page while an Apply is pending issues only options-only requests (no `chart_ids`). |
| AC2 | Selected checkbox values + labels survive search text change, page turn and a rejected chart response. |
| AC3 | Valid saved record → first request is options-only; charts load only after validity acceptance; assert call order. |
| AC3 | Invalid saved audience (`valid:[]`, `invalid:[value]`) → no chart call at all, empty audience, explicit prompt. |
| AC3 | Absent saved audience → no chart call, prompt, `chart_ids: []`. |
| AC3 | Single-option audience fixture → still no auto-select, no chart call, prompt until Apply. |
| AC3 | `require_choice` preserved; no `all 18+` default in any body or storage record. |
| AC3 | Four states distinguishable: no data / missing selection / pending validity / options failure. |
| AC2/retention | Retained charts persist through a slow response and through a 503; caption names applied selection, not draft. |
| Retry | Failed Apply → Retry re-runs exactly the failed scope set; success replaces retained charts. |
| Draft | Draft survives a failed Apply, retention window and option search. |
| U8 | Summary and `exportCapture` derive from applied result; during retention the summary equals the retained selection. |
| Model | `managedDashboardState` unit tests: apply/discard/dirty transitions; `applyValidity` prunes draft only; storage write only on accepted Apply. |

Existing suites that must stay green unmodified in intent: `ManagedDashboardFilters.test.tsx` (checkbox render, All hint, invalid message, selection/focus survive paging, off-page label retention, honest placeholder), `managedV2SelectionScope.test.ts`, `managedDashboardReadAdmission.test.ts`, `managedDashboardFence.test.tsx`, `dashboardApi.queryKey.test.tsx`.

### 3.3 Backend differential/parity tests

- **Golden capture before the edit** **[A]:** record `option_page` output (values, order, `total_count`, `validity.valid/invalid`) for every data-derived control and for `offset 0` / off-page / selected-value / search variants on the real repository fixture.
- New parity tests in `tests/dashboard_packages/test_dashboard_query_options.py`: grouped pass equals the golden for counts, ordering, page bounds and authoritative validity, including `exclude_own_selection_from_options` and off-page selected values.
- Keep green: `test_options_only_request_works_without_audience`, `test_each_option_excludes_own_selection_but_keeps_validity`, `test_global_options_ignore_profile_year_narrowing`, `test_static_controls_have_no_data_values`, `test_page_bounds_total_and_offpage_value_validity`, `test_sql_option_page_counts_all_candidates_and_bounds_membership_transfer`, `test_audience_alternatives_keep_other_row_context_and_selected_validity`, plus `test_agent_parity_scenarios.py` and `test_dashboard_query_deadline.py`.
- **Budget untouched:** assert `managed_query_timeout_seconds == 30` and row caps unchanged; add a regression test that the option path never performs a dashboard-wide scan (statement count / graph-scoped predicate). **[S]**
- One integration check that the grouped pass issues one vocabulary statement per request instead of per control (statement-count seam), proving the measured win without timing flakiness. **[A]**

---

## 4. Verification plan for 216 (Codex-owned)

**Environment note (blocking for after-measurement):** running containers bind-mount `C:\py_dev\mkobi` (`app` → `/app/src`, `frontend` → `/app/src`), so worktree edits are invisible. After-change live measurement requires recreating **`app` and `frontend`** from this worktree; the `mkobi_postgres_data` volume and the existing publication (revision 1, epoch 0, 7,112,420 rows) must be **reused, never re-imported**. Use a distinct compose project name or stop the current stack first, because ports 5173/8010 collide; the worktree has no `.env`. **[B]**

**Protocol:** one login and one reused token (5 logins / 300 s limiter); identical request bodies to baseline `.ai/tmp/214/`; serial, never concurrent; ≥3 samples per scenario; report **median and range**; record cache state (warm = shared_buffers miss / page-cache hit) and a `docker stats --no-stream` snapshot beside every sample block. **[B]**

| Scenario | Fixture/body | Baseline | After expectation |
|---|---|---|---|
| A | `options6.json` (`charts=[]`, 6 controls) | 6,048 ms median | ≤ ~2,500 ms |
| B | `options-category.json` (1 control) | 2,887 ms | ≤ ~1,300 ms |
| C | `market-broad.json` | 9,764 ms | ≤ ~6,000 ms |
| D | `structure-broad-2026.json` | 11,395 ms | ≤ ~8,000 ms |
| E | `market-narrow.json`, `structure-narrow-2025.json` | 8,306 / 9,392 ms | −≥30% |
| F | saved-selection initial open (UI reload) | market 14.2–30.9 s, structure 14.4–30.4 s, 2/5 over budget | 0/5 over budget; first chart < 12 s |
| G | profile-year change only | 1 structure request, 7.1–9.4 s, 0 market | 1 request after Apply, < 5 s |
| H | second edit 7.5 s into a read | 1 abort, 7.5 s discarded | 0 chart requests between drafts; ≤1 read per Apply |
| I | 503 recovery | permanent failure | error + Retry; one click recovers |
| J | restored invalid audience | 2 chart reads spent, no prompt | no chart read before validity; explicit choice |

**UI half:** confirm multi-check categories and searchable brand panel with stable labels and paging; fresh/invalid audience waits for explicit choice + Apply; valid saved selection opens automatically; distinct "no published data" state; filters responsive while requests are active. Report request counts, first-chart and full-dashboard time, all 11 charts with values/coverage, and summary/export coherence. **[S]**

**Fixture to be created by Codex:** one disposable synthetic dashboard (tiny CSV upload) with a **single available audience and no saved selection**, to exercise AC3's single-option case that the Theiss fixture cannot. This is not the Implementor's deliverable; 216 must plan it before its browser pass. **[B]**

**Contention:** baseline recorded a second unrelated stack (`mkobi-test-test-*` at ~47%/28% CPU) producing 6.6 s vs 30.9 s spread on one body. 216 must record host load and either idle the second stack or note the confound per sample; composition, not absolute wall clock, is the comparable unit. **[B]**

---

## 5. Risks and mitigations

| Risk | Severity | Mitigation |
|---|---|---|
| `ManagedDashboardView.tsx` is 1,384 lines with fence, recovery, retention, export interleaved; a large edit risks regressions in untested paths. | High | Keep changes additive (new state fields, new derive functions, one new context/selector) rather than restructures; extract new pure logic into `managedDashboardState.ts` / small helpers so it is unit-testable; no move of fence/admission code. |
| `managedDashboardApi.ts` is a declared shared file with task 232 (blocked by 223). | High | Confine 215 changes to request builders/key functions already touched by 215; no generated-contract surface changes; record the touched symbols in the handoff so 232 rebases deliberately. |
| Test inversion: a green suite after the change proves nothing if assertions are quietly relaxed. | High | §3.1 table is the review contract: every re-specified assertion keeps its payload/scope purpose and only changes the trigger. Reviewer must diff the test names in the PR description. |
| Options-first restore could still dispatch a chart read if a guard is conditional on timing. | High | Make it structural: the chart request builder derives from `applied`, and `applied.audience` is only set inside the validity-acceptance path. Add the explicit "no chart call before acceptance" ordering test. |
| Grouped SQL changes validity or ordering semantics. | High | Golden parity capture before the edit (§3.3); validity computed from the full distinct set, page sliced afterwards; ordering asserted explicitly. |
| Grouped SQL memory/spill; statement-local `work_mem`. | Medium | Classified as an internal technical constant per the configuration standard: named typed constant in the repository module, `SET LOCAL` in the read transaction, no ENV, documented rationale, verified with `EXPLAIN (ANALYZE, BUFFERS)` on the fixture; no dashboard-wide scan. |
| Measurement contention corrupts before/after comparison. | Medium | 216 protocol: one stack, serial samples, `docker stats` per block, median+range, explicit cache state. |
| Retention resurrects a stale generation or an unauthorized result. | Medium | Retention keyed to the accepted response's generation tuple; existing fence/authority checks remain the only write path into the retained slot. |
| No `frontend/node_modules` in this worktree. | Low | `npm ci` in `frontend/` before any frontend test (already required by audit §6.5). |

---

## 6. Out of scope / deferred

- `dashboard_filter_values` staleness design (needs a publication-scoped contract: no `published_revision`/`reset_epoch` column). **[B]**
- Analytics/metric/coverage definitions and audience semantics. **[S]**
- 30 s deadline and 2,000 / 20,000 row-cap changes. **[S]**
- Task 232 contract projections and any generated-contract work; login/token-refresh defect (§7.4 baseline) is noted, not fixed here. **[A]**
- Server-side read admission (does not exist; only the frontend mutex) and any server caching. **[B]**

---

## 7. Definition of done and minimal checks

**214 — done** (`4039118a`): baseline + attribution committed; A–J scenarios pinned with cache state; no source/test/doc change.

**215 — done when:**
1. U1–U8 landed with the API contract, counts, ordering, validity, generation checks and budgets unchanged.
2. §3.1 assertions re-specified and §3.2 tests present and passing; no dropped coverage of payload/scope invariants.
3. Docs updated (`docs/02-dashboards/**`, `docs/07-frontend/pages.md`).
4. Implementor runs, in this worktree:
   - `cd frontend && npm ci` (no `node_modules` today), then `npm run test -- src/features/dashboards` (vitest), `npm run lint`, `npx tsc -b` (or `npm run build`, which runs `tsc -b && vite build`).
   - Backend focused pytest: `tests/dashboard_packages/test_dashboard_query_options.py`, `test_dashboard_query_api.py`, `test_dashboard_query_deadline.py`, `test_agent_parity_scenarios.py`, `test_dashboard_query_entity_scope.py`.
   - Manual/no-browser confirmation is not required; report any check that could not run and why.

**216 — done when** Codex publishes `.ai/research/216-theiss-dashboard-read-and-filter-verification.md` with A–J before/after (median + range, ≥3 samples, cache state, `docker stats`), request counts, browser fixture confirmation including the single-audience fixture, and an explicit blocked-scenario list.

---

## 8. Tech Lead decisions (execution addendum)

- **D1 — Documentation split.** The 215 Implementor does not edit `docs/`. At batch close the docs-specialist updates `docs/02-dashboards/**` and `docs/07-frontend/pages.md`, and one Implementor commits those paths separately. U8 therefore ships code and tests only.
- **D2 — Option context vs applied context.** Chart request bodies derive from `applied` only. Option-page requests follow the **draft** filter context, because the panel must narrow values while the user edits (today's behaviour: brand list narrows with the current category selection). A draft edit may therefore refresh option pages but must never dispatch chart data; an option refresh must not block the panel or the search input.
- **D3 — `work_mem` confinement.** The raised statement-local `work_mem` must be confined to the grouped option statement and must be proven not to alter chart-query plans, timing or memory during the same request. If confinement is not clean, keep `period` and any control with unproven parity on the existing path instead of widening the setting. No new ENV setting and no second default value.
- **D4 — Commit split.** U1 lands as its own conventional commit before any frontend file changes. The frontend units land as a second conventional commit that includes the task move. Both diffs are reviewed in isolation; no other staged paths.
- **D5 — 216 handover.** This batch does not create the single-audience fixture and does not run 216. The handover carries the baseline table, scenarios A–J, the fixture blocker, the one-token/serial protocol, and the bind-mount note.

## 9. Validation findings adopted (2026-12-03)

Independent plan validation (`.ai/tmp/validate-plan-81.md`) returned **PASS WITH CONDITIONS**. These are binding for execution:

- **B1 — option context is per control.** `_option_context` clears each control's own field, so one shared scan cannot serve all controls. U1 must group controls by identical context and run one pass per distinct context, or prove a superset scan filtered in SQL. The 1.31 s figure is one unfiltered context and is not general evidence. Golden oracle must cover no selection, one/two categories, brand, audience, search, offset and selected-value validity.
- **B2 — durable option store (U3).** `basePages` and the validity gate currently derive from `market.options`/`structure.options`. Removing option pages from chart reads requires a durable option-page store and a re-pointed validity gate, or the panel empties and validity stops working.
- **B3 — statement-count test re-specification.** `test_sql_option_page_counts_all_candidates_and_bounds_membership_transfer` asserts exact counts `[1,7,1,1]`; it must be deliberately re-specified, never deleted.
- **B4 — AC1 wording.** The zero-request assertion applies to **chart-bearing** calls only; draft edits may refresh option pages (D2).
- **M1/M2 — test targets.** Retention and retry assertions live in the V2 task-183 tests, not the V1 `:827`; at least twelve V2 assertions assume edit→dispatch, so the plan uses an explicit Apply-migration rule instead of "six assertions".
- **M3 — U2–U4 atomic.** The state split is not independently green before Apply exists; U2–U4 land as one coherent change.
- **M4 — option identity (resolved).** Option pages get a durable store and identity independent of chart responses, so `basePages` and validity no longer depend on `market.options`. The **admission mutex is preserved unchanged**: 215's constraints require it and task 182 introduced one physical read per dashboard deliberately. An options request may therefore wait behind an in-flight chart read; AC2 is scoped to "the panel stays open, draft values and labels persist, and the request is issued and served", with a visible pending state — not to concurrent server reads. No second admission lane, no preemption.
- **Year option read (accepted inefficiency).** The store body carries `profile_year`, so a year edit re-reads every option page (~1.9 s) before Apply can accept. Dropping it would remove the only authoritative check of the year selection (`_own_selections` reads `request.profile_year`). Correctness is kept; splitting the year page into its own query is deferred to a follow-up and is measured by 216 scenario G.
- **M5 — SQL ordering/paging.** Ordering, collation, `ILIKE` and page bounds stay in SQL; no Python sort/pagination.
- **M6 — `work_mem` confinement.** Set and restore around the option statement; prove `_coverage` and chart plans are unchanged.
- **M10 — retained tuple.** Retention keeps `{request, response, generation}` together; summary and export read that tuple, not the live request.
- **M11 — discriminating assertions.** "All" audience entry absence and the pre-validity ordering must be the discriminating assertions, not guards that already pass.
- **216 corrections.** A "tiny CSV upload" does not create a managed V2 dashboard (it requires `packages/theiss/apply`); `-p mkobi-wt` would create new volumes/networks rather than reuse `mkobi_postgres_data`; the Theiss fixture has no vocabulary above one page, so live UI paging cannot be claimed.

**Signed: Planner, DeepSeek V4.1 Flash, 2026-12-03.** Tech Lead decisions added 2026-12-03. Validation findings adopted 2026-12-03.
