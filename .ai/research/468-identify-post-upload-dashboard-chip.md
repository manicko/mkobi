# Task 468 — Identify the reported post-upload dashboard chip

**Durable research report title:** *Task 468 — Identify the reported post-upload dashboard chip (DCP-06, batch 467)*

**Signed:** Researcher — 2026-12-15
**Task:** `.ai/tasks/todo/468-identify-post-upload-dashboard-chip.yaml` — type `research`, batch parent `467`, milestone `DAI-02`, objective `OBJ-024`, finding `DCP-06`
**Worktree:** `C:\py_dev\mkobi\.worktrees\glowing-circuit` (never edited `C:\py_dev\mkobi`)
**Revision inspected:** `1c3e7b74252e357a63b456e85cbe797550e02f81` (worktree HEAD, branch `worktree/mkobi-glowing-circuit-fbc63695`, clean tree throughout)
**Served stack inspected for rendered evidence:** main checkout `4c85cb7df79521c09219702af89dce4a04284e82` mounted by `mkobi-frontend-1` / `mkobi-app-1`; `git diff --name-only 1c3e7b74 -- frontend` is empty, so the served frontend source is **identical to worktree HEAD for every frontend file**. The only `4c85cb7d..1c3e7b74` diff paths are `.ai/tasks/todo/461-*.yaml`, `.ai/tasks/todo/467-*.yaml`, `docs/ROADMAP.md`, `tests/test_roadmap_render.py`.
**Read-only:** no source, test, task, plan, doc or database row was modified; all scratch is under `.ai/tmp/468/`.

> **Verdict: `go-with-changes`.** The reported post-upload “chip” is confirmed as the persisted publication success line: `ManagedDashboardActions` renders an MUI success `Alert` at `data-testid="managed-data-action-transcript"`, `role="region"`, `aria-label="Last data action"`, with message `The upload published new data. Publication revision N.` (plus the refresh-guidance sentence when the post-publication re-read is unsettled). **Literal matching against `Screenshot_7.webp` and the reporter attachments could not be performed because the files are absent from the worktree.** The code candidate is confirmed by pinned source plus rendered browser DOM evidence on the source-identical served frontend. **`DCP-06` disposition: `new task` → target task `469`**, with the `469` scope amended before dispatch as detailed in §6.

---

## 1. Evidence base and commands

Rendered evidence root: `.ai/tmp/468/`; summary and digests: `.ai/tmp/468/evidence.json`.

| Evidence | Command / method | Result | Confidence |
|---|---|---|---|
| Worktree revision/tree | `git rev-parse HEAD`; `git status --porcelain=v1 --untracked-files=all` | `1c3e7b74…`; tree clean | HIGH |
| Served frontend correspondence | `docker inspect mkobi-frontend-1 --format '{{range .Mounts}}…{{end}}'`; `git -C C:\py_dev\mkobi rev-parse HEAD`; `git diff --name-only 1c3e7b74 -- frontend`; `git -C C:\py_dev\mkobi status --porcelain=v1 --untracked-files=all -- frontend` | stack mounts `C:\py_dev\mkobi` (main HEAD `4c85cb7d`); frontend diff against worktree HEAD empty; no frontend changes in main worktree | HIGH |
| Tool probes | `agent-browser --version`; `npx playwright --version`; `node --version`; `npm --version` | agent-browser `0.45.0`; Playwright CLI `1.66.0`; Node `v24.15.0`; npm `11.12.1` | HIGH |
| Served app probes | HTTP GET `http://localhost:5173/`, `http://localhost:8010/health` | both `200` | HIGH |
| Browser rendered reproduction | `agent-browser session id --scope worktree --prefix task468` → `task468-b93ef0945d94`; login; open Theiss dashboard; seed sessionStorage transcript; reload; `eval` probe `.ai/tmp/468/probe.js` | restored persisted success line rendered exactly as recorded in §2; HeadlessChrome/158.0.0.0; viewport `1258×566` | HIGH for the code candidate rendering; **bounded** for fresh isolated upload (see §2.4) |
| Screenshot assets | recursive search for `.webp` / names in worktree | `Screenshot_7.webp`, `image(20261215-152555).webp`, `image(20261215-153127).webp`, `image(20261215-153328).webp` **absent** | HIGH absence; literal match impossible |
| Baseline tests | `.\Makefile.ps1 fe-test-fast managedDashboardActions.test.tsx` | **Test Files 1 passed (1); Tests 43 passed (43)**; vitest `4.1.7`; `14.72s`; tree remained clean | HIGH |
| Artifact digests | `Get-FileHash … -Algorithm SHA256` | recorded in `.ai/tmp/468/evidence.json` (probe `ec851465…`, restored-published JSON `28674b8f…`, unsettled JSON `858f4024…`, test log `6762f235…`) | HIGH |

