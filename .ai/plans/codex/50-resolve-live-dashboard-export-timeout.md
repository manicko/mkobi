# Plan 50 — Resolve live dashboard PNG and PDF export timeouts (task 112)

Status: accepted by Codex
Owner: Codex for acceptance
Created: 2026-11-13
Source task: [112](../../tasks/done/112-resolve-live-dashboard-export-timeout_DONE.yaml)
Source audit: `.ai/tmp/audit-112.md` (Auditor, 2026-11-13T07:20:00Z)
Source research: `.ai/tmp/research-112-export-timeout.md` (Researcher, 2026-11-13T07:12:08Z)
Roadmap milestone: `DV2-4` — PNG and full-dashboard PDF

## 0. Directory and numbering confirmation

- **Plans directory**: `.ai/plans/codex/` is the correct location. The audit, the
  task `source_reference`, and `theiss-roadmap.md` all live here.
- **Number `50` is free.** Existing plans run `23 … 49` (plus
  `theiss-roadmap.md`); no `50` exists anywhere under `.ai/plans/`. Confirmed by
  directory listing. `49-b07-approval-readiness.md` is present and is the origin
  record.
- **Scope: exactly one task (112)** from `todo/` to `done/`. No other task is
  pulled in.
- **Roadmap alignment**: YAML `roadmap_milestone: DV2-4` agrees with the roadmap
  row, which cites `112-resolve-live-dashboard-export-timeout.yaml` and keeps the
  gate pair `G-EXPORT` / `G-PRESENTATION` **Codex-owned**. This plan's evidence
  feeds the `DV2-4` row but the plan **does not** close `DV2-4` or any gate.
- The original task YAML is **not** edited by this plan. Scope expansion is
  recorded as an attributed addendum in §9 only.

## 1. Verified premises (from audit + research, re-checked in source)

| Fact | Value | Where verified |
|---|---|---|
| Deadline constants | `MANAGED_EXPORT_JOBS = { png: 15_000, pdf: 30_000, total: 120_000 }` | `managedDashboardExport.ts` |
| Per-call clip | `remainingFor(context, adapterMs) = min(adapterMs, total − elapsed)` | `managedDashboardExport.ts` |
| Flat refusal | `boundary()` returns `jobRefusal('timeout')` for **both** per-call and cumulative expiry; no stage/index | `managedDashboardExport.ts` |
| PNG export viewport | `MANAGED_CHART_PNG_VIEWPORT = { width: 960, height: 540 }` | `useManagedChartPngAction.ts` |
| Stage resolution | **1920×1080** is the *browser/stage* viewport, **not** the export size | audit AC 1 + plan 48 |
| PDF path | `runPdf` iterates `drawablePositions(snapshot)` **sequentially**, then one `encode` under `remainingFor(pdf)` | `managedDashboardExport.ts` |
| Figure count | 11 charts in the Theiss V2 layout | `tests/dashboard_packages/fixtures/theiss_design_v2/layout.json` |
| Renderer deadline | renderer has **no** deadline; it awaits `document.fonts.ready` then `plotly.toImage(...)` | `managedChartExportRenderer.ts` |
| Stage driver | `tests/dashboard_packages/theiss_v2_browser_stage_driver.py`; project `mkobi-082-stage`, port band via `choose_port()`, `--lifetime-minutes` (default 120) | driver `_parser()` |
| Recorded identity (driver JSON) | `project`, `origin`, `bundle_sha256`, `owned`, `retained_v1`, `unmanaged`, `lifetime`, `teardown` | driver `main()` output |
| Teardown | `docker compose -p <project> -f <compose> down -v --remove-orphans` + `require_absent_network` | `stage.teardown_command`, driver `teardown()` |
| Inspectors | `npm run inspect:png` / `inspect:pdf` take a **file path** (provenance, not timing) | `frontend/package.json`, research §1.3 |
| Frontend gate commands | `fe-lint`, `fe-test`, `test`, `test-select` | `.kilo/rules/commands.md` |

## 2. Execution order and dependency DAG

```
Gate 0 (re-stage) ──▶ Step 1 (instrument) ──▶ Step 2 (reproduce) ──▶ Step 3 (discriminate)
                                                       │
                            ┌──────────────────────────┴───────────────────┐
                            ▼                                               ▼
                  Step 4 (repair: Option C; A only if measured)   Step 5 (focused boundary test)
                            └──────────────────┬───────────────────┘
                                               ▼
                                    Step 6 (download + inspectors)
                                               ▼
                                    Step 7 (checks + done)
```

- **Strictly sequential between gates.** Gate 0 unblocks everything; Step 1
  (instrumentation) must land before Step 2 (reproduce), because criterion 1
  requires the reproduction to *name the failed stage* — the current flat
  `timeout` cannot.
- **Steps 4 and 5 are one implementor change** (the repair and its boundary test
  are the same coherent deliverable); they are listed separately for review
  clarity but must not be split across two implementors.
- **`depends_on: ['082','084','085']`** all satisfied (082 accepted, 084/085
  inspectors). No new dependency is added.
- **At most 1 implementor agent at a time** (`.kilo/rules/commands.md`). All
  steps are serialized under that cap; no step is parallelizable with another.

