# Plan 62 — Managed-import truthfulness and admin-creation repair (177 → 178 → 174 → 179)

Owner: Tech Lead. Planner: `planner` subagent (read-only outside `.ai/plans`).
Repo: `C:\py_dev\mkobi` · Branch: `feat/react` · Baseline HEAD: `e71f624d`.
Canonical task files (authoritative, unchanged by this plan):
`.ai/tasks/todo/174-integrate-package-dashboard-creation.yaml`,
`.ai/tasks/todo/177-restore-managed-import-controls-and-progress-access.yaml`,
`.ai/tasks/todo/178-show-truthful-import-finalization-progress.yaml`,
`.ai/tasks/todo/179-batch-managed-runtime-verification-queries.yaml`.
Signed audit (verified ground truth, line references independently re-confirmed by the Tech Lead):
`.ai/tmp/audit-batch-174-179.md`.

This document is a **living roadmap**. It sequences already-settled work; it does not reinterpret the
tasks. Findings and status changes are appended in §10, never rewritten in place.

---

## 1. Scope, ordering decision, and hard boundaries

**Fixed order: 177 → 178 → 174 → 179.** No dependency is forced: the four file sets are disjoint
(see §3). The order is chosen by blast radius and reviewability:

| Step | Why here |
|---|---|
| **177** first | Live user-facing bug (wrong reason sentence for PREPARING / AWAITING_CONFIRMATION). Smallest change: one private derivation in a pure module + two maintained tests. |
| **178** second | Independent frontend model/UI presentation; must not disturb the action-state reasons landed by 177. |
| **174** third | Admin creation completion semantics + real navigation regressions + one doc correction. Independent of 177/178 files. |
| **179** last | Highest risk (verification fencing / correctness / possible concealment of an illicit association) and it needs a **new fixture** (second, differently sized package definition) plus a container-only runner. |

**Both 174 and 177 are Codex-reopened.** Their `implementation_20261127` blocks describe an earlier
first pass. The required revision is **not** complete:

- **174**: blank-mode completion is still mode-blind (`DashboardManagement.handleCreated` navigates
  unconditionally).
- **177**: `laneReason` still derives "awaiting confirmation" from `view.retryable`.

Neither task may be re-delivered by re-stating its old notes. Both must satisfy the corrections in
§4 and §6 and then hand back `status: done`, `validate_gate: pending`.

**Non-negotiable boundaries**

- Do not edit source, tests, docs, or the four task YAMLs while executing this plan's authoring step;
  implementors edit only the files listed per task.
- No task may claim **Codex live acceptance**. `G-ADMIN-CREATE` (174) and the Hide/reopen flow (177)
  remain Codex-owned. A mocked or component-level test is never that acceptance.
- The tasks are serialized (one implementor at a time). Parallelism is not used even where files are
  disjoint, because the shared doc file (§3) and the shared verification gate make review cheaper
  serial.

---

## 2. Status table

Statuses at authoring time. Risk = implementation/consequence risk, not effort.

| Task | Order | Status | Risk | Files | Checks (definition of done) | Docs | Notes (Tech Lead updates after each task) |
|---|---|---|---|---|---|---|---|
| **177** — restore managed import controls and progress access | 1 | `DONE` (commit `4b27fcd7`) | low | `dashboards/ui/managed/managedDataActionsState.ts`; `dashboards/__tests__/managedDashboardActions.test.tsx`; `docs/07-frontend/upload-ui.md` (§308–344 only) | `managedDashboardActions.test.tsx` green incl. 4 new real-projection reason cases; Codex's 2 repro cases pass when replayed; `ManagedBatchUploadModal.test.tsx` + `useManagedBatchLane.test.tsx` stay green; `fe-lint`; `build` | `upload-ui.md` reason derivation corrected | Accepted. 33/33 focused; repro 2→0; lint exit 0; build 5.25s. No 178/174 files touched. Codex still owns live Hide/reopen. |
| **178** — truthful indeterminate finalization | 2 | `DONE` (commits `73c46999`, `2308f232`) | low | `upload/model/managedBatchState.ts`; `upload/ui/BatchProgress.tsx`; `upload/model/__tests__/managedBatchState.test.ts`; `upload/__tests__/BatchProgress.test.tsx`; `docs/07-frontend/upload-ui.md` (§227–300 + row at :241) | New pure projection covered without React (35/35 prepared, PREPARING, 99 → indeterminate); `BatchProgress.test.tsx` blank-cell notice suite still green; no numeric 99 text and no `aria-valuenow` in that state; `fe-lint`; `build` | `upload-ui.md` finalization notice + corrected "renders verbatim" row | Accepted. 99/99 focused, 375/375 upload suite; lint 0; build 6.42s. Rejected then corrected: the blank-cell assertion echoed `resolveFinalizationPresentation` and was replaced by anchored literal shapes. |
| **174** — integrate package creation into the admin form | 3 | `DONE` (commit `5f72c2ad`) | low | `admin/ui/DashboardManagement.tsx`; `admin/ui/CreateDashboardDialog.tsx`; `admin/__tests__/DashboardManagement.test.tsx`; `docs/07-frontend/architecture.md` (:168–169); other listed docs only if they restate navigation | Corrected blank assertions (`:323`, `:685`) prove **zero** navigation + both invalidations + closed form; package case proves exactly one navigation to the returned id; single-send / uncertainty / superseded guards unchanged; `fe-lint`; `build`; backend 170/171 selection | `architecture.md:168–169` mode-aware completion | Accepted. 24/24 focused; full suite 1788/1788; lint 0; build 6.09s; backend 74 passed. Blank assertions were corrected, not extended. Codex still owns live G-ADMIN-CREATE; A01 open. |
| **179** — batched runtime-definition verification reads | 4 | `DONE` (commits `f91b042f`, `2f219fd4`) | **high** | `src/mkobi/services/ingestion_batch_service.py` (`_verify_runtime` only); `tests/dashboard_packages/test_batch_runtime_verification.py` (new); the second-definition fixture module (new, under `tests/dashboard_packages/`); `tests/dashboard_packages/query_fixtures.py` (optional predicate parameter only — see §7.3) | Instrumented PG: valid Theiss verification ≤ **5** SELECTs (from 21) and a second differently sized definition has a **constant** count; every prior field/membership/association refusal preserved incl. an **extra foreign association**; mutation between two verifications detected; fences untouched; container-run regressions green | No user doc change (internal read path); recorded SQL-count evidence goes in the task YAML + §10 | Accepted. 21 → 5 (Theiss) and 14 → 5 (`theiss-small`), constant both. 9/9 refusal matrix; second-call mutation detected; tamper → FAILED, no rows, no revision. 16/16 new tests; 113 regressions; lint + typecheck clean. Rejected then corrected: fence test could pass with verification never running. `query_fixtures.py` untouched (option 2). |

---

## 3. File ownership and protected dirty state

**Exclusive ownership**

| Task | Owns (may edit) | Must **not** touch |
|---|---|---|
| 177 | `managedDataActionsState.ts`, `managedDashboardActions.test.tsx`, `upload-ui.md` §"Opening the dialog is not starting an import" | `upload/model/managedBatchState.ts` (**178 owns it**), `useManagedBatchLane.ts`, `useManagedBatchLane.test.tsx`, admin files, `BatchProgress.tsx` |
| 178 | `managedBatchState.ts`, `BatchProgress.tsx`, `managedBatchState.test.ts`, `BatchProgress.test.tsx`, `upload-ui.md` progress/finalization region | `managedDataActionsState.ts`, `ManagedDashboardActions.tsx`, `ManagedBatchUploadModal.tsx`, admin files, any backend file |
| 174 | `admin/ui/DashboardManagement.tsx`, `admin/ui/CreateDashboardDialog.tsx`, `admin/__tests__/DashboardManagement.test.tsx`, `docs/07-frontend/architecture.md`, the guide/API/playbook docs listed in the task | `managedDataActionsState.ts`, `managedBatchState.ts`, `BatchProgress.tsx`, dashboards managed UI, backend |
| 179 | `ingestion_batch_service.py` (`_verify_runtime` only), new `tests/dashboard_packages/test_batch_runtime_verification.py`, new second-definition fixture module | everything frontend; `dashboard_filter_repo.py`; `dashboard_package_service.py`; the aggregate writer; any migration |