Source read: `ManagedDashboardActions.tsx`, `managedDataActionsState.ts`, `ManagedBatchUploadModal.tsx`, `managedDashboardActions.test.tsx`, `ManagedDashboardView.tsx`, `ManagedDashboardView.test.tsx`, `ManagedChartCard.tsx`, `BatchProgress.tsx`, `ManagedDashboardFilters.tsx`, `DashboardFilters.tsx`; context: `AGENTS.md`, `.ai/context/commands.md`, `.ai/context/react-code-standards.md`, `.ai/context/frontend-design-standards.md`, `docs/00-overview/development-process.md` (Task lifecycle, Execution batches, Closure), `.ai/plans/106-shared-dashboard-presentation.md`, `.ai/problems/05_dashboard_chart_presentation_problems.md`, `.ai/objectives.yaml` OBJ-024, `docs/00-overview/decision-register.md` THF-06, `docs/07-frontend/upload-ui.md` §§432–435, 593–664, `docs/99-reference/browser-evidence-guide.md`, done records 368 and 348, audit files `.ai/tmp/audit-468.md` and `.ai/tmp/audit-batch-467.md`.

---

## 2. Identification of the rendered element

### 2.1 Owning component and exact rendering path

The reported post-upload “chip” is the **persisted publication success line** in `ManagedDashboardActions`:

- Owning component: `ManagedDashboardActions` (`frontend/src/features/dashboards/ui/managed/ManagedDashboardActions.tsx` line 124), mounted inside the V2 action row `data-testid="managed-actions-panel"` by `ManagedDashboardView.tsx` lines 2128–2142.
- Render site: `ManagedDashboardActions.tsx` lines 493–521. It renders an MUI `Alert` (`component="section"`, `role="region"`, `aria-label="Last data action"`, `data-testid="managed-data-action-transcript"`) with `severity={view.severity}`, `action` = `Dismiss` for `published`, and `{view.message}`.
- Message source: `dataActionView(record)` (`managedDataActionsState.ts` lines 329–353). For `outcome.kind === 'published'`, `severity: 'success'`, action `'dismiss'`, message:
  - `UPLOAD_PUBLISHED_MESSAGE = 'The upload published new data.'` (line 308)
  - plus ` Publication revision N.` when `revision !== null`
  - plus ` ${UPLOAD_PUBLISHED_UNSETTLED_READ_MESSAGE}` when `refreshed` is false (`'The dashboard could not be re-read yet; refresh the page to load it.'`, lines 299–300).
- This is **not an MUI `Chip`**: no `.MuiChip-root` exists in the rendered success state. It is an MUI `Alert` (paper-like rectangular block, `borderRadius: 4px`, success palette). The reporter’s word “chip” describes this element in the screenshot; the code element is the transcript `Alert`.

### 2.2 Rendered DOM evidence (source-identical served frontend, revision `4c85cb7d`)

Captured on `http://localhost:5173/dashboard/fd995cf9-5c3e-441e-9a53-2785a452ee18` (Theiss), seeded **only** in browser sessionStorage with the persisted transcript key for the signed-in actor/dashboard. No server data or database row was changed.

- Transcript key shape: `mkobi:managed-data-action:v1:<actor>:<dashboard>` (`managedDataActionsState.ts` lines 207–209).
- Actor `43ca12ac-6a32-41f3-bef3-7c9c224f5674`, dashboard `fd995cf9-5c3e-441e-9a53-2785a452ee18`.

**Baseline without a stored record** (`rendered-baseline.raw.json`):
- no `[data-testid="managed-data-action-transcript"]`; `managed-actions-panel` contains only Upload data / Reset data / palette controls;
- one action-surface `role="status"` region, `aria-atomic="true"`, text `""`, visually clipped `1×1`;
- one unrelated info `Alert` (`role="alert"`) `Choose an audience to display this dashboard.`
- `.MuiChip-root` count on the base dashboard: `0`.

