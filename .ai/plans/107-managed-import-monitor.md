# Shared managed Import Monitor

Milestone `PA-ING-07`, objective `OBJ-025`. Follow [plan authoring](../../docs/00-overview/development-process.md#plan-authoring) and [execution batches](../../docs/00-overview/development-process.md#execution-batches).

## Intake and scope

Deliver a shared Import Monitor for dashboard packages from file selection through publication, confirmation or recovery.

The design source is [MKOBI_Import_Monitor_Design.zip](design/MKOBI_Import_Monitor_Design.zip), SHA-256 `3b0eff59d15d9fba55ccf41fc215262b8b6036a739805ec69b7e3bd43baaba3c`. Use the archive's `README.md`, `DESIGN.md`, `index.html` and nine captures for the UX. The prototype illustrates selected, transfer, preparation, publication, completion, preparation failure, filtered errors, overlap and mobile states. Demo timings, filenames, seeded rows and prototype navigation are illustrative.

Use the existing managed dialog entry for every dashboard package, including future packages. The unmanaged modal is an independent sequential legacy upload path, with a per-file job endpoint and no managed atomic batch evidence. Verify it through a regression smoke check. This work covers the monitor surface, including the result visible before the dialog closes. The dashboard success chip stays under batch 467.

## Architecture at the planning revision

Baseline `4c85cb7d`. The packaged dashboard host `ManagedDashboardActions` obtains its lane from `useManagedBatchLane` and opens `ManagedBatchUploadModal`. The modal observes the controller's immutable snapshot through `useSyncExternalStore`. The lane owns capabilities, admission, byte progress, bounded observation and write reconciliation. It calls the typed `ingestionBatchApi` surface, which reaches `ingestion_batches.batch_status` and `IngestionBatchService.status`. The service projects the authorized batch, loaded member rows and a database clock sample into Pydantic `BatchStatus`. Publication result and revision come from the authoritative settled snapshot. The host continues to refresh dashboard data once per published revision.

| Evidence | Implication |
| --- | --- |
| `ManagedBatchUploadModal` renders its draft list beside the `BatchProgress` member list. `BatchProgress` separates local transfer and server progress. | Project one table with stable row identity and separate transfer and preparation states. Replace overall bars with the timeline and retain localized measured transfer when available. |
| The create command starts admission before the sequential member uploads finish. The DB stage chain is observational and may report finalizing while the committed status is still preparing. | Show observed overlaps and gaps. Keep local transfer duration separate from server elapsed since creation. Indicate activity and elapsed during publication. Use neither a weighted percentage nor an ETA. |
| Members already have stable IDs, ordinal, counts, error and optional preparation timestamps. Live `BatchMemberStatus` lacks actual compressed bytes although the member ORM row can carry them. | Use local size for selected files. Demonstrate the draft-to-member identity join using the accepted mapping, including equal basenames. Use existing optional values when present. Terminal or restored size is unavailable unless sourced from observed bytes. |
| `BatchStatus` includes creation/finish times, stage spans, attempts, uploaded/prepared counters and a result. A terminal batch can have closed spans without a current stage. `resolveStagePresentation` currently falls back when current stage is absent. | Read terminal evidence independently of the active stage, preserve a frozen measured end and represent unsupported values as unavailable. Spans can describe the current attempt only. Keep waits separate and avoid double counting any finalization intervals before and after confirmation. |
| The lane already has authority and stale/paused/refused/unknown outcome handling. Restoration follows the existing session lane and can be partial. | Freeze active timers on stale evidence and resume from a new accepted snapshot. Show terminal detail on reopen or reload only when the current lane exposes the snapshot. Keep the same restoration reads and persistence. |
| `BatchStatus.overlap` and the observed generation/revision/digest tuple bind a confirmation to the report the user saw. | Preserve date-only notices, key-overlap confirmation, stale tuple recovery and Cancel, plus capability retry, Stop, unknown-write reconciliation, cleanup warnings and blank-cell diagnostics. |

[Managed upload contract](../../docs/07-frontend/upload-ui.md#managed-batch-dialog), [product-wide APPEND overlap contract](../../docs/03-processing/processing-api.md#the-append-overlap-contract-product-wide-standard), [dashboard interaction standard](../../docs/07-frontend/architecture.md#dashboard-interaction-standard-normative), and [THF-07 stage and timing contract](../../docs/03-processing/processing-api.md#managed-batch-stage-and-timing) constrain implementation.

## Archive requirements and findings

Each row qualifies an archive requirement with the relevant source section, current gap or constraint, and the disposition for this plan.

| ID and archive source | Requirement and gap | Disposition and owner |
| --- | --- | --- |
| IM-01, DESIGN §§1–3 and §5.1–2, §5.6 | Use one accessible, responsive monitor across packages with summary, stage timeline, one files table and diagnostics. The dialog currently presents both draft and reported lists. | New task 474, frontend implementor. |
| IM-02, DESIGN §§2, 4 and §5.2–3 | Measured status, progress and durations survive settlement and known restore. Current active-stage presentation drops completed timings when the stage clears. | New task 473, frontend implementor, after source proof in 472. |
| IM-03, DESIGN §§2, 4 and §5.3–4 | Report server-backed counters, per-file evidence, sizes and quality. Compressed size currently comes from a local draft file, while the status DTO omits stored observed size. | New task 473, frontend implementor, after source proof in 472. |
| IM-04, DESIGN §§2 and 4 | Provide summary and copyable operational diagnostics bounded to approved metadata, with waiting called out separately. Current notice details may carry diagnostic values that must stay out of copied data. | New task 473, frontend implementor, with presentation in 474. |
| IM-05, DESIGN §§2–4 and §5.2, §5.5–6 | Preserve all callable selection and recovery controls, distinguish batch and file failures, and use real APPEND review. Reuse current MUI theme, interaction primitives and accessible behavior. | New task 474, frontend implementor. |
| IM-06, DESIGN §§4–5 | Prove parity, frozen evidence, no new reads/scans and usable desktop and narrow layouts across real states. Existing 359 proves stage/log correlation, which is a different acceptance outcome. | New task 475, independent validator. |

## Design and compatibility

Project one typed display model at the existing managed presentation boundary. The controller remains the owner of draft identity, accepted snapshots, observation and commands. This leaves a second presentation consumer able to use the same evidence without rerunning admissions or reads. The trade-off is that restored snapshots can expose fewer values than a live client with the selected files. Unknown values are rendered as unavailable. Task 472 tests a frontend-only projection first. The sole candidate contract addition is optional observed compressed bytes from the member rows already loaded for status; adding this field must preserve schema compatibility and the SQL read count. Missing observations remain nullable. Keep available terminal counts, revision and frozen times on the same shared surface.

Use the server's received count, and distinguish selected bytes, measured received bytes and an incomplete total. Use eligible and excluded portions only with a confirmed nonzero source count and keep aggregate rows separate. Show currently observed facts during failure, with Prepared distinct from Imported. Permit elapsed or a local measured indicator for applicable operations. The performance scale compares measured lengths and names the longest measured stage. Keep action-required wait distinct. Copy diagnostics through a fixed allowlist; raw filenames, paths, source rows, sample values, raw error text, authentication and report tokens stay out of the payload.

The archive's performance examples motivate the display. Additional publication instrumentation, storage, migrations, separate per-file polling, additional reads or scans, write replay, pipeline changes and chart changes are outside this cycle. The existing atomic publication and explicit APPEND authority stay at their current owners. Preserve any established dashboard refresh, failure and Reset recovery. Test the package-independent entry with Theiss and a second package fixture.

## Dispatch and split rationale

The design is one product outcome. The research gate and its dependent implementation and verification are members of batch 471. Task 472 isolates the evidence and resolves applicability before the status or UI boundary changes. Task 473 isolates the typed seam and its oracle from the MUI layout. Task 474 owns rendering and operator controls, including the superseding upload UI document. Task 475 independently verifies integration and live request budgets across both implementation slices.

Parent 467 is the external prerequisite for 471. Task 469 and task 474 both edit `docs/07-frontend/upload-ui.md`; finish the chip batch first to serialize that document and preserve its resolved feedback policy. Task 359 remains a separate timing/log verification. Closed tasks 350–352 introduced the observed stages and their display and log correlation. This redesign addresses the unified monitor and terminal presentation gaps beyond those deliveries. It neither changes their telemetry lifecycle nor duplicates their log verification.

```mermaid
flowchart LR
    Chip["467 · tech lead · done"] --> Batch["471 · tech lead · in-progress"]
    Research["472 · researcher · pending"] --> Projection["473 · frontend-implementor · pending"]
    Projection --> Surface["474 · frontend-implementor · pending"]
    Surface --> Verify["475 · independent-validator · pending"]
    classDef task fill:#cfe8ff,stroke:#2f6f9f,stroke-width:1px,color:#000000
    class Chip,Batch,Research,Projection,Surface,Verify task
```

Solid arrows are task prerequisites. Batch membership comes from the task records.

## Documentation and acceptance

Update [Upload UI](../../docs/07-frontend/upload-ui.md) in 474, including the unified presentation and terminal/failure behavior, and record the scoped presentation successor to `THF-07` in the [decision register](../../docs/00-overview/decision-register.md) before acceptance. Task 473 changes the [Processing API](../../docs/03-processing/processing-api.md) only if the optional field ships. Research and independent verification contribute evidence.

After independent acceptance of parent 467, the Tech Lead clears the milestone blocker and dispatches 471, then its researcher runs 472. A favorable verdict and complete residual dispositions release 473 under the research gate rules. Task 474 follows 473, then the independent validator runs 475 and records one integrated report pinned to the tested revision. The report maps every parent and objective criterion to callable results, matched before/after HTTP and SQL counts, zero monitor-added source scans, and rendered checks. Compare the same fixture, accepted lane settings and deterministic snapshot and read schedule. Include command/filter parity without browser automation and use browser evidence for visual behavior.

No product decision is pending at intake. Scope and the accepted archive support the planning operation. The telemetry availability verdict belongs to 472; release stays subject to that recorded result. A standalone implementation task for new publication instrumentation and direct dispatch of members were refused because they fall outside this design outcome and its integrated acceptance boundary.

## Research gate 472 outcome and REPLAN adjustments

REPLAN recorded 2026-12-16 after task 472 returned **`go-with-changes`** at revision `9c01174a736bbec6c627702ba48a8ea27a85113e` (code-identical to audit pin `1d0d7a0c...`). The signed report is `.ai/tmp/472/report.md` with fixtures under `.ai/tmp/472/`. The decisions and requirements above stand; the existing batch members were amended in place, no task id changed, and no new task was created.

| Adjustment | Owner | Recorded decision |
| --- | --- | --- |
| Optional measured stored bytes | 473 | Add the one optional, additive, nullable `BatchMemberStatus.compressed_bytes: int \| None = Field(default=None, ge=0)` mapped from the member row `IngestionBatchService.status` already loads. It adds 0 SQL statements, reads, scans, requests, storage or migrations; Pydantic, hand TypeScript mirror, `.ai/context/openapi.json` and generated `frontend/src/shared/api/generated/api.ts` update together. Null or absent renders unavailable (`—`), never 0; a stored-byte total appears only when every member has an observed value and stays distinct from the selected total. |
| Projection inputs and honest timing | 473 | Project over the accepted view plus retained draft/transfer ledger and observation snapshot; read terminal closed spans (`view.stages`, `createdAt`, `finishedAt`) independently of `view.stage`; freeze stale elapsed at `view.at`; treat `attempts` as the recorded claim count including the current claim and past-attempt timings as unavailable; preserved `confirmation_started_at` can merge a prior pause; no DB/client clock mixing; selected file sizes only while a `File` is retained. |
| Safe diagnostics allowlist | 473 (serializer), 474 (presentation) | Fixed allowlist over batch id, state, confirmed timing/spans, confirmed counters/result and stable codes; exclude filenames, `draftId` (embeds filename), `File`/sizes, blank-cell headers/samples, raw details/messages, overlap/load digests and tokens, business dates and scope/auth ids. |
| Render content and documented bounds | 474 | Stored versus selected bytes with `—` fallback and complete-only totals; terminal spans/frozen durations/stale freeze; action-required wait separate from service time; allowlist-only copy; document in `docs/07-frontend/upload-ui.md` that the mounted lane and dialog hide/reopen expose the snapshot while a full page reload creates a new lane with no prior batch/draft/transfer detail; append a new scoped THF-07 successor row to `docs/00-overview/decision-register.md` without editing existing rows (THF-07 is a finding id, not a register row); leave the unmanaged legacy modal untouched. |
| Independent verification evidence | 475 | Pin the measured baselines and parity recipe: status SQL 6 SELECT admin (non-admin 7), capability SQL 9 SELECT admin (non-admin 10), zero added source/retained-aggregate scans, before/after request counts and a deterministic read/observation schedule, no write replay, one chart refresh per published revision; use the derived `theiss-small` fixture pattern (real `DashboardPackageService.apply`, monkeypatched `_load_definition`; managed create/upload/finalize proven) plus a package-independent frontend fixture, recording the absence of a second registered production package as a bound; cover terminal/stale/attempts/wait/restoration/diagnostics-exclusion and a separate legacy smoke including `managedDashboardFence.test.tsx`; the durable report under `.ai/tasks/validation/` maps parent 471 AC1–AC3 and OBJ-025/C1–C3. |
| Documentation coordination | 473, 448 | `docs/03-processing/processing-api.md` "Managed batch stage and timing" is shared with open task 448: 473's conditional edit includes the `compressed_bytes` provenance/unavailable semantics and the `attempts`/`stages` wording correction (attempts counts the current claim too) only when the field ships, serialized with 448 without taking its scope. |
| Host-path wording correction | plan and records | `ManagedDashboardView` owns `useManagedBatchLane` and injects the controller into `ManagedDashboardActions`, which opens `ManagedBatchUploadModal`; the entry remains package-independent. |

### Objective documentation obligation (OBJ-025)

- `docs/07-frontend/upload-ui.md` — replaced managed dialog presentation contract, states, diagnostics, recovery and the supported restoration boundary (task 474), preserving the THF-14 no-chip feedback policy.
- `docs/00-overview/decision-register.md` — append the scoped THF-07 successor row for managed presentation before acceptance (task 474).
- `docs/03-processing/processing-api.md` — optional `compressed_bytes` provenance/unavailable semantics and `attempts`/`stages` wording correction when the field ships (task 473, coordinated with open task 448).

The batch graph and order are unchanged: `467 → 471`; `472 → 473 → 474 → 475`. Handoff: the researcher closure of 472 records `research_verdict: go-with-changes` with one `residual_items` entry per material finding (IM-02, IM-03, IM-04, IM-06 and F-472-01 through F-472-05), and the amended requirements of 473, 474 and 475 require independent review before 473 is dispatched under the research gate rules.

## Validation 475 outcome and REPLAN adjustments

REPLAN recorded 2026-12-16 by the planner under Tech Lead delegation (`validate-implementation` / `implement-multiple-tasks`), carrying the signed independent verification report `.ai/tmp/475/report.md` and the batch audits under `.ai/tmp/audit-*.md`. The report is pinned to revision `ea59a1df0a0f98626bf721a35c421a4c8eef3347` and returns verdict **`REQUIRES REWORK`** on two blocking findings against the closed members 473 and 474. The accepted decisions above stand: adapt the archive with current MUI tokens and real observations; preserve APPEND confirmation authority, idempotency, atomic publication and DIA-1–DIA-4; keep the existing controller, dialog entry, capability read, writes and observation lifecycle; no new reads, scans, migrations or instrumentation; no requirement weakening. No task id is renumbered, no closed record (473, 474) is edited, and no parent field changes. The two findings are absorbed as new members inside batch 471 per the integrated-acceptance rule, and 475 remains the single independent verification.

### Findings and dispositions

| Finding | Severity | Source unit and observed seam | Disposition | Recorded decision |
| --- | --- | --- | --- | --- |
| F-475-01 | major (blocking) | 473 projection `frontend/src/features/upload/model/managedBatchState.ts` (`monitorUntimedStep`, terminal `awaiting_confirmation` insertion) and 474 rendering `ImportMonitorMetrics.tsx` / `ImportMonitorOverview.tsx` | New task 476, cited against closed 473 and 474 (their result is insufficient) | Only an actual open/active `awaiting_confirmation` step or observed confirmation wait span may carry `userWait`; skipped/pending steps must not. Action required renders only from `projection.actionRequired.active` (or a genuinely active wait with measured elapsed); user-wait text is suppressed on skipped steps. Terminal `completed`, `failed`, `cancelled` and `expired` views without confirmation wait become truthful and pinned by regression tests. |
| F-475-02 | major (blocking) | 474 UI `ImportMonitorOverview.tsx` summary `<dl>` (`Metric` wrapper) and `ImportFilesTable.tsx` scroll container (`import-files-scroll`) | New task 477, cited against closed 474 (its result is insufficient), serialized after 476 because both edit `ImportMonitorOverview.tsx` | Valid summary list markup with no `definition-list` violation; the files-table scroll container becomes keyboard-focusable (`tabIndex={0}`, accessible role/name, visible focus ring) so horizontal scrolling works at narrow widths even when the table is empty; markup/keyboard regression assertions added. |
| F-475-03 | advisory (non-blocking) | 474 rendering of the publication-indeterminate notice during `AWAITING_CONFIRMATION` and `Preparing files`; `docs/07-frontend/upload-ui.md` wording differs | Advisory only — no task and no requirement authored | Per the rule that an advisory never becomes a task without an owner decision. Any future alignment of wording/gating or the upload-ui wording needs an owner decision; it is not absorbed into 476 or 477. |

### Rework ordering and split rationale

- `474 → 476` (F-475-01): the projection and rendering truthfulness is a separate oracle from the accessibility markup; a reviewer can accept or reject each finding alone.
- `476 → 477` (F-475-02): both tasks edit `frontend/src/features/upload/ui/ImportMonitorOverview.tsx`, so they are serialized by `depends_on` even though their logic is independent; the shared file is named in both task records so the order survives a later replan.
- `474 → 475`, `476 → 475`, `477 → 475`: 475 stays open/pending and its `verifies` set is extended to `473, 474, 476, 477`, so integrated re-verification runs after both rework tasks and covers both findings. Its original acceptance criteria remain unchanged; an append-only amendment records the rerun obligation in `acceptance_evidence` and the edge changes in `depends_on`/`verifies`.
- No new parent, no new objective, no objective amendment: every new member names `OBJ-025`, a subset of parent 471's objectives, and the members together still cover it. No documentation task is authored because both reworks make implementation match the existing `docs/07-frontend/upload-ui.md` contract.

### Documentation obligations

- F-475-01 (task 476): `no_impact_reason` — `docs/07-frontend/upload-ui.md` already requires action-required/user wait to stay separate from measured service time and terminal settled evidence to be shown; the rework restores that contract.
- F-475-02 (task 477): `no_impact_reason` — `docs/07-frontend/upload-ui.md` already requires keyboard-accessible controls, accessible labelling and contained horizontal overflow at narrow widths; valid list markup and a focusable scroll region restore that contract.
- F-475-03 (advisory, no task): no documentation change is required unless an owner decides to align the publication-indeterminate wording/gating or the `upload-ui.md` wording on a future touch.
- The objective-level documentation obligations recorded above are unchanged (`docs/07-frontend/upload-ui.md`, `docs/00-overview/decision-register.md`, `docs/03-processing/processing-api.md`).

### Updated batch graph

```mermaid
flowchart LR
    Chip["467 · tech lead · done"] --> Batch["471 · tech lead · in-progress"]
    Research["472 · researcher · done"] --> Projection["473 · frontend-implementor · done"]
    Projection --> Surface["474 · frontend-implementor · done"]
    Surface --> Truth["476 · frontend-implementor · pending"]
    Truth --> A11y["477 · frontend-implementor · pending"]
    Surface --> Verify["475 · independent-validator · pending"]
    Truth --> Verify
    A11y --> Verify
    classDef task fill:#cfe8ff,stroke:#2f6f9f,stroke-width:1px,color:#000000
    class Chip,Batch,Research,Projection,Surface,Truth,A11y,Verify task
```

Solid arrows are `depends_on` prerequisites, prerequisite to dependent. Membership comes from the task records (`batch_parent: '471'`). No status column is kept in the plan tables.

### Next action

Dispatch 476 to the frontend implementor (Rework terminal monitor action-required truthfulness, F-475-01); when it closes `done`, dispatch 477 (Rework Import Monitor accessibility markup and keyboard focus, F-475-02); when both close `done`, re-dispatch the independent Validator on 475 to rerun integrated verification at the resulting pinned revision and refresh the durable report.