**One shared file, disjoint sections.** `docs/07-frontend/upload-ui.md` is listed by both 177 and 178.
177 edits only the "Opening the dialog is not starting an import" subsection (and the `retryable`
sentence at the end of it). 178 edits the progress-region row in the surface table and adds the
finalization paragraph. Because the order is 177 → 178, **178 must not revert 177's reason text** and
vice versa. No other overlap exists.

**Protected dirty files (all four tasks must preserve, none may revert or normalize)**

| Path | State | Owner |
|---|---|---|
| `frontend/src/features/dashboards/ui/managed/useManagedBatchLane.ts` | modified (task-175 effect-owned Strict-Mode lifecycle) | peer (175) |
| `frontend/src/features/dashboards/__tests__/useManagedBatchLane.test.tsx` | untracked | peer (175) |
| `frontend/src/features/dashboards/model/managedDashboardPdfPlan.test.ts` | modified (line-ending only) | unrelated |
| `.kilo/**`, `.codex/**` deletions, `.opencode/opencode.jsonc` | modified/deleted | housekeeping |

`git status --porcelain` at planning time = 29 entries, exactly as the audit records. Implementors must
not run repo-wide format/fix commands (`eslint --fix .`, `prettier --write .`) that would rewrite the
line-ending-only file.

**177 may not edit `managedBatchState.ts`.** The authoritative discriminator 177 needs is already
exposed: `BatchViewSuccess.status: IngestionBatchStatus` (`managedBatchState.ts:821`, assigned at
`:1065`). 177 consumes that field; it does not add one.

---

## 4. Task 177 — corrected `laneReason` derivation

### 4.1 Goal

Replace the `retryable`-based inference with a derivation from the authoritative server status, so
that a PREPARING/PUBLISHING batch says "an import is in progress" and an AWAITING_CONFIRMATION batch
says "waiting for your confirmation". No new strings, no new capability, no controller rewrite.

### 4.2 Exact files

1. `frontend/src/features/dashboards/ui/managed/managedDataActionsState.ts` (production change).
2. `frontend/src/features/dashboards/__tests__/managedDashboardActions.test.tsx` (maintained suite).
3. `docs/07-frontend/upload-ui.md` (reason-derivation sentences only).

Optional and only if a rendering assertion is impossible without it:
`frontend/src/features/upload/__tests__/ManagedBatchUploadModal.test.tsx` (no expected change),
`frontend/src/features/dashboards/__tests__/useManagedBatchLane.test.tsx` (**peer-owned; must not edit**).

### 4.3 Ordered semantic units

1. **`managedDataActionsState.ts` → import surface.** Add `IngestionBatchStatus` to the existing
   `import { DashboardPermission, PackageDataStatus } from '../../../../shared/types/enums'` line.
   `DataActionReason` and `DATA_ACTION_REASONS` stay **exactly** as they are (`import_in_progress`
   already reads "An import is in progress. Use Upload data to follow its progress.",
   `preparing_for_confirmation` already reads "This import is waiting for your confirmation. …").
2. **`managedDataActionsState.ts` → remove `reportedRetryAllowed`.** After the rewrite it has no
   caller. Deleting it removes the misleading name; `view.retryable` keeps its own meaning for the
   controller and is untouched.
3. **`managedDataActionsState.ts` → `laneReason(snapshot)`,** evaluated in this precedence:
   1. `snapshot.uncertain` → `'previous_import_unresolved'` (unchanged).
   2. **Trustworthy view** (`view !== null && view.ok === true`), authoritative `view.status`:
      - `AWAITING_CONFIRMATION` → `'preparing_for_confirmation'`
      - `ADMITTING` | `QUEUED` | `PREPARING` | `PUBLISHING` → `'import_in_progress'`
      - `COMPLETED` | `FAILED` | `CANCELLED` | `EXPIRED` (terminal) → `null`
   3. **No trustworthy view** (`view === null` or `view.ok === false`):
      - lane holds admitted work (`snapshot.batchId !== null` or `ACTIVE_LANE_PHASES.has(snapshot.phase)`)
        → `'import_in_progress'` — the conservative value; it equals today's behaviour because
        `retryable` is `null`, never `false`, in this branch, so **no new write is granted**.
      - otherwise → `null`. **This arm must not change.** A fresh lane with no batch and no view must
        stay startable, or the root-Strict-Mode empty-dashboard control case
        (`managedDashboardActions.test.tsx`, permission/open suites) breaks.
   The single branch structure replaces both the active-lane and settled-lane expressions (`:111`,
   `:113–114`), so a settled lane showing a stale non-terminal status also reports
   `import_in_progress` rather than a confirmation request.
4. **`managedDashboardActions.test.tsx` → new describe, real projection.** Add
   `describe('ManagedDashboardActions reason derivation, real projection', …)` that mirrors
   `.ai/tmp/codex-177-reason-regression.test.ts` but against the produced message, not only the
   internal reason. For each case: create a real controller via `createManagedBatchController`
   (`identity()` + `beginAuthenticatedSession()`, `storage: sessionStorage`, `clock: Date.now`),
   call the **real** `resolveBatchView` with a real `BatchStatus`, build
   `{ ...owner.getSnapshot(), phase: 'observing', batchId, view }`, then assert
   `startBlockedReason(snapshot, PackageDataStatus.EMPTY)` **and** the rendered sentence from
   `DATA_ACTION_REASONS`:
   | Case | status | expected reason | expected sentence fragment |
   |---|---|---|---|
   | 1 | `PREPARING` (`progress: 99`, one PREPARED member) | `import_in_progress` | "An import is in progress." |
   | 2 | `PUBLISHING` | `import_in_progress` | "An import is in progress." |
   | 3 | `AWAITING_CONFIRMATION` | `preparing_for_confirmation` | "waiting for your confirmation" |
   | 4 | `COMPLETED` (terminal) | `null` (start admitted when data is known) | — |
   Cases 1–2 are Codex's two failing regressions; case 3 is the inverse error Codex named; case 4
   guards against over-blocking. Always `owner.dispose()` in `finally`.
5. **`docs/07-frontend/upload-ui.md` → reason block (`:336–344`).** State that the reason is derived
   from the authoritative batch status (awaiting confirmation vs import in progress), and correct the
   sentence "Start follows the producer's `retryable`" so it no longer implies that retryability
   decides the *reason*. Keep the existing table of situations unchanged — 177 changes only the
   sentence a withheld action shows, never which action is withheld.
6. **Non-changes to verify, not edit.** `ManagedDashboardActions.tsx:202–214` already consumes
   `openBlockedReason` / `resetBlockedReason` / `startBlockedReason`; `openBlockedReason` still
   withholds only on `disposed`/`revoked`; `resetBlockedReason` still needs a settled, known data
   state. If the implementation is tempted to touch these, stop: the defect is one derivation.

### 4.4 Acceptance criteria → concrete check