**Restored settled publication** — seeded `{outcome:{kind:"published",revision:7,refreshed:true}, at:1765800000000}` then reload (`rendered-restored-published.json`, digest `28674b8f…`):
- `section` / `role="region"` / `aria-label="Last data action"` / `data-testid="managed-data-action-transcript"`;
- class `MuiAlert-root MuiAlert-colorSuccess MuiAlert-standard`; computed `borderRadius: 4px`, background `rgb(237, 247, 237)`, box `487×48`;
- `.MuiAlert-message` text exactly: **`The upload published new data. Publication revision 7.`**;
- one button in the Alert action slot: **`Dismiss`**;
- the only action-surface `role="status"` region is **separate**, `aria-atomic="true"`, text `""` (restored record is visible and silent);
- `document.body.innerText` has no `Updated at` line; `hasPublished: true`.

**Restored unsettled publication** — seeded `{outcome:{kind:"published",revision:7,refreshed:false}, …}` then reload (`rendered-unsettled-published.json`, digest `858f4024…`):
- same `section` / `region` / `Last data action` / testid;
- message text exactly: **`The upload published new data. Publication revision 7. The dashboard could not be re-read yet; refresh the page to load it.`**;
- same success class and `Dismiss` button. This is the failed-refresh guidance currently riding on the `published` record; it is not a separate failure component.

Exact HTML of the restored settled transcript is stored in `rendered-restored-published.json` (`transcriptOuterHTML`); its message div is `MuiAlert-message` and action div contains the single `Dismiss` button.

### 2.3 Literal screenshot matching limitation

`Screenshot_7.webp` and `image(20261215-*.webp)` are **not present anywhere in the worktree** (confirmed by recursive scan; names appear only in the problem doc, objective and plan). Therefore **literal screenshot-to-DOM matching could not be performed**; confidence that the reporter meant this exact element rests on: (a) it is the only persisted post-upload success UI on the managed dashboard; (b) it matches the exact candidate named by task 468 and plan 106; (c) the rendered text/DOM matches `UPLOAD_PUBLISHED_MESSAGE` and the component trace. Confidence in the target identification: **HIGH on code/rendered correspondence; bounded by the missing screenshot bytes.**

### 2.4 Rendered-evidence boundary (honest scope)

The worktree’s own stack was not started; the running stack serves the main checkout at `4c85cb7d`. That is acceptable for this component **because the served `frontend/` source is identical to worktree HEAD `1c3e7b74` for every frontend file** (`git diff --name-only 1c3e7b74 -- frontend` empty and main worktree has no frontend changes). No isolated successful upload was executed against the main checkout dev database (that would mutate the main checkout’s dev state). The rendered evidence reproduces the exact persisted restored-publication rendering path (`readDataActionRecord` → `dataActionView` → transcript `Alert`), and the fresh-publication path (`fencePublication` → `remember({kind:'published',…})` → same `dataActionView` → same `Alert`) is pinned by the passing lifecycle test `publishes the line with its revision behind the open dialog …` (`managedDashboardActions.test.tsx` lines 1485–1525) and by code lines 258–292, 440, 493–521. This is an equivalent reproduction within the bounds the task description allows, not a live isolated-upload browser capture; task 469/470 must capture the actual post-upload absence at the tested revision.

---

## 3. Distinguishing other chip-like renders and outcomes

