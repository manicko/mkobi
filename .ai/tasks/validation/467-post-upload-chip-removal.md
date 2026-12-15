# Independent validation — Batch 467 post-upload chip removal (Task 470, DAI-02, OBJ-024, DCP-06)

**Durable report title:** *Task 470 — Verify dashboard upload feedback after chip removal (DCP-06, batch 467)*
**Durable destination:** copy this report verbatim to `.ai/tasks/validation/467-post-upload-chip-removal.md` (written by the Implementor; the validator's write set here was `.ai/tmp/validate-470.md` and scratch `.ai/tmp/470/`).
**Signed:** Validator subagent (fresh session; read-only code and Git access; no tracked source, test, task, plan or documentation file was edited; no Git mutation performed)
**Date:** 2026-12-15
**Worktree:** `C:\py_dev\mkobi\.worktrees\glowing-circuit` — branch `worktree/mkobi-glowing-circuit-fbc63695`
**Pinned revision tested:** `32332161cb1baa304e1e84558a64397538ce7353` (HEAD; tree clean before and after verification: `git status --porcelain=v1 --untracked-files=all` empty, `git rev-parse HEAD` = `32332161cb1baa304e1e84558a64397538ce7353`)
**Delivered commits verified:** `be2413c65b201dfb4096729f4cb39b61c91832da` (`feat(469, DAI-02): remove the dashboard post-upload success chip`, the fix) and `32332161cb1baa304e1e84558a64397538ce7353` (`chore(469, DAI-02): close the dashboard post-upload success chip task`, closure); tested baseline before delivery `96774aeb5b77684f97e32da9afa547762b816a0d`
**Isolation:** Only this worktree was used. The main checkout `C:\py_dev\mkobi` and its running `mkobi` stack (`mkobi-app-1`/`mkobi-frontend-1`, ports 8010/5173) were never used, restarted or modified. Scratch and evidence: `.ai/tmp/470/` (ignored). The worktree-only dev stack started for rendered evidence was stopped (`stack-down.log`), the scratch static/proxy server and browser session were closed. After that cleanup (23:58:31 local), a fresh set of containers for the same worktree compose project (`db`, `redis`, `migrate`, `app`, `rq-worker`; no `frontend`) appeared at 23:59:18–19 local, created outside this validation session; this validator did not start or touch them (the main stack was not involved).

**Verdict:** **ACCEPTED WITH ADVISORIES** — no critical or blocking implementation findings; no regressions routed to task 469.

---

## 1. Commands and results (pinned revision `32332161`)

All commands were run from the worktree root at `32332161cb1baa304e1e84558a64397538ce7353` on 2026-12-15.

| Command | Result | Log / evidence |
|---|---|---|
| `.\Makefile.ps1 fe-test-fast managedDashboardActions.test.tsx` | **Test Files 1 passed (1); Tests 43 passed (43); EXIT=0** (Vitest 4.1.7; 19.80 s) | `.ai/tmp/470/fe-test-fast-focused.log` |
| `npm --prefix frontend run build` | **clean build (`tsc -b && vite build`), `✓ built in 7.67s`, EXIT=0** | `.ai/tmp/470/build.log` |
| `.\Makefile.ps1 fe-test-fast managedDashboardActions.test.tsx ManagedDashboardView.test.tsx ManagedBatchUploadModal.test.tsx` | **Test Files 4 passed (4); Tests 218 passed (218); EXIT=0** (207.73 s; the three filter basenames selected four matching repository test files) | `.ai/tmp/470/fe-test-fast-related.log` |
| `.\Makefile.ps1 fe-lint` | **eslint . clean, EXIT=0** | `.ai/tmp/470/fe-lint.log` |
| `uv run --no-sync python .ai/tools/roadmap.py check` | **verdict: 0 fail, 50 warn (exit 0)**; no warning names 467, 468, 469 or 470 | command output |
| `git diff 96774aeb..32332161 -- docs/00-overview/decision-register.md` | **1 insertion, 0 deletions**: only the appended `THF-14` row; `THF-06` row byte-unchanged (`numstat` `1 0`) | section 3 |
| `uv run --no-sync python .ai/tools/roadmap.py check` warnings for 467–470 | none | — |
| `git status --porcelain=v1 --untracked-files=all` after all checks | **empty** | — |

`git cat-file -t` resolves both `be2413c65b201dfb4096729f4cb39b61c91832da` and `32332161cb1baa304e1e84558a64397538ce7353` as `commit`.

## 2. Independent implementation and test inspection (amended criteria)

Files changed by `be2413c6` (6 files, 340 insertions / 499 deletions): `ManagedDashboardActions.tsx`, `managedDataActionsState.ts`, `ManagedBatchUploadModal.tsx`, `managedDashboardActions.test.tsx`, `docs/00-overview/decision-register.md`, `docs/07-frontend/upload-ui.md`. Scope is confined to the task; no unrelated production file changed.

Verified directly in source and tests:

- **No publication success record or success Alert.** `DataActionOutcome` (`managedDataActionsState.ts` L178–182) now has only `refresh_failed`, `reset_accepted`, `reset_refused`, `reset_unknown`; `UPLOAD_PUBLISHED_MESSAGE`, `UPLOAD_PUBLISHED_UNSETTLED_READ_MESSAGE`, the `published` outcome branch, `StoredOutcome`/`normalizeOutcome`, the announcement state/`role="status"` region and `flushAnnouncement`/`completeUploadExit` are gone (repository-wide grep in `frontend/src` and `docs` finds no references to the removed symbols; only historical task/research records name them). No replacement badge, icon, toast or `Updated at` line is added by the diff.
- **Once-per-revision refresh behind stale guards.** `fencePublication` (`ManagedDashboardActions.tsx` L217–235) keeps `publishedRevision` dedupe, calls `fence.refreshAfterBatch({})` only for a new committed revision, captures `actionEpoch` and dispatches under `stillCurrent(dispatchedUnder)`; `recordFailure` requires both `stillCurrent` and `publishedRevision.current === revision && actionEpoch.current === epoch`. `remember` and `dismissLine` increment `actionEpoch`. On a settled refresh (`refreshed === true`) no record is written. `publishedRevision` is deliberately preserved by `dismissLine`.
- **Distinct failed-refresh outcome.** `refresh_failed` is written only from the fence non-settlement/rejection paths (`recordFailure`), rendering `dataActionView` as `{ severity: 'warning', message: REFRESH_FAILED_MESSAGE, action: 'dismiss' }`; `REFRESH_FAILED_MESSAGE` (`managedDataActionsState.ts` L280–281) is byte-exact `The dashboard could not be re-read yet; refresh the page to load it.` It renders in the existing transcript Alert with `component="section"`, `role="region"`, `aria-label="Last data action"`, `data-testid="managed-data-action-transcript"`, warning severity, one `Dismiss`; `dismissLine` clears the stored key and returns focus to `Upload data`. There is no timer; `ambiguous` (Reset gate) still checks only `reset_unknown`, so `refresh_failed` does not gate Reset. No `role="status"`/`aria-live` remains on the action surface.
- **Legacy stored `published` records suppress to nothing.** `isOutcome` (`managedDataActionsState.ts` L200–215) accepts `refresh_failed`, `reset_accepted`, `reset_refused`, `reset_unknown`; `default` returns `false` for `published` regardless of `refreshed` (settled, unsettled or missing). `parseRecord` returns `null`, so restoring the transcript renders nothing. Transcript key remains `mkobi:managed-data-action:v1:<actor>:<dashboard>` with no version bump or second key.
- **Failed upload feedback and reset outcomes unchanged.** In `ManagedBatchUploadModal.tsx` the only production change is removal of the announcement-only optional `onExitComplete` prop and its `slotProps.transition.onExited` wiring; `managed-batch-start-failure`, `managed-batch-capability-recovery` and `BatchProgress` are untouched (not in the diff). `reset_accepted` (`readOnlyRetry` true/false), `reset_refused` (`Try again`), `reset_unknown` (`Check again`, no `Dismiss`, keeps Reset disabled while ambiguous), `adoptCleared`, `confirmClear`, `reconcile` and `DATA_ACTION_REASONS` are unchanged.
- **Tests amended, not weakened.** `managedDashboardActions.test.tsx` now has 43 passing cases, including: a settled publication fences once and renders/stores nothing, the same revision observed again does not refresh; each legacy `published` shape renders nothing on mount and remount; late failures are suppressed against a later publication, a later reset outcome, a dismissal and an unmount; the failed-refresh warning persists across reload, dismisses with focus return, does not gate Reset, has no success class/wording and no announcement; `reset_unknown`/`reset_refused` lifetime and controls unchanged; fake-timer case shows no timer and no progress vocabulary.
- **No contract-export misuse.** The only removed exported names are the retired success constants/legacy helpers; `npm run build` (TypeScript project build) and `fe-lint` are clean, and repository grep finds no remaining importer.

## 3. Documentation and contract verification

- **`docs/00-overview/decision-register.md` — `THF-14` appended append-only.** `git diff 96774aeb..32332161 -- docs/00-overview/decision-register.md` is exactly `1 file changed, 1 insertion(+)` (`numstat` `1 0`); the `THF-06` row is not edited, rewritten or deleted. The appended `THF-14` row is textually identical to the recommended scope in research 468 §6.1 (normalized comparison: both 2142 chars, `EQUAL=True`). It states: no publication-success line or replacement badge; once-per-revision fence refresh; no `published` success record and legacy `published` renders nothing; unchanged failed upload surfaces (`managed-batch-start-failure`, `BatchProgress`); distinct failed-refresh warning with the exact text `The dashboard could not be re-read yet; refresh the page to load it.`, persisted under the existing transcript key, dismissible, never auto-hidden, never announced; dismissal offered for `reset_accepted` and the refresh-failure guidance, `reset_refused`/`reset_unknown` controls unchanged; surviving `THF-06` no-timer, failure-record-preservation and sign-out-retains rules.
- **`docs/07-frontend/upload-ui.md` matches implementation.** The section heading changed from `Managed publication outcome notification` to `Managed publication refresh feedback`; the deliberate-behaviours bullet link was updated to `#managed-publication-refresh-feedback` (heading exists; no live document links to the old anchor — only historical done record 368 mentions the old heading). Content matches the code: no success line/badge/icon/toast/`Updated at`; once-per-revision refresh under stale guards; `refresh_failed` warning with exact text, warning severity, `managed-data-action-transcript`/`role="region"`/`aria-label="Last data action"`, persistence under `mkobi:managed-data-action:v1:<actor>:<dashboard>`, `Dismiss` focus return, no auto-hide/announcement, does not gate Reset, cleared by dismissal/later reset, stale suppression; legacy `published` suppressed; reset outcomes unchanged; failed upload surfaces unchanged; P1 `Updated at` remains separate/unscheduled; no `role="status"` region on the action surface.
- **No product-doc edit made by this validator.** Verification only.

## 4. Commit trace and scope discipline

- `be2413c6`: subject `feat(469, DAI-02): remove the dashboard post-upload success chip` — names task id `469` and milestone `DAI-02` in the subject; body records the behavior, rejected alternative and constraints. Changed files are exactly the expected production seams, lifecycle test and two documentation files.
- `32332161`: subject `chore(469, DAI-02): close the dashboard post-upload success chip task` — names task id and milestone; moves the task record to `.ai/tasks/done/469-suppress-confirmed-upload-success-chip_DONE.yaml`, records `closure.state: done`, `closed_by: implementor`, `closed_at: 2026-12-15`, `revision: be2413c65b201dfb4096729f4cb39b61c91832da` (resolves as a commit), test/build/lint/related-filter/docs/research evidence, and the typed capability-unavailable rendered-evidence verdict. It re-renders `docs/ROADMAP.md` (task 469 `done`, DAI-02 counts) and updates `tests/test_roadmap_render.py`'s `LIVE_REGION_SHA256` pin accordingly — legitimate roadmap re-render/pin updates for closure, not unrelated behavior changes.
- Task record 469 retains its original criteria above the attributed `amendments` block and carries the required closure fields. Research record 468 carries `research_verdict: go-with-changes` and `residual_items` with `DCP-06` disposition `new task` targeting `469`.

## 5. Rendering evidence (at tested revision `32332161`)

**Isolated setup (this worktree only):** started only the worktree dev services `db`, `redis`, `migrate`, `app`, `rq-worker` under compose project `mkobi-glowing-circuit-fbc63695` with `.env` (worktree-derived app `127.0.0.1:20402`, dev DB `127.0.0.1:20403`). The Vite dev container (`20404`) was deliberately not started because task 469 recorded its OOMKill during optimizer (no need to repeat it). Instead the **production build of the tested revision** (`frontend/dist` from `npm --prefix frontend run build`) was served at `http://127.0.0.1:20404` by a scratch Node static + `/api` proxy (`.ai/tmp/470/serve-dist.mjs`) forwarding to the worktree app `127.0.0.1:20402`. Tool versions: `agent-browser 0.45.0`, Playwright `1.66.0`, Node `v24.15.0`, npm `11.12.1`, Docker `29.9.2`, HeadlessChrome `158.0.0.0`. Browser session `task470-b93ef0945d94` (worktree-scoped). The main stack was never used. Stack/server/browser were stopped afterwards (23:58:31 local; `stack-down.log`); a separate set of same-worktree dev containers created at 23:59:18–19 outside this session was left untouched and was not used for evidence.

**Disposable dashboard fixture:** applied built-in package `theiss` via `POST /api/v1/dashboards/packages/theiss/apply` as the dev admin → dashboard `82f19afa-1e39-4a2d-ba95-0f10af332056` (`task470 disposable dashboard`, data state initially `empty`). Actor `60ee4eca-9a8a-4c87-99ee-22a9acd378e3`; transcript key `mkobi:managed-data-action:v1:60ee4eca-9a8a-4c87-99ee-22a9acd378e3:82f19afa-1e39-4a2d-ba95-0f10af332056`. Upload fixture `.ai/tmp/470/upload.csv` (Theiss delimiter `;`, decimal comma, all required columns plus optional `QuantitySum`). Probe script `.ai/tmp/470/probe.js`; manifest and digests `.ai/tmp/470/evidence.json`.

Observed rendered results:

| Rendered state | Evidence file | Observed |
|---|---|---|
| Baseline empty dashboard | `rendered-baseline.json` | `managed-actions-panel` with `Upload data`/`Reset data`; no `managed-data-action-transcript`; 0 `role="status"` in action panel; 0 `.MuiChip-root`; only info Alert “No data has been published for this dashboard yet.” |
| Legacy stored `published` (settled `refreshed:true`, unsettled `refreshed:false`, missing `refreshed`) | `rendered-legacy-published-{settled,unsettled,missing}.json` | After reload with the legacy record seeded in sessionStorage: **transcript absent**, no success/refresh text, no `Updated at`, 0 `role="status"` in panel, Reset enabled; legacy key remains stored but inert. |
| Failed-refresh warning (persisted `refresh_failed`) | `rendered-refresh-failed.json`, `rendered-refresh-failed-with-data.json`, `rendered-refresh-failed-warning.png` | Transcript Alert present with `data-testid="managed-data-action-transcript"`, `role="region"`, `aria-label="Last data action"`, class `MuiAlert-colorWarning` (not success); message exactly `The dashboard could not be re-read yet; refresh the page to load it.`; one `Dismiss` button; 0 `role="status"` in panel; no “published new data”, no `Updated at`; Reset enabled. Persists across reload. Same rendering after data publication. |
| Warning dismissal | `rendered-refresh-failed-dismissed.json`, `rendered-refresh-failed-dismissed-reload.json` | Dismiss clears stored key and removes Alert; focus moves to `Upload data` button; reload stays absent; Reset enabled. |
| Live publication (upload dialog) | `rendered-after-publication-dialog-open.json`, `rendered-failed-upload-dialog.json` | Real upload via `Upload data` → file selection → `Start the batch` → `Batch completed`, `Publication revision 1`, publication counts (aggregate rows 8). While dialog open: no transcript in action panel, no stored key, 0 `role="status"` in panel, no success wording; the pre-existing `BatchProgress` dialog result (`Batch completed`, `Publication revision 1`) stays inside the dialog, as distinguished in research 468 §3. A deliberately incomplete first CSV (missing optional `QuantitySum`) produced unchanged failed-upload feedback inside `BatchProgress`: error Alert “The server reported this batch as failed. Managed batch could not be processed” (`MuiAlert-colorError`) with failed member row; no action-panel transcript and no status region. |
| Settled publication, dialog closed | `rendered-settled-publication.json`, `rendered-settled-publication-reload.png` | Dialog closed; action panel only `Upload data`/`Reset data`; **no transcript**, empty sessionStorage keys, no “published new data”, no “Updated at”, no `.MuiChip-root`, no success Alert (only info Alert `Choose an audience to display this dashboard.`), 0 `role="status"` in panel, Reset enabled; the empty-data notice is gone (dashboard refreshed with published data). |
| Settled publication, reload | `rendered-settled-publication-reload.json` | Reload of the published dashboard: same absent chip/transcript/storage/status; `No data has been published...` remains gone (published data renders/loads after reload). |

**Boundary stated honestly:** the live publication and reload were exercised end-to-end on the worktree backend at the tested revision; the failed-refresh warning was rendered from a persisted `refresh_failed` record (restored path) rather than by forcing a live fence rejection (live creation of `refresh_failed` is pinned by the component lifecycle tests and source inspection). Literal comparison against `Screenshot_7.webp`/reporter attachments was not performed because those assets are absent from the worktree (already recorded by research 468; target confirmation rests on the code-identified/rendered ManagedDashboardActions transcript).

## 6. Per-criterion verification and stable-position mapping

### Task 470 acceptance criteria

| # | Criterion | Verification | Result |
|---|---|---|---|
| 470-AC1 | On an isolated dashboard, verify publication displays fresh data, then reload and confirm the chip stays absent. | Rendered live publication revision 1 on disposable dashboard: empty-data notice clears after refresh; no transcript/chip/status/storage; dialog close and reload both absent; screenshots + probe JSON §5. | **PASS** |
| 470-AC2 | Verify failure and refresh-retry behavior with component fixtures. Record OBJ-024/C1 evidence at the tested revision and return regressions to task 469. | Focused 43 tests and related 218 tests pass; failed-refresh warning, stale guards, reset recovery (`reset_accepted` readOnlyRetry, `reset_refused` Try again, `reset_unknown` Check again/Reset gate), failed-upload dialog tests; rendered failed-upload Alert and warning §5; no regressions found. | **PASS** |
| 470-AC3 | Verify a new publication refreshes chart data once per revision through the existing fence behind stale guards and leaves no persisted or rendered success record; verify legacy stored `published` records render nothing. | Source `fencePublication`/`publishedRevision`/`stillCurrent`/`actionEpoch`; tests “fences … exactly once … without recording an outcome”, late-failure guards (a)–(d), legacy settled/unsettled/missing records; rendered post-publication/reload (empty key) and seeded legacy variants §5. | **PASS** |
| 470-AC4 | Verify failed upload feedback in `ManagedBatchUploadModal` and `BatchProgress` and all reset outcomes remain unchanged, and verify the exact failed-refresh text … is persisted, dismissible, never auto-hides and is never announced. | Diff shows only `onExitComplete` removal in the modal and no `BatchProgress` change; reset outcome code/text/actions unchanged; exact text matched by test equality and rendered `.MuiAlert-message`; persisted/reloaded; Dismiss clears key + returns focus; fake-timer test and code show no timer; no `role="status"`/`aria-live` on action surface (panel status count 0); warning class, not success. | **PASS** |
| 470-AC5 | Write the independent durable validation report under `.ai/tasks/validation/` pinned to the tested revision and mapped by stable position to parent 467 AC1 and OBJ-024/C1, including rendered absence evidence … (or typed capability-unavailable verdict), and confirm the appended `THF-14` row and updated `docs/07-frontend/upload-ui.md` match the implementation without rewriting `THF-06`. | This report (to be copied verbatim by the Implementor to `.ai/tasks/validation/467-post-upload-chip-removal.md`) is pinned to `32332161`; mapping below; rendered evidence §5 (no capability-unavailable verdict needed — rendered evidence was actually obtained); `THF-14` append-only diff and `upload-ui.md` verified §3. | **PASS** |

### Stable-position mapping to parent 467 and OBJ-024/C1

| Parent 467 position | Text | Evidence at `32332161` | Result |
|---|---|---|---|
| Parent AC1 (`batch_context.acceptance_criteria[1]`, task `acceptance_criteria[0]`) | “A published upload leaves a usable, refreshed dashboard without the reported chip.” / “After successful upload, the dashboard shows fresh data without the reported chip, including after reload, and refresh or publication failures remain actionable.” | 470-AC1 + 470-AC3: live publication revision 1 on disposable dashboard, data notice cleared, absence before/after reload; legacy stored suppression; 43/43 and 218/218 tests; build/lint clean. | **PASS** |
| Parent constraint (`batch_context.constraints[0]`) | “Keep failure and refresh recovery reachable and test new and stored outcomes.” | 470-AC2 + 470-AC4: failed-refresh warning exact text/persisted/dismissible/unannounced, failed upload feedback unchanged and rendered, reset outcomes unchanged and tokenized by tests, stale guards, new and legacy stored outcomes rendered/fixture-tested. | **PASS** |
| OBJ-024 / C1 clause 1 | “The reported chip is absent after successful publication and reload.” | 470-AC1/AC3; rendered live publication + reload; legacy stored records all render nothing; success Alert/outcome lifecycle removed. | **MET** |
| OBJ-024 / C1 clause 2 | “Publication still refreshes chart data.” | `fencePublication` calls `refreshAfterBatch` once per new revision under `stillCurrent`/dedupe/epoch guards; tests assert once-per-revision and no second refresh; rendered empty-data notice clears onto published data volume. | **MET** |
| OBJ-024 / C1 clause 3 | “users can recover from publication and refresh failures.” | Distinct `refresh_failed` warning with exact text, persisted under existing key, Dismiss focus return, Reset not gated; failed upload dialogs/BatchProgress unchanged; reset retry/reconcile unchanged; tests + rendered warning/upload failure. | **MET** |
| Parent expected evidence | “Confirmed UI target, passing lifecycle tests and independent visual verification.” | 468 confirmed target (`go-with-changes`); 43 focused + 218 related tests pass; build/lint clean; independent rendered evidence on worktree stack §5. | **MET with advisory record findings F1/F2** |

## 7. Findings

### Critical

None.

### Major

**F-1 — Non-resolving revision pin remains in member 468 closure record and plan 106 (carried from the amended-requirements review F-1).**
- **Evidence:** `.ai/tasks/done/468-identify-post-upload-dashboard-chip_DONE.yaml` L68 `closure.revision: 1c3e74252e357a63b456e85cbe797550e02f81` and L71 evidence text use the 38-character string `1c3e74252e357a63b456e85cbe797550e02f81`; `git cat-file -t 1c3e74252e357a63b456e85cbe797550e02f81` fails with `fatal: Not a valid object name` (`git rev-parse` cannot resolve it). The same wrong pin remains in `.ai/plans/106-shared-dashboard-presentation.md` L7 (and pre-existing 462 report/DONE references; 462 is not in batch 467). The actual commit is `1c3e7b74252e357a63b456e85cbe797550e02f81` (40 chars; the research 468 report and the 468 `files` amendment rationale already carry the correct pin).
- **Classification:** `DOC-UPDATE` (record/evidence pin correction; not an implementation defect, not a 469/470 rework).
- **Impact:** `batch_parent 467` includes research member 468; the required closure `revision` field currently does not resolve, weakening traceability of 468's evidence. It does not change the verified behavior or 470's rendered/test evidence.
- **Required fix (before recording milestone acceptance; not a blocker to accepting the behavior evidence):** repair the pin in the 468 DONE closure/evidence and plan 106 line 7 (and the pre-existing 462 records if the authorized record repair covers them), preserving original text per record rules or recording an erratum.

### Minor

**F-2 — 469 rendered-evidence report cites log artifacts that are not present.**
- **Evidence:** `.ai/tmp/469/rendered-evidence.md` lists `.ai/tmp/469/up.log` and `.ai/tmp/469/down.log` as evidence artifacts (and says `up.log` was the isolated `.\Makefile.ps1 up` log). At `32332161`, `.ai/tmp/469/` contains only `build.log`, `commit-a-message.txt`, `commit-b-message.txt`, `failing-before.log`, `fe-lint.log`, `fe-test-fast-after.log`, `fe-test-fast-final.log`, `fe-test-fast-related.log`, `rendered-evidence.md`; both `up.log` and `down.log` are absent.
- **Classification:** `DOC-UPDATE` (evidence-trace hygiene).
- **Impact:** low — the capability-unavailable verdict is not load-bearing for acceptance now because task 470 independently produced rendered evidence at the tested revision; however the dangling log references cannot be re-checked.
- **Required fix:** record the missing logs' disposition (state they were not preserved / remove the references) when the record is next touched; not blocking.

### Advisory

- **A-1 — Failed-refresh warning survives a later successful publication until dismissed or reset.** Source `fencePublication`/`remember` and docs/THF-14 state the warning is cleared by dismissal or a later reset outcome; a later successful publication writes nothing and therefore does not clear an older `refresh_failed` record. This matches the written contract and docs exactly; it is recorded only as an observation in case product later wants a new publication to supersede the old warning (a contract change, out of scope here).
- **A-2 — Historical scope list vs removed symbols.** Task 469's `files.targets` retains planned symbols that the completed change removed/renamed (`UPLOAD_PUBLISHED_MESSAGE`, `StoredOutcome`, `normalizeOutcome`, `flushAnnouncement`, `completeUploadExit`), and the optional `onExitComplete` target omission noted in review F-6 remains a record-advisory. The implementation correctly removed those seams; no code change is recommended (task records are historical scope, not an API contract).
- **A-3 — Pre-existing 470 `source_section` label mismatch** (`"Acceptance for finding 6"` vs problem `## Acceptance` chip bullet) remains as recorded by audit-470; no effect on verification.

## 8. Regression routing to task 469

None. No failure, behavior regression, test regression or rendered-defect was found in the task 469 delivery. Findings F-1/F-2 are record/evidence corrections outside the 469 implementation; A-1/A-2/A-3 are advisory.

## 9. Checks not run

- No full frontend test suite or full backend suite was run (only the task's requirements and related filters); the 469 change has no backend file or contract change.
- `npm --prefix frontend run check` (generated contract check) was not run; no OpenAPI/TypeScript contract file changed in `96774aeb..32332161`.
- Literal screenshot comparison against `Screenshot_7.webp` / `image(20261215-*.webp)` was not performed (assets absent from the worktree; target confirmed by 468).
- The isolated `.\Makefile.ps1 up` Vite dev container was not retried; rendered evidence used the worktree backend stack plus the production build served by a scratch proxy (deliberate, avoiding the recorded OOMKill).
- No Git mutation was performed; no tracked file was edited. `.\Makefile.ps1 fe-lint`, `npm run build`, `fe-test-fast` focused and related, and `roadmap.py check` were executed as recorded.

## 10. Final acceptance recommendation

- **Task 470:** **ACCEPTED WITH ADVISORIES** — pinned revision `32332161`, all five amended criteria pass, lifecycle tests/build/lint clean, independent rendered evidence captured for settled publication, reload, legacy stored records and the failed-refresh warning, and `THF-14`/`upload-ui.md` match the implementation without touching `THF-06`. Copy this report verbatim to `.ai/tasks/validation/467-post-upload-chip-removal.md`.
- **Batch parent 467:** **may be accepted on this evidence** for behavior and parent AC1 / `OBJ-024/C1` (all clauses mapped and met; constraints and expected evidence satisfied). Before recording milestone acceptance, apply the record-only correction **F-1** (468 closure revision pin and plan 106 line 7; optional F-2 log-reference hygiene). No task 469 rework is required.

*Signed: **Validator subagent** — 2026-12-15, at `32332161cb1baa304e1e84558a64397538ce7353`. Evidence artifacts under ignored `.ai/tmp/470/`; no tracked file or main checkout was modified.*
