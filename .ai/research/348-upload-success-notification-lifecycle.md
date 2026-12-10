# Task 348 — Upload success feedback: current lifecycle, alternatives and a proposed rule

**Task:** `348-research-upload-success-notification-lifecycle.yaml` (research gate; plan 93 finding `THF-06`, milestone `TRR-02`)
**Executor:** Researcher (DeepSeek V4.1 Flash) · **Verification owner:** Codex · **Maintainer owns the product ruling**
**HEAD:** `6116c7574aeaaaf4352ffc7acdca4ec912cffb74` (`worktree/mkobi-quick-star-65844d62`), tree clean at time of writing
**Worktree:** `C:\py_dev\mkobi\.worktrees\quick-star` (`frontend/node_modules` present)
**Read-only:** no source, test, task, plan, config or document other than this note was modified. No implementation was attempted.

> **Decision status: APPROVED — maintainer ruling 2026-12-10.** The rule in §7 is the accepted contract: explicit dismissal only, never a timer; offered for success outcomes only (`published`, `reset_accepted`); one labelled `Dismiss` clears the stored transcript record and returns focus to `Upload data`; the outcome is announced once, deferred until the upload dialog is closed, and a record restored from session storage is visible but not re-announced; sign-out does not clear the transcript. Rejected: timed auto-dismiss and pure state-based dismissal. The notification itself is not implemented here; a future `THF-06` implementation task must implement this rule.

---

## 0. Summary

After a managed upload is published, the dashboard header renders an inline success `Alert` — `"The upload published new data. Publication revision N."` — driven by a session-storage transcript. Nothing in the repository ever removes that transcript, no timer exists, and the record's `at` timestamp is written but never read. The message therefore survives dialog close, route change, remount and reload, and it is only replaced when a *later* data action writes a new record.

Two facts make this more than a cosmetic nuisance:

1. **The message is currently the only persisted "publication happened" evidence for the managed V2 path.** There is no shipped "Updated at <time>" status line even though decision-register ruling `P1` requires one. Today the transcript doubles as that persistent indicator.
2. **The success line is never announced to assistive technology.** The record can only be written while the upload dialog is observing (observation is paused while the dialog is hidden), and MUI marks the application root `aria-hidden` while that modal is open; the `role="status"` element is inserted with its text inside that hidden subtree, so the live region has no audible moment of change. It becomes perceivable only visually, after the dialog closes.

Accepted rule (§7, maintainer ruling 2026-12-10): keep the line persistent, add an explicit **Dismiss** control for success outcomes only, never auto-dismiss, and announce the outcome once — when the upload dialog is no longer open — from a region that already exists. Unresolved (`reset_unknown`) records must stay non-dismissible because that record is what keeps the destructive Reset control disabled.

---

## 1. Evidence base

| Evidence | Command / source | Result | Confidence |
|---|---|---|---|
| Required gate | `.\Makefile.ps1 fe-test-fast managedDashboardActions.test.tsx` | **1 file, 35 tests passed**, 13.60 s (vitest 4.1.7, node v24.15.0); deps were already installed, no `fe-install` needed | HIGH (measured) |
| Success copy and view mapping | `managedDataActionsState.ts` → `UPLOAD_PUBLISHED_MESSAGE`, `dataActionView` | one `success` line, `action: null` | HIGH (source) |
| Transcript storage key | `managedDataActionsState.ts` → `transcriptKey` | `mkobi:managed-data-action:v1:<actor>:<dashboard>` | HIGH (source) |
| Removal path | grep `managed-data-action`, `removeItem` across `frontend/src` | **no production code removes this key**; only `setItem`/`getItem` | HIGH (source) |
| Timestamp use | grep `record.at`, `at: number` | `at` is written and parsed, **never read** — no expiry logic anywhere | HIGH (source) |
| Publication write point | `ManagedDashboardActions.tsx` → `fencePublication` | writes the record **before** the fence refresh settles, discards the fence result (`.catch(() => undefined)`) | HIGH (source) |
| Observation visibility | `useManagedBatchController` (`observation.visible`, `setVisible`), `ManagedBatchUploadModal` effect | the poll loop runs **only while the upload dialog is open**; hiding pauses it | HIGH (source) |
| Modal hides the app root | `node_modules/@mui/material/Modal/useModal.js` (`ariaHidden`), test-file comment in `managedDashboardActions.test.tsx` | siblings of the open modal get `aria-hidden` | HIGH (source) |
| Persistence across remount | `managedDashboardActions.test.tsx`, "keeps the outcome per actor and dashboard across a reload" | a second mount re-reads and re-renders the same line | HIGH (passing test) |
| No persistent status line | grep `updated|Updated`, `managedDashboardViewState.ts` messages | only "data may be out of date — last updated" (retained-query marker), unrelated surface | HIGH (source) |
| Repo ruling | `docs/00-overview/decision-register.md` rows `P1`, `DP-13-D` | `P1` requires "a confirmation toast **and a persistent status line** progressing from 'Processing…' to 'Updated at <time>'"; `DP-13-D` requires one persistent inline surface for the main view | HIGH (document) |
| Sibling behaviour | `BatchProgress.tsx` | the dialog's progress region shows `Publication revision N` while the dialog holds the batch | HIGH (source) |