| YAML `acceptance_criteria` bullet | Check |
|---|---|
| 1. Root Strict Mode empty-dashboard controls remain available without an audience; 175 lifecycle regression stays green; no unrelated package-creation change reverted | `.\Makefile.ps1 fe-test-fast src/features/dashboards/__tests__/managedDashboardActions.test.tsx` (permission/open suites) plus `npx vitest run src/features/dashboards/__tests__/useManagedBatchLane.test.tsx` (peer file, read-only); `git diff --stat` shows no admin/creation file touched |
| 2. Controlled admission sends one create, each member once, one finalize; Hide → action → reopened dialog shows the same batch and progress, resumes only eligible status reads, zero extra mutations; works with a known-id uncertain operation | Existing test `'Hide then reopen shows the same batch and progress with zero additional mutations'` (`managedDashboardActions.test.tsx:825–999`) stays green with its `writes === ['create','uploadMember','finalize']` trace; the uncertain read-only reopen case in the same file stays green |
| 3. Start/draft mutation/reset stay blocked during active or unresolved work; reasons visible and useful; unknown create/clear, authority change, missing data state, disposed ownership never acquire unsafe writes; no replay or silent intent deletion | Cases 1–3 of §4.3(4) assert the *sentence*; existing unknown-outcome, revoked, disposed and `data_state_unknown` cases stay green; terminal case 4 proves re-admission |
| 4. Terminal completion/failure/cancellation/observation-window exhaustion have a reachable truthful surface; a terminal response re-enables only allowed actions; Reset still confirms and sends at most once | Existing terminal-recovery and reset single-send cases in `managedDashboardActions.test.tsx` (`:405–546`) stay green; case 4 of §4.4 |
| 5. Record tests failing before the fix and passing after; focused action/dialog/controller checks, lint, typecheck, documented flow; no live bind-mount swap for negative controls | Run the new describe **before** editing `laneReason` and record the exact failure text in the task YAML `implementation_*` block (the audit already measured `expected 'preparing_for_confirmation' to be 'import_in_progress'` and the inverse); then after the fix; then `.\Makefile.ps1 fe-lint` and `npm --prefix frontend run build`. Codex's `.ai/tmp/codex-177-reason-regression.test.ts` may be replayed for confirmation but is **not** a deliverable and must not be copied into `src/` |

### 4.5 Commands

```powershell
# 1. Pre-fix evidence (new describe fails for cases 1-3)
.\Makefile.ps1 fe-test-fast src/features/dashboards/__tests__/managedDashboardActions.test.tsx

# 2. Reference replay of Codex's ad-hoc repro (2 failures before, 0 after) - optional, not a deliverable
Push-Location frontend; npx vitest run --config ../.ai/tmp/codex-177-reason-regression.config.ts; Pop-Location

# 3. Post-fix focused checks
.\Makefile.ps1 fe-test-fast src/features/dashboards/__tests__/managedDashboardActions.test.tsx
npm --prefix frontend run test -- --coverage.enabled=false src/features/upload/__tests__/ManagedBatchUploadModal.test.tsx src/features/dashboards/__tests__/useManagedBatchLane.test.tsx

# 4. Style gates
.\Makefile.ps1 fe-lint
npm --prefix frontend run build
```

### 4.6 Notes

- The claimed residual "controller preparing phase" is **refuted** and must not be carried forward:
  `ManagedBatchPhase` (`useManagedBatchController.ts:398–406`) has no `preparing` member; `preparing`
  is a *server* status (`shared/types/enums.ts:308`). The task asks for this correction in the notes.
- The stale "15 failures in `DashboardPackagePicker.test.tsx`" claim is **false now** (15/15 green,
  audit §7). Do not restate it, in code comments or in the delivery notes.
- Do not expand scope into `isDraftFrozen` server-`preparing` coverage or the uncertain-Cancel
  precondition; both remain observed-not-fixed residuals out of this task's phase list.

---

## 5. Task 178 — indeterminate finalization presentation

### 5.1 Goal

When the producer has prepared every member but is still `preparing`/`publishing`, stop presenting
"server 99%" with a determinate bar. Present observed evidence (all files prepared) plus an
indeterminate publication indicator. No fabricated step, no ETA, no numeric residual claim.

### 5.2 Exact files

1. `frontend/src/features/upload/model/managedBatchState.ts` (new exported pure projection).
2. `frontend/src/features/upload/ui/BatchProgress.tsx` (render the presentation).
3. `frontend/src/features/upload/model/__tests__/managedBatchState.test.ts`.
4. `frontend/src/features/upload/__tests__/BatchProgress.test.tsx`.
5. `docs/07-frontend/upload-ui.md` (progress-region row + a short finalization paragraph).

**No DTO, controller, or ingestion-operation change.** All evidence is already carried by
`BatchStatus` → `BatchViewSuccess` (`status`, `server.{percent,prepared,total}`, `counts`).

### 5.3 Ordered semantic units

1. **`managedBatchState.ts` → new exported projection beside `resolveBatchView`** (module scope,
   after `progressLabel` and before `resolveBatchView`, so it reads top-down with its neighbours):

   ```ts
   export type BatchFinalizationPresentation =
     | { readonly finalizing: true; readonly notice: string; readonly serverPercent: null;
         readonly progressLine: string }
     | { readonly finalizing: false; readonly notice: null; readonly serverPercent: number;
         readonly progressLine: string }
   export function resolveFinalizationPresentation(view: BatchViewSuccess): BatchFinalizationPresentation
   ```

   Rule: `finalizing === true` **iff** `view.status` is `PREPARING` or `PUBLISHING`, `view.counts.total > 0`
   and `view.counts.prepared === view.counts.total`. In that case `serverPercent` is `null` and
   `notice` states the evidence only — all files prepared, the server is still finishing publication,
   and this step's progress is not measured. It must **not** name a SQL step, must not claim
   publication committed, and must not mention a remaining percentage or time. `progressLine` keeps
   the transfer channel (`Transfer {view.transfer.percent}%`) and drops the server percentage for this
   state; for every other state `progressLine === view.progressLabel` and
   `serverPercent === view.server.percent`. Return a frozen object (`Object.freeze`), like the
   neighbouring pure helpers, so it is safe to hand to a UI subscription.
   **Leave `resolveBatchView`, `progressLabel`, `clampPercent` and every existing field byte-for-byte
   unchanged** — the pinned numeric tests (`managedBatchState.test.ts:291–313`, `:331–345`) must not
   need edits.
2. **`BatchProgress.tsx` → consume the projection.** Compute
   `const presentation = view === null ? null : resolveFinalizationPresentation(view)` next to the
   existing `transferPercent`/`serverPercent` derivations (`:416–425`). Then:
   - the progress line renders `presentation.progressLine` instead of the raw `view.progressLabel`
     (`:458–460`);
   - when `presentation.finalizing` → render `presentation.notice` as a `Typography`/`Alert` in the
     same region and render the server bar as
     `<LinearProgress variant="indeterminate" aria-label="Server finalization progress" />` with
     **no** `value`, **no** `aria-valuenow` (aria-valuemin/max may be omitted too);
   - otherwise keep the existing determinate server bar (`:471–480`) with its `aria-valuenow`.
   The transfer bar, `TransferredMilestone`, `ActivePhase`, notices, blank-cell details, cleanup
   warning and recovery buttons are untouched.
3. **`managedBatchState.test.ts` → pure projection cases** (new describe; no React):
   - 35/35 prepared, `PREPARING`, `progress: 99` on a real `resolveBatchView` output →
     `finalizing === true`, `serverPercent === null`, `notice` contains "prepared" and not "99", and
     `progressLine` contains no `server 99%`;
   - same with `PUBLISHING` → identical outcome;
   - `PREPARING` with 34/35 prepared → `finalizing === false`, `serverPercent === 99`;
   - `AWAITING_CONFIRMATION` with 35/35 → `finalizing === false` (confirmation keeps its own flow);
   - `COMPLETED` → `finalizing === false`, `serverPercent === 100`;
   - `FAILED` / `EXPIRED` / `CANCELLED` with prepared === total → `finalizing === false` (never an
     apparently active finalization);
   - inconsistent evidence: `total === 0` with prepared `0`, and `prepared > total` → `finalizing === false`.
   Record these as failing against the old presentation (before the new export exists, the projection
   is absent — capture the failure as "not a function" / no notice, then after).
