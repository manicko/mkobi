# Plan 54 — Scope-bound selected-export labels (task 119)

Status: accepted on d28dc1a3. [Codex evidence](48-theiss-browser-handoff-acceptance.md#task-119-acceptance-and-integrated-candidate)
Owner: DeepSeek (implementor) · Codex (stage acceptance)
Created: 2026-11-14
Source task: [119](../../tasks/done/119-preserve-selected-export-labels_DONE.yaml)
Source audit: `.ai/tmp/audit-119.md` (Auditor, 2026-11-14)
Source evidence: `.ai/plans/codex/48-theiss-browser-handoff-acceptance.md` § `Task 119 first review`
Roadmap milestone: `DV2-4` — PNG and full-dashboard PDF
Blocks: `G-EXPORT`, `DV2-5`, B07 chain

## 0. Directory and numbering confirmation

- **Plans directory**: `.ai/plans/codex/` is correct — the audit, the task
  `source_reference`, `theiss-roadmap.md` and `48-…` all live here.
- **Number `54` is free.** Existing plans run `23 … 53` plus `theiss-roadmap.md`;
  no `54` exists under `.ai/plans/`. Confirmed by directory listing.
- **Scope: exactly one task (119)** from `todo/` to `done/`. No other task is
  pulled in. The YAML is not edited by this plan; scope/description
  discrepancies are recorded as attributed notes in §10.
- **Working-tree state**: the first patch is already present and uncommitted
  (`managedDashboardExportSnapshot.ts` +116, `.test.ts` +148). This plan is the
  **delta** over that patch and does **not** revert it.

---

## 1. Objective

The live dashboard selected `Cat Export Zero` and `A20-54`, but the production
PDF context read `Категории: Категория` / `Аудитория: Аудитория` (handoff §
`Export gate follow-up`, lines 113–115). The snapshot's raw IDs are correct; only
the **human label projection** is wrong. Task 119 must make the export name the
accepted selection, not the control title.

Codex returned the first patch with a specific residual (`remaining`): *"Bind
display option labels to the accepted generation and request scope. Prove stale
labels are ignored and a valid opaque ID without label evidence stays
unavailable."* The original control-title symptom is fixed in the working tree;
the residual gap is **provenance**, not the symptom.

---

## 2. Current patch state (the starting point — not reverted)

File: `frontend/src/features/dashboards/model/managedDashboardExportSnapshot.ts`

Already in the working tree:

- `MANAGED_EXPORT_UNAVAILABLE_LABEL = '(unavailable)'` — the explicit fallback,
  replacing the old control-title substitution.
- `optionLabel(pages: readonly OptionPage[], controlId, value): string | null` —
  matches by `control_id` only, returns the candidate `values[].label` or `null`
  (no more `fallback` parameter).
- `isRowOptionControl(control)` — `binding === 'row' && options_from_data !== false`.
- `isEligibleSelection(pages, controlId, value)` — reads the complete-relation
  `page.validity.valid`.
- `selectedValueLabel(pages, control, value)` — order: current option label →
  (row-option **and** eligible) value-as-its-own-label → `'(unavailable)'`.
- `controlFor(binding, slot)` — the declared control owning a request slot.
- `captureLabels` builds `const pages = [...market.options, ...structure.options]`
  and passes the flat list to `selectedValueLabel`.
- `ManagedExportCaptureInput.options` retyped `QueryOptionControl[]` →
  `OptionPage[]`, documented as **ignored**.
- `controlIdFor` replaced by `controlFor` reuse in `controlLabelFor`.

Test file adds `audienceOptionPage(...)`, a `selected scope labels` describe block
(selection order, friendly label ≠ id, out-of-page canonical value, unavailable
fallback) and updates the audience expectation to `'Adults 18+'`.

**What the patch already satisfies**: the original defect (control-title
substitution) is gone; the fallback is explicit; current option labels win;
selection order is preserved in the join; the audience row-option canonical
value is used. **What it does not satisfy** (Codex `remaining`):

1. The flat `[...market.options, ...structure.options]` concat loses the
   *owning response*, so a page's generation/scope binding is not proven at the
   lookup site (audit §2.3.1, §2.3.2, BLOCKER-1/2).
2. `optionLabel` matches only by `control_id`, so a cross-scope page for the same
   id is indistinguishable (audit §2.3.1).
3. `ManagedExportCaptureInput.options` is a typed, documented, caller-populated
   display-page input that the projection ignores — the exact surface Codex
   flagged (audit §2.3.3, §10.1).

---

## 3. Resolved decisions (D1–D5)

### D1. Provenance predicate — what makes an option page label evidence

An `OptionPage` is **label evidence** for a selected value of control `C` only
when **all** hold:

1. **Generation binding.** The page is read only via the response that carries
   it, and that response passed the accepted-generation check used by
   `validateIdentity` — i.e. `managedGenerationSignature(response.generation) ===
   managedGenerationSignature(capture.generation)` **and** the four-field
   `expected_generation` equality (`published_revision`, `reset_epoch`,
   `definition_revision`, `fingerprint`). Since `validateIdentity` already refuses
   the whole capture unless **both** responses pass, a page carried by
   `capture.marketResponse`/`capture.structureResponse` is generation-bound
   **by construction**; the predicate's job is to *carry that provenance to the
   lookup site* rather than collapse it.
2. **Control match.** `page.control_id === C.id`.
3. **Request-scope ownership.** The page must come from the response whose scope
   owns `C`. Scope is derived from the declared control via
   `resolveRequestSlot(C, true)` → the market/global vs structure/profile
   partition, cross-checked against `theiss/filters.json` scopes
   (`category`/`audience`/`measure`/`entity_ids`/`dimension_mode` = `global` →
   market response; `profile-year` = `profile` → structure response). Concretely:
   the page set for `C` is drawn from `marketResponse.options` when `C`'s slot is
   market/global, and from `structureResponse.options` when `C`'s slot is
   structure/profile. The flat concat is replaced by this per-scope selection.

A **display page** (any `ManagedExportCaptureInput.options` entry) and any page
from **another generation** is **never** evidence — enforced structurally by
removing the field (D3), not merely by ignoring it.

**Where it lives.** A single new pure helper in
`managedDashboardExportSnapshot.ts`, e.g.
`scopedOptionPages(control, marketResponse, structureResponse)` (name is a
proposal; no new abstraction beyond this predicate), returning the pages owned by
the response that owns the control. `captureLabels` calls it per control instead
of building the flat list; `optionLabel`/`isEligibleSelection` receive that
qualified set. No line numbers; the function sits beside `controlFor`.

Reused existing symbols: `resolveRequestSlot` (from `./managedDashboardState`),
`ManagedRequestSlot`, `managedGenerationSignature` (already imported),
`validateIdentity`. **No loosening** of `validateIdentity` (audit §9).

### D2. Canonical source label

The dashboard's own labelling of a valid selection is
`resolveV2DashboardPresentation` in
`frontend/src/features/dashboards/ui/managed/managedDashboardLayoutState.ts`:

```
labelFor(id, value) = optionPages[id]?.values.find(o => o.value === value)?.label ?? value
```

and the view patches those pages before rendering (`ManagedDashboardView.tsx`,
the `optionPages` loop): for each `page.validity?.valid` value that is selected
and absent from `values`, it injects `{ value, label: value }`. So the dashboard's
**canonical source label for an out-of-page valid selection is the value itself**
(its stable identity). There is no separate resource-label channel in the
response or the package (audit §3, §5.3).

**Resolution order** (mirrors the dashboard, restated on qualified evidence):

1. Current generation- and scope-qualified option label — a page owned by the
   response owning `C`, containing `values[].value === selected` → use
   `values[].label`.
2. Else, when the **same qualified relation** (`validity.valid`) confirms the
   value **and** `C`'s row-option contract labels values by identity
   (`isRowOptionControl(C)` — `binding === 'row' && options_from_data !== false`)
   → use the value as its own label. This covers the Theiss `category` and
   `audience` controls, which are `row`/`global` and excluded from their own
   candidate page by `_option_context`/`_own_selections`.
3. Else → `MANAGED_EXPORT_UNAVAILABLE_LABEL` (`'(unavailable)'`) — the explicit
   fallback for other opaque IDs (and for `options_from_data: false` controls,
   whose relation never labels a value, per `_static_complete_values`).

**When the canonical source has no entry** (value not in any qualified page's
`values`, not evidenced by the qualified relation, or the control has no
row-option label contract) → step 3, `'(unavailable)'`, **never** the control
title and **never** the raw opaque ID.

### D3. Capture input — remove the display-page path

**Decision: remove** `ManagedExportCaptureInput.options`. Code evidence:

- `captureLabels` never reads `capture.options`; the only label source it may
  use is the two validated responses (the patch's own doc says so).
- The **sole production producer** is `ManagedDashboardView.tsx` (`exportCapture`),
  which sets `options: { market: market.options, structure: structure.options }`.
  Removing the field requires deleting those two lines there.
- Other producers are tests/fixtures only: `frontend/src/test/managedExportFixture.ts`
  (`captureInput`, `wideCaptureInput`), `inspectManagedChartPng.test.ts`,
  `managedDashboardExportSnapshot.test.ts`, `useManagedDashboardPdfAction.test.tsx`,
  `useManagedChartPngAction.ports.test.ts`. Each must drop `options: …`.
- Precedence: removal over hardening because the field is unused by the
  projection and its presence is exactly the misleading seam Codex flagged
  ("accepted a bare display option page as higher-priority label evidence"). A
  hardened field would keep a seam with no reader; removal deletes the surface.

**Impact on the exported signature** (`ManagedExportSnapshotV1`): **none**. The
field is not part of the snapshot; `MANAGED_EXPORT_SNAPSHOT_VERSION` stays `1`,
`MANAGED_EXPORT_SNAPSHOT_KEY` stays `'mkobi.export.snapshot.v1'`, `metadata`,
`serialized`, `queryIdentity`, `positions`, `results` unchanged. The only API
change is the input type, internal to the export chain.

### D4. Stale-label proof — the unit tests that must exist

All at the snapshot layer (`captureManagedExportSnapshot` is a pure synchronous
callable — module header), with synthetic `OptionPage`/`DashboardPackageQueryResponse`
fixtures. Additions beyond the first patch:

- **Stale generation ignored.** A page carrying a label for the selected value
  but coming from a response whose `generation` signature differs from the
  accepted one → label not used; capture either refuses (`generation_mismatch`,
  via `validateIdentity`) or the qualified resolution reports `'(unavailable)'`.
  (Drive via a mismatched `generation`/`expected_generation` on one response.)
- **Wrong request scope ignored.** A `profile-year`/structure page (or a
  market page for a structure control) carrying the selected value's label is not
  used for the other scope's control; the correct scope's page or the fallback
  wins. Prove with a category/audience selection whose value appears only in a
  structure-scope page.
- **Valid opaque ID with no label evidence → `'(unavailable)'`.** A value in
  `validity.valid` of a qualified page, but on a control that does not use the
  row-option label contract, renders `MANAGED_EXPORT_UNAVAILABLE_LABEL` — never
  the control title (extend the existing `options_from_data: false` case; keep
  asserting `!== control.label`).
- **Canonical Theiss selection keeps its real label.** `Cat Export Zero` /
  `A20-54` on row-option global controls, absent from their own candidate pages,
  resolve to their own value (D2 step 2) and are **not** `'(unavailable)'`.
- **Selection order preserved.** Multiselect category labels join in selection
  order (already covered; keep).
- **Friendly label ≠ ID preserved.** `A20-54 → 'Adults 20-54'` from a qualified
  page wins over the raw value (already covered; keep).
- **Unchanged invariants.** Snapshot `version === 1`; raw `category_ids`/
  `audience_id`/`entity_ids` still raw; complete labels for `palette`,
  `dimension_mode`, `measure`, `rating_type`, `profile_year`, `sections`,
  `charts` unchanged; `validateIdentity` authority/generation/scope checks
  unchanged (no loosening).
- **No export-triggered request.** `captureManagedExportSnapshot` remains a
  synchronous, request-free callable — assert no new query port/call is added
  (the existing "no additional export-triggered requests" test, if present,
  stays; otherwise the invariant is proven by the pure-callable signature).

### D5. Evidence ownership

- **Stage/Codex-owned** (audit §8): the fresh production-stage PDF/`pdftotext`
  proof — Cat Export Zero, A20-54, TVR, G01 zero drawable, six status cards,
  identical PNG/PDF snapshot labels, and **no new package query** across export.
  This is `G-EXPORT` and cannot be produced from a documented repo command.
- **Implementor-local**: focused unit tests (D4) on the snapshot projection;
  `fe-lint`; production build. The implementor does **not** block on the stage.
- Outstanding after the implementor's work: live PDF comparison and the
  `G-EXPORT` verdict remain with Codex.

---

## 4. Unit sequence (semantic units)

Units are ordered so each is independently reviewable and dependency-safe. No
line numbers; anchors are symbols.

- **U0 — Freeze the delta plan (this file).** No code.
- **U1 — Provenance predicate (D1).** In
  `managedDashboardExportSnapshot.ts`: add the pure per-control scope selector
  (`scopedOptionPages` or equivalent) beside `controlFor`, reusing
  `resolveRequestSlot` + `ManagedRequestSlot` + `managedGenerationSignature`.
  No behavior change yet (not wired).
  Verify: `npx vitest run src/features/dashboards/model/managedDashboardExportSnapshot.test.ts` still green.
- **U2 — Wire `captureLabels` to the predicate (D1/D2).** Replace the flat
  `[...market.options, ...structure.options]` with the per-control qualified set;
  keep `selectedValueLabel`'s order (current qualified label → row-option
  canonical value → `'(unavailable)'`) and pass the qualified set to
  `optionLabel`/`isEligibleSelection`.
  Verify: same focused test command; all existing label tests green.
- **U3 — Remove the display-page input (D3).** Delete
  `ManagedExportCaptureInput.options` and its doc; delete the two `options:` lines
  in `ManagedDashboardView.tsx` `exportCapture`; drop `options: …` from every
  fixture/consumer (`test/managedExportFixture.ts`, snapshot test,
  `inspectManagedChartPng.test.ts`, `useManagedDashboardPdfAction.test.tsx`,
  `useManagedChartPngAction.ports.test.ts`).
  Verify: focused snapshot test + `npx vitest run src/features/dashboards`
  (compile-level proof that no consumer references the field).
- **U4 — Test additions (D4).** Add the stale-generation, cross-scope,
  unavailable-for-non-row, canonical-Theiss-selection, and invariant cases to
  `managedDashboardExportSnapshot.test.ts`.
  Verify: focused snapshot test.
- **U5 — Gates.** `.\Makefile.ps1 fe-lint`; `cd frontend; npm run build`;
  optional broader `npx vitest run src/features/dashboards`.
- **U6 — Commit + task move.** Commit the two snapshot files + test; move
  `119-preserve-selected-export-labels.yaml` from `todo/` to `done/` with the
  `_DONE` suffix per the repo convention. Do **not** stage `.ai/plans/**` or
  `.codex/**`.

Parallelism: none of U1–U4 is independently parallelizable (all touch the same
module); U5 depends on U1–U4. Single implementor, sequential.

---

## 5. Verification commands

```powershell
# working dir: frontend  (host-native; libmagic not needed for the model test)
npx vitest run src/features/dashboards/model/managedDashboardExportSnapshot.test.ts
# broader export/dashboard scope
npx vitest run src/features/dashboards
# repo lint + production build (per .kilo/rules/commands.md)
cd ..; .\Makefile.ps1 fe-lint
cd frontend; npm run build
```

Optional containerized alternative for the broader suite:
`.\Makefile.ps1 test-select -k managedDashboardExportSnapshot -v`.

---

## 6. Commit scope

Stage only:

- `frontend/src/features/dashboards/model/managedDashboardExportSnapshot.ts`
- `frontend/src/features/dashboards/model/managedDashboardExportSnapshot.test.ts`
- `frontend/src/features/dashboards/ui/managed/ManagedDashboardView.tsx`
  (only the `options:` removal, if U3 keeps removal in this commit)
- `frontend/src/test/managedExportFixture.ts` and the consumer tests touched by U3
- the task move `todo/119-…yaml` → `done/119-…yaml`

**Never stage** `.ai/plans/**` or `.codex/**` (owned by another agent).

---

## 7. Risks (highest first)

1. **Test blast radius of D3 removal.** Five+ fixture/consumer sites set
   `options:`. Missing one breaks the build; the `npx vitest run src/features/dashboards`
   sweep is the compile-level guard.
2. **Scope-ownership derivation for non-global controls.** `resolveRequestSlot`
   returns `null` for unsupported controls; the predicate must treat `null` as
   "no scope owner" and fall to `'(unavailable)'`, not silently read both
   responses. Verify against `theiss/filters.json` scopes.
3. **Over-generalizing D2 step 2.** The row-option canonical-value branch must
   stay gated on `isRowOptionControl` **and** qualified `validity.valid`
   evidence; loosening it to "any eligible value" reintroduces opaque-ID-as-label.
4. **Codex re-review of the predicate.** If Codex wants the rejection to be
   explicit (a negative test that a stale page is *rejected*, not just unused),
   U4's stale-generation test must assert the refusal path, not only the fallback.
5. **Snapshot-shape drift.** Any accidental change to `MANAGED_EXPORT_SNAPSHOT_VERSION`,
   raw IDs, complete labels or `validateIdentity` fails acceptance; the invariant
   tests in U4 guard this.

---

## 8. Agent notes

- Read-only planner: this file only; no source/test/config edits.
- The first patch is the floor; the delta is D1 (predicate), D2 (order on
  qualified evidence), D3 (remove input), D4 (tests).
- `optionLabel` currently takes a flat `OptionPage[]`; after U2 it should take
  the qualified set for one control. Keep the change minimal — no new
  abstraction beyond the scope predicate.
- Do not add an option-enumeration request on export (module header invariant).
- The view's `options:` removal is the only production-source change; keep it to
  those two lines.

---

## 9. Appendable progress log

- 2026-11-14 — Plan 54 created from the audit (D1–D5 resolved with code
  evidence). Implementor to start at U1.

---

## 10. Attributed discrepancies (not in scope of the code fix)

- Task YAML `files:` lists `ManagedDashboardView.tsx` `targets:
  [ManagedV2DashboardView]` but the first patch did not touch it; U3 will.
  `[DOC-UPDATE]`.
- Task `description:` still describes the HEAD control-title symptom; the
  working tree already prints the raw values. The residual is provenance.
  `[DOC-UPDATE]`.
- `_static_complete_values` returns only the single `default` for a measure
  control (`dashboard_query_service.py`); a latent label-evidence gap, not
  triggered by the Theiss `rating` control. Note only.