External guidance was read on 2026-12-10 from the URLs cited in §6; quotes below are verbatim from those pages.

---

## 2. Current-state trace, end to end

### 2.1 Where the message comes from

`managedDataActionsState.ts`

- `transcriptKey(actorId, dashboardId)` → `mkobi:managed-data-action:v1:<encoded actor>:<encoded dashboard>`.
- `readDataActionRecord(storage, actorId, dashboardId)` parses and validates the stored `{ outcome, at }`; a malformed record is treated as absent.
- `writeDataActionRecord(...)` persists; failures are swallowed.
- `DataActionOutcome` has four kinds: `published` (`revision: number | null`), `reset_accepted`, `reset_refused`, `reset_unknown`.
- `dataActionView(record)` maps the outcome to `{ severity, message, action }`. For `published` it returns severity `success`, the message `The upload published new data.` (plus ` Publication revision N.` when the revision is known) and **`action: null`** — so a success line has no control at all today.
- There is **no** `clearDataActionRecord`/`removeDataActionRecord` export. Deletion is not part of the module's vocabulary.

`ManagedDashboardActions.tsx`

- Mount reads the record once: `useState(() => readDataActionRecord(storage, actorId, dashboardId))`.
- `remember(outcome)` builds `{ outcome, at: Date.now() }`, sets component state and writes storage.
- `fencePublication(committedRevision)` is the publication path:
  - it dedupes on `publishedRevision.current` so one revision fences once per mount;
  - it calls `remember({ kind: 'published', revision })` **before** `fence.refreshAfterBatch({})`;
  - the fence result — including `refreshed: false` on a failed re-read — is discarded (`void ... .catch(() => undefined)`).
- The render block: `view !== null && <Alert component="section" role="status" aria-label="Last data action" data-testid="managed-data-action-transcript" severity={view.severity} action={...}>`.
- The `action` slot is `retry` (reopens the reset confirmation) or `reconcile` (read-only re-read); success has no action.
- The whole surface is rendered only for `edit`/`admin` (`canMutateDashboardData`); a viewer never sees the transcript.

### 2.2 The upload entry → exit path that triggers publication

1. `Upload data` sets `uploadOpen`, and `ManagedBatchUploadModal` mounts `controller.setVisible(true)` (its effect), which lets the bounded read loop run.
2. Start → `create` → member PUTs → `finalize`; the lane observes until the producer reports a terminal, completed batch with `result.published_revision`.
3. `ManagedDashboardActions` derives `committedRevision` from the snapshot and calls `fencePublication`, which writes the transcript and refreshes the dashboard through the 022 fence (`refreshAfterBatch` → `runFenceTransition` → forced detail read + scoped re-reads).
4. Hiding the dialog calls `controller.setVisible(false)`; **observation pauses**, so no new publication can be detected while the dialog is closed.
5. The message is visible in the header's secondary action row (`ManagedDashboardView` renders `dataActions` beside the host actions), i.e. underneath the modal while it is open.

