# Task 312 — Theiss profile-year request lifecycle and the immediate transition

**Researcher:** DeepSeek V4.1 Flash · **Date:** 2026-12-08 · **Worktree:** `C:\py_dev\mkobi\.worktrees\playful-cabin`
**HEAD:** `42e15e911c9e7303b6bde2ff9f334366bc49ed0e` (`docs(decisions): qualify managed chart colour stability for neighbour-aware assignment (P14)`), which contains `c7581ca0` (G11 task scoping), `4512b45d` (AC3 correction in 306/312/315) and `09845595` (task 301).
**Task:** `.ai/tasks/todo/312-research-theiss-profile-year-request-lifecycle.yaml` (research) · **Gate for:** 306 (`depends_on: ['301','312']`, `status: blocked`), verified live by 315.
**Inputs read:** the task card, `.ai/tmp/audit-312-313.md` (§1, §3, §4), `.ai/plans/87-ingestion-closeout-and-residual-fixes.md` §9, `.ai/problems/04_theiss_dashboard_followup_problems.md` §4, tasks 306 and 315, `docs/02-dashboards/dashboards-managed-query-api.md`, `docs/07-frontend/pages.md`, and the source/tests named below.
**Read-only:** no source, test, doc, task, plan or config file was modified. The only writes are this report and the two throwaway probes under `.ai/tmp/` (AGENTS rule 17). No Git mutation, no stack start or stop.

---

## 0. Commands run (recorded)

| # | Command | Result |
|---|---|---|
| G1 | `.\Makefile.ps1 fe-test-fast ManagedDashboardView.test.tsx ManagedDashboardFilters.test.tsx` | **3 files / 185 tests passed**, 113.52 s (vitest 4.1.7, jsdom). The two named files plus `UnmanagedDashboardView.test.tsx`, which matches the first filter as a substring. 301 has landed, so both gate files are clean and the run is reproducible |
| G2 | `.\Makefile.ps1 test-select tests/dashboard_packages/test_dashboard_query_calculations.py -q` | **107 passed**, 51.42 s (Python 3.12.15, pytest 9.1.0, test-db `:22733` healthy) |
| G3 | `.\Makefile.ps1 test-select "tests/dashboard_packages/test_dashboard_query_calculations.py::test_g11_profile_year_selects_the_calendar_window" -q` | **1 passed**, 3.22 s — the test **exists** (it is `tests/dashboard_packages/test_dashboard_query_calculations.py:812`), so no substitute was needed |
| G4 | `.\Makefile.ps1 test-select .ai/tmp/312_g11_scope_probe.py -q -s` | **5 passed**; printed evidence recorded in §5.2 (throwaway probe, real service, real fixtures) |
| G5 | `.\frontend\node_modules\.bin\vitest.cmd run --root . .ai/tmp/312_request_key_probe.test.ts` | **3 passed**; request/key identity evidence in §4.3 (throwaway probe, real builders) |

Tree state at HEAD: the git index carries uncommitted `.ai` edits by the maintainer (the 312/306/313 task cards, plan 87, requirements, 302/308) and two untracked sibling reports (307, 311). The amended AC3 is committed at HEAD (`git show HEAD:.ai/tasks/todo/312-*` contains "intersected").

**Concurrent tree changes (recorded, not mine).** The worktree is shared. When this research started, `frontend/`, `src/`, `tests/` and `docs/` were clean; by the end of it, unrelated in-flight edits had appeared (`src/mkobi/api/routes/{upload,ingestion_batches}.py`, `src/mkobi/app.py`, `src/mkobi/config.py`, a new `src/mkobi/api/multipart_spool_slots.py` and `tests/test_upload_spool_slots.py`, `docker/docker-compose.yml`, four docs, `.ai/context/config-catalog.json`). G1–G5 passed in the state described above; none of the selections touches those modules, but the Python gates are only byte-reproducible at a fixed HEAD, so 306 must re-run its gate at its own revision (plan 87 §9 definition of done, item 4).

---

## 1. The current request sequence (deferred year)

### 1.1 What carries the year

| Element | Source anchor | Behaviour |
|---|---|---|
| Scope membership | `frontend/src/features/dashboards/api/managedDashboardApi.ts:267-285` (`chartScope`) | `theiss` G05–G10 (`profile_year`/`display_group`) and G11 (`profile_year`/`observed_weeks`, `kind: scatter`, no `scatter` block, no arrows) are `structure`; G01–G04 are `market` |
| Year in the body | `managedDashboardApi.ts:300-314` (`buildManagedV2Request`) | `...(scope === 'structure' && profile_year != null ? { profile_year } : {})` — the market body can never carry it; `date_interval` and `entity_scope` come from the same normalized context for both scopes |
| Body source | `frontend/src/features/dashboards/ui/managed/ManagedDashboardView.tsx:900-908` | `chartRequest(scope)` is built from **`applied`**; `marketRequest`/`structureRequest` derive from it. `optionRequest` (`:904-906`) is built from **`draft`** |
| Key identity | `managedDashboardApi.ts:175-203` (`managedDashboardContextSignature` includes `profile_year`), `:344-372` (`managedV2Key` = prefix + dashboard + actor + sessionRevision + generation + context signature + body shape) | A year change changes the **structure** key only; the market body is byte-identical, so its key is unchanged (proved in §4.3) |
| Read enablement | `ManagedDashboardView.tsx:1114-1124` | `chartReadable` requires an applied audience; the structure query additionally requires `marketRequest.audience` |