| Surface | Where | What it shows | Verdict / distinction |
|---|---|---|---|
| **Reported post-upload success line** | `ManagedDashboardActions.tsx` 493–521; `managedDataActionsState.ts` 329–340 | MUI `Alert` `managed-data-action-transcript`, `role=region`, `Last data action`, text `The upload published new data. Publication revision N.` + optional unsettled sentence, button `Dismiss` | **The reported element (code candidate)** |
| **Failed-refresh guidance** | Currently same `published` record `dataActionView` lines 332–340 with `refreshed:false` | Same success `Alert` + `The dashboard could not be re-read yet; refresh the page to load it.` | **Not separate today** — rides on the success line; must be preserved independently when the success line is removed (§5) |
| **Failed upload feedback** | `ManagedBatchUploadModal.tsx`: `managed-batch-start-failure` Alert lines 441–449, `managed-batch-capability-recovery` Alert lines 340–359; `BatchProgress` failure/terminal Alerts (e.g. `ServerFailed` lines 380–389), controller/transport states | Actionable refusal/failure text inside dialog or progress region; no published-success phrasing | **Keep unchanged**; not the reported chip |
| **Data coverage state** | `ManagedChartCard.tsx` lines 285–302 (`managed-chart-coverage-${chart.id}` warning `Chip` + coverage statement); metric coverage classifier | Per-chart coverage/measure diagnostics (e.g. reduced coverage) | Chart data-coverage chrome, not post-upload publication; do not remove under DCP-06 |
| **Chart state chips** | `ManagedChartCard.tsx` `stateChip` lines 144–160; render lines 248, 292 | MUI `Chip` labels `Ready` / `Output limit` / `No data` / `No visible points` / `No structure year` / `Unavailable` | Chart presentation state; unrelated |
| **BatchProgress chip** | `BatchProgress.tsx` `ActivePhase` lines 352–378, `Chip` line 365 | Small MUI `Chip` with phase/stage label **only while `view.terminal` is false** inside the upload dialog | Dialog progress phase, not post-upload dashboard chip; unchanged |
| **Filter chips** | `ManagedDashboardFilters.tsx` line 705; legacy `DashboardFilters.tsx` line 318 | Selected filter values rendered as MUI `Chip` inside a Select/field | Filter selection UI; unrelated |
| **Reset success/failure outcomes** | `ManagedDashboardActions.tsx` 493–521 with `reset_accepted` / `reset_refused` / `reset_unknown` views (`managedDataActionsState.ts` 342–351) | `reset_accepted`: success `Alert` + `Dismiss`; `reset_refused`: error `Alert` + `Try again`; `reset_unknown`: warning `Alert` + `Check again`, no `Dismiss`, keeps **Reset data** disabled via `ambiguous` | Separate reset lifecycle; **keep unchanged** |

No other post-upload success UI exists on the managed dashboard: the P1 persistent `Updated at <time>` line is not implemented in this code (docs `upload-ui.md` line 659 says it is a separate surface and not part of this behavior; rendered body has no `Updated at`). The DOCS code comment in `upload-ui.md` line 659 says the success line is currently the only persisted publication indication; after 469, there will be no persisted publication-success indication (unless P1 is later scheduled), which the successor row must state.

---

## 4. Trace of new and restored outcomes, guards, and failure vs success

### 4.1 Storage and restore

- Transcript key: `mkobi:managed-data-action:v1:${encodeURIComponent(actorId)}:${encodeURIComponent(dashboardId)}` (`managedDataActionsState.ts` 207–209). `writeDataActionRecord` (261–269), `readDataActionRecord` (250–258), `clearDataActionRecord` (278–286). No version bump/second key.
- Mount state: `ManagedDashboardActions.tsx` lines 141–142 initialise `record` from `readDataActionRecord(storage, actorId, dashboardId)`. `parseRecord` (236–247) validates `{outcome, at}`; `isOutcome` (211–227) accepts `published` with optional `refreshed`; `normalizeOutcome` (230–234) converts absent `refreshed` to `false` (never claims a settled read).
- Every render computes `view = record === null ? null : dataActionView(record)` (line 440); if non-null, renders the transcript `Alert` (493–521). A restored record therefore renders identically to a newly recorded one (visible), but is **not announced** because `pendingAnnouncement.current` is null on mount.

### 4.2 New publication lifecycle (task 368 implementation)

- Snapshot subscription via `useSyncExternalStore` (lines 241–243). `committedRevision` is taken from `observed.ok && observed.completed && observed.result !== null ? observed.result.published_revision : null` (287–289); effect calls `fencePublication(committedRevision)` (290–292).
- `fencePublication` (258–284):
  - dedupes `revision === null || publishedRevision.current === revision`; sets `publishedRevision.current = revision`;
  - captures identity `{dashboardId, actorId, sessionRevision}`;
  - writes `remember({kind:'published', revision, refreshed:false})` **at the moment of publication** (so a reload during refresh does not lose a confirmed publication); `remember` writes `{outcome, at}` to the transcript key (197–201);
  - queues `pendingAnnouncement.current = revision`;
  - calls `fence.refreshAfterBatch({})` once (chart data refresh). On `refreshed === true` and `stillCurrent(dispatchedUnder)` and held record still `kind==='published' && revision===revision` and not already refreshed, amends same record to `refreshed:true` in place (no new announcement/revision); rejection is swallowed (`catch(() => undefined)`), leaving the unsettled record; `finally` flushes announcement when dialog closed and exit not pending.
