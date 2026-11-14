# Plan 53 — Living roadmap: 116 (G11 rework), 117 (transfer count), 118 (uncertain recovery)

- **Owner / planner:** Kilo (dependency-aware planner, read-only on source)
- **Date:** 2026-11-14
- **Checkout HEAD at planning:** `a1037aa6502a1f6257f5de8510a5d10554ade27d`
- **Tasks:**
  - 116 — `.ai/tasks/todo/116-keep-v2-long-labels-readable.yaml` (REOPENED, `codex_review.verdict: reopened`, revision `4af949b6`)
  - 117 — `.ai/tasks/todo/117-preserve-failed-batch-transfer-count.yaml`
  - 118 — `.ai/tasks/todo/118-expose-uncertain-batch-status-recovery.yaml`
- **Inputs:** `.ai/tmp/audit-116-reopened.md`, `.ai/tmp/audit-117-118.md`, `.ai/tmp/audit-116.md`, `.ai/tmp/research-116.md`, `.ai/plans/codex/52-theiss-v2-narrow-label-readability.md`, `.ai/plans/codex/48-theiss-browser-handoff-acceptance.md#task-116-browser-review`, `theiss-roadmap.md`
- **Executor:** DeepSeek V4.1 Flash (per each task `executor`)

> This roadmap does **not** rewrite any task. It appends an attributed addendum to
> plan 52 for 116 (append-only) and records 117/118 planning here. If a decision
> here conflicts with a task's intent, the task wins and the conflict is raised to
> Codex; nothing here is written into the task YAMLs except where a task explicitly
> invites it.

---

## 1. Objective (all three tasks)

- **116 (rework):** Fix the reopened G11 point-label **vertical placement** defect
  — the high point's label crosses the translated Plotly top clip by 37 px at both
  widths and loses two lines on the rasterized PDF page 11, and the middle label
  overlaps the native axis titles. Preserve G05 and the centred case, native axes,
  marker clipping, centres, inputs, hover and both typography profiles. **Code
  seams:** `profileScatterAxes`, `pointTextPosition`, `profileScatterFigure` in
  `frontend/src/features/dashboards/ui/charts/managedChartV2Figure.ts`; tests in
  `managedChartConversion.test.ts` and `ManagedChartRenderer.test.tsx`;
  `managedChartExportRenderer.test.ts` stays a pass-through guard.
- **117:** Render the aggregate transferred/total counts from the already-projected
  `BatchStatus.uploaded_members` (`view.counts`), so a FAILED member no longer drops
  the summary from `1 of 1` to `0 of 1`. Keep member failure detail and the
  held-by-server label member-derived. **Seams:** `TransferredMilestone` in
  `frontend/src/features/upload/ui/BatchProgress.tsx`; `BatchProgress.test.tsx`.
- **118:** Expose a **read-only Refresh status** action while an owned, known batch
  is uncertain and the controller's existing read budget can reconcile; explain the
  unresolved state when there is no batch id or no read budget; keep Load/Cancel/Start
  unavailable and never replay a write. **Seams:** `BatchProgress` / `UnknownWrite` /
  `canRefresh` in `BatchProgress.tsx`; a controller-derived snapshot field in
  `frontend/src/features/upload/model/useManagedBatchController.ts`
  (`ManagedBatchSnapshot`, `buildSnapshot`, eligibility next to `readAdmission`);
  tests in `BatchProgress.test.tsx` and `managedBatchObservation.test.ts`.

## 2. Execution order and sequencing rationale

**Recommended session order: 117 → 118, then 116 (independent lane).** (Decision P6.)

```
117 (small, lands the shared-fixture fix) ─┐
                                          ├─► shared files (BatchProgress.tsx, BatchProgress.test.tsx)
118 (eligibility + recovery, rebased on 117)┘
116 (own file + own tests; parallel, no shared file with 117/118)
```

- 117 and 118 both edit `BatchProgress.tsx` and `BatchProgress.test.tsx`; the only
  genuine merge hazard is the shared test-fixture block (`view()` / `COUNTS` /
  `memberView`). **117 first** lands a small, local fixture reconciliation and a
  stable baseline; **118 second**, rebased, adds new describes that build their own
  explicit `counts` rather than relying on the shared default (audit-117-118 §5).
- Both tasks are `depends_on: ['115']`, which is **done**; ordering is otherwise free
  and no unmet dependency blocks either (audit-117-118 §3).