## 3. Gate 0 — re-stage the pinned synthetic target (BLOCKER)

The audit's BLOCKER: no `mkobi-082-stage` exists (`docker ps -a --filter
name=mkobi-082` and `docker network ls --filter name=mkobi-082` are empty). The
observing preview was consumed and retired. **AC1 and AC3 cannot execute before
this gate passes.**

### 3.1 Exact command

From the repository root (PowerShell 7+):

```powershell
uv run python -m tests.dashboard_packages.theiss_v2_browser_stage_driver `
  --workspace C:/py_dev/mkobi/.ai/tmp/112-live `
  --project mkobi-112-stage `
  --lifetime-minutes 120
```

- `--workspace` is a **fresh, owned** directory (`.ai/tmp/112-live`) so this run
  never collides with the retired `082-live` records.
- `--project mkobi-112-stage` is the run's own Compose project. `_require_project`
  validates the name; the start guard (`guard()`) refuses a second stage while an
  expired, unconsumed project still owns resources.
- `--port` is omitted; the driver picks a free port in its band via `_free_port` /
  `choose_port()` and derives db/redis ports. Record the resolved port from the
  driver's `origin` output.
- `--lifetime-minutes 120` = a **bounded** lifetime (driver default). This is the
  ceiling that must not be exceeded.
- **Retention is deliberate**: the driver leaves the project running and writes a
  handoff the reader consumes. Do **not** pass `--teardown` here; teardown is the
  owned cleanup at the end of Step 6 (see §3.4).

### 3.2 Identity that must be recorded

Capture the driver's stdout JSON verbatim into the task evidence record
(credentials in `.ai/tmp/112-live` are **excluded** from shared evidence, as in
plan 48 L5):

| Field | Meaning | Source |
|---|---|---|
| `origin` | the resolved preview origin (`http://127.0.0.1:<port>`) | driver JSON `origin` |
| `bundle_sha256` | SHA-256 of the served production bundle | driver JSON `bundle_sha256` |
| `app_image` image id | the running API image id (`sha256:…`) | `docker inspect` on the project's app service, or the 082 precedent (`sha256:a30effae…`, plan 48 L3) |
| `project` | `mkobi-112-stage` | driver JSON `project` |
| `lifetime` | the retention record (started/expiry) | driver JSON `lifetime` |
| `owned` / `retained_v1` / `unmanaged` routes | the served routes | driver JSON |

Also record the **stage resolution 1920×1080** as the browser viewport used for
the reproduction, and separately state that the PNG export itself is `960×540`
(§1) — the two must not be conflated in the record.

### 3.3 If re-staging fails

- The driver writes a `record_failure` handoff (same schema, `failed: true`) with
  a bounded lifetime, then raises. If it fails, the implementor **stops and
  marks the task BLOCKED** with the driver's failure record as evidence.
- **Forbidden:** fabricating reproduction, timing, or download evidence against a
  stage that never ran. There is no fallback "simulated stage" that satisfies AC1
  or AC3.
- Permitted fallback (reduces but does not satisfy AC1): proceed with Step 1
  (instrumentation) and Step 5 (the fake-clock boundary test), which need no
  stage, and explicitly record AC1/AC3 as **not executed** with the failure
  record attached.