- Stale-response guards: `stillCurrent` (183–189) = `live.current` (set false on unmount/identity change effect 178–181) + current `actorId`/`sessionRevision`/`dashboardId` equal dispatched + `isAuthenticatedSessionCurrent(dispatchedUnder.sessionRevision)`. `fencePublication` additionally checks held record identity/revision and `refreshed` idempotency; `recordRef` (150, 192–195) keeps late completions aligned with visible record.
- Announcement: `flushAnnouncement` (210–217) drains `pendingAnnouncement`, only announces if record still `published` and revision matches, writing `setAnnouncement(dataActionView(held).message)` into the always-mounted visually hidden `role="status"` `aria-atomic="true"` region (526–546) mounted empty first; deferred until dialog exit via `completeUploadExit`/`exitPending` (220–223, 329–334) and `ManagedBatchUploadModal` `onExitComplete` (`slotProps.transition.onExited`, modal lines 321–326, 477 in actions). New publication only; restored record and settled amendment are silent; reset outcomes are never announced.
- Dismissal `/Dismiss/`: `dismissLine` (232–237) clears storage key via `clearDataActionRecord`, `adoptRecord(null)`, clears pending announcement, returns focus to `uploadControl`; deliberately leaves `publishedRevision.current` untouched so same revision cannot be re-written/re-announced. A late fence result after dismissal fails the held-record/revision guard and writes nothing.
- Replacement: newer published revision replaces the same single Alert node in place (test lines 1512–1521), one line only.

### 4.3 Slow/failed refresh vs upload failure vs reset

- Publication refresh failure (`fence.refreshAfterBatch` returns `refreshed !== true` or rejects): leaves stored `published.refreshed:false`; view appends `UPLOAD_PUBLISHED_UNSETTLED_READ_MESSAGE`; severity still `success`; control still `Dismiss`. A legacy record without `refreshed` normalizes to `false` and shows the same guidance. **This is the guidance that would disappear if the published line is simply not rendered; §5 resolves it.**
- Upload refusal/failure: confined to `ManagedBatchUploadModal`/`BatchProgress`, not the transcript; unaffected by removing the publication success line.
- Reset outcomes: `reset_accepted` (`readOnlyRetry` true/false) success line with `Dismiss`; `reset_refused` error with `Try again` (reopens reset confirmation, never auto-resends); `reset_unknown` warning with `Check again` (`reconcileCurrentData` read-only) and no `Dismiss`, `ambiguous` keeps Reset disabled. Stale reset results are guarded by `stillCurrent` (lines 363, 392, 398, 431). All remain unchanged by DCP-06.

Tests pinning all of the above: `managedDashboardActions.test.tsx` lines 395–427 (fence once / failed refresh records publication), 573–612 (restored actor/dashboard + dismiss), 1484–1793 (publication lifecycle: replacement, unsettled appendix + legacy normalisation, announcement, restore silence, dismiss/focus/late fence, reset failure states, no timer/no progress vocabulary); `ManagedDashboardView.test.tsx:1351` uses a `reset_refused` record only for transcript placement.

---

## 5. Smallest rendering change and affected contract

### 5.1 Confirmed change for 469

Remove the visible publication-success line **and its replacement badge**: `ManagedDashboardActions` must render **no** transcript `Alert` and no other badge after a successful publication, including on remount/navigation/reload and including a legacy stored `published` record. The minimal complete change is:

1. **Stop rendering and persisting the publication success outcome.**
   - `managedDataActionsState.ts`: remove the visible `published` view branch / `UPLOAD_PUBLISHED_MESSAGE` success text from the rendered vocabulary. Treat any stored `published` record (settled, unsettled, or legacy missing `refreshed`) as **not renderable**; ideally drop/ignore it in `parseRecord`/`isOutcome` (or clear it on read) so an old key cannot resurrect a line. Because `published` records become non-renderable, remove or narrow `DataActionOutcome`'s `published` variant, `StoredOutcome`/`normalizeOutcome` legacy handling, and `DataActionView` success branch. No replacement success badge, icon, toast, or `Updated at` line is introduced.
   - `ManagedDashboardActions.tsx`: `fencePublication` keeps its **`publishedRevision` dedupe** and still calls `fence.refreshAfterBatch({})` exactly once per new committed revision so chart data still refreshes. Remove `remember({kind:'published', …})` at write time and the settled in-place amendment; remove the publication announcement queue (`pendingAnnouncement`, `flushAnnouncement`, `completeUploadExit`, `exitPending`, `announcement`, and the now-unused `role="status"` region on the action surface; and stop passing `onExitComplete` to `ManagedBatchUploadModal`). `ManagedBatchUploadModal.onExitComplete` was introduced only for that announcement; leaving the optional prop unused is harmless, or include its removal in a scope amendment (see §6.2). `dismissLine` focus-return remains for reset success lines.