### 1.2 The draft → applied boundary today

| Operation | Anchor | Effect |
|---|---|---|
| `setSelection` | `frontend/src/features/dashboards/model/managedDashboardState.ts:1260-1269` | Writes `draft` only, through `transitionManagedV2Selection` (`:424-460`); a year edit is accepted only if `isCivilYear(value)` (`:452-453`, `:379-381`) |
| `apply` | `managedDashboardState.ts:1271-1290` | Requires: draft ≠ applied; a recorded validity snapshot that describes **the exact draft**; a selected audience; audience validity `true`; `invalidSelectionValues(...).length === 0`. Then persists and promotes the **whole draft** |
| `applyValidity` | `managedDashboardState.ts:1323-1335` | Prunes the **draft** only; a reported-invalid year becomes `null` (`revalidateSelections` V2 branch `:598-621`, year slot `:614-616`) |
| `discard` | `managedDashboardState.ts:1317-1321` | `draft = applied`, validity forgotten, no request of its own |
| Delivery patch | `ManagedDashboardView.tsx:1545-1558` (`applyAction`), `ManagedDashboardFilters.tsx:244-265` | One Apply for the whole panel; `disabled: !optionStoreCurrent \|\| !audienceSelected`; the year toggle itself is `SegmentedControl` (`ManagedDashboardFilters.tsx:933-964`) driven by `displaySelections` (`ManagedDashboardView.tsx:1511-1513`) |
| Applied year read-back | `ManagedDashboardView.tsx:1188` (`resolvedYear`), `:1511-1513` | The displayed year falls back to the **response's** `scope.profile_year` while the draft year is null |

**Sequence today (a year change):** click year → `handleChange` (`ManagedDashboardView.tsx:1356-1379`) → `controls.setSelection` → **draft only** → the draft option context changes, so one **options-only** read is issued (`optionStoreRequest`, `:909-911`; enabled at `:1111-1113`) and Apply is disabled until that snapshot is current → click **Apply** (the test helper itself waits for this, `ManagedDashboardView.test.tsx:277-282`) → `controls.apply()` promotes the whole draft → the structure key changes → exactly one structure read, now with `profile_year` → the market key is unchanged, so no market read.

### 1.3 The expectation(s) that pin deferred year application

Four independent assertions in `frontend/src/features/dashboards/__tests__/ManagedDashboardView.test.tsx` fail on the target behaviour. Each asserts **zero chart dispatch immediately after a year click** and relies on the following Apply.

| # | Test (line) | Pinning assertion | Why it pins deferral |
|---|---|---|---|
| P1 | `discovers options only, applies the audience as the first chart read and re-reads only structure on a year Apply` (`:1284`) | `:1325-1327` — click `2025`, then `expect(chartBodies()).toHaveLength(2)`; `:1328-1331` Apply → `structureReads() === 2`, last body `{ chart_ids: ['channels'], profile_year: 2025 }` | The count must still be 2 (the two Apply reads) right after the click |
| P2 | `never dispatches a queued option search that becomes obsolete, and admits the current one` (`:2569`) | `:2590-2595` — click `2025`, then `expect(state.dispatched.some(structure && year 2025)).toBe(false)`; `:2596-2599` Apply → `true` | Explicit "no 2025 structure body before Apply" predicate |
| P3 | `re-reads exactly one structure body and no market body for a year-only Apply` (`:2757`) | `:2769-2774` — click `2025`, then `expect(chartBodies()).toHaveLength(2)`; Apply → `structureReads() === 2`, `marketReads() === 1` | The structure count may move only after Apply |
| P4 | `carries a global category and a local profile year in one Apply` (`:2784`) | `:2796-2800` — three draft edits including the year, then `expect(chartBodies()).toEqual([])`; `:2803-2814` Apply → one market (no year) + one structure (year 2025) | Asserts the year edit is one of the "no chart read" edits |

Comments that state the same contract in prose: `:1326`, `:2590-2592`, `:2798-2799`. Tests that merely *use* Apply after a year click but assert nothing about the click — `:1340`, `:1361`, `:1378`, `:2985` — keep passing under the target behaviour (the Apply click becomes an `unchanged` no-op), so they need a comment fix, not a rewrite.