- Recoverable causes worth one retry: a leftover expired project (the guard names
  it; retire it with that run's own `teardown_command`) or an occupied port
  (re-run with a different `--port`). Record the retry.

### 3.4 Owned teardown (end of Step 6)

The handoff JSON prints the exact `teardown` command. Execute it (or use the
driver's own `--teardown`/`--consume` path):

```powershell
# consume the handoff for THIS run, then retire it
uv run python -m tests.dashboard_packages.theiss_v2_browser_stage_driver `
  --workspace C:/py_dev/mkobi/.ai/tmp/112-live `
  --consume "task-112" --evidence "task 112 export timeout reproduction"
uv run python -m tests.dashboard_packages.theiss_v2_browser_stage_driver `
  --workspace C:/py_dev/mkobi/.ai/tmp/112-live `
  --project mkobi-112-stage --teardown
docker ps -a --filter "name=mkobi-112-stage"    # must be empty
docker network ls --filter "name=mkobi-112-stage"  # must be empty
```

Teardown is **ownership-scoped to this project only**; never run a global prune.
The empty `docker ps -a` / `docker network ls` output is the required teardown
proof for AC3.

## 4. Step 1 — Diagnostic instrumentation design (Option C, before any deadline change)

**No deadline is changed in this step.** This is the single highest-value change
and is what AC1 demands (a reproduction that *names the first stalled stage*
rather than one flat string).

### 4.1 Semantic units (anchors; no line numbers)

Surface: `frontend/src/features/dashboards/model/managedDashboardExport.ts`.

- `ManagedExportJobRefusal` — **append-only** field(s); extend the existing
  refusal shape, do **not** re-declare it. The base shape is
  `Omit<ManagedExportRefusal, 'reason'> & { reason: ManagedExportRefusalCode }`
  (verified). Add:
  - `stage: 'fontWait' | 'moduleLoad' | 'render' | 'encode'` (which phase),
  - `figureIndex: number` (which figure; `0` for a single PNG),
  - `deadline: 'per_call' | 'job_total'` (which bound fired).
- `boundary(context)` — currently returns `jobRefusal('timeout')` for both
  branches. It must distinguish the **per-call** branch from the **cumulative
  `total`** branch in the appended `deadline` field. Keep the existing
  `reason: 'timeout'` value and the existing message string unchanged
  (`'The export took too long and was stopped.'`) so no UI string contract moves.
- `remainingFor(context, adapterMs)` — keep the formula; the instrumentation
  records the **effective** budget (`remainingFor(png)`), not a new budget.
- `renderImage(...)` — the race with `deadlineSignal(remainingFor(png))` is where
  `stage: 'render'` / `figureIndex` originate on expiry.
- `runPdf(context)` — the sequential loop over `drawablePositions(snapshot)` is
  where the `job_total` branch and the current `figureIndex` are known.
- `runPng(context)` — the `figureIndex: 0` single-PNG case.

### 4.2 Payload shape (append-only, exactly one)

- Extend `ManagedExportJobRefusal` with the three **optional** fields above.
  Existing construction sites that omit them stay valid (a refactor of
  `jobRefusal` may add them; no caller signature changes).
- The reserved `reason` stays the union `ManagedExportJobRefusalReason`; the plan
  **does not** change the set of `reason` values in this step (only `reason` stays
  `'timeout'` while the new fields carry the discrimination). Whether to add a
  dedicated reason value is deferred to the repair decision (§6) so that the
  focused test can assert whichever the repair adopts.
- **No telemetry service, no new module, no exporter, no global.** The payload
  rides on the existing refusal object that the UI already routes through the
  shared `JOB_REFUSAL_MESSAGES` path.
- The instrumentation is **evidence-only** and must not alter control flow: the
  abort still fires at the same instant; only the *reported* identity changes.

### 4.3 Why this file (D1/D2 resolution input)

The audit's D1/D2: the value that most plausibly tripped (`total`, and the
clipping in `remainingFor`) lives in `managedDashboardExport.ts`, which is
**outside** the task's declared `files:`. The renderer has no deadline, so no
renderer change can move *when* the abort fires. This step therefore edits
`managedDashboardExport.ts` — the scope addendum in §9.

## 5. Step 2 — Reproduction at the stage resolution

On the Gate-0 stage, at **1920×1080** with the **11-figure synthetic fixture**
(`theiss_design_v2`):

1. Open the `owned` route from the handoff; confirm all 11 figures render (the
   082/plan-48 precedent).
2. Trigger the single-chart PNG export through the real UI action
   (`exportManagedChartPng`, the callable shared with the UI). Record:
   - browser identity (name/version/channel),
   - bundle SHA-256 and origin from Gate 0,
   - the chart (route + figure),
   - the **failing stage** (`stage` + `figureIndex` + `deadline` from Step 1),
   - the effective budget that fired (`remainingFor(png)` as recorded).
3. Trigger the full-dashboard PDF export. Record the same fields plus the
   first-`figureIndex` that hit `job_total`, if any.
4. **Phase timings** (research §1.2, User Timing API only, no committed
   telemetry): read `performance.getEntriesByName('mkobi:font-await')`,
   the cold-chunk `resource` entry for `plotly` (`initiatorType === 'script'`),
   and per-figure `toImage` measures, plus the total job duration. Use
   `page.evaluate`-style injection with a one-off `PerformanceObserver`
   (`buffered: true`); nothing is committed to the repo.
5. **Second browser (criterion 1)** — required **only if the first browser alone
   reproduces**. The research (§0, §6, residual 5) found **no second browser
   declared in-repo** and **no Playwright config**. The plan therefore:
   - attempts a second supported browser **only if one is installed and
     available** on the host;
   - if none is available, **records this as a documented limitation** — an
     explicit "second-browser comparison not performed: no second supported
     browser available in this environment" line in the evidence, naming the
     browsers actually probed;
   - **never fabricates** a second-browser result or a browser identity.
   The acceptance text makes the second browser conditional; an honest
   unavailability note satisfies the *conditional* clause without inventing data.

**Deliverable of this step:** a reproduction record (.ai/tmp or the task evidence
file) with the identity block, the stage/figure/deadline triple, and the phase
timings — or an explicit BLOCKED/limitation statement.

## 6. Step 3 — Root-cause discrimination (evidence decides; no bound moves blind)

Two candidate mechanisms (research §3, §5):

| Candidate | Mechanism | Which bound | Discriminating measurement |
|---|---|---|---|
| **M1 — PNG** | single-chart PNG hits the **per-image 15 s** (`remainingFor(png)`) | `MANAGED_EXPORT_JOBS.png` / `per_call` | `t_success` (median warm `toImage`) ≪ 15 s ⇒ the stall is **not** `toImage` (font-await / module-load / main-thread); `deadline: 'per_call'` |
| **M2 — PDF** | 11-figure PDF hits the **cumulative 120 s** (`total`) | `MANAGED_EXPORT_JOBS.total` / `job_total` | `t_success × 11 > 120 s` (or the recorded `figureIndex` where `job_total` fired mid-loop) ⇒ sequential throughput vs the cumulative ceiling |

Decision rule:
- The Step-1 instrumentation is the **only** admissible discriminator: the
  recorded `deadline` + `stage` + `figureIndex`.
- **Forbidden:** changing `MANAGED_EXPORT_JOBS` (or any bound) **before** the
  instrumented evidence identifies which branch fired. AC2 forbids a
  deadline change without evidence; the plan enforces it as a hard gate.
- If M1 and M2 both appear (PNG timed out per-call **and** PDF timed out on
  `job_total`), treat them as **two mechanisms, two repairs** — do not collapse
  them into one change.

## 7. Step 4 — Repair decision (Option C default)

**Default: Option C (research §3.1/§5) — stage-identifying refusal + reserve-based
step budget, with the constants `png: 15_000`, `pdf: 30_000`, `total: 120_000`
UNCHANGED.**

Concretely, in `managedDashboardExport.ts`:
- keep the three constants exactly as they are;
- derive the per-step budget from the *remaining work* rather than a flat clip:
  `budget_i = clamp(remaining − (n_remaining − 1) × RESERVE, MIN_STEP, MANAGED_EXPORT_JOBS.png)`
  so a later figure cannot be silently starved to a near-zero budget and then
  reported as a plain "too long"; a starved step refuses with a **stage-specific**
  reason/value plus `figureIndex`, not the bare `timeout`;
- attach `stage` / `figureIndex` / `deadline` to the refusal (Step 1 already adds
  the fields; the repair makes the budget honest).

**Conditional: Option A (research §2.3/§5) — bounded `awaitFonts` in
`managedChartExportRenderer.ts` — ONLY IF the measured `fontWait` phase from
Step 2 is material** (i.e. the `mkobi:font-await` measure is a dominant fraction
of the failing call, per §6's discriminator). Option A is: skip the await when
`document.fonts.size === 0`, otherwise `Promise.race([document.fonts.ready,
timeout(FONT_READY_MS)])`. It removes a documented hang class (§2.2) without
widening any bound, and it is **~4 lines in one function**.

**Rejected alternatives (recorded with reasons):**
- **Raise the deadlines** (`png`/`pdf`/`total` up). Rejected: a repair made
  before evidence exists; AC2 forbids it; the research shows `total` is a product
  promise, not a tunable.
- **Renderer-only fix** (change only `managedChartExportRenderer.ts`). Rejected:
  the renderer has **no deadline**, so it cannot change when the abort fires
  (research §5); it cannot fix the 11-figure cumulative case. Acceptance text
  ("trace the shared renderer") is half-right (audit D2) — the *slow work* is in
  the renderer, but the *abort decision* is in the orchestrator.
- **Option B2** (render at 1× / reduce pixels): rejected — changes delivered
  output quality, violates the fixed `2×` contract
  (`MANAGED_CHART_IMAGE_SCALE`); needs product sign-off, not "smallest".
- **Option B1** (`imageDataOnly: true`): rejected — a no-op (research §5/B1).
- **Option B3** (`requestIdleCallback` pre-warm): a **diagnostic control only**,
  never the repair (research §5/B3).
- **Option D** (progress-based extension + stall watchdog): rejected as
  overengineering for this task; needs a stall detector and a new UI state
  (research §3 table (d)).

**After the repair, re-measure** (Step 2 procedure) and confirm the bound is
honest. If the repaired per-figure median × 11 still exceeds 120 s **with
margin**, that is a **separate, evidence-backed decision** (Option B2 or splitting
the PDF work) and is **out of scope** for 112 — record it as a follow-up, do not
change the constant.

## 8. Step 5 — Focused boundary test

**Location (research §6.1): new sibling file
`frontend/src/features/dashboards/model/managedDashboardExport.deadlines.test.ts`.**
The existing `describe('deadlines')` lives in
`managedDashboardExport.test.ts` (962 lines); a boundary contract is a distinct
concern and the `SUITE_TIMEOUT_MS` there presupposes artifact-building cases. Do
**not** put it in `managedChartExportRenderer.test.ts` — that file has **no
clock** (fake Plotly only). Import or reuse the existing `harness()`, `pngInput`,
`pdfInput`, `completePdfRun` fixtures from the sibling module.

**Fake renderer + injected clock; no browser; no fake-Plotly substitution.**
(`advanceTimersByTimeAsync` is the vitest clock; never assert wall-clock ms —
assert the *branch* and *stage*.)

### 8.1 Exact contracts the test must assert

**Contract 1 — sequential PDF reaches the cumulative boundary.**
- Build the 5-position fixture from `managedDashboardExport.test.ts`.
- `harness()` with a deferred `render` resolved only when the test advances the
  clock; for each figure `k`, resolve after `advance(t_k)` where
  `Σ t_k > MANAGED_EXPORT_JOBS.total` but **every `t_k < MANAGED_EXPORT_JOBS.png`**.
- Assert **all**:
  1. `result.ok === false`;
  2. `result.reason` is the stage-specific value (e.g. `render_step_timeout` or
     `job_timeout`) — **not** the bare `timeout`;
  3. `result.stage === 'render'` and `result.figureIndex === k` (the first figure
     that hit the cumulative branch);
  4. the renderer was **not called for figures after `k`** (no wasted work; the
     refusal happened at the *loop* boundary, not inside `renderImage`);
  5. `commands.isBusy()` stays `true` until the in-flight adapter promise
     settles (the existing "slot release" contract) — the repair must not
     regress it.

**Contract 2 — single PNG hits the per-image boundary at exactly 15 000.**
- Advance by **exactly `MANAGED_EXPORT_JOBS.png` (15_000)** and assert:
  - the render-deadline reason;
  - `stage === 'render'`;
  - `figureIndex === 0`;
  - **exactly one** render call.

**Contract 3 — no later render after refusal** (also enforced by 8.1.4 above;
listed as its own assertion so a regression in the loop order fails loudly).

**Contract 4 — busy-until-settle** (existing `single in-flight reservation` /
`slot release` behaviour) is re-asserted against the new boundary path.

### 8.2 Negative control (required)

The new test must **fail against the pre-repair artifact** (the flat `timeout`
with no stage/figure fields) and pass after the repair. The implementor runs it
against `HEAD^` / the pre-change tree and records that it fails, per the plan-46
precedent (107's "11 new tests fail on the pre-fix artifact").

### 8.3 Explicitly out of scope

- A real-browser/Playwright timing test — **no** Playwright exists in-repo
  (research §0, §6.3). A timed stage run is **evidence**, not a CI gate, and must
  not be added as a flaky test.
- Asserting `toImage` wall time in the unit test — the injected clock is the
  point.

## 9. Step 6 — Download + inspector verification (AC3)

1. From the built **production preview** on the Gate-0 stage, produce a **real
   PNG** download via the single-chart PNG action, and write the bytes to disk
   (e.g. `.ai/tmp/112-artifacts/chart.png`).
2. Produce a **real full-dashboard PDF** download and write it to disk
   (`.ai/tmp/112-artifacts/dashboard.pdf`).
3. Run the existing **independent inspectors** on the captured files:

   ```powershell
   npm --prefix frontend run inspect:png -- --png .ai/tmp/112-artifacts/chart.png
   npm --prefix frontend run inspect:pdf -- .ai/tmp/112-artifacts/dashboard.pdf
   ```

   (Both inspectors take a path; they verify **provenance** — signature, iTXt
   snapshot, Poppler text — **not** timing. Timing evidence is the Step-2 Phase
   measures.)
4. Record for each artifact: identity (bundle SHA-256, origin, image id),
   duration (produce time + inspector result), outcome (pass/fail + key
   assertions), and the **owned cleanup** (§3.4 teardown proof).
5. **Hand-off boundary:** `G-EXPORT` and `G-PRESENTATION` stay **Codex-owned**.
   This plan supplies evidence to the `DV2-4` row; it does **not** assert the gate
   verdict. The final "download, geometry and typography acceptance" belongs to
   Codex after `G-PRESENTATION`.

## 10. Step 7 — Checks

From `.kilo/rules/commands.md`:

- **Frontend lint** (host-native): `.\Makefile.ps1 fe-lint`
- **Frontend tests** (host-native): `.\Makefile.ps1 fe-test`
- **Focused new test** (host-native, no coverage):
  `npm --prefix frontend run test -- managedDashboardExport.deadlines` (vitest
  run of the new sibling module).
- **Stage run** (host-native): the Gate-0 driver command (§3.1) and the
  production preview (`npm --prefix frontend run build`, then
  `npm --prefix frontend run preview`) used for AC3.
- **Backend gate:** `.\Makefile.ps1 test-select` is **NOT** run — this task
  touches no Python. If, unexpectedly, a Python file enters the change, the
  implementor must stop and re-plan (it would contradict the task's frontend
  scope).

No `.\Makefile.ps1 test` full-suite run is required by this task's evidence
(the change is frontend-only; `fe-test` is the frontend gate). If the implementor
prefers the containerized full gate for confidence, it is optional, not required.

## 11. Step 8 — Definition of done

Common (per plan-46 precedent):
- Move the task YAML `todo/` → `done/` as
  `112-resolve-live-dashboard-export-timeout_DONE.yaml`, **unchanged in content**
  except its `status`.
- **One conventional commit**, **task-related files only** (never commit other
  agents' in-flight changes). Include the optional scope addendum resolution
  (§12) in the commit body.
- No scope creep beyond §7/§12.

Evidence attached to the `DV2-4` row:
1. **Staging identity** — origin, bundle SHA-256, image id, project, lifetime
   (Gate 0 JSON).
2. **Reproduction record** — stage resolution 1920×1080, the 11-figure fixture,
   recorded `stage`/`figureIndex`/`deadline`, phase timings, and the
   second-browser limitation note (or result).
3. **Instrumentation output** — the stage-identifying refusal payload from the
   reproduction.
4. **The focused test** — new sibling file, contracts 1–4, plus the negative
   control (fails pre-repair).
5. **Inspector output** — `inspect:png` / `inspect:pdf` results on the captured
   artifacts.
6. **Teardown proof** — empty `docker ps -a` / `docker network ls` for
   `mkobi-112-stage`.

This plan does **not** close `DV2-4`; it provides the evidence Codex needs for the
`G-EXPORT` verdict.

## 12. Risks and mitigations

| Risk | Mitigation |
|---|---|
| **Stage re-creation failure** | Gate 0 is hard; on failure mark BLOCKED with the driver's `record_failure` record. Fallback: Steps 1 + 5 only, AC1/AC3 recorded as not executed. One retry for a recoverable cause (stale project / occupied port). |
| **Browser unavailability** | Second browser is conditional; record an honest "not performed: no second supported browser available" limitation. Never fabricate. |
| **Evidence leakage** | Credentials/labels live in `.ai/tmp/112-live`, excluded from shared evidence (plan-48 L5 precedent). The shared record carries only origin/bundle/hash/image id/durations/outcomes. |
| **Scope creep** | The repair is limited to Option C (+ A only if measured); every other option is explicitly rejected with reasons (§7). B2/output-changing work is out of scope without product sign-off. |
| **Weakening the deadline to "make it pass"** | Forbidden by AC2 and by §6's hard gate: no bound changes before the instrumented evidence identifies the branch; constants stay at 15 000/30 000/120 000 by default; any later widening is a separate evidence-backed decision. |
| **Flaky timing in tests** | The boundary test uses the injected clock and asserts **branch + stage**, never wall-clock ms. No browser timing test is added to CI. |
| **D1 scope discrepancy** | Resolved by the attributed addendum (§13) — the fix touches `managedDashboardExport.ts`, outside the declared `files:`; the task YAML is **not** edited. |

## 13. Attributed addendum notes

> Addendum (Planner, 2026-11-13) — **D1: scope addendum — `managedDashboardExport.ts`
> enters scope.** Task 112's declared `files:` list only
> `frontend/src/features/dashboards/ui/charts/managedChartExportRenderer.ts` and
> its test. The audit (D1/D2) and research (§5) both establish that the **deadline
> and the flat refusal live in
> `frontend/src/features/dashboards/model/managedDashboardExport.ts`** (`MANAGED_EXPORT_JOBS`,
> `remainingFor`, `boundary`, `renderImage`, `runPdf`, `runPng`,
> `ManagedExportJobRefusal`), and that the renderer has **no deadline at all**.
> The smallest correct repair (Option C) and the focused boundary test therefore
> belong to `managedDashboardExport.ts` and its sibling test. **This plan extends
> task 112's working scope to include `managedDashboardExport.ts` and the new
> `managedDashboardExport.deadlines.test.ts`.** The original task YAML is **not**
> modified by this plan; this addendum is the record of the scope decision.

> Addendum (Planner, 2026-11-13) — **AC2 wording vs code reality (D2).** The task
> says "trace the shared renderer before adjusting any deadline". The *slow work*
> is in the renderer, but the *decision to abort* is in the orchestrator; a
> renderer-only change cannot move the abort (research §5, audit D2). "Preserve
> current bounds, snapshot authority and the callable command shared with the UI"
> is honored: `MANAGED_EXPORT_JOBS` values are preserved by default,
> `captureManagedExportSnapshot` is untouched, and
> `createManagedExportCommands` / `exportManagedChartPng` /
> `exportManagedDashboardPdf` keep their signatures.

> Addendum (Planner, 2026-11-13) — **D4/D5 note.** The inspectors are path-based
> CLIs, so AC3 requires first writing a real download to disk, then running the
> CLI on it (research §1.3, audit D4). The focused test's correct home is a new
> sibling `deadlines` test because `managedDashboardExport.test.ts`'s "deadlines"
> describe block is the only place with a clock and the renderer test has none
> (research §6.1, audit D5).

> Addendum (Tech Lead, 2026-11-13) — **second scope addendum: the production
> export port enters scope.** The reproduction proved the timeout root cause and
> the fix is committed (`e4df270a`), but AC3's full-dashboard PDF remains
> impossible for a separate, pre-existing reason discovered by this task:
> `createProductionPorts` in
> `frontend/src/features/dashboards/ui/managed/useManagedChartPngAction.ts`
> stores the frozen snapshot in `pending` and clears it inside `render`, so the
> port serves exactly one render. `runPdf` renders one image per drawable figure
> (eleven on the live layout), so the second figure throws
> `The export snapshot was not frozen for this render.` and the job fails with
> `render_failed` — deterministically, in `HEAD` as well, and not a timing
> failure (all eleven figures render standalone in 133–607 ms; evidence in
> `.ai/tmp/112-live/evidence/REPORT.md` §5).
>
> Decision: **extend scope to the production port**, because AC3 cannot be met
> otherwise and the defect is in the same export path this task owns. The
> smallest compliant repair is to keep the captured snapshot until the next
> `capture` call instead of consuming it on the first `render`. The global
> reservation (`isBusy`) already serializes jobs, so a later job always starts
> with its own `capture`; `boundary()` continues to enforce authority and
> staleness around every render. No deadline value, snapshot projection,
> renderer port signature or callable command changes.
>
> The port factory is exported for a focused regression test at the
> port/orchestrator seam: one capture followed by N renders must succeed (N =
> the fixture's drawable figures), with a valid PNG data URL and a fake encoder.
> The test must fail on the pre-fix port (`render_failed` on the second render)
> and pass after the lifetime change. This addendum is the record of the scope
> decision; the original task YAML is **not** edited.

> Addendum (Tech Lead, 2026-11-13) — **task 112 completion is two-phase.** Commit
> `e4df270a` resolved the timeout (AC1/AC2 evidence and the PNG half of AC3) and
> moved the task to `done/` while the PDF half remained blocked. The follow-up
> commit that fixes the production port must carry the PDF download +
> `inspect:pdf` evidence and an `evidence_addendum` in the DONE YAML recording
> the two phases. The task YAML itself stays unchanged.

> Addendum (Tech Lead, 2026-11-13) — **third wiring defect: the captured binding
> never reaches the PDF encoder.** With the snapshot lifetime fixed
> (`ab68757e`), the PDF now renders all eleven figures but still fails at encode:
> `dashboardPdfPort` calls `encoder.encode({ ...request, charts })` and
> `planFromSnapshot` returns `null` when `binding` is absent, so the job ends as
> `encode_failed` ("The export file could not be written."). The binding is
> already present in `ManagedExportCaptureInput.binding`; it is per-dashboard and
> only known at capture time, so it must follow the same capture-scoped lifetime
> as the frozen snapshot. Authorized repair: `createProductionPorts` remembers
> the captured binding and hands it to the encode port (explicit second argument
> or an equivalent typed seam — do not widen the public `ManagedExportPorts`
> contract and do not add the binding to the serialized snapshot). The port test
> must assert the encoder receives the capture's binding, and the live run must
> produce the real full-dashboard PDF for `inspect:pdf`. This is the same file
> and the same scope decision as the snapshot-lifetime addendum above.

## 14. Agent assignment

| Step | Agent | Reason (one line) |
|---|---|---|
| Gate 0 — re-stage target | **Implementor** | Operates the host-only driver, records identity, owns teardown — a run, not a code change, but it is the implementor's precondition. |
| Step 1 — instrumentation (Option C fields) | **Implementor** | Code change to the shared export module (`managedDashboardExport.ts`) — one implementor task. |
| Step 2 — reproduction on the stage | **Implementor** | Executes the reproduction and captures evidence; same owner as the instrumentation it depends on. |
| Step 3 — root-cause discrimination | **Implementor** | Reads the instrumentation output to pick the branch; a decision on evidence the implementor gathered. |
| Step 4 — repair (C; A if measured) | **Implementor** | Code change plus the boundary test — one coherent deliverable, not split. |
| Step 5 — focused boundary test | **Implementor** (same task) | The test is part of the same change; splitting would create a coupling seam. |
| Step 6 — download + inspectors | **Implementor** | Produces artifacts and runs the path-based inspectors; evidence collection. |
| Step 7 — checks | **Implementor** | Runs the frontend gates on the change. |
| Independent verification of AC evidence | **Validator** | Independent confirmation that the repair matches the instrumented branch, the boundary test fails pre-repair, and the artifacts are real — after implementation. |
| Gate verdict `G-EXPORT` / `G-PRESENTATION` | **Codex** (hand-off, not a dispatched agent here) | Kept Codex-owned per AC3 and the roadmap; this plan does not dispatch Codex. |
| `DV2-4` row update | **Codex** (hand-off) | Roadmap/verdict ownership; this plan only supplies evidence. |

- **Auditor: not required** for the implementation steps — the audit is complete
  and its findings are consumed here; no new audit surface appears.
- **Researcher: not required** — the research is complete and answers every open
  question this plan relies on; **no further Researcher unless a new open question
  appears** (e.g. if the reproduction reveals a mechanism outside the two
  candidates).
- **Validator: required once**, after Step 7, to independently confirm the
  evidence chain. No "just in case" agents added.

## 15. Agent notes log

- **Planner — 2026-11-13:** Plan 50 created from the 112 audit and research.
  Confirmed `.ai/plans/codex/` is the plans directory and `50` is free (existing
  run `23…49` + `theiss-roadmap.md`). Verified in source: deadline constants
  (`15_000`/`30_000`/`120_000`), `remainingFor` clipping, flat `boundary()`
  refusal, PNG export viewport `960×540` (distinct from the 1920×1080 *stage*
  resolution), sequential `runPdf` over `drawablePositions`, 11-chart
  `theiss_design_v2` layout, the driver's `--workspace/--project/--port/
  --lifetime-minutes` options and `down -v --remove-orphans` teardown, and the
  path-based inspectors. Recorded the D1 scope addendum (`managedDashboardExport.ts`
  enters scope). No task YAML modified.

- **Tech Lead — 2026-11-13:** Second scope addendum (§13): the snapshot lifetime
  inside `createProductionPorts`. Basis: the live stage rendered figure 0 and threw
  "The export snapshot was not frozen for this render." on figure 1, with all eleven
  figures rendering standalone in 133–607 ms, so the fault was the port's single-shot
  slot, not timing. Scope: that file plus the seam test; deadlines, the snapshot
  projection, the renderer port signature and the callable command stay unchanged.
  Implemented in `ab68757e` (`fix(dashboard): keep the export snapshot for every
  render of a job`), which also exported `createProductionPorts` for the seam test
  and added `useManagedChartPngAction.ports.test.ts`.

- **Tech Lead — 2026-11-13:** Third scope addendum (§13): the captured binding in
  the PDF encode path. Basis: with the snapshot fixed, all eleven figures rendered
  and the encode port still failed, because `dashboardPdfPort` never passed the
  trusted binding and `planFromSnapshot` returns `null` without it
  (`plan_refused` → `encode_failed`). Scope: the same file; a private
  `ProductionPdfEncoder(request, binding)` seam so the public
  `ManagedExportPorts` contract and the serialized snapshot stay untouched.
  Implemented in `7b87bcd0` (`fix(dashboard): hand the captured binding to the PDF
  encoder`); AC3 artifacts then passed both inspectors on bundle `477794f0…`.

- **Accepted edge note (advisory 6, task 112 validation) — 2026-11-13:** the port
  remembers the binding and snapshot for the current capture. A hot module reload
  *between* a capture and its encode creates a fresh module whose memory is empty,
  so that encode fails loudly with "The export binding was not captured for this
  encode." (or the snapshot equivalent) instead of encoding stale data. Accepted as
  documented: the shared reservation plus capture-first invariant cover a single
  page load, and a reload mid-export is a development-only event that surfaces as
  a visible refusal. If it ever matters operationally, the follow-up is a
  `capture.fingerprint` check in the encode guard, not a longer lifetime.

- **Tech Lead — 2026-11-13:** Task 112 closed. Validator verdict **PASS**
  (`.ai/tmp/validation-112.md`), no required fixes; advisories 1–3 and 5 closed in
  `cb947264`, advisory 4 retracted as a validator misread, advisory 6 accepted
  above. Accepted commits: `e4df270a` (raw-clock admission), `ab68757e` (snapshot
  lifetime), `7b87bcd0` (binding handoff), `cb947264` (guard assertions + notes).
  Final evidence: PDF 6 949 610 B / 11 pages / A3 landscape, `inspect:pdf` 9/9
  checks; PNG 278 764 B / 1920×1080, `inspect:png` pass; bundle `477794f0…`; stage
  `mkobi-082-112-final2` torn down with no leftovers. `DV2-4` and `G-EXPORT`
  remain Codex-owned — this plan closes no gate and authorises no release.
## Codex acceptance review

Codex accepted 112 on `d6207951`. The task archive still said `pending` after phase 3, so the accepted task record now says `done`. The reported first-figure failure was on the second render, after the first render consumed the captured snapshot. The three fixes address the raw clock comparison, per-job snapshot lifetime and missing encoder binding.

- **Export.** The independent review passed 250 focused tests. The existing inspectors reproduced a passing G01 PNG at 1920×1080 with matching chart and snapshot and a passing 11-page A3 PDF with nine checks. The fresh stage rebuilt the same bundle digest `477794f0dab06321b563cee01ba17d3acf82f2948f2a3e03f16a7b03e5fd518b`. Both browser downloads succeeded again on that stage. The fresh PDF also measured 11 A3 pages via `pdfinfo`. Development parity, the remaining edge-case artifacts, runtime bounds, authority loss and legacy export regression are Codex checks before `G-EXPORT` can pass.
- **Presentation and V1.** The structure year switched to 2024 and the market chart IDs stayed present. That observation does not establish unchanged market results. V1 `Cat Paging` with audience `A20-54` expanded from 100 to 200 brand options through the live API. The remaining interaction checks are in the [roadmap](theiss-roadmap.md).
- **Batch.** Two synthetic members reached the overlap warning on the real worker. Load published revision 2 and the UI showed 100% with 474 source rows, 466 eligible, eight excluded and 2,563 aggregate rows. The terminal view was confirmed through Refresh status. Canceling the reset confirmation returned to the dashboard, then confirming reset removed all V2 plots and the retained V1 still rendered 11 plots. Another 291 focused batch and dashboard tests passed. The live overlap Cancel, permission, uncertain writes and stale-read suppression still require separate browser evidence.
- **Cleanup.** Codex recorded consumption and removed the isolated `mkobi-082-codex112` project. The exact project label returned zero containers, volumes and networks afterward.
- **Candidate checks.** The complete covered frontend run passed all 1,192 tests in 75 files at `d6207951`. Coverage was 86.07% statements, 79.77% branches, 85.92% functions and 88.84% lines. An independent rollback replay on the same checkout verified resource identity, binding revisions 1→2→3 and both stale-generation 409 responses. The prepared-batch fence still relies on the earlier in-process evidence. The replay removed its owned containers, volumes, network and image tags.

### Workflow correction

The 082 handoff was previously staged separately from browser verification and retired unconsumed. The roadmap described Codex-owned presentation and V1 work as blocked while the driver and browser were available. The first B07 review then found a real export defect but left independent browser and batch checks as waits. Task 112 also reached the archive before its final artifact criterion, with `pending` left in the completed record. These were failures to distinguish who had the next action and to keep task delivery and gate acceptance current.

The existing roadmap now names the next Codex checks and records presentation, V1, export and batch as in progress. The validation skill requires Codex to trace each dependency branch, execute ready checks and consume expiring handoffs in the same session. DV2-5 still needs the same-candidate acceptance evidence from those gates. Codex owns 097, DeepSeek produces the wheel, role and sizing evidence, and Codex owns 098 after 047. The implementor delivered the Linux runner fix in [113](../../tasks/done/113-run-rollback-tests-in-linux-suite_DONE.yaml).