Actual chronology consequence: **the success record is always written while the upload dialog is open**. That is not incidental — it is forced by the visibility gate.

### 2.3 What clears it today

Nothing except overwriting. There is no `removeItem` for the transcript key anywhere in `frontend/src`; `clearAuthenticatedSessionStorage()` only removes `mkobi-auth-session:*` keys, so signing out does not clear it. The only events that end the message are:

| Event | Effect |
|---|---|
| A later data action (publication, accepted reset, refused reset, unknown reset) | record replaced |
| Tab/window closed | `sessionStorage` discarded by the browser |
| Different actor signs in | different key prefix by actor, so the record is not read |
| Manual storage clearing / dev tools | record gone |

### 2.4 Observed lifecycle matrix

| Situation | Today | Evidence |
|---|---|---|
| First publication observed | line appears immediately, behind the open dialog | `fencePublication` + `visible` gate |
| User closes the dialog | line is now visible; **no announcement** was produced | `aria-hidden` during modal, text inserted while hidden |
| Reload (F5) | line reappears on mount, permanently | mount `readDataActionRecord`, passing "across a reload" test |
| Route away and back | lane is disposed on unmount and recreated; record re-read → line reappears | `useManagedBatchLane` effect lifecycle |
| Actor change without reload | line disappears (other key) | test "another actor … never sees a foreign transcript" |
| New upload starts | old `published` line stays until the new publication completes | no write on start |
| Fence refresh fails | identical success text; the failed re-read is silently dropped | `void fence.refreshAfterBatch(...).catch(...)` |
| Reset accepted / refused / unknown | same persistence, forever; `reset_unknown` keeps Reset disabled | `ambiguous` derived from the record |

---

## 3. Duplication and honesty analysis

- **Duplicate of dialog state:** while the dialog holds the batch, `BatchProgress` already shows `Publication revision N` plus counts. The header line is a second copy of the same fact; after the dialog closes it becomes the *only* copy.
- **Duplicate of server state:** the dashboard detail (`dashboard.config.package_data_state.published_revision`) is re-read by the fence and reaches the view model, but it is **not rendered**. The success line asserts a fact the UI otherwise hides.
- **Missing persistent indicator:** `P1` requires a persistent status line ("Processing…" → "Updated at <time>"). No such line exists on the managed path; grep finds no managed "updated" copy. The transcript is an accidental, poorly-worded stand-in that never updates and never clears.
- **Honesty gap:** a publication whose `refreshAfterBatch` failed is presented exactly like one whose refresh succeeded. The reader may be looking at pre-publication charts under a "published new data" banner. The reset path already models this distinction (`reset_accepted` + `readOnlyRetry` → `RESET_ACCEPTED_READ_ONLY_MESSAGE`), so the pattern exists in-repo.
- **Not invented progress:** nothing here fakes progress; the defect is only lifetime and the missing honest variant for a failed re-read.

---

## 4. Accessibility findings

1. **`role="status"` is correct in kind, wrong in placement.** `W3C ARIA22` requires the container to carry `role="status"` **before** the message occurs (test procedure step 1) and recommends explicit `aria-atomic="true"`. Today the `Alert` and its text are inserted in the same commit. Even without the modal, insertion-with-content live regions are unreliable across screen readers.
2. **The publication announcement cannot currently be heard at all.** The record is written only while the modal is open; MUI sets `aria-hidden` on the app root for an open modal (`useModal.js` → `ariaHidden(modalRef.current, true)`), and the header action surface lives inside that hidden root. Content inserted into a live region inside an `aria-hidden` subtree is not announced. When the dialog closes the text is already present, so no change event follows. *Confidence: HIGH on the DOM mechanism, MEDIUM on exact AT delivery; the validator should confirm with a screen reader before accepting any implementation claim.*
3. **No timing criterion applies today.** There is no time limit, so WCAG 2.2.1 is not engaged by the current behaviour; the failure is persistence, not timing.
4. **`role="status"` vs `role="alert"`.** The acceptable severity mapping is: success/informational → `status` (polite); failure that must be noticed without stealing focus → `alert` only if a change of context does not occur. `WCAG 2.2` lists "using `role="alert"` or `aria-live="assertive"` on content which is not important and time-sensitive" as a *failure* of 4.1.3. The current transcript uses `status` for all four outcomes — defensible, since none of them interrupts a task.
5. **The removal-of-status-text note in 4.1.3 applies to a future timer.** "In situations where status text is entirely removed, its absence may itself convey information … non-sighted users would be unaware of this change." A timed dismissal would therefore need a compensating announcement, which is exactly the complexity §6 rejects.