2. **Keep failed upload feedback unchanged.**
   - `ManagedBatchUploadModal` `managed-batch-start-failure` / capability-recovery Alerts and `BatchProgress` failure/terminal states remain the actionable upload-failure surfaces. No transcript success line is involved.

3. **Preserve failed-refresh guidance as a distinct failure outcome (concrete recommended behavior for 469).**
   - Currently `UPLOAD_PUBLISHED_UNSETTLED_READ_MESSAGE` and its refresh guidance ride on the `published` record. Removing that line without re-homing this would violate `OBJ-024/C1` and parent constraint “Keep failure and refresh recovery reachable”.
   - **Recommended:** add a dedicated, non-success outcome kind (e.g. `refresh_failed` / `publication_fetch_failed`) written only when the post-publication `fence.refreshAfterBatch` does **not** settle (`resolved refreshed !== true` or rejected). Do not write a record at publication time; therefore no transient failure is shown while the refresh is still in flight, and a successful publication leaves **zero** transcript record.
   - `dataActionView` for that outcome returns a warning/error `Alert` with the existing exact sentence **`The dashboard could not be re-read yet; refresh the page to load it.`** (rename or reuse `UPLOAD_PUBLISHED_UNSETTLED_READ_MESSAGE`; do not invent new copy). Render it in the same transcript `Alert` slot (same `data-testid`, `role="region"`, `Last data action`, or an equivalent dedicated failure message testid) with `Dismiss` so the user can clear the warning after reloading; it must never look like a success (no green success severity, no “published new data” wording, no publication revision success claim). It persists under the same transcript key so reload keeps the guidance, never auto-hides, is never announced (consistent with failure records), does not gate Reset, and is cleared by dismissal or a later reset outcome. If product wants an explicit retry control, that is an additive control beyond the existing flow; the existing recovery flow is the page refresh stated in the message.
   - **Legacy stored `published` records** (including old `refreshed:false` or missing `refreshed`) show **no chip** after upgrade, satisfying 469 AC1. The old stored unsettled guidance is retired with the old published record; new refresh failures use the new outcome. This should be stated explicitly in the successor row and verified for new and stored outcomes.
   - **Stale guards for the new failure write:** guard with `stillCurrent(dispatchedUnder)` and with a “no newer action/revision superseded this publication” guard equivalent to today's `held.revision === revision` check (e.g. compare a sequence epoch captured at publication, incremented by `remember`/`dismissLine`, and keep `publishedRevision.current === revision`). A late refresh failure from revision N must not overwrite a later publication or a reset outcome, and success/remount must not write anything.

4. **Reset outcomes stay.**
   - `reset_accepted`, `reset_refused`, `reset_unknown`, their controls, persistence and `reset_unknown` Reset gate are untouched. Only `published` success line/`published`-specific lifecycle and refreshed guidance migration change.

### 5.2 Affected files/symbols and contract

- Production:
  - `frontend/src/features/dashboards/ui/managed/ManagedDashboardActions.tsx` — `fencePublication`, `dismissLine`, `remember` usage, transcript render condition (493–521), announcement refs/handlers/region (145–162, 210–223, 263, 280, 329–334, 477, 526–546), `onExitComplete` prop pass.
  - `frontend/src/features/dashboards/ui/managed/managedDataActionsState.ts` — `DataActionOutcome`, `StoredOutcome`, `isOutcome`, `normalizeOutcome`, `parseRecord`, `DataActionView`, `dataActionView`, `UPLOAD_PUBLISHED_MESSAGE` (remove), `UPLOAD_PUBLISHED_UNSETTLED_READ_MESSAGE` (re-home/rename), new refresh-failure outcome + view; `clearDataActionRecord`/key shape unchanged.
  - `frontend/src/features/upload/ui/ManagedBatchUploadModal.tsx` — only if removing the now-unused optional `onExitComplete` exit-complete signal; otherwise no source change is forced.