Also pinned around the year: the export pairing deliberately **excludes** the year (`ManagedDashboardView.tsx:194-212`, `sameChartSelection`; consumed at `:1571-1587`), and the option pages are keyed by the **draft** (`docs/07-frontend/pages.md:280-285`, code `:904-911`).

---

## 2. State-transition and request matrix

Legend: `D` = draft, `A` = applied. "Chart reads" excludes options-only bodies (the tests count them with `chartBodies()`, `ManagedDashboardView.test.tsx:2712-2715`).

### 2.1 Today (HEAD)

| # | Trigger | D (year / main) | A (year / main) | Requests dispatched | Visible / export | Anchor |
|---|---|---|---|---|---|---|
| T0 | First mount, no applied audience | restored or defaults; year may be null | audience cleared | one options-only discovery; **no chart read** | audience-required message; export null | `:1242-1262`, `:1114-1124`, `:1571-1587` |
| T1 | Apply a main scope (audience) | unchanged | = D | one market + one structure (both without a year when the draft year is null) | charts render; export available | test `:1307-1309`, model `:1286-1289` |
| T2 | Click a year | year = 2025 | **still the last accepted year (2026 here)**, never the clicked one | **options-only** read for the new draft context; **no chart read** | toggle shows 2025 (draft), charts show the accepted year; Apply disabled until the option snapshot re-accepts; export still the old pair | `:1356-1379`, `:909-911`, `:1547`, P1–P4 |
| T3 | Apply with a year-only change | 2025 | 2025 | **one structure read**, `profile_year: 2025`, applied interval; **no market read** | charts update after the response; storage record rewritten | `:1271-1290`, P1/P3, `:1336-1337` |
| T4 | Discard after a year edit | 2025 → applied year | unchanged | none (the option context reverts; a cached options key may satisfy it) | toggle returns to the applied year | `:1317-1321` |
| T5 | Invalid year reported by the option page | year → `null` (pruned) | unchanged | options read as the context changes; no chart read until Apply | control cleared; Apply then sends no year | `:1323-1335`, `revalidateSelections:614-616`, test `:1501-1546` |
| T6 | Out-of-order (`2025` held, then `2026` applied) | last click | last Apply | the older read settles and is refused; its key id is no longer the live `structureId` | the older body never becomes visible | `:1067-1077` (`current()`), `:1086`, `:1126-1130`; test `:3017-3048` |
| T7 | Year-only structure failure → Retry | unchanged | unchanged | Retry refetches exactly the failed structure key | retained pair stays visible | `:1531-1536`, test `:2985-3015` |
| T8 | Reload with a saved year | restored year | audience cleared, then restore | discovery → options-only restore → one market + one structure with `profile_year` | year toggle pressed from the applied selection | `managedDashboardState.ts:1242-1249`, `:1292-1315`; tests `:1361-1376` |

### 2.2 Target (the transition this report recommends)

Only the two rows that change are listed; every other row above is preserved.

| # | Trigger | D (year / main) | A (year / main) | Requests dispatched | Visible / export | Guard reused |
|---|---|---|---|---|---|---|
| N2 | Click a year | year = 2025 | **year = 2025 only**, every other applied slot untouched | **one structure read** with `profile_year: 2025` and the last applied main filters; **no market read**; the draft option context still refreshes options-only (one read, which the admission lease may serialize with the structure read) | toggle and charts name 2025 as soon as the structure response is accepted; the previous pair stays visible and exportable meanwhile | key identity (§4.3), `chartReadable` `:1118-1124`, admission `managedDashboardReadAdmission.ts:99-181`, retained pair `:1138-1160`, `sameChartSelection` `:201-212` |
| N3 | Apply with dirty main filters after a year commit | year = 2025, category = Retail | year = **2025**, category = previous | one market + one structure carrying the new category and the **retained** year | charts update on acceptance; storage record written | `apply` `:1271-1290` unchanged |

Consequences that 306 must implement or explicitly accept (each is a real behaviour, not a preference):

- **The draft year must move with the applied year** (or the toggle would show a pending value for a chart that already changed). `dirty` then compares only the main slots.
- **Storage**: the applied record is written by the commit (`writeManagedV2Selections`, `:1287`), because no Apply follows; otherwise a reload would silently revert the year. This narrows — it does not bypass — the "only Apply writes" invariant documented at `:1223-1226`.
- **Apply's other guards stay**: dirty-main Apply still needs the recorded-validity snapshot and `invalidSelectionValues` (`:1277-1286`); the year commit reuses `transitionManagedV2Selection` (civil-year shape) and must keep the prune cascade coherent (T5).
- **The option read on every year click remains** (the option key embeds `profile_year`, §4.3); the commit must not wait for it (otherwise "immediate" costs the same round trip as today) and must tolerate the later snapshot reporting the committed year invalid (T5) by clearing the applied slot too, not just the draft.

---

## 3. Effective year and eligibility, end to end

### 3.1 Server: the year is intersected with the applied interval