---

## 5. Official sources used

| Topic | Source | Used for |
|---|---|---|
| Timing Adjustable (A) | https://www.w3.org/WAI/WCAG22/Understanding/timing-adjustable.html | "a temporary message (such as a 'toast' message) … disappears after 5 seconds" is only exempt **when the same information is available elsewhere** |
| Status Messages (AA) | https://www.w3.org/WAI/WCAG22/Understanding/status-messages.html | status messages must be programmatically determinable without focus; removal caveat; "wide risk of making an application too 'chatty'" |
| `role=status` technique | https://www.w3.org/WAI/WCAG22/Techniques/aria/ARIA22 | container must exist before the message; `aria-atomic="true"` |
| APG Alert Pattern | https://www.w3.org/WAI/ARIA/apg/patterns/alert/ | "It is also important to avoid designing alerts that disappear automatically." |
| MDN `status` role | https://developer.mozilla.org/en-US/docs/Web/Accessibility/ARIA/Reference/Roles/status_role | implicit `aria-live="polite"`, `aria-atomic="true"`; never move focus to it |
| Carbon Design System — Notification | https://carbondesignsystem.com/components/notification/usage/ | "Inline notifications do not dismiss automatically. They persist … until the user dismisses them or takes action that resolves the notification."; toasts "persist by default" but may time out after five seconds and then need an alternative route to the same information |
| GOV.UK Design System — Notification banner | https://design-system.service.gov.uk/components/notification-banner/ | successful-outcome banner is `role="alert"`, removed "when the user moves to a new page"; dismissal research is explicitly still open |
| Nielsen Norman Group — indicators, validations, notifications | https://www.nngroup.com/articles/indicators-validations-notifications/ | a user lost five minutes because a message "quickly faded away after 5 seconds" |
| Repo rulings | `docs/00-overview/decision-register.md` (`P1`, `DP-13-D`, `P13`) | persistent inline indicator for the main view; one notification owner per context |

---

## 6. Alternatives and trade-offs

### A. Timed auto-dismiss

*What:* hide the success line after a fixed delay (a toast-like 5 s, or a longer 10–30 s).

| Aspect | Assessment |
|---|---|
| Best for | transient acknowledgement when the information exists elsewhere |
| Fails here because | the whole point of the message is the case where the reader was away during a 15–40 minute upload; a timer destroys exactly that information |
| WCAG 2.2.1 | a self-hiding message is a content-set time limit; the only available exception is "the user can discover the same information another way". Today there is no other route (no persistent status line, no rendered revision), so a timer would **fail** the criterion unless §7's indicator exists first |
| WCAG 4.1.3 | removal of status text is itself a status change that non-sighted users cannot perceive; a timer needs a compensating announcement |
| Guidance | APG: "avoid designing alerts that disappear automatically". GOV.UK removes success banners on navigation, not on a clock. Carbon allows toast timeouts only with a second way back to the message |
| Cost / risk | needs a timer, needs pause-on-hover/focus/interaction handling, needs an alternative indicator, and still leaves a 20-minute-away user with nothing |
| Verdict | **rejected.** It introduces a timing problem where none exists, and it would be accessible only after a second feature (the persistent indicator) is built. |

Exact duration question (5 s vs 10 s) is therefore moot; recording a number would invite a false sense of an accessible result. If the maintainer nevertheless wants a timer, the minimum honest package is: timer **plus** a persistent status line **plus** an announcement on removal — three features for one message.

### B. Explicit user dismissal only

*What:* keep the line until the reader dismisses it with a control; no timer.