- Tests: `frontend/src/features/dashboards/__tests__/managedDashboardActions.test.tsx` — the 7 lifecycle cases at 1484–1793, publication arms at 395–427 and 573–612 must be amended to assert **absence** of the success line for new and legacy stored records, refresh still called once, failed refresh warning/dismiss/retry behavior, stale guards, preserved reset outcomes, no announcement of publication. `ManagedDashboardView.test.tsx:1351` uses a `reset_refused` record and should continue passing unchanged.
- Contract/documentation:
  - `docs/07-frontend/upload-ui.md` lines 432–435 (deliberate behaviours bullet) and 593–664 (`Managed publication outcome notification` subsection) must be revised: no persisted publication success line; chart refresh still occurs; failed-refresh warning contract and legacy record behavior; reset records unchanged; P1 still separate/unscheduled. Also the section cross-reference/link from deliberate behaviours must point to the revised section name.
  - `docs/00-overview/decision-register.md`: append the scoped successor row (§6.1); never rewrite/delete the `THF-06` row (line 166).
  - Task 469 `files` currently lists only `ManagedDashboardActions` and `UPLOAD_PUBLISHED_MESSAGE` (`469-...yaml` lines 21–29) and omits `managedDashboardActions.test.tsx` and the named seams; scope amendment required before dispatch (§6.2).

---

## 6. THF-06 supersession, documentation ownership, and 469 dispatch readiness

### 6.1 Recommended successor row (append-only)

Append a new row to the `Presentation and frontend` table in `docs/00-overview/decision-register.md`; **do not edit or delete the `THF-06` row (line 166)**. Recommended id `THF-14` (no existing `THF-14` in the register/plan 93; `THF-07..13` are different Theiss findings). Exact recommended wording/scope:

| ID | Decision | Rejected alternative | Consequence | Status | Evidence |
|---|---|---|---|---|---|
| `THF-14` | The managed dashboard renders no publication-success line or replacement badge after a successful upload. A newly published revision is handed once to the existing post-batch fence to refresh chart data; no `published` success outcome is written to the action transcript or shown after remount, navigation or reload, and a legacy stored `published` record renders nothing. Failed upload feedback keeps its existing dialog/progress surfaces (`managed-batch-start-failure`, `BatchProgress`). A post-publication fence re-read that does not settle is recorded as a distinct failure outcome (not a publication success) and renders only the warning guidance `The dashboard could not be re-read yet; refresh the page to load it.`, persisted under the existing transcript key, dismissible, never auto-hidden and never announced; dismissal is offered for `reset_accepted` and this refresh-failure guidance, while `reset_refused` (`Try again`) and `reset_unknown` (`Check again`, no Dismiss, Reset remains disabled) keep their current lifetime and controls. `THF-06`'s no-timer, failure-record-preservation and sign-out-retains rules continue for the remaining records. | Keeping the persistent success line with timed or state-based removal — rejected by the 2026-12-15 owner instruction that the dashboard show the published data without that chip or a replacement badge; hiding the whole transcript including failure records — it would remove actionable upload/refresh guidance required by `OBJ-024/C1`. | The published success line, its `Dismiss`/focus lifecycle, its `role="status"` announcement and the `onExitComplete` announcement signal are retired; `published` records render nothing; a new failure outcome carries refresh guidance; reset outcomes and failure recovery are unchanged; `OBJ-024/C1` is verified for new and legacy stored outcomes. | active; supersedes the visible success-line and published-outcome lifecycle obligations of `THF-06` | maintainer instruction, 2026-12-15 (December 15 owner instruction recorded in `.ai/problems/05_dashboard_chart_presentation_problems.md` §6 `DCP-06` and task `469`); `OBJ-024/C1` |

**Authority instrument citation:** the December 15, 2026 owner/maintainer instruction recorded as `.ai/problems/05_dashboard_chart_presentation_problems.md` §6 `DCP-06` (and restated in plan 106 line 8/31 and task 469 description), together with `OBJ-024/C1`. The row's own decision text stands alone per the decision-record rule; do not cite a future-deleted research report as the only argument. Status wording follows the register precedent `active; narrows DP-11-B` / `TRR-R7`.

**Scope of supersession:** only the visible publication-success line, its published outcome presentation, its Dismiss/focus/announcement lifecycle and its unsettled-appendix-on-published. It does **not** supersede `THF-06`'s no-timer rule, failure-record preservation, `reset_unknown` non-dismissibility/Reset gate, `reset_accepted`/`reset_refused` behavior, or sign-out retention for remaining records. It also does not revive timed/state-based auto-dismiss.

### 6.2 Authority/docs ownership split vs task-record obligation