4. **`BatchProgress.test.tsx` → rendered semantics.** Build the view through the real
   `resolveBatchView` (the suite already does) with status `PREPARING`, 2/2 prepared, progress 99:
   assert the notice text is visible, `screen.queryByText(/server 99%/)` is `null`,
   `getByLabelText('Server finalization progress')` exists and has **no** `aria-valuenow`, and the
   transfer bar keeps its own `aria-valuenow`. Keep the existing blank-cell notice suite
   (`describe('blank numeric cell notice')`) and every terminal/refusal outcome case unmodified and
   green.
5. **`docs/07-frontend/upload-ui.md`.** Correct the surface-table row that says the progress region
   "renders server text verbatim (`view.progressLabel`)" to describe the two presentations, and add a
   short paragraph under the progress discussion: the finalization notice states only that all files
   are prepared and publication is still finishing; it is an indeterminate indicator, not a measured
   percentage, and no extra read or write is introduced. Do not touch 177's reason subsection.

### 5.4 Acceptance criteria → concrete check

| YAML `acceptance_criteria` bullet | Check |
|---|---|
| 1. Real projected report 35/35 prepared, PREPARING, server 99 → honest finalization notice and indeterminate bar with no numeric 99 claim; same rule testable without React via the exported pure projection | `managedBatchState.test.ts` case 1 + `BatchProgress.test.tsx` case 4 (notice text present, `server 99%` absent, no `aria-valuenow` on the finalization bar) |
| 2. Partly prepared keeps authoritative progress; all-prepared `awaiting_confirmation` keeps the original confirmation flow; completed shows committed completion; failed/expired/cancelled never appear as active finalization; empty/inconsistent counts fabricate no stage; transfer progress/counts stay separate | `managedBatchState.test.ts` cases 3–7 (34/35 → 99, AWAITING_CONFIRMATION → not finalizing, COMPLETED → 100, three terminal statuses → not finalizing, inconsistent counts → not finalizing); the transfer bar's own `aria-valuenow` assertions in `BatchProgress.test.tsx` remain |
| 3. Tests fail against the old presentation and cover visible text and accessible progress semantics; no extra GET/mutation; existing blank-cell notices and progress/recovery tests pass; focused suites, lint, typecheck; document the behaviour | Pre-fix run recorded in the task YAML; `BatchProgress.test.tsx` blank-cell describe unmodified and green; no network call added (no new client/api import in the two production files); `.\Makefile.ps1 fe-lint`, `npm --prefix frontend run build`, doc paragraph |

### 5.5 Commands

```powershell
# Pre-fix evidence (new projection absent; new rendered assertions fail)
npm --prefix frontend run test -- --coverage.enabled=false src/features/upload/model/__tests__/managedBatchState.test.ts src/features/upload/__tests__/BatchProgress.test.tsx

# Post-fix focused
npm --prefix frontend run test -- --coverage.enabled=false src/features/upload/model/__tests__/managedBatchState.test.ts src/features/upload/__tests__/BatchProgress.test.tsx
.\Makefile.ps1 fe-test-fast src/features/upload/__tests__/BatchProgress.test.tsx

# Style gates
.\Makefile.ps1 fe-lint
npm --prefix frontend run build
```

### 5.6 Design note (recorded decision)

The presentation is **not** added as a field on `BatchViewSuccess`. Three peer-adjacent test files
construct `BatchViewSuccess` literals (`managedDashboardActions.test.tsx:235`, `:638`,
`ManagedBatchUploadModal.test.tsx:89`); a required field would force edits in two suites this task
must not disturb. Exporting a pure function that takes the view keeps the Agent-First parity property
(callable from a plain script, testable without React) with zero interface churn. `BatchProgress.tsx`
is the only consumer of `progressLabel` (verified), so a single render site is sufficient.

---

## 6. Task 174 — mode-aware completion

### 6.1 Goal

Blank success stays in Admin: close and reset the form, refresh both lists, **zero navigation**.
Package success invalidates both keys and navigates **exactly once** to the returned id. Existing
guards (single send, uncertainty, superseded session, edited-name protection) are preserved.

### 6.2 Exact files

1. `frontend/src/features/admin/ui/DashboardManagement.tsx` — `handleCreated` becomes mode-aware.
2. `frontend/src/features/admin/ui/CreateDashboardDialog.tsx` — forward the dispatched mode.
3. `frontend/src/features/admin/__tests__/DashboardManagement.test.tsx` — correct the blank
   assertions and add the real integration regressions.
4. `docs/07-frontend/architecture.md` — lines 168–169 (completion contract).
5. Only if they restate the generic-navigation claim: `docs/11-guides/create-dashboard.md`,
   `docs/02-dashboards/dashboards-api.md`, `docs/99-reference/agent-verification-playbook.md`. The
   audit found these three already correct/scoped; **verify, do not rewrite**.
6. The task YAML's `implementation_20261127.completion` delivery note is corrected when the implementor
   appends its new implementation block (it currently claims blank mode navigates).

`CreateDashboardDialog.test.tsx` does not exist; do not create it. The task marks it optional.

### 6.3 Ordered semantic units

1. **`CreateDashboardDialog.tsx` → `onCreated` contract.** Change
   `readonly onCreated: (dashboardId: string) => void` (`:106`) to carry the creation mode, e.g.
   `readonly onCreated: (created: { readonly dashboardId: string; readonly mode: DashboardCreationMode }) => void`.
   `DashboardCreationMode` is already imported from `../model/dashboardCreation` (the module exports
   `DASHBOARD_CREATION_MODES` and the draft union).
2. **`CreateDashboardDialog.tsx` → `submit`.** At `:278`, pass the mode that **produced** the request.
   The dispatched draft is frozen during dispatch (`locked`/`isDispatching`), so `draft.mode` is the
   dispatched mode; do not read a later state. `requestCreation(draft, request)` already routed on
   `draft.mode` (`:225`, `:277`). No other behaviour changes: `uncertainAttempt` suppression,
   `inFlightRef` guard, definite-refusal state retention and `superseded` handling stay as they are.
3. **`DashboardManagement.tsx` → `handleCreated(created)`** (`:218–228`). Always:
   `invalidateQueries(['admin','dashboards'])`, `invalidateQueries(['dashboards','my'])`,
   `setCreateDialogOpen(false)`. Then branch on `created.mode`:
   - `FROM_PACKAGE` → `void Promise.resolve(navigate(`/dashboard/${created.dashboardId}`))` **once**.
     No second detail request as a condition of navigation.
   - `BLANK` → **no navigate**; instead reset the form for the next open
     (`setCreateFormKey((key) => key + 1)`, the same mechanism `openCreateDialog` uses at `:230–233`).
     Both lists are refreshed by the invalidations; the admin table re-renders in place.
   Keep both query-key constants (`:48`, `:50`) as the single definition sites; do not introduce a
   shared key module.
4. **`DashboardManagement.test.tsx` → correct the two blank assertions (these currently encode the bug).**
   - `:323` — replace `await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/dashboard/new-1'))`
     with the blank contract: dialog closed (`expect(screen.queryByRole('dialog')).toBeNull()`),
     `expect(screen.queryByTestId('location')).toBeNull()` (the location probe only renders on the
     `/dashboard/:id` route — same technique already used at `:479`), both invalidations asserted, and
     the admin row list refreshed.
   - `:685` (catalog-failure blank case) — same replacement for `/dashboard/blank-1`.
   These are corrections, not extensions: the old expectations must not survive anywhere.
5. **`DashboardManagement.test.tsx` → new real integration regressions** (in the existing
   `describe('DashboardManagement …')` blocks, using the real task-172 model and task-173 picker; only
   `adminApi`, `react-hot-toast` and the MUI grid stay mocked, plus the Axios adapter for catalog/apply):
   - `blank creation stays in Admin, closes the form, invalidates both lists and navigates nowhere`
     — exactly the assertion set of (4), with `expect(mockCreateDashboard).toHaveBeenCalledTimes(1)`.
   - `package creation navigates exactly once to the returned id and invalidates both lists` — assert
     the destination is the returned UUID, `applyCalls` length 1, `mockCreateDashboard` not called,
     both invalidations, and that a second click/Enter after success dispatches nothing (the existing
     single-send guard).
   - `a refused blank creation keeps the form, the input and the Admin route` — route probe still
     `null`, dialog present, input retained.
   - Keep the existing uncertainty/superseded/duplicate-name cases green; they already assert
     `queryByTestId('location')` is `null`.