| Aspect | Assessment |
|---|---|
| Best for | durable, low-urgency confirmations the reader may return to |
| Matches | Carbon inline notification ("persist … until the user dismisses them"), GOV.UK success banner (removed on navigation), `DP-13-D` (persistent inline surface) |
| WCAG | no time limit, so 2.2.1 is not engaged at all; the message stays in the reading order |
| Keyboard | one extra tab stop in the header row; focus must be handled on dismissal (the control disappears) |
| Risk | a dismissible success can be dismissed by someone else reading over a shoulder — irrelevant — and dismissal must not delete anything that gates a control (see `reset_unknown`) |
| Verdict | **accepted as the core of the recommendation.** |

### C. State-based dismissal tied to the authoritative publication state

*What:* remove the line when the dashboard's authoritative generation (`published_revision`) reaches the recorded revision **and** the scoped charts have been re-read — i.e. "the charts themselves are the evidence".

| Aspect | Assessment |
|---|---|
| Best for | "the UI already proves it" situations |
| Honest? | yes — it never claims more than the server says |
| Fails here because | the fence refresh completes within seconds, usually while the dialog is still open; the line would vanish **before the reader could see it**, recreating the missed-message problem inside the same feature. It is a timer in disguise with an unpredictable duration |
| Extra requirement | the reader needs a different, persistent way to answer "did my upload land?" — the missing `P1` status line |
| Cost | needs the accepted generation threaded into the actions surface (today only `dataStatus` is passed) |
| Verdict | **rejected as the primary rule**, but its honest ingredient is kept: the recorded revision must match server truth, and the failed-re-read variant must be worded separately. |

### D. Persistent status line + transient acknowledgement (the `P1` shape)

*What:* a permanent "Updated at <time> · revision N" line owned by the dashboard, plus a short-lived acknowledgement.

| Aspect | Assessment |
|---|---|
| Best for | the final, fully accessible target described by `P1` |
| Why not now | it is a new permanent surface with its own data source (a publication timestamp the UI does not currently receive) and its own review; it exceeds this finding's scope ("no retention rewrite or upload-status modal redesign") |
| Relationship to the rule | optional later step; the recommended rule does not depend on it, and adding it later only lets the acknowledgement become briefer |

### E. Combination chosen by this note

Explicit dismissal (B) + honest state wording + one announcement (from §4) + no timer. Simplest rule that is truthful about server state and accessible.

---

## 7. Recommended rule (exact, implementable)