| Step | Anchor | Fact |
|---|---|---|
| Global scope | `src/mkobi/services/dashboard_query_service.py:1128-1142` (`_base_scope`) | `date_start/date_end` come from `request.date_interval` |
| Structure scope | `dashboard_query_service.py:713-748` | Resolved **only** when a requested chart is a V2 structure chart, from the market-rank graph, with `request.profile_year` |
| Resolution | `dashboard_query_service.py:914-946` (`_resolve_v2_structure_scope`) | `year is None` → `latest_profile_year(...)` (`:922-925`); year outside 1..9999 → `VALIDATION_ERROR` "Structure year must be from 1 to 9999" (`:929-933`); then `start = max(global.date_start or Jan 1, Jan 1)`, `end = min(global.date_end or Dec 31, Dec 31)` (`:934-938`); an empty intersection leaves `date_start/date_end` **null** with `profile_year` kept |
| G05–G10 | `dashboard_query_service.py:1644-1672` (`_profile_chart`) | Uses `structure_scope` verbatim when present |
| G11 | `:1205-1219`, `:1899-2005` (`_profile_scatter_chart`) | Requires `structure_scope`; reads with `scope` (the interval gate is `if scope.date_start is not None`, `:1928-1942`); publishes `ProfileScatter(year=year, ...)` from `scope.profile_year` (`:1910`, `:1995-2005`); a null year yields an empty envelope (`:1911-1912`) |
| Declared year scope | `src/mkobi/dashboard_packages/theiss/filters.json:73-83` | `profile-year`, `field: year`, `scope: profile`, `default_policy: latest_year`, `chart_ids` = G05–G11 |
| G11 declaration | `src/mkobi/dashboard_packages/theiss/charts.json:133-142` | `weekly-weight-scatter`, `kind: scatter`, `period: profile_year`, `denominator: observed_weeks` |

### 3.2 Eligibility (which years a reader can choose)

The year control's candidates are data-derived from `dims.date` under the general row context, **excluding the year itself**, and the context keeps the applied interval (`_option_context`, `dashboard_query_service.py:2693-2718`; `_own_selections` excludes the requested year, `:2670-2692`; page assembly `:2403-2499`, `:2605-2626`). So the offered years are exactly the observed years inside the requested interval — proved in §5.2 (`['2026']` for `2025-03-01…2026-09-30`, `['2025']` for `2025-01-01…2025-12-31`).

Two consequences for the frontend:

- `validity.valid/invalid` describe only the **currently requested** values (`_assemble_option_page`, `:2613-2625`), so an accepted page cannot "validate" a year that has not been requested yet. The only year evidence available on click is **candidate membership** in the toggle list itself. This is the factual basis for the verdict in §4.4.
- Because the option request embeds `profile_year` in its context signature (`managedDashboardApi.ts:175-203`), a year click changes the option-store key and therefore re-issues an options-only read even though the server answer is invariant to the year (`_option_context` zeroes it). This is pre-existing churn, not introduced by 306.

### 3.3 The V1-only "fixed current ISO YTD" path

`_chart_scope`'s `is_scatter` branch keys on `PackagePeriodPolicy.CURRENT_ISO_YTD` and nulls the dates and the year (`dashboard_query_service.py:1144-1162`; enum `src/mkobi/models/enums.py:572`). **No Theiss V2 chart declares that period** (`src/mkobi/dashboard_packages/theiss/charts.json` has only `calendar_year`, `comparable_ytd`, `iso_week_previous_year`, `profile_year`). The only `current_iso_ytd` scatter in the tree is the frozen V1 fixture (`tests/dashboard_packages/fixtures/theiss_frozen_v1/charts.json:76`), and the API contract says so explicitly: `date_interval` "Constrains V2 G11; V1 G11 retains its business-clock ISO window" (`docs/02-dashboards/dashboards-managed-query-api.md:82`), `profile_year` "V2 structure year for G05–G11, intersected with the global interval; … V1 G11 ignores it" (`:84`), plus `:116-128` ("G05–G11 share the selected structure-year rank"; "V2 G11 returns `profile_scatter`"). **AC3 as amended is correct and needs no product ruling**; audit finding M1 is resolved by `4512b45d`.

---

## 4. research_gate verdict

### 4.1 Verdict: `go-with-changes`

A traced route exists, it uses only existing request identity, generation, admission and export guards, and it leaves `apply` untouched for every other control. It still needs a precise state boundary, one guard decision (which validity evidence accepts the year) and four test rewrites, so 306 must be amended before dispatch rather than dispatched as written.

### 4.2 The recommended transition (one sentence)

**Promote only the `profile_year` slot into `applied` through a new scoped commit inside `useManagedV2DashboardControls` that copies exactly that slot (never the draft), keeps the existing civil-year transition and the existing prune cascade, and lets the unchanged query-key identity dispatch exactly one structure read with the last applied main filters — no Apply click and no market read.**