6. **`docs/07-frontend/architecture.md:168–169`.** Replace the uniform-navigation sentence with the
   mode-aware contract: both modes invalidate exactly `['admin','dashboards']` and `['dashboards','my']`;
   **Blank** closes the form, resets it and stays in Admin; **From package** navigates once to the
   returned `dashboard_id`. Keep the "dialog is keyed per open" sentence.
7. **Verify-not-rewrite docs.** `docs/11-guides/create-dashboard.md:84–90` (Blank subsection) does not
   state the post-create UI behaviour — add one sentence only if it is needed to avoid contradiction
   with `architecture.md`; `:115–117` (package) is already correct. `dashboards-api.md:589–591` is
   correctly scoped to the apply response. `agent-verification-playbook.md:246–251` already contains
   the MG-1 correction. No generic-navigation claim exists in the last two.

### 6.4 Acceptance criteria → concrete check

| YAML `acceptance_criteria` bullet | Check |
|---|---|
| 1. Rendered integration tests use the real model/client/picker with transport boundaries controlled; generic payload/validation and management actions compatible; package selection + name/description sends one apply POST with no generic create/update and no hidden layout/acknowledgment | `DashboardManagement.test.tsx` existing `'defaults to Blank and sends the unchanged generic payload'` (payload `{name, layout}`), `applyCalls` assertions, `mockCreateDashboard` call counts; no new mocks added for the picker/model |
| 2. Prove navigation to the returned ID and both real invalidations; duplicate clicks/Enter/re-renders cannot send twice; validation/duplicate-name/auth failures retain state; lost response shows uncertainty without retry; stale authority cannot navigate or mutate the next session; selecting another page/package never silently overwrites an edited name | §6.3(5) blank + package cases (`toHaveBeenCalledTimes(1)`, single `applyCalls` entry, destination equals returned id); existing refusal/uncertainty/superseded cases; existing "edited name not overwritten" case in the picker/manage suite |
| 3. Loading/error/empty catalog does not disable blank creation; packaged creation requires an accepted selection; keyboard accessible and narrow-layout fit; no Swagger step documented; no hard-coded package list or provider condition | Existing catalog-availability describe (`:673–745`) stays green, with `:685` corrected; existing "refuses packaged creation without an accepted selection" case; `npm --prefix frontend run build` typechecks the props; grep the diff for package names — none |
| 4. After final integration run full frontend tests, lint, build/typecheck once, plus backend package regression for 170/171; record actual revision and results; Codex still performs G-ADMIN-CREATE — do not label a mocked form test as that acceptance | §8 final gates: full `npx vitest run`, `fe-lint`, `build`, `.\Makefile.ps1 test-select -k "package_catalog or package_provisioning or package_lifecycle" -v`; the task YAML records revision + counts and keeps `validate_gate: pending` |

### 6.5 Commands

```powershell
# Pre-fix evidence: the corrected blank assertions fail against the current unconditional navigate
.\Makefile.ps1 fe-test-fast src/features/admin/__tests__/DashboardManagement.test.tsx

# Post-fix focused (admin creation + picker)
npm --prefix frontend run test -- --coverage.enabled=false src/features/admin/__tests__/DashboardManagement.test.tsx src/features/admin/__tests__/DashboardPackagePicker.test.tsx

# Style gates
.\Makefile.ps1 fe-lint
npm --prefix frontend run build

# Backend 170/171 regressions (container runner; see §8)
.\Makefile.ps1 test-select -k "package_catalog or package_provisioning or package_lifecycle" -v
```

### 6.6 Notes

- `MY_DASHBOARDS_QUERY_KEY` is mirrored locally (`:50`) while the real key literal lives in
  `dashboardApi.ts:201` (`useMyDashboards`). Do **not** refactor that duplication in this task; the
  invalidations are asserted by value, which is the contract.
- The dialog is remounted per open via `key={createFormKey}`, so a blank success needs the key bump
  only to honour "reset the form" immediately (a later open would reset anyway). Implement it; it is
  cheap and makes the reset observable in the same render cycle.
- Do not touch `CreateDashboardDialog`'s refusal/uncertainty copy, its authority capture, or its
  `skipAuthRefresh` apply client.

---

## 7. Task 179 — batched runtime-definition verification (highest risk)

### 7.1 Goal and non-goals

Collapse `IngestionBatchService._verify_runtime` (`src/mkobi/services/ingestion_batch_service.py:178–244`)
from **21** reads to **five** SELECTs while checking the same current database evidence at every
existing boundary.

**Explicitly forbidden (from the task and the Tech Lead):** per-attempt or global cache; relaxed
verification cadence; any "trusted payload" flag; schema migration; any change to the aggregate
writer; any change to `managed_target`'s fences; any frontend change. No new endpoint, no new DTO.

**Goal table (current → target):**

| Read | Current | Target |
|---|---|---|
| graphs | 11 × `SELECT Graph.id, dashboard_id, name, type, dimensions, metrics, config WHERE id = …` | **1** projected `SELECT … WHERE Graph.id.in_(runtime_graph_ids)` |
| filters | 4 × `SELECT Filter.name, type, config WHERE id = …` | **1** projected `SELECT Filter.id, Filter.name, Filter.type, Filter.config WHERE Filter.id.in_(…)` |
| associations | 4 × `get_filter_dashboards(identity, db)` | **1** `SELECT dashboard_filters.c.filter_id, dashboard_filters.c.dashboard_id WHERE dashboard_filters.c.filter_id.in_(…)` |
| layout | 1 | **1** (unchanged) |
| processing config | 1 | **1** (unchanged) |
| **total** | **21** | **5** |

### 7.2 Ordered sub-steps