- **116 shares no file** with 117/118 and has no ordering coupling; place it as an
  independent lane so a browser-gate failure on 116 cannot block the B06 pair.
  Within 116, sequence the seams the auditor identified (R1 → R2/R3 → R5) so the
  shared padded domains land as a reviewable no-op before the rule change.

## 3. Status table

| Task | Milestone | depends_on | status (task file) | implementation | gate owner |
| --- | --- | --- | --- | --- | --- |
| 116 | `DV2-3-VERIFY` | `[]` | `pending` (reopened) | rework pending | **Codex** (browser pixel/clip + PDF page 11) |
| 117 | `B06` | `['115']` (done) | `pending` | pending | **Codex** (live staged upload, queued vs failed) |
| 118 | `B06` | `['115']` (done) | `pending` | pending | **Codex** (live dropped-202 finalize, read-only recovery) |

## 4. Resolved decisions (P1–P6)

Recorded here as planner rulings. P1 and P6 are Tech-Lead-ruled per the plan-spec.

### P1 — 118 eligibility: controller-derived snapshot field (ruled)

**Decision (Tech Lead ruling encoded):** expose a **controller-derived** read-only
eligibility field on the snapshot; do **not** re-derive the predicate in the UI.

- **Field:** `ManagedBatchSnapshot.readReconciliationAvailable: boolean`, computed in
  `buildSnapshot` (`useManagedBatchController.ts`) from the same lane state
  `readAdmission('refresh')` reads — but as a pure predicate, **not** by calling
  `readAdmission` (which returns a refusal). Compute it beside `uncertainRemaining()`.
- **Exact truth conditions (all must hold):**
  1. `state.disposed === false`
  2. `state.revoked === false`
  3. `isAuthorityCurrent() === true` (session revision still current)
  4. `state.batchId !== null` (owned, known batch id)
  5. `observation.visible === true`
  6. `state.view?.ok === true && state.view.terminal === false` (non-terminal view;
     a `null` view is treated as **not** eligible, matching `readAdmission`'s
     terminal check which only fires on a present terminal view — but a `null` view
     with a known id is the not-yet-observed case; see note)
  7. `state.inFlight === null || isReadInFlight()` (not busy with a non-read)
  8. `uncertainRemaining() > 0`
- **Note on condition 6:** `readAdmission` refuses only a *present* terminal view
  (`current?.ok === true && current.terminal`). A `null` view with a known id is
  admissible. So the eligibility predicate must mirror `readAdmission` exactly:
  refuse only `state.view?.ok === true && state.view.terminal === true`; do **not**
  require a non-null view. (Audit-117-118 §1 confirms `readAdmission` semantics.)
- **How the UI consumes it:** `BatchProgress` reads
  `snapshot.readReconciliationAvailable` (a plain boolean) and shows the Refresh
  button when it is true **and** `snapshot.uncertain === true` (the recovery banner
  case). The click still calls the existing `controller.refreshStatus(rev)`; the
  controller re-admits and may still refuse — the field is advisory display state,
  never a bypass.
- **No semantics change:** `readAdmission` and `refreshStatus` are **untouched**; no
  mutation is added; the finite 3-read / 45 s `uncertainRemaining()` budget, the
  authority fence and the `ambiguityRefusal` write freeze are preserved.