### 4.3 Request assumptions (verified, not assumed)

| Assumption | Proof |
|---|---|
| Market body carries the applied interval and never the year; structure carries both | probe G5, assertion 1 (`312_request_key_probe.test.ts`), source `managedDashboardApi.ts:300-314` |
| A year change leaves the **market key byte-identical** and changes only the structure key | probe G5, assertion 2 — this is what makes "no new market request" structural, not a convention |
| Year-only change dispatches exactly one structure read | implication of the above plus `ManagedDashboardView.tsx:1118-1124` (`enabled` is a function of the key) |
| Option pages stay keyed by the **draft** | `:904-911`, `docs/07-frontend/pages.md:280-285`; probe G5 assertion 3 (the option key moves with the draft year) |
| The commit may act while `optionStoreCurrent === false` **for the year slot only** | required because the accepted page cannot pre-validate an unrequested year (§3.2); `applyAction.disabled` (`:1547`) must stay as-is for dirty main filters |
| Export stays coherent without a year | `sameChartSelection` excludes `profile_year` (`:194-212`), the retained pair is written only when coherent (`:1156`), and `exportCapture` is gated on the pair (`:1571-1587`). A structure refresh therefore keeps the previous pair exportable and makes the new pair exportable on acceptance |
| Out-of-order and superseded responses are already fenced | `current()` compares the request's key id with the live ids (`:1067-1077`) and is re-checked after the await (`:1086`); generation is re-validated at `:1126-1130`; a single lease per actor/session/dashboard serializes reads (`managedDashboardReadAdmission.ts:99-181`) |
| Retry covers a year-only failure | `retryFailedApply` refetches exactly the failed keys (`:1531-1536`); it needs an applied audience (`:1534`), which is mandatory before any chart read (`:1118-1124`), so a year failure before an audience is unreachable rather than uncovered |

### 4.4 The state boundary 306 must implement

1. **New operation** on `ManagedV2DashboardControls` (same hook, `managedDashboardState.ts:1228-1371`), e.g. `commitProfileYear(value)`:
   - reject a value that is not a civil year or equals the applied year (no request, no write);
   - `next = { ...stateRef.current.applied, [yearControlId]: value }` — **constructed from `applied`, never from `draft`**, so `applied.audience` and every main slot are preserved by construction;
   - `update({ draft: { ...stateRef.current.draft, [yearControlId]: value }, applied: next, pendingRestore: false })` — the year leaves the dirty diff;
   - `writeManagedV2Selections(storage, savedScope, savedManagedV2Controls(filters, next))`.
2. **`apply` stays the only path for every other control** (`:1271-1290`): no guard is relaxed, and the year slot is not re-promoted (it is already equal in draft and applied).
3. **Eligibility evidence = candidate membership.** The clicked value comes from the toggle built from the accepted page (`SegmentedControl` `ManagedDashboardFilters.tsx:933-964`); the accepted page's `validity` cannot describe an unrequested year (`_assemble_option_page`, `dashboard_query_service.py:2613-2625`). The commit therefore must **not** wait for `optionStoreCurrent`.
4. **Prune coherence**: when `applyValidity` (`:1323-1335`) prunes the year slot, the applied year must be cleared in the same update and the structure key must be allowed to move back to the server-resolved default (`_resolve_v2_structure_scope:922-925`). One extra line in the existing prune, not a second mechanism.
5. **Do not build a second year mechanism**: `displayYear`/`displaySelections` (`ManagedDashboardView.tsx:1511-1513`) already carries a display-only draft override from `resolvedYear` (`:1188`). It must be kept as the first-load fallback and **not** extended into a parallel applied source (audit A1).
6. **Restore edge**: `settleRestore` promotes the *recorded* draft and would overwrite a year committed before the restore settled (`:1292-1315`). Either ignore year clicks while `restorePending` (the charts are disabled then anyway, `:1118-1124`) or make `settleRestore` preserve the current applied year when it is valid for the recorded selections. Decide it explicitly; do not leave it to effect ordering.

### 4.5 Affected modules

| Module | Change |
|---|---|
| `frontend/src/features/dashboards/model/managedDashboardState.ts` (`useManagedV2DashboardControls`) | the scoped commit + the applied-year prune rule (§4.4). No change to `apply`, `discard`, `setSelection` semantics |
| `frontend/src/features/dashboards/ui/managed/ManagedDashboardView.tsx` (`ManagedV2DashboardView`) | route the year control's change to the commit; keep `applyAction`, `retryFailedApply`, `exportCapture` and the retained pair untouched; keep `displayYear` as the first-load fallback |
| `frontend/src/features/dashboards/__tests__/ManagedDashboardView.test.tsx` | rewrite P1–P4 (§4.6) and add the regression fixtures (§4.7) |
| `docs/07-frontend/pages.md:259-278` | the "applied together" sentence (`:266-267`) and the row "profile year only → structure" (`:276`) describe one Apply for both; the year becomes its own commit. The keyed-by-draft paragraph (`:280-285`) stays true |
| *(not needed)* `managedDashboardApi.ts`, `src/mkobi/**`, `docs/02-dashboards/**` | the request builder and the server already implement AC3 (§3, §5); the API contract at `:82-84` is already written for this behaviour |