**179.1 — Baseline evidence test first (fails against today's 21 reads).**
Create `tests/dashboard_packages/test_batch_runtime_verification.py` with a capture harness (see
§7.3) and a first test asserting `len(verification_selects) <= 5` for a valid Theiss verification.
Run it in the container and record the **measured** baseline (expected 21) in the task YAML. This
proves the test is meaningful before any production edit.

**179.2 — Rewrite the verification scope of `_verify_runtime` only.**
Keep `require_transition(set(binding.runtime_ids.graphs) == set(expected_graphs))`,
`… filters …`, `… layouts == {"layout"}` (`:184–186`) untouched — they are in-memory. Replace the
three loops with:

1. One graphs read:
   `select(Graph.id, Graph.dashboard_id, Graph.name, Graph.type, Graph.dimensions, Graph.metrics, Graph.config).where(Graph.id.in_(binding.runtime_ids.graphs.values()))`
   → `.all()`; index rows by `Graph.id`; for each `(key, fields)` in `expected_graphs` compare
   `row is not None`, `row.dashboard_id == target.id`, and **every** declared field via the same
   `all(getattr(row, name) == value for name, value in fields.items())` expression. Exact per-field
   comparison and exact runtime-id membership are preserved (the `in_` set is derived from
   `runtime_ids.graphs.values()`, never from the snapshot).
2. One filters read projecting `Filter.id` as well as `Filter.name, Filter.type, Filter.config`
   (the id is needed to key the association map): `.where(Filter.id.in_(binding.runtime_ids.filters.values()))`.
   For each filter compare the same three fields against `expected_filters`, refusing a missing row.
3. One association read over the mapped `dashboard_filters` table
   (`mkobi.db.models.filters.dashboard_filters`), projecting `filter_id` and `dashboard_id`, filtered
   **only** by `filter_id IN (<all expected filter ids>)` — **no dashboard prefilter**, so an extra
   foreign association is visible. Build `dict[filter_id, set[dashboard_id]]` and require, per filter,
   `associations.get(identity, set()) == {target.id}`. This replaces
   `self.guard.dashboard_filter_repo.get_filter_dashboards(...)` (`:219–226`) in this read path only;
   the repository method itself and its other callers are untouched.
4. Layout and processing reads stay verbatim (`:227–244`), including
   `owned_name(target.id, "layout")` and `_processing_projection`.
   Note the projection must remain a **scalar** `select(...)`, never `select(Graph)` /
   `select(Filter)` and never a relationship traversal: `Graph`/`Filter.body` relations are
   `lazy="selectin"` (`filters.py:68–73`), and an ORM entity load would re-introduce the very
   round-trips this task removes and would silently raise the counted statement total.
   Also avoid `db.scalars` on entity loads in this scope; use `db.execute(...).all()` on projections.

Everything outside the verification body — `managed_target`(`:122–176`) with its
`install_timeouts`, locked/unlocked target read (`load_relationships=False` / `raiseload("*")`),
`authorize`, the frozen binding/epoch comparison and the final locked verification — is **out of
scope and must remain byte-identical**. The only call site of `_verify_runtime` is
`managed_target`'s final line (`:175`); do not change its placement, arguments or count.

**179.3 — Second, differently sized definition fixture.**
The trusted registry has exactly one package (`TRUSTED_PACKAGES = {"theiss": …}`,
`registry.py:40–42`), and Theiss has 11 graphs (`test_package_lifecycle.py:90`). Add a test-only
*second* definition so the "constant query count" criterion is meaningful:

- Preferred (real provisioning path): in a new module
  `tests/dashboard_packages/runtime_verification_fixtures.py` (or a fixture block inside
  `test_batch_runtime_verification.py`), derive a **smaller** `DashboardPackageDefinition` from
  `load_dashboard_package("theiss")` via `model_copy` — a strict subset of `charts` (e.g. 4) and the
  subset of `filters` those charts need, with a distinct `manifest.key`/`version`. Then provision it
  through the real service with the loader replaced for that instance only:
  `monkeypatch.setattr(service, "_load_definition", lambda key: derived)` and
  `await service.apply("theiss-small", DashboardPackageApplyRequest(name="…"), db)` in a
  caller-owned transaction with `await db.commit()` (the `package_env` / `activate()` pattern,
  `test_package_lifecycle.py:26–62`). This yields real graph/filter/layout/processing rows, real
  `dashboard_filters` rows and a real binding, so `_verify_runtime` exercises production shapes.
  `apply` resolves its definition only through `_load_definition` (`dashboard_package_service.py:117`,
  `:253`), which is why a per-instance patch is sufficient and no registry edit is needed. Use
  `dashboard_id=None` (new instance) so no existing binding can conflict.
- Fallback if `apply` rejects a derived definition: build a synthetic `DashboardPackageBinding`
  directly, following the existing synthetic-binding helpers
  (`tests/dashboard_packages/test_batch_preparation.py:50–63`,
  `test_package_v2_resource.py:128–151`) and materialize the matching rows; record in the YAML why the
  real path was not usable.
- Cleanup must be explicit and owned (delete the dashboard, its `pkg.{id}.`-prefixed filters/layouts,
  its graphs/processing config, and the actor user), mirroring `package_env`'s teardown.

**179.4 — Preserve and prove every guard.** In the new test module, add one refusal case per guard,
each asserting `AppException` with the same error code the current code raises (the paths all use
`require_transition`, so assert the transition/error the helper produces — read `require_transition`
and reuse its expected code rather than inventing one):

| Case | Mutation before verification | Expected |
|---|---|---|
| missing graph row | delete one `Graph` by runtime id | refused |
| changed graph field | update `Graph.name` or `config` | refused |
| graph on another dashboard | set `Graph.dashboard_id` to a foreign id | refused |
| missing filter row | delete one `Filter` | refused |
| changed filter field | update `Filter.config` | refused |
| missing association | delete one `dashboard_filters` row | refused |
| **extra foreign association** | insert `(foreign_dashboard_id, filter_id)` | refused — this is the case a dashboard-prefiltered query would conceal |
| changed layout definition | update `Layout.definition` | refused |
| changed processing config | update `ProcessingConfig.settings` | refused |

**179.5 — Prove no stale cache and no partial commit.**
- Two consecutive `managed_target(..., lock=True)` calls on an unchanged valid dashboard → both
  valid; mutate one graph field between them → the **second** call refuses (proves per-attempt reads).
- Tampering before publication cannot produce a committed revision or partial rows: perform the
  tamper, attempt the publication/publication-completing path used by the existing publication
  regression, and assert no `published_revision`/partial aggregate rows exist afterwards. Reuse the
  assertion style from `test_batch_publication.py` rather than inventing new invariants.
- Record repeated timings on identical owned data (same dashboard, N repeats) and report the measured
  statement counts + timings. Do not claim a full-import speedup: `_verify_runtime` is one part of the
  run, and task 176 owns the main bottleneck attribution.

**179.6 — Verification-scope counting discipline.**
The acceptance requires the **verification scope** measured separately from authorization, timeout and
lease statements. Implement the capture so that:

- the harness observes `after_cursor_execute`/`before_cursor_execute` on
  `maker.kw["bind"].sync_engine` (the pattern in `test_batch_publication.py:374–397`);
- the counted window encloses **only** `service._verify_runtime(...)` (call it directly on an
  authorized target inside an owned transaction, or bracket `managed_target` and classify statements),
  and the test asserts both numbers separately: verification SELECTs ≤ 5, and the fence statements
  (timeout `SET`/`SET LOCAL`, the authorization/lease reads, the locked target read) excluded from that
  count and asserted as a stable set where practical;
- the filter matches only the verifier's tables (`graphs`, `filters`, `dashboard_filters`, `layouts`,
  `processing_configs`) and only `SELECT` statements, so background/heartbeat statements can never
  inflate the count;
- the assertion is `<= 5` for **both** definitions, and equality of the two counts (constant query
  count, not constant row count).

**179.7 — Hand back.** Update the task YAML with the measured numbers, the fixture decision, the exact
runner used, and explicit confirmation that `_verify_runtime` is the only production symbol changed
(`git diff --stat` evidence). Keep `validate_gate: pending`; Codex verifies the fences.

### 7.3 The harness and `capture_query_reads` (discovered constraint — read before coding)

`tests/dashboard_packages/query_fixtures.py::capture_query_reads` records **only** statements that
contain `aggregated_data` (`:381`) and returns `QueryRead(sql, parameters, rowcount)`; it is used by 20
call sites across the dashboard-query suites for exactly that purpose. It therefore cannot be reused
as-is for the verification tables. Two acceptable resolutions, in preference order:

1. **Extend it default-preservingly**: add an optional keyword
   `predicate: Callable[[str], bool] = _aggregated_read` so every existing call site keeps today's
   behaviour byte-for-byte, and 179 passes a predicate for its five tables. This keeps the shared
   fixture single-sourced and makes the plan's "reuse `capture_query_reads`" intent literal.
2. If the Tech Lead prefers the shared fixture untouched: implement a local context manager inside
   `test_batch_runtime_verification.py` with the same `event.listen(engine, "after_cursor_execute", …)`
   structure and `try/finally` removal. Never mutate the shared fixture's filter semantics.

Either way, `query_fixtures.py` may be touched **only** for the optional default-preserving parameter;
no existing predicate may change.

### 7.4 Acceptance criteria → concrete check