- **No reason this is worse than a UI predicate:** the controller already owns every
  input (`batchId`, `visible`, `uncertainRemaining`, `disposed`, `revoked`, authority,
  terminal view); a UI predicate would duplicate that logic and would have to
  independently reproduce the overloaded-refusal caveat (`budget` is reused for
  hidden/terminal/exhausted — audit-117-118 §1). The controller field gives the
  Agent-First parity path (rule #18) the same predicate for free and keeps a single
  source of truth. **Cost:** it widens `ManagedBatchSnapshot`, so the
  `createControllerDouble` in `BatchProgress.test.tsx` and the `snapshot()` fixture
  must add the field (a mechanical, one-line default).

### P2 — 116 placement rule: exact deterministic rule (pure, width-independent)

The rule replaces the horizontal-only `pointTextPosition` with a **both-axis** rule
that consumes the padded domains computed once (R1). All inputs are deterministic;
no viewport width and no font engine.

- **New shared seam (R1):** `profileScatterAxes` already computes
  `x = paddedRange(xCenter, …observed_weeks)` and `y = paddedRange(yCenter, …aww)`
  locally and discards them. Have it (or a sibling helper) return the two domains so
  `profileScatterFigure` reuses the **same** ranges for placement. Do not recompute
  from raw observed values (that was the accepted M1 deviation; this rework removes
  it, matching plan 52 D3).
- **Named constants (single knobs, documented like `AVERAGE_CHARACTER_EM`):**
  - `EDGE_FRACTION = 0.15` — **existing**, reused for both axes.
  - `ESTIMATED_LINE_HEIGHT_EM = 1.2` — **new**, documented as an admitted
    approximation for the figure's sans-serif stack, used only to choose a
    direction, never to claim pixel bounds.
- **Per-point inputs:** `point.observed_weeks`, `point.aww`, the padded
  `xDomain = [x0, x1]`, `yDomain = [y0, y1]`, the wrapped line count
  `lines(p) = wrapPlotlyLabel(p.group.label, G11_LINE_LENGTH).split('<br>').length`,
  and `type.labelPx`.
- **Normalized positions:**
  `fx = (observed_weeks − x0) / (x1 − x0)`, `fy = (aww − y0) / (y1 − y0)`
  (guard `x1 === x0` / `y1 === y0` → treat that axis as centred).
- **Rule (output = one of the nine documented `textposition` values):**
  ```
  horizontal = fx <= EDGE_FRACTION        ? 'right'
             : fx >= 1 - EDGE_FRACTION    ? 'left'
             : 'center'                                   // inward alignment preserved (R4)
  nearTop    = fy >= 1 - EDGE_FRACTION                      // GENEROUS, mirrors horizontal (R3)
  vertical   = nearTop ? 'bottom' : 'top'
  placement  = `${vertical} ${horizontal}`
  ```
- **"Wrapped line height" role:** estimated as `lines(p) × ESTIMATED_LINE_HEIGHT_EM ×
  type.labelPx`. It is used **only** to decide whether a `top`-placed block would
  plausibly reach the top clip / an axis title (a *direction* choice). It is **never**
  used to assert a pixel bound. `bottom *` moves the whole multi-line block below the
  marker deterministically because it is a position mode, not a measurement
  (audit-116-reopened §2).
- **Preserved:** a single mid-height point stays `top center` (guard: `nearTop`
  false, `fx` interior); the left/right inward tokens are unchanged; `cliponaxis`
  stays default.

### P3 — 116 title collision (deterministic predicate + alternative placement)

- **Axis titles and positions:** the two free axes are built by `freeAxis`:
  - `xaxis` title `'Weeks on air'`, positioned by
    `position = (yCenter − y0) / (y1 − y0)` (the x-axis line's free position along y).
  - `yaxis` title `'AWW'`, positioned by `position = (xCenter − x0) / (x1 − x0)`.
  Both titles are fixed strings and both positions are pure functions of the padded
  domains the figure already computes — so collision **is** deterministically
  reason-able at figure-build time; it is not a layout-time-only unknown.
- **Deterministic collision predicate:** a label placement collides when the chosen
  vertical token would drive the block toward the axis it shares a band with:
  - The `'AWW'` y-axis title sits along the left/top band; the `'Weeks on air'`
    x-axis title sits along the bottom band. A `top *` block on a point whose
    `fx` is near the **left** edge (or whose `fy` is near the top) risks the
    `'AWW'` band; a `bottom *` block on a low point risks the `'Weeks on air'` band.
  - **Rule:** if the naive `placement` is `top *` **and** the block's estimated
    height would place it in the top band (`fy >= 1 − EDGE_FRACTION`), it is already
    flipped to `bottom *` by P2 — so the remaining collision case is a top-placed
    block that reaches the axis line's title band **from a mid-height point near the
    left edge**. Predicate: `placement starts with 'top'` **and**
    `horizontal === 'right'` (extends leftward, toward the `'AWW'` title column)
    **and** the estimated block top (`fy` in plot units minus
    `lines(p) × ESTIMATED_LINE_HEIGHT_EM × type.labelPx` converted to a plot
    fraction) crosses the axis line. **Alternative placement:** flip the vertical
    token to `bottom`, keeping the horizontal token (i.e. `bottom right`).
- **Smallest safe rule (fallback):** if a deterministic band cannot be established
  without the exact rendered title metrics (there is no font engine), the smallest
  safe rule is to **reserve the top band**: any `top *` placement for a point with
  `fy >= 1 − EDGE_FRACTION` uses `bottom *` (which P2 already does), and any
  `top right`/`top left` placement for a point in the **upper-left** interior band
  likewise uses `bottom *`. The predicate must remain a pure function of the
  normalized positions + line count + the two known title strings; it must **not**
  read DOM geometry. Containment stays the Codex browser gate.

### P4 — 117 fixture reconciliation (exact)

- The shared `view()` fixture supplies `counts: COUNTS = { total: 2, uploaded: 2,
  prepared: 2, completed: 2, failed: 0 }` while the cancel/expired cases pass a
  **1-member** list with `transferred: true` and assert `1 of 1` at
  `BatchProgress.test.tsx:377` and `:418`. Switching `TransferredMilestone` to
  `view.counts` makes those read `2 of 2` and breaks both assertions.
- **Reconciliation (exact):**
  1. Make `COUNTS` **derived from the case's `members` length** where a case supplies
     members, or default `COUNTS.total`/`COUNTS.uploaded` to match the default
     `members: []` (i.e. `0/0`), so `counts` is never inconsistent with `members`.
  2. For the cancel and expired 1-member cases, pass an explicit
     `counts: { total: 1, uploaded: 1, … }` alongside the 1-member list, so
     `1 of 1` stays truthful.
  3. **New cases are independent of the shared default:** the FAILED-count cases
     (`1 of 1` with `counts.uploaded: 1`, and `0 of n` with `counts.uploaded: 0`)
     must pass their own explicit `counts` and `members`, not rely on `COUNTS`.
- This keeps every existing assertion truthful and makes the new cases independent
  of shared defaults, so 118's later rebase never fights over `COUNTS`.

### P5 — Evidence ownership (per task; outstanding, never claimed)

| Task | Acceptance evidence | Owner | Implementor disposition |
| --- | --- | --- | --- |
| 116 | Browser pixel/clip at 390×844 and 1920×1080; PDF page-11 raster (no lost lines, no title overlap); "no horizontal page overflow"; hover/Av-rail visual | **Codex** | Record as **outstanding**; implementor owns only figure-contract tests, lint, build |
| 117 | Live synthetic browser/API flow: submit invalid-date.csv, compare queued vs failed status, transfer count stays 1, publication revision unchanged (`B06`) | **Codex** | Record as **outstanding**; implementor owns focused UI assertions only |
| 118 | Live staged upload: forward finalize once, drop the HTTP 202, refresh from the live browser; one finalize + read-only recovery, no write replay (`B06`) | **Codex** | Record as **outstanding**; implementor owns focused UI + controller tests only |

The implementor must **not** claim any browser/staged/PDF artifact. All three tasks
say "Leave final gate acceptance to Codex" / "Record B06 evidence"; that is Codex's.

### P6 — Order (confirmed)

**117 → 118 for the shared files; 116 independent.** Justification: 117 is the
smaller, self-contained change that also repairs the shared fixture; 118 adds a new
eligibility surface and new tests that should sit on a stable fixture. Reversing
would stack 118's describes on a fixture 117 then rewrites. 116 has no shared file
and no ordering coupling (audit-117-118 §3, §5). **Session execution order: implement
117, then 118, with 116 in a parallel independent lane.** (This matches the audit's
"safe order is 117 then 118".)

## 5. Per-task implementation plans (semantic units; no line numbers)

### Task 116 — G11 vertical placement rework

Files: `frontend/src/features/dashboards/ui/charts/managedChartV2Figure.ts`,
`managedChartConversion.test.ts`, `ManagedChartRenderer.test.tsx` (pass-through
guard stays in `managedChartExportRenderer.test.ts`).

- **U1 (R1) — padded domains computed once and reused.**
  *Change:* `profileScatterAxes` (or a sibling helper) returns the two padded
  domains (`x`, `y`) alongside `{ xaxis, yaxis }`; `profileScatterFigure` consumes
  them for placement instead of recomputing from raw observed values.
  *Invariant:* the returned `xaxis`/`yaxis` objects are byte-identical to today.
- **U2 (R2/R3/R4) — both-axis alignment from normalized positions + wrapped line
  height.** *Change:* rewrite `pointTextPosition` to accept the two domains and the
  wrapped line count and implement P2 exactly; add `ESTIMATED_LINE_HEIGHT_EM`;
  reuse `EDGE_FRACTION`. *Output:* one of the nine documented values; a single
  mid-height point stays `top center`; inward left/right tokens preserved.
- **U3 (R5) — axis-title collision avoidance.** *Change:* add the P3 predicate over
  the two known titles (`'Weeks on air'`, `'AWW'`) and their pure positions; flip a
  colliding `top *` to `bottom *` keeping the horizontal token. *Constraint:* pure;
  no DOM reads.
- **U4 (R6) — preservation.** No change; assert in tests (below).
- **U5 — tests (`managedChartConversion.test.ts` owns the figure contract).**
  *Existing assertions that change:* the three-point `textposition` array
  (`['top right','top center','top left']` → both-axis values, e.g.
  `['top right','top center','bottom left']`) and the single-centred recompute.
  *Existing assertions that must stay green:* blast-radius wrap (shared 25-char
  default), hover/inputs (`customdata`/`hovertemplate`), axes/centres
  (`expectIntersection`), typography sizes, `cliponaxis` undefined.
  *New assertions required (owner: `managedChartConversion.test.ts`; renderer
  pass-through in `ManagedChartRenderer.test.tsx`):*
  1. **vertical edge** — the Codex control `(1,50)`, `(4,75)`, `(8,100)` gives the
     `(8,100)` point a `bottom *` value while the low/middle keep top/centre;
  2. **two-axis placement recomputed independently** from the figure's own padded
     domains, wrap and line count (do **not** call the production rule);
  3. **inward alignment preserved** — horizontal tokens unchanged by the vertical
     flip;
  4. **title-collision avoidance** — a colliding placement clears the title and the
     axis `title.text` values are unchanged;
  5. **invariants with the new fixture** — axes/centres/hover/inputs/typography;
  6. **both profiles** — same placed values (or a documented difference) under
     `MANAGED_PDF_FIGURE_TYPE`.

### Task 117 — aggregate transferred count (tests first)

Files: `frontend/src/features/upload/ui/BatchProgress.tsx` (`TransferredMilestone`),
`frontend/src/features/upload/__tests__/BatchProgress.test.tsx`.

- **U1 (tests first) — fixture reconciliation + new cases.** Implement P4 exactly:
  harmonize `counts` with `members`; keep `1 of 1` truthful for the cancel/expired
  1-member cases; add independent FAILED cases (`counts.uploaded: 1` → `1 of 1`;
  `counts.uploaded: 0` → `0 of n`), asserting the failure detail and the
  held-by-server label stay member-derived.
- **U2 — switch the aggregate source.** In `TransferredMilestone` read
  `view.counts.uploaded` / `view.counts.total` (equivalently `view.server.uploaded`/
  `view.server.total`) instead of counting `view.members`.
- **Must not change:** `MemberStatusList` and the per-member `held by the server`
  label (member-derived); member failure rendering; `canRefresh`/`UnknownWrite`/the
  action row; the controller/model; the percentage lines and `progressLabel`.
- **No model change required** — `view.counts` already exists (audit-117-118 D1).

### Task 118 — read-only uncertain recovery

Files: `frontend/src/features/upload/ui/BatchProgress.tsx`
(`UnknownWrite`, `BatchProgress`, `canRefresh`), `useManagedBatchController.ts`
(`ManagedBatchSnapshot`, `buildSnapshot`, eligibility beside `readAdmission`),
`BatchProgress.test.tsx`, `managedBatchObservation.test.ts`.

- **U1 — controller-derived field (P1).** Add
  `ManagedBatchSnapshot.readReconciliationAvailable: boolean` and compute it in
  `buildSnapshot` beside `uncertainRemaining()` per P1; do **not** call
  `readAdmission`; do **not** change `readAdmission`/`refreshStatus`.
- **U2 — expose Refresh for the owned-uncertain case.** In `BatchProgress`, show
  Refresh status when `snapshot.uncertain === true && snapshot.readReconciliationAvailable`;
  the click calls the existing `controller.refreshStatus(rev)`. Keep Load/Cancel/Start
  unavailable while unresolved.
- **U3 — explain the unresolved state.** Extend `UnknownWrite` messaging for the
  no-id / no-budget cases (no actionable Refresh), distinguishing them from the
  actionable case, without claiming a batch that no id confirms.
- **U4 — tests.** `BatchProgress.test.tsx`: (i) owned-uncertain-with-known-id →
  Refresh visible + `refreshStatus(rev)` called, Load/Cancel unavailable; (ii) unknown
  create, no id → explanation, no Refresh; (iii) budget exhausted
  (`uncertainReadsRemaining: 0`) → no Refresh + explanation; (iv) revoked/hidden → no
  Refresh. Update the `createControllerDouble`/`snapshot()` fixture with the new
  snapshot field. `managedBatchObservation.test.ts`: real-controller integration
  where a lost finalize leaves `uncertain === true`, then `refreshStatus` spends one
  budget unit and publishes the terminal status with **no write replayed**, and the
  derived field is `true` before and `false` after budget exhaustion.
- **Must not change:** `readAdmission`/`refreshStatus` semantics; authority fencing;
  observation limits; the "writes never replay while uncertain" invariant; Load/Cancel
  hidden while unresolved; transfer counts (out of scope — 117's).

## 6. Risks (implementor must not miss)

1. **116 blast radius.** The same builder feeds screen + PNG + PDF. Do **not** touch
   `DEFAULT_LABEL_WIDTH`/shared wrap, `G05_LINE_LENGTH` + `durationGutter` + Av rail,
   the V1 builders, or typography profiles. Only the G11 path may change.
2. **116 cross-profile determinism.** The placement rule must be text/size-derived
   and produce the same decision in both profiles (or a documented difference), never
   a hard-coded screen-only value. The `ESTIMATED_LINE_HEIGHT_EM` constant decides
   **direction only** — never assert pixel bounds in Vitest.
3. **116 containment is not provable in Vitest.** jsdom has no layout engine and
   Plotly is mocked; jsdom geometry assertions are vacuous. Containment, PDF lines
   and title overlap stay the Codex browser gate.
4. **117 fixture trap.** Switching the count source naively breaks `1 of 1` at the
   cancel/expired cases; the fixture must be reconciled in the same change (P4).
5. **118 safety gate.** `canRefresh` and the action row are the single fence that
   prevents writes while a write is unresolved. A mistake could expose Refresh
   beside Load/Cancel or expose it when hidden/terminal/budget-exhausted — violating
   the observation contract.
6. **118 eligibility mirror.** The predicate must mirror `readAdmission` exactly,
   including the subtlety that a `null` view with a known id is admissible and only a
   *present terminal* view is refused; and `budget` is an overloaded refusal reason
   (hidden/terminal/exhausted) the UI cannot disambiguate from the reason alone.
7. **118 snapshot widening.** Adding a field to `ManagedBatchSnapshot` requires
   updating the `createControllerDouble`/`snapshot()` fixtures in
   `BatchProgress.test.tsx`; keep the default value coherent with each case.
8. **Evidence ownership.** Do not claim browser/PDF/staged artifacts for any task
   (P5). The implementor owns focused tests, lint and build only.

## 7. Verification strategy

- **Unit (jsdom), focused:** figure-contract assertions for 116 (P2/P3 values +
  preserved invariants, both profiles); UI assertions for 117 (aggregate count,
  failure detail, held-by-server); UI + controller assertions for 118 (eligibility
  cases, real-controller lost-finalize/no-replay).
- **Quality gates:** frontend lint, production build, whole frontend suite (coverage
  gate only enforced by the full run).
- **Browser (Codex):** 116 pixel/clip at both widths + PDF page 11; 117 live
  queued-vs-failed B06 flow; 118 live dropped-202 read-only recovery. All recorded
  as outstanding by the implementor.

## 8. Agent notes

- **Implementor (DeepSeek V4.1 Flash):** execute **117 → 118**, with 116 in a
  parallel independent lane. For 116, land U1 (shared domains) as a reviewable no-op
  before the rule change; keep `ESTIMATED_LINE_HEIGHT_EM` and `EDGE_FRACTION` single
  named constants so the browser gate has one knob each. For 117, tests first. For
  118, settle P1 before editing; keep the field advisory and never a bypass.
- **Auditor/validator:** confirm 116's rule is pure and width-independent and that no
  assertion fakes geometry; confirm 117's existing assertions stayed truthful; confirm
  118's predicate mirrors `readAdmission` and that Load/Cancel remain unavailable.
- **Codex (gate):** own the browser/PDF/staged evidence for all three tasks (P5).

## 9. Progress log

> Append-only. Newest entry at the bottom. One line per event: `YYYY-MM-DD — actor — event`.

- 2026-11-14 — planner (Kilo) — Roadmap 53 created covering 116 (reopened rework), 117, 118; P1–P6 resolved; per-task unit sequences defined; browser/staged/PDF evidence marked Codex-owned and outstanding; session order 117 → 118 with 116 independent.

<!-- append below this line -->
- 2026-11-14 — implementor (DeepSeek V4.1 Flash) — Task 117 implemented and moved to `.ai/tasks/done/117-preserve-failed-batch-transfer-count_DONE.yaml`: `TransferredMilestone` now renders `view.counts.uploaded`/`view.counts.total`; shared `view()` fixture reconciled (counts follow members; explicit counts win); FAILED 1-of-1 and zero-upload 0-of-2 cases added. Pre-fix failure recorded (`0 of 1` rendered where `1 of 1` was required). Focused 18/18 and 42/42, lint and build green. Live B06 browser/API evidence NOT produced and NOT claimed (Codex-owned, P5). 117 → 118 unblocked.
- 2026-11-14 — implementor (DeepSeek V4.1 Flash) — Task 118 implemented and moved to `.ai/tasks/done/118-expose-uncertain-batch-status-recovery_DONE.yaml` (rebase-on-117 tree, 117 boundary untouched). P1 followed: `ManagedBatchSnapshot.readReconciliationAvailable` computed by the pure `isReadReconciliationAvailable()` in `buildSnapshot` (disposed/revoked/authority/known-id/visible/present-terminal/busy/budget mirrored from `readAdmission`, which is NOT called); `readAdmission`/`refreshStatus` semantics unchanged, no mutation added. `BatchProgress` offers Refresh from that field and calls `refreshStatus(rev)`; `UnknownWrite` explains no-id and no-budget. Load/Cancel/Start stay unavailable while unresolved. Tests first: pre-fix 4 UI + 5 controller failures recorded (field absent; Refresh unreachable). Final: 27/27, 29/29, 56/56 combined, lint and build green, adjacent modal/dashboard suites 44/44. Live dropped-202 staged recovery through the real API remains Codex-owned and is NOT claimed.
- 2026-11-14 — implementor (DeepSeek V4.1 Flash) — Task 116 reopened rework (P2/P3) implemented and moved to `.ai/tasks/done/116-keep-v2-long-labels-readable_DONE.yaml`: padded domains computed once by an internal `profileScatterGeometry` helper (exported `profileScatterAxes` signature preserved, `profileScatterFigure` calls it once); both-axis `textposition` from `fx`/`fy` over the padded domains with `fy >= 1 - EDGE_FRACTION` -> `bottom *` and inward left/right tokens preserved; `ESTIMATED_LINE_HEIGHT_EM = 1.2` decides direction only; title-collision predicate flips a centred `top` to `bottom` when `abs(fy - 0.5) <= EDGE_FRACTION + blockFraction` (single-point plots keep their placement). G05/`durationGutter`/Av rail/`DEFAULT_LABEL_WIDTH = 25` untouched. Pre-fix failure recorded on the three-point control (`(8,100)` was `top left`). Focused 117 tests, lint, build and full suite 1234 passed. Browser geometry at 390x844/1920x1080 and PDF page 11 raster NOT produced and NOT claimed (Codex-owned, P5).
- 2026-11-14 — Codex — Accepted 117 on the live worker and reopened 116 for axis-caption overlap and 118 for a retained write intent after terminal reconciliation. The browser retest confirmed the G11 clip fix and one read-only recovery with no finalize replay. [Evidence](48-theiss-browser-handoff-acceptance.md#batch-116118-recheck).
- 2026-11-14 — Codex — Accepted 118 after one live finalize and read-only recovery cleared the warning and restored Reset. Retested 116 and verified caption separation in the browser and PDF. Numeric ticks still overlap point labels, so 116 remains open. [Evidence](48-theiss-browser-handoff-acceptance.md#caption-and-finalize-retest).
- 2026-11-14 — Codex — Reopened 116 after live Plotly and exported PDF omitted all numeric ticks. Verified the same-session delayed chart response stayed suppressed after Reset. [Evidence](48-theiss-browser-handoff-acceptance.md#numeric-rail-and-reset-race-retest).
- 2026-11-14 — Codex — Accepted 116 on 76f07579 using the original live Cyrillic fixtures and production PDF page 11. Closed G-PRESENTATION and G-BATCH-ACCEPT. G-EXPORT remains open for the remaining artifact and authority checks. [Evidence](48-theiss-browser-handoff-acceptance.md#rail-acceptance-on-76f07579).