- **Must be recorded by task 469 itself (against its `documentation_impact`):** the append-only `docs/00-overview/decision-register.md` successor row. It encodes the owner decision and resolves `THF-06`; it cannot be delegated as prose cleanup or invented by docs-specialist. 469's closure must cite the row and its evidence/authority instrument. Also 469 owns the factual behavior contract changes in `docs/07-frontend/upload-ui.md` (must be true after implementation).
- **Can be handled by docs-specialist under 469's direction:** editing/linking/proofreading the `docs/07-frontend/upload-ui.md` prose after 469 fixes the exact behavior and successor wording; checking any cross-references or page wording (none found in `pages.md` for this line). Docs-specialist must not decide scope, alter the authority/date, or rewrite `THF-06`. The task record must still show the document path obligation and the completion evidence.

### 6.3 Required scope reconciliation before 469 dispatch (`go-with-changes` amendment)

Task 469 is currently `blocked` on 468 and its `files` lists only `ManagedDashboardActions` + `UPLOAD_PUBLISHED_MESSAGE`. Before dispatch, the batch owner/implementor must be given an attributed amendment (do not rewrite the existing criteria text; append an `amendments` entry or update task `files`/`documentation_impact` per process) covering:

1. The additional production seams/targets: `managedDataActionsState.ts` (`DataActionOutcome`/`StoredOutcome`/`isOutcome`/`normalizeOutcome`/`parseRecord`/`DataActionView`/`dataActionView`, `UPLOAD_PUBLISHED_UNSETTLED_READ_MESSAGE`), `ManagedDashboardActions.tsx` (`fencePublication`, `dismissLine`, transcript render, announcement plumbing and `role="status"`), and (only if removing the now-unused signal) `ManagedBatchUploadModal.tsx` `onExitComplete`;
2. The test file `frontend/src/features/dashboards/__tests__/managedDashboardActions.test.tsx` (the existing lifecycle cases at 1484–1793, 395–427, 573–612 must be amended for absence/new failure outcome);
3. The concrete failed-refresh handling decision above (new failure outcome + exact guidance wording + Dismiss/no-announcement/persistence/legacy published suppression), so the implementation does not either silently drop refresh guidance or leave a replacement success chip;
4. The exact `THF-14` successor row wording/scope and append-only rule; and confirm the `docs/00-overview/decision-register.md` obligation in parent 467 documentation impact (currently parent only names `upload-ui.md`; audit advisory gap);
5. Note `469` acceptance evidence should include `.\Makefile.ps1 fe-test-fast managedDashboardActions.test.tsx`, `npm --prefix frontend run build`, and rendered absence/refresh evidence from a disposable dashboard at the tested revision; 470 owns the independent durable validation report under `.ai/tasks/validation/` mapped to `OBJ-024/C1`.

---

## 7. Verdict and closure values

**`research_verdict`: `go-with-changes`**

Reason: target is confirmed with high confidence on source and rendered DOM, and `DCP-06` maps directly to existing task 469; changes are required to 469's scope/seams and refresh-failure contract before implementation, and literal screenshot matching could not be done because the attachments are absent.

**`residual_items` (exact entry for the Implementor to record at closure):**

```yaml
research_verdict: go-with-changes
residual_items:
  - id: "DCP-06"
    disposition: "new task"
    owner: "frontend-implementor"
    detail: "Target task 469 (batch 467, OBJ-024): remove the confirmed ManagedDashboardActions published-success transcript Alert (managed-data-action-transcript; UPLOAD_PUBLISHED_MESSAGE) and its lifecycle, apply the §6.3 scope/seam amendment before dispatch, preserve failed-refresh guidance as a distinct non-success outcome with exact text 'The dashboard could not be re-read yet; refresh the page to load it.', keep failed upload and reset recovery unchanged, and append the scoped THF-14 successor row to docs/00-overview/decision-register.md plus update docs/07-frontend/upload-ui.md. Screenshot assets remain unavailable; rendered evidence was taken on the source-identical served frontend revision 4c85cb7d (worktree HEAD 1c3e7b74 differs only in task/docs/pin files) and literal screenshot matching was not performed."
```

Disposition is within the closed vocabulary (`new task`, target task id named in detail = `469`). `DCP-06` is the only material finding carried by this research; no separate disposition for chart findings `DCP-01..05` (other batches).

**Baseline test result:** `.\\Makefile.ps1 fe-test-fast managedDashboardActions.test.tsx` at worktree HEAD `1c3e7b74` → **1 test file passed, 43 tests passed (43)**, vitest `4.1.7`, `14.72s`; tracked tree clean after run.

---

*Signed: **Researcher** — 2026-12-15. Evidence artifacts and digests under `.ai/tmp/468/`; no tracked files or main checkout were modified.*