| YAML `acceptance_criteria` bullet | Check |
|---|---|
| 1. Instrument actual SQL execution in PostgreSQL; current valid Theiss verification uses ≤ 5 SELECTs instead of 21, and a second differently sized definition has constant query count; verification scope measured separately from authorization/timeout/lease statements | 179.1 baseline (21 recorded), post-change ≤ 5 for Theiss, equal count for the derived second definition, and the separate fence-count assertion (179.6). Must run in the container (§8) |
| 2. All prior field/membership checks preserved; missing/changed graph, filter, layout, processing config, missing association and extra foreign dashboard association refused; a mutation between two verifications is detected by the second call; tampering before publication cannot produce a committed revision or partial rows | 179.4 refusal matrix (9 cases incl. extra foreign association) + 179.5 two-call mutation case + 179.5 no-partial-commit case |
| 3. Tests meaningfully fail against the per-item implementation or a removed guard; repeated timings on identical owned data reported without promising an unmeasured full-import speedup; existing ingestion/publication/lifecycle regressions, lint and declared backend typecheck pass; no user import or running service modified | 179.1's pre-change failure recorded; delete-a-guard sanity check performed locally on a scratch copy of the assertion (do not ship it); timings recorded in the YAML; `.\Makefile.ps1 test-select tests/dashboard_packages/test_batch_publication.py tests/dashboard_packages/test_package_lifecycle.py tests/dashboard_packages/test_batch_service.py -q` + the suite in §8; `.\Makefile.ps1 lint`, `.\Makefile.ps1 typecheck`; only owned/disposable dashboards touched |

### 7.5 Commands (container runner is mandatory)

Host `uv run pytest` **cannot import the service** (`ImportError: failed to find libmagic` on this
Windows host). Backend verification for 179 **must** use the container runner.

```powershell
# Environment pre-flight
docker port mkobi-test-test-db-1            # expect 5432/tcp -> 0.0.0.0:15434
docker ps --filter name=mkobi-test-test-db-1 # expect healthy

# New module must be collected before it is trusted
.\Makefile.ps1 test-select --collect-only -q tests/dashboard_packages/test_batch_runtime_verification.py

# Baseline (expect 21 verification SELECTs) then post-change (expect <= 5)
.\Makefile.ps1 test-select tests/dashboard_packages/test_batch_runtime_verification.py -q

# Regression selection for the touched read path
.\Makefile.ps1 test-select tests/dashboard_packages/test_batch_publication.py tests/dashboard_packages/test_package_lifecycle.py tests/dashboard_packages/test_batch_service.py -q

# Declared backend gates
.\Makefile.ps1 lint
.\Makefile.ps1 typecheck
```

### 7.6 Risk register (179)

| Risk | Mitigation / gate |
|---|---|
| A dashboard-prefiltered association query hides an illicit second dashboard association (correctness/security) | Explicit "extra foreign association" refusal test (179.4) and the no-prefilter requirement in 179.2(3) |
| ORM entity loads re-introduce `selectin` round-trips, making the count look worse or unstable | Scalar projections only; assertion is `<= 5` and the failure message prints the captured SQL list |
| Batching changes per-field comparison semantics (e.g. comparing only a subset) | Reuse the existing `all(getattr(row, name) == value for name, value in fields.items())` expression verbatim; the 9-case refusal matrix exercises each field family |
| Statement counting silently includes fences or heartbeat noise | Predicate limited to the five verifier tables and `SELECT`; window brackets only the verification scope and asserts the fence count separately |
| The derived second definition is rejected by `apply` (validation asymmetry) | Documented fallback to a synthetic binding; the constant-count assertion still holds on the fallback |
| Fixture cleanup leaks rows across tests | Explicit teardown mirroring `package_env`; the dashboard-query suites depend on a clean owned set |
| Scope creep into caching/cadence/schema | Forbidden list restated in §7.1; implementor must report `git diff --stat` showing one production file |

---

## 8. Verification strategy and final gates

Audit §8 commands, re-verified during planning.

**Frontend (all commands from repo root unless noted)**

| Purpose | Command |
|---|---|
| One focused file (Makefile fast path) | `.\Makefile.ps1 fe-test-fast src/features/upload/model/__tests__/managedBatchState.test.ts` |
| One or more focused files (coverage off) | `npm --prefix frontend run test -- --coverage.enabled=false <file> [<file> …]` |
| Full frontend suite (**once**, at the end of 174) | `Push-Location frontend; npx vitest run; Pop-Location` |
| Lint | `.\Makefile.ps1 fe-lint` (`eslint .`, expected: no output, exit 0) |
| Build + typecheck | `npm --prefix frontend run build` (`tsc -b && vite build`) |
| Codex repro (reference only, never a deliverable) | `Push-Location frontend; npx vitest run --config ../.ai/tmp/codex-177-reason-regression.config.ts; Pop-Location` |

Note: the `test` script is `vitest run --coverage`, so `--coverage.enabled=false` is required for
focused runs. Vitest config is embedded in `frontend/vite.config.ts`; there is no separate
`vitest.config.*`.

**Backend (container only)**

| Purpose | Command |
|---|---|
| Focused backend file | `.\Makefile.ps1 test-select tests/dashboard_packages/<file>.py -q` |
| 170/171 package regressions (174's gate) | `.\Makefile.ps1 test-select -k "package_catalog or package_provisioning or package_lifecycle" -v` |
| 179 regressions | `.\Makefile.ps1 test-select tests/dashboard_packages/test_batch_publication.py tests/dashboard_packages/test_package_lifecycle.py tests/dashboard_packages/test_batch_service.py -q` |
| Backend style/type gates | `.\Makefile.ps1 lint`, `.\Makefile.ps1 typecheck` |

Test PG is healthy: `mkobi-test-test-db-1` published at `localhost:15434`; `tests/conftest.py` defaults
to that host/port.

**Gate order (do not re-run needlessly; each gate is a single measurement recorded in the task YAML)**

1. Per task: the focused suites listed in that task's block, run pre-fix (to capture the failing
   behaviour) and post-fix.
2. Per task: `.\Makefile.ps1 fe-lint`.
3. After 174 (the last frontend task): `npm --prefix frontend run build` (typecheck + bundle) and the
   **full** frontend suite once.
4. After 174: the backend 170/171 package regression selection.
5. After 179: the backend regression selection, `lint`, `typecheck`, and the recorded SQL-count
   evidence.
6. Handoff: all four tasks move to `.ai/tasks/done/*_DONE.yaml`-style `status: done` with
   `validate_gate: pending`; no roadmap gate (`A01`/`G-ADMIN-CREATE`, `B06`, `P01`) is closed by an
   implementor.

---

## 9. Risks, known-false claims, and acceptance boundaries

1. **Dirty tree is the default failure mode.** 29 pre-existing entries, including peer task-175 work
   (`useManagedBatchLane.ts` modified + `useManagedBatchLane.test.tsx` untracked) and a
   line-ending-only change in `managedDashboardPdfPlan.test.ts`. Every task must preserve them; 177
   in particular must not "restore" an older hook, and no task may run repo-wide format/fix commands.
   Verification of "preserved" = `git status --porcelain` before/after shows the same entries.
2. **Codex's stale claim is false and must not be carried forward.** The 177 implementation note about
   "15 failed in `DashboardPackagePicker.test.tsx`" does not reproduce: the file is **15/15 green**
   (audit §7). Never restate it as current.
3. **The refuted residual must not return.** There is no `preparing` member in `ManagedBatchPhase`;
   `preparing` is a server batch status. The 177 delivery note must be corrected rather than carrying
   a speculative controller defect.
4. **174/177 still require Codex live acceptance.** `G-ADMIN-CREATE` (blank creation staying in Admin,
   package creation reaching the managed dashboard, narrow/desktop + picker checks) and the real
   Hide/reopen flow with a running import are **Codex-owned**. The Implementor must state "component/
   unit evidence only" and must not claim a live check from mocked snapshots. 174's `validate_gate`
   and the A01 roadmap gate stay open.
5. **174's existing tests encode the bug.** `DashboardManagement.test.tsx:323` and `:685` assert blank
   *navigation*; they must be **corrected**. Extending without correcting leaves the plan's contract
   unimplemented while the suite is green.
6. **178 must not change the view contract.** Adding a required field to `BatchViewSuccess` would
   ripple into `managedDashboardActions.test.tsx` and `ManagedBatchUploadModal.test.tsx` literals —
   files owned by 177's/other surfaces. The exported projection is the deliberate alternative (§5.6).