### 4.6 Replacement assertions for the four pins (exact)

**P1 — `:1284`.** Replace `:1325-1327` with:

```ts
await userEvent.click(await screen.findByRole('button', { name: '2025' }))
// A year commit is its own applied change: exactly one structure read, no market
// read, and no Apply click. The market pairing (and its export) is unchanged.
await waitFor(() => expect(structureReads()).toBe(2))
expect(marketReads()).toBe(1)
expect(chartBodies()).toHaveLength(3)
expect(chartBodies().at(-1)).toMatchObject({ chart_ids: ['channels'], profile_year: 2025 })
expect(screen.getByText('Annual volume')).toBe(market)
```
and delete the `applyFilters()` at `:1328` (an unchanged Apply would still be a no-op; keeping it is allowed but must not be relied on). `:1333-1337` becomes: the legacy fingerprint record is still untouched, and the V2 record now holds `profile: 2025` **because the commit wrote it**.

**P2 — `:2569`.** Replace `:2590-2599` with:

```ts
// The year commit re-reads the structure group only, so that read owns the lease
// while the market group (and its accepted option pages) stays intact.
await user.click(await screen.findByRole('button', { name: '2025' }))
await waitFor(() => expect(state.dispatched.some((request) =>
  readLabel(request) === 'structure' && request.profile_year === 2025)).toBe(true))
expect(state.dispatched.filter((request) => readLabel(request) === 'market')).toHaveLength(1)
expect(state.active).toBe(1)
```
The rest of the test (queued search behind the held structure read) is unchanged and keeps its value.

**P3 — `:2757`.** Rename to `refreshes exactly one structure body and no market body when the year changes` and replace `:2769-2774` with:

```ts
await user.click(await screen.findByRole('button', { name: '2025' }))
await waitFor(() => expect(structureReads()).toBe(2))
expect(marketReads()).toBe(1)
expect(chartBodies().at(-1)).toMatchObject({ chart_ids: ['channels'], profile_year: 2025 })
// The year is no longer a discardable draft diff; only main edits are.
expect(screen.getByRole('button', { name: 'Discard' })).toBeDisabled()
// A main-filter Apply still needs the current option snapshot (unchanged rule).
await expectOptionStoreSettled()
expect(screen.getByTestId('managed-apply')).toBeEnabled()
```

The Discard assertion is the new contract (the year is no longer a draft diff); the Apply assertion records that the year commit does **not** relax the rule for main filters.

**P4 — `:2784`.** Split into two cases so the *dirty main filter* path is pinned separately:

```ts
it('uses the last applied main scope for an immediate year change and leaves the draft main edits untouched', async () => {
  // … choose audience, apply, then edit Category = Retail (draft only) …
  await user.click(await screen.findByRole('button', { name: '2025' }))
  await waitFor(() => expect(structureReads()).toBe(2))
  expect(marketReads()).toBe(1)
  const structure = chartBodies().filter((body) => body.chart_ids?.includes('channels'))
  expect(structure.at(-1)).toMatchObject({ profile_year: 2025 })
  // The applied selection, not the dirty draft, supplied the main filter.
  expect(structure.at(-1)!.entity_scope!.category_ids).toEqual([])
  // With the interval fixture of §4.7 this also asserts
  //   expect(structure.at(-1)!.date_interval).toEqual(appliedInterval(fixture, 2025))
  expect(screen.getByRole('button', { name: 'Discard' })).toBeEnabled()
})

it('still carries a global category and the retained year in one Apply', async () => {
  // … the same setup, then apply …
  expect(market[0]).not.toHaveProperty('profile_year')
  expect(market[0].entity_scope.category_ids).toEqual(['Retail'])
  expect(structure[0]).toMatchObject({ profile_year: 2025 })
  expect(structure[0].entity_scope.category_ids).toEqual(['Retail'])
})
```

### 4.7 Regression fixture 306 must add (one focused suite)

| Case | Assertion |
|---|---|
| Dirty main filters | year click → applied main scope in the body (`category_ids` from `applied`), `dirty` still true for the main edit, `Discard` enabled, zero market reads |
| Rapid switch | click 2025 (held), click 2026 → the 2026 body is the last dispatch; releasing the 2025 body never changes the visible scatter year (extend `:3017-3048` to the year axis) |
| Scoped retry | year commit fails → `Retry` refetches **only** the structure key (adapt `:2985-3015` to drop the Apply click) |
| Invalid / unobserved year | the accepted page reports the committed year invalid → the slot is cleared in draft **and** applied, no further structure read with that year; an unobserved-but-legal year yields an accepted `EMPTY` response, not an error |
| Discard | after a year commit, `Discard` of a main edit keeps the committed year |
| Export | during the structure refresh the retained pair stays exportable; after acceptance the capture names the new year |