> **Accepted contract — maintainer ruling 2026-12-10.**
>
> **R1 — Appearance trigger.** The success line is rendered whenever a `published` outcome record exists for the current `(actor, dashboard)` — including one restored from the session transcript at mount — and, while mounted, it appears immediately at the moment this surface records a new `published` outcome (a committed publication whose `published_revision` differs from the last revision this mount has already fenced). It is rendered even while the upload dialog is open (it is simply behind the modal); the announcement is what waits (R4). Text: `The upload published new data.` plus ` Publication revision N.` when the revision is known. If the fence re-read did not settle (`refreshed !== true`), append: `The dashboard could not be re-read yet; refresh the page to load it.` and record that fact with the outcome (mirroring `reset_accepted`'s `readOnlyRetry`).
>
> **R2 — Lifetime.** No timer and no automatic removal of any kind. The line persists until R3 dismisses it, a later data action replaces it, the tab is closed, or the actor changes; signing out does not clear the stored transcript. This removes the WCAG 2.2.1 timing question instead of managing it.
>
> **R3 — Dismissal affordance.** A success line carries exactly one control in the Alert action slot: a `Dismiss` button (text label, keyboard reachable, no icon-only affordance without an accessible name). Activating it (a) removes the stored transcript record for this `(actor, dashboard)` — a new `clearDataActionRecord`-style function in `managedDataActionsState.ts`, symmetric with `writeDataActionRecord` — and (b) clears the component's record state in the same handler, and (c) returns focus to the `Upload data` button so no focus is lost. Dismissal survives reload and remount, because the record no longer exists.
>
> **R4 — Assistive announcement.** Each newly recorded `published` outcome is announced **exactly once**, politely, through a `role="status"` region with explicit `aria-atomic="true"` that is **mounted empty before the message** (ARIA22 procedure step 1) and is **not inside an `aria-hidden` subtree at the time of the change**. Because the surface always observes a publication behind its own open modal, the announcement is queued and emitted when that upload dialog is no longer open (immediately if it is already closed). A record restored from session storage at mount is rendered visibly but **not** announced. Never move focus to the message.
>
> **R5 — Repeats and revisions.** One line only. A newer published revision replaces the previous text in place and is announced once. Dismissal always applies to the revision currently shown; a later revision shows again. Re-observing the same revision within a mount never rewrites the record (the existing `publishedRevision` dedupe already provides this).
>
> **R6 — Remount, reload and route change.** The persisted record is rendered again on mount, without an announcement, and remains dismissible. A dismissed record does not return after reload, route change or a new mount, because nothing resumes observation of an acknowledged batch: `managedBatchPersistence.ts` stores only a *write intent* (an unconfirmed create/PUT/finalize or a held load), and a batch whose write was acknowledged leaves no record behind. One legitimate exception: a restored unconfirmed intent that is later reconciled and then publishes produces a genuinely new fact, so writing (and announcing) it again is correct.
>
> **R7 — Failure and recovery states are separate and unchanged in lifetime.** `reset_refused` (error, `Try again`), `reset_unknown` (warning, `Check again`) and `reset_accepted` keep their current persistence. **Dismissal is offered for success outcomes only (`published`, `reset_accepted`).** `reset_unknown` must stay non-dismissible: that record is what keeps the Reset control disabled (`ambiguous` in `ManagedDashboardActions`), so deleting it would re-enable a destructive action after an unconfirmed write. No failure state is ever hidden, auto-dismissed, or replaced by a success claim.
>
> **R8 — No invented progress.** No countdown, percentage, spinner or "almost done" text is added to the line. The wording states only what the server returned.

Acceptance checks that follow directly from R1–R8 (for the later implementation task):

1. Publication observed with the dialog open → line present; closing the dialog produces one polite announcement; a reload produces none.
2. `Dismiss` removes the line and the stored record; reload and route return keep it absent.
3. Second publication (rev N+1) re-shows the line and announces once; rev N's dismissal does not suppress it.
4. Failed fence re-read → the read-only sentence is appended; the line is still dismissible.
5. `reset_refused` / `reset_unknown` have no `Dismiss` control; removing them by other means is impossible from the UI.
6. Viewer permission renders no line and no announcement.

---

## 8. Implementation seams (advisory only — no change made here)

| Seam | File / symbol | Delta implied by the rule |
|---|---|---|
| Outcome record | `managedDataActionsState.ts` — `DataActionRecord`, `DataActionOutcome`, `readDataActionRecord`, `writeDataActionRecord` | add `published` carrier for the fence result (`refreshed: boolean`), and a `clearDataActionRecord` symmetric to the writer |
| View mapping | `managedDataActionsState.ts` — `DataActionView`, `dataActionView` | extend `action` with `'dismiss'` and keep `action: null` only where no follow-up exists |
| Surface | `ManagedDashboardActions.tsx` — `remember`, `fencePublication`, transcript `Alert` block | await/observe the fence result, render the dismiss control, queue the announcement until `uploadOpen === false`, own the always-mounted live region |
| Live region | `ManagedDashboardActions.tsx` render tree | one empty `role="status" aria-atomic="true"` region mounted with the surface; the visible transcript rendered outside it |
| Host wiring | `ManagedDashboardView.tsx` (`dataActions`, `seamContext`) | optional: expose the accepted generation if a later `P1` indicator needs it; not required by this rule |
| Tests | `frontend/src/features/dashboards/__tests__/managedDashboardActions.test.tsx` | the existing 35 cases stay valid; new cases for R1–R7. Current assertions that only check text presence (e.g. "publication revision 4") remain compatible |

Estimated cost: one small pure-module addition, one component handler plus one control, one always-mounted region, and roughly six new test cases. No backend change, no storage-key version bump (the existing `v1` record shape only gains an optional field if the fence result is stored).

Storage-key note: dismissing deletes rather than adds an "acknowledged" marker on purpose. An ack marker would need its own key, its own versioning and its own cross-tab reasoning; deletion is sufficient because a record is only written by a fresh publication observation (R5/R6).

---

## 9. Risks, rejected details and open questions

Risks accepted by the recommendation:

- **Header-row layout.** A dismiss button adds a third focusable element to the action row. `THF-04` (task 345) is moving that panel; the implementation must not reintroduce the spacing defect that finding describes.
- **Dismissal discoverability.** GOV.UK notes that whether users want to dismiss notifications is still open research. The control is therefore a plain labelled button, not an icon-only `×`.
- **Actor re-login.** Because the key is actor-scoped and sign-out does not clear it, the same actor signing out and back in can see their own earlier success line. Arguably correct ("your last data action"); flagged rather than changed, since clearing it would require the auth layer to know about a dashboard record.

Explicitly rejected details:

- a fixed duration (5 s / 8 s / 10 s) — without a second route to the fact, any number fails 2.2.1 and would be tuned by taste;
- `role="alert"` for success — 4.1.3 lists assertive messaging of non-urgent content as a failure mode;
- dismissal for `reset_unknown` — would re-enable Reset after an unconfirmed write;
- a "progress-like" countdown or staged text — invents progress;
- suppressing the message while the dialog is open — the state would then be invisible to a reader who never closes the dialog, and the record would still exist.

Open questions as put to the maintainer (ruling 2026-12-10):

1. Approve the dismiss-success-only split (R7), or should a refused reset also be dismissible? — **Ruled: approved as proposed; dismissal is offered for `published` and `reset_accepted` only.**
2. Should the `P1` persistent status line be scheduled now (separate task, separate surface) so that a future, briefer acknowledgement becomes available? — **Not decided by this ruling; remains open and does not block the accepted rule.**
3. On explicit sign-out, should the acting actor's transcript be cleared? — **Ruled: no. Sign-out does not clear the transcript.**

---

## 10. Decision

**Decision: APPROVED — maintainer ruling 2026-12-10.**

The maintainer ruled the rule in §7 as written, with these load-bearing points:

- **Explicit dismissal only.** Never a timer and never auto-hide.
- **Appearance.** The line appears on a newly recorded `published` outcome for the current `(actor, dashboard)`; a newer published revision replaces it in place and is announced once.
- **Dismissal.** One labelled `Dismiss` button clears the stored transcript record and returns focus to the `Upload data` button; the dismissal survives reload.
- **Announcement.** The outcome is announced exactly once through a `role="status"` region with `aria-atomic="true"`, mounted empty before the message and deferred until the upload dialog is closed; a record restored from `sessionStorage` on mount is visible but not re-announced.
- **Success-only dismissal.** Dismissal is offered for success outcomes only (`published`, `reset_accepted`); `reset_unknown` stays non-dismissible because it keeps the destructive Reset control disabled; failure and recovery records are never hidden or auto-cleared.
- **Persistence.** Sign-out does **not** clear the transcript.
- **Failed re-read.** If the post-publication re-read did not settle, append the refresh guidance and record that fact with the outcome.

Rejected alternatives (recorded, not to be reopened without a superseding ruling):

- **Timed auto-dismiss** — a WCAG 2.2.1 risk: the message is removed after a fixed delay with no equivalent, reachable information elsewhere, and removal is itself a status change non-sighted users cannot perceive.
- **Pure state-based dismissal** — the state settles in seconds while the dialog still covers the line, so it would vanish before it could be read: a timer with an unpredictable duration.

The notification UI is not implemented by this research task. `THF-06` is closed as a research gate; a future implementation task must implement the accepted rule. The task file moves to `.ai/tasks/done/`; routing and finalisation belong to the Tech Lead.

---

**Signed:** Researcher agent (DeepSeek V4.1 Flash), read-only research for task 348, 2026-12-10.
**Verification requested:** re-run `.\Makefile.ps1 fe-test-fast managedDashboardActions.test.tsx` at the validator's HEAD and confirm the announcement finding (§4.2) with a screen reader before accepting any implementation claim.