7. **179's runner constraint is a real gate, not a nuisance.** Host pytest cannot import the service
   (`libmagic`); a "green" host run of a truncated selection proves nothing. Every 179 measurement must
   come from `.\Makefile.ps1 test-select`.
8. **179's new fixture is the weak point.** If the derived second definition is rejected by `apply`,
   fall back to a synthetic binding and say so; do not weaken the constant-count assertion or reuse
   Theiss as both definitions (that would make the criterion vacuous).
9. **No aggregate-writer or ingestion-semantics change anywhere in this batch.** 179 is a read-path
   consolidation; if it appears to need a write-path or model change, stop and return to Codex.

---

## 10. Progress log

Append-only. One entry per status change, with the exact evidence (commands + counts) and a signature.
Do not rewrite earlier entries.

| # | Date | Actor | Entry |
|---|---|---|---|
| 1 | 2026-11-28 | planner | Roadmap 62 authored. Order fixed 177 → 178 → 174 → 179. Inputs read: the four task YAMLs and the signed audit `audit-batch-174-179.md`. Additional code confirmations made during authoring: `DashboardManagement.handleCreated` is unconditional (`:218–228`); `CreateDashboardDialog` holds `draft.mode` at dispatch but drops it (`:277–278`); `laneReason` still branches on `retryable` (`:111`, `:113–114`); `BatchViewSuccess.status` is available (`:821`, `:1065`); `_verify_runtime` performs 21 reads (`:187–244`); `BatchProgress` is the only consumer of `progressLabel`/`server.percent`; `capture_query_reads` filters to `aggregated_data` only (`query_fixtures.py:381`), so §7.3 records the default-preserving-parameter resolution; the derived-second-definition path is viable because `apply` resolves its definition only via `_load_definition` (`dashboard_package_service.py:117`, `:253`). Status row for 178's doc overlap with 177 recorded in §3. |
| 2 | 2026-11-28 | implementor → Tech Lead | **177 DONE** (`4b27fcd7`). `laneReason` now derives from `BatchViewSuccess.status` (`IN_PROGRESS_BATCH_STATUSES` = ADMITTING/QUEUED/PREPARING/PUBLISHING → `import_in_progress`; AWAITING_CONFIRMATION → `preparing_for_confirmation`; terminal → `null`); `reportedRetryAllowed` deleted. No-view arm unchanged (held batch → conservative `import_in_progress`; fresh lane → `null`). Pre-fix: 4 failed / 29 passed, exact Codex texts reproduced. Post-fix: 33/33 focused; modal+lane 39/39; Codex repro 2 failed → 2 passed; `fe-lint` exit 0; build 5.25s. Commit scope = 3 files + task rename (R074). `managedBatchState.ts` untouched; peer `useManagedBatchLane.*` untouched. One maintained assertion corrected (it had encoded the retryable-derived reason); mutation-safety assertions retained. YAML notes corrected: stale "15 failed DashboardPackagePicker" refuted; controller-`preparing` residual refuted. |
| 3 | 2026-11-28 | implementor → Tech Lead | **178 DONE** (`73c46999` + `2308f232`). Exported frozen `resolveFinalizationPresentation(view)` beside `resolveBatchView`; `finalizing` iff status PREPARING/PUBLISHING and `counts.total > 0` and `counts.prepared === counts.total`; then `serverPercent: null`, transfer-only `progressLine`, evidence-only notice (no step name, no committed-publication claim, no ETA). `resolveBatchView`/`progressLabel`/`clampPercent` unchanged. Pre-fix: 10 failed / 89 passed (`resolveFinalizationPresentation is not a function`; `server 99%` + `aria-valuenow=99` rendered). Post-fix: 99/99 focused; upload suite 375/375; `fe-lint` 0; build 6.42s. Tech Lead rejected the first blank-cell assertion (`getByText(resolveFinalizationPresentation(published).progressLine)` — tautological) and required anchored literal shapes: `/^Transfer 50%$/` for the all-prepared lane plus `not.toMatch(/server/)`, `/^Transfer 50% · server 50%$/` for the partly prepared one. Fixture default `COUNTS` made coherent (`prepared: 0, completed: 0`). Production files byte-identical across both commits. |
| 4 | 2026-11-28 | implementor → Tech Lead | **174 DONE** (`5f72c2ad`). `onCreated({ dashboardId, mode })` (`CreatedDashboard`); `handleCreated` always invalidates `['admin','dashboards']` + `['dashboards','my']` and closes, `FROM_PACKAGE` navigates once, `BLANK` bumps `createFormKey` and never navigates. Pre-fix: 3 failed / 21 passed, all three `expected <div data-testid="location"> to be null` with `/dashboard/new-1`, `/dashboard/blank-keep`, `/dashboard/blank-1`. Post-fix: 24/24 focused; picker 39/39 combined; **full suite 92 files / 1788 tests**; `fe-lint` 0; build 6.09s; backend `package_catalog or provisioning or lifecycle` 74 passed. Test arithmetic cross-check: 1771 (Codex baseline) + 17 new focused tests = 1788 ✓. Docs: `architecture.md` Completion is mode-aware. `create-dashboard.md`/`dashboards-api.md`/`playbook` verified, not rewritten. Codex still owns live G-ADMIN-CREATE; A01 stays open. |
| 5 | 2026-11-28 | implementor → Tech Lead | **179 DONE** (`f91b042f`, `2f219fd4`). `_verify_runtime` 21 → 5 SELECTs (Theiss) and 14 → 5 (`theiss-small`), constant both; association read has no dashboard prefilter and exact-set equality still refuses an extra foreign association. Baseline 21 captured before the edit. 9/9 refusal matrix; second call detects a between-call mutation; tamper before publication → `FAILED`, no rows, no revision. 16/16 new tests; 113 regressions; `lint` + `typecheck` clean. Rejected then corrected: the fence test could pass with verification never running (`assert verification` + `1 <= n <= 5` + classifier disjointness). `query_fixtures.py` untouched. |
| 6 | 2026-11-28 | validator → Tech Lead | **Batch validated: 177, 178, 174, 179 all PASS.** 195 focused frontend tests, 179 module 16, backend regressions 113, 170/171 selection 74, full frontend suite 1788/1788, `fe-lint` 0, build 6.32 s, backend `lint`/`typecheck` clean. **Blocking B1:** task 175 is `done`/`gate passed` but its hook (sha256 `d3b4e9b2…`, matches the version task 177 cites) and `useManagedBatchLane.test.tsx` were never committed — HEAD still carries the pre-175 `useMemo` hook. Outside our six commits, but it gates a clean-checkout rollout; routed for a scoped commit. Non-blocking: 174 `visited` dedups identical consecutive paths (single dispatch still proven by `applyCalls === 1`); 178 `serverPercent` has no production consumer and the transfer line is formatted twice; 177 asserts the reason sentence at model level but not a rendered awaiting-confirmation surface; 179 timings/21→5 were not re-captured by the validator. |
| 7 | 2026-11-28 | implementor → validator → Tech Lead | **B1 RESOLVED** (`30bd9d8c`). Task 175's hook and regression are now in history; a detached checkout of `5411cbdc` carries both, the blob hashes to `d3b4e9b2…` with no CRLF artefact (`.gitattributes` pins `*.ts eol=lf`), and the regression passes 9/9 from that checkout. Guards closed: `df236db6` (177 rendered awaiting-confirmation reason; would fail against the `retryable` derivation because the fixture uses the real `retryable: true` for AWAITING_CONFIRMATION), `11461ab8` (178 notice prohibitions; "step" deliberately not forbidden), `5411cbdc` (174 doc sentence + plan 62 committed). Recheck checks: 78/78 focused, `fe-lint` 0. Remaining dirty entry is the untouched line-ending-only `managedDashboardPdfPlan.test.ts`. **Batch complete for delivery; Codex live acceptance outstanding.** |