Test-fixture caveat: `makeV2Response` (`ManagedDashboardView.test.tsx:189-216`) copies the market `scope` into the structure chart and sets only `scope.profile_year`, ignoring `date_interval`. A fixture that must prove the **effective interval** of G11 has to set `date_start/date_end` from the request's interval and the year, as the server does (`_resolve_v2_structure_scope:934-938`); otherwise the frontend test cannot distinguish "year applied" from "interval intersected".

---

## 5. Proof that V2 G11 uses `profile_year ∩ applied interval`

### 5.1 Code path (one reading, no inference)

`request.profile_year` (`dashboard_query_service.py:738`) → `_resolve_v2_structure_scope` intersects it with `request.date_interval` via `_base_scope` (`:1138-1139`) and returns `RowScope(profile_year=year, date_start=…, date_end=…)` (`:939-946`) → `_chart_result` routes an observed scatter to `_profile_scatter_chart(... structure_scope ...)` (`:1205-1219`) → the scatter reads only inside that scope (`:1928-1942`) and publishes `ProfileScatter(year=year, …)` (`:1995-2005`). G05–G10 use the same `structure_scope` (`:1659-1664`), so G11 is not special-cased.

### 5.2 Recorded two-year evidence (probe G4, real service, real fixtures, frozen clock 2026-01-18)

Applied global `date_interval = 2025-03-01 … 2026-09-30`, entity scope `["A","B"]`:

| Year | `chart.scope.date_start` | `chart.scope.date_end` | `chart.scope.profile_year` | `profile_scatter.year` | status |
|---|---|---|---|---|---|
| 2025 | `2025-03-01` (= interval start, not Jan 1) | `2025-12-31` (= year end, not interval end) | 2025 | **2025** | `empty` — the fixture's 2025 rows sit on `2025-01-06` (`tests/dashboard_packages/query_fixtures.py:137-150`), outside the intersection |
| 2026 | `2026-01-01` (= year start) | `2026-09-30` (= interval end) | 2026 | **2026** | `complete` |
| 2024 (outside) | `None` | `None` | 2024 | **2024** | `empty`, `points == []` |
| 0 (refused) | — | — | — | — | `AppException` 422 "Structure year must be from 1 to 9999" |

Additional recorded facts from the same probe:

- Omitted `profile_year` resolves **inside** the interval: `2025-03-01…2026-09-30 → 2026` (window `2026-01-01…2026-09-30`), `2025-01-01…2025-12-31 → 2025`.
- Year candidates follow the interval: `2025-03-01…2026-09-30 → ['2026']`, `2025-01-01…2025-12-31 → ['2025']`.
- Cross-check by the shipped test G3 (`test_g11_profile_year_selects_the_calendar_window`, `tests/dashboard_packages/test_dashboard_query_calculations.py:812-846`): for 2025 and 2026 with **no** interval it asserts `profile_scatter.year == year` and `(scope.date_start, scope.date_end) == (Jan 1, Dec 31)` of that year.

### 5.3 Test gap found

Two tests do pass both `profile_year` and a `date_interval` in one request — `test_dashboard_query_calculations.py:1217-1218` (`profile_year=2026`, `date_interval=CURRENT_WINDOW`) and `:1279-1280` (same pair) — but `CURRENT_WINDOW` is defined as `2026-01-01 … 2026-12-31` (`:37`), **identical to the 2026 year window**. The intersection therefore collapses to the bare year and is **unpinned**: no test uses a partial interval, so reverting `_resolve_v2_structure_scope` to return the bare year window (or to ignore the interval) would keep every existing test green. The only evidence for a real intersection today is the throwaway probe in §5.2. A permanent pin is a test-only change outside 306's file list; 315's acceptance ("Switch between two eligible years and check the V2 G11 profile_scatter.year, effective date interval and visible scatter against the accepted structure response", `315-verify-theiss-profile-year-request-scope.yaml:21-25`) is the live gate that would catch it.

---

## 6. Residual findings

| ID | Sev | Finding |
|---|---|---|
| F1 | MEDIUM | **Plan 87 §9 still carries the V1 G11 premise.** Line 246 (312's evidence row) says "G11's fixed current ISO YTD independence"; line 249 (306's row) says "G11 keeps its fixed window". Both contradict 306's committed AC1 and `dashboards-managed-query-api.md:84`. The plan rows need the same correction the task cards received in `4512b45d` |
| F2 | MEDIUM | **The intersection is effectively untested** (§5.3). The only two requests carrying both a year and an interval use `CURRENT_WINDOW = 2026-01-01…2026-12-31`, i.e. the same window the year alone would produce. Only a live acceptance (315) or a new test-only task can pin a partial interval |
| F3 | LOW | The option store re-reads on every year click because the option key embeds `profile_year` (`managedDashboardApi.ts:175-203`) although the server's year page is invariant to it (`_option_context:2715`). This costs one serialized read per click and keeps Apply disabled for that interval; 306 should not make the year commit depend on it |
| F4 | LOW | `retryFailedApply` treats the structure query as failed only when `marketRequest.audience` is set (`ManagedDashboardView.tsx:1534`). Harmless for a year failure after an audience exists; a year change before any audience never dispatches charts (`:1118-1124`), so the case is unreachable, not uncovered |
| F5 | LOW | `displayYear`/`displaySelections` (`:1511-1513`) is a display-only year override fed by `resolvedYear` (`:1188`) — a half-built precedent. 306 must reuse it as the first-load fallback and not grow a second applied source (audit A1) |
| F6 | LOW | `_chart_scope`'s `is_scatter` (`dashboard_query_service.py:1151`) tests `period == CURRENT_ISO_YTD`, not "is a scatter"; the name is what made AC3 read as a V2 rule. Rename to `is_current_iso_ytd` (audit R4) — cosmetic, V1-only |
| F7 | LOW | `makeV2Response` (`ManagedDashboardView.test.tsx:189-216`) ignores `date_interval`, so no frontend test can observe the effective interval today; the new fixture must model it (§4.7) |

## 7. Limitations (recorded, not claimed)

- No served dashboard and no dev data volume in this worktree (audit §0); every claim above is repository code, shipped fixtures, or a recorded command. 315 owns the live observations.
- jsdom exercises the real host but stubs `PlotlyChart`; the report asserts request identity, key identity, state transitions and response scope fields — not pixels.
- The probes under `.ai/tmp/` are throwaway (`312_g11_scope_probe.py`, `312_request_key_probe.test.ts`); they are evidence for this report, not regression coverage.
- The worktree was concurrently modified by another agent while this research ran (§0); the recorded gate results are valid for the tree at the time of each run, not for an arbitrary later revision.

---

**Verdict: `go-with-changes`** — the route exists and reuses the existing guards; 306 must adopt the state boundary of §4.4, the request assumptions of §4.3, the module list of §4.5, the replacement assertions of §4.6 and the fixture list of §4.7 before dispatch, and plan 87 §9 lines 246/249 must drop the V1 G11 premise (F1).

Signed: Researcher (DeepSeek V4.1 Flash), 2026-12-08, HEAD 42e15e911c9e7303b6bde2ff9f334366bc49ed0e; evidence: `.\Makefile.ps1 fe-test-fast ManagedDashboardView.test.tsx ManagedDashboardFilters.test.tsx` (185 passed); `.\Makefile.ps1 test-select tests/dashboard_packages/test_dashboard_query_calculations.py -q` (107 passed); `.\Makefile.ps1 test-select "…::test_g11_profile_year_selects_the_calendar_window" -q` (1 passed); `.\Makefile.ps1 test-select .ai/tmp/312_g11_scope_probe.py -q -s` (5 passed); `.\frontend\node_modules\.bin\vitest.cmd run --root . .ai/tmp/312_request_key_probe.test.ts` (3 passed); files `frontend/src/features/dashboards/{api/managedDashboardApi.ts:175-203,267-285,300-319,344-372}, model/{managedDashboardState.ts:311-421,424-460,584-621,1195-1371}, model/managedDashboardReadAdmission.ts:49-181, ui/managed/{ManagedDashboardView.tsx:194-212,838-960,1067-1181,1188,1242-1262,1356-1379,1511-1558,1571-1608, ManagedDashboardFilters.tsx:244-265,933-964}, __tests__/ManagedDashboardView.test.tsx:189-216,262-287,1284-1338,1501-1546,2569-2640,2757-2818,2985-3048}`, `src/mkobi/{services/dashboard_query_service.py:713-748,914-946,1128-1162,1205-1219,1644-1672,1899-2005,2403-2499,2605-2626,2670-2718, dashboard_packages/theiss/{charts.json:133-142,filters.json:73-83}, models/enums.py:572}`, `tests/dashboard_packages/{test_dashboard_query_calculations.py:812-871, query_fixtures.py:137-150}`, `tests/dashboard_packages/fixtures/theiss_frozen_v1/charts.json:76`, `docs/02-dashboards/dashboards-managed-query-api.md:82-84,116-132`, `docs/07-frontend/pages.md:259-285`, `.ai/{tasks/todo/312-*.yaml, tasks/todo/306-*.yaml, tasks/todo/315-*.yaml, plans/87-ingestion-closeout-and-residual-fixes.md:190-258, tmp/audit-312-313.md, problems/04_theiss_dashboard_followup_problems.md:30-34}`. Read-only: no source, test, doc, config, compose, task or plan file was modified; the only writes are this report and the two `.ai/tmp` probes.
