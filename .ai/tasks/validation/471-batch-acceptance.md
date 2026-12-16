# Independent Validator acceptance report — execution batch parent 471 (OBJ-025, PA-ING-07)

**Report:** `.ai/tmp/acceptance-471.md`
**Task scope:** integrated acceptance of `type: batch` parent `471` ("Deliver the shared managed Import Monitor"), milestone `PA-ING-07`, objective `OBJ-025`, with members `472`–`477`.
**Validator:** independent Validator subagent, fresh session (read-only on source, tests, docs, task records, plans and Git; wrote only this report and scratch evidence under `.ai/tmp/acceptance-471/`).
**Date:** 2026-12-16
**Worktree:** `C:\py_dev\mkobi\.worktrees\glowing-knight` — branch `worktree/mkobi-glowing-knight-9f0c1763`
**Current base (`git rev-parse HEAD`):** `ddd3a3754353c481157ffb83159c605e04db047e` (`test(475, PA-ING-07): close shared managed Import Monitor verification (accepted with advisories)`)
**Tested/pinned acceptance revision:** `4422bc1dd457bfe9668a9305fe100ee4c4d11175` (`fix(477, PA-ING-07): make Import Monitor markup and table scroll accessible`)
**Prior validation revision (superseded `REQUIRES REWORK`):** `ea59a1df0a0f98626bf721a35c421a4c8eef3347`
**Cycle baseline pin:** `9c01174a736bbec6c627702ba48a8ea27a85113e` (research 472 baseline)

**Verdict: `ACCEPTED WITH ADVISORIES`**

**Explicit authorization: parent 471 `done` closure is AUTHORIZED on this evidence, with `closed_by: validator` (independent of the batch executor `tech-lead`).** The Implementor may record the lifecycle-only closure, move `.ai/tasks/todo/471-deliver-shared-managed-import-monitor.yaml` to `.ai/tasks/done/471-deliver-shared-managed-import-monitor_DONE.yaml`, and in the same commit re-render the `roadmap-tree` region of `docs/ROADMAP.md` and re-pin `LIVE_REGION_SHA256` in `tests/test_roadmap_render.py` (the `RENDER-PIN-STALE` rule). The parent's protected fields must remain byte-identical to the snapshot observed here: protected digest `c90fffb00fc19356e358777a5d38c72dd61c9ac28bc966a6094c362195117647`, record digest `ad7392e4b29e3d50017ef2f5eb41bad075383f6ea29f7502e35a211bb2ad7652`. No source, test, task, plan, doc or Git state was modified by this validator; no queue was moved and no task status was written.

---

## 1. Revision identity and delta from the tested pin

`git rev-parse HEAD` = `ddd3a3754353c481157ffb83159c605e04db047e`; `git status --porcelain` empty before and after all checks.

`git diff --name-status 4422bc1d...HEAD` contains exactly:

- `R071 .ai/tasks/todo/475-verify-shared-managed-import-monitor.yaml -> .ai/tasks/done/475-verify-shared-managed-import-monitor_DONE.yaml`
- `A .ai/tasks/validation/471-shared-managed-import-monitor.md`
- `M docs/ROADMAP.md`
- `M tests/test_roadmap_render.py`

Filtering out `.ai/**`, `docs/ROADMAP.md` and the `tests/test_roadmap_render.py` pin leaves **no changed source or test file**. Therefore the checked-out source/tests are identical to the tested revision `4422bc1d`; no re-base or re-run was required beyond the cheap read-only confirmations in section 6. The durable validation report `.ai/tasks/validation/471-shared-managed-import-monitor.md` is byte-identical to `.ai/tmp/475/rerun-report.md` (both SHA-256 `2b3a74f02c005a051b0f801482545c7e2c0e5b720660c3b26e71398f0123b683`, 46,836 bytes). The durable research report `.ai/research/472-verify-import-monitor-observation-sources.md` is byte-identical to `.ai/tmp/472/report.md` (both SHA-256 `fc60ec294380f8591b5a09e9b6d15924e3ea25d2eca64af7cf640f6f05816872`).

The proposed parent `closure.revision` is `ddd3a3754353c481157ffb83159c605e04db047e` (the base at which integrated acceptance is recorded, matching the precedent of closure revisions on batch parents `461`/`467`), while every evidence entry pins the tested revision `4422bc1dd457bfe9668a9305fe100ee4c4d11175`.

---

## 2. Batch shape, membership and terminal state

Parent record `.ai/tasks/todo/471-deliver-shared-managed-import-monitor.yaml`: `type: batch`, `status: in-progress`, `executor: tech-lead`, `objective: OBJ-025`, `roadmap_milestone: PA-ING-07`, `depends_on: ['467']`, AC1–AC3, `batch_context` with OBJ-025, constraints, findings IM-01–IM-06, decisions and expected evidence. `check_task_move.py snapshot` returned no collision (`record`/`protected` digests above).

Membership derived solely from `batch_parent: '471'` yields exactly six records, all in `.ai/tasks/done/`, all with `objective: OBJ-025`, `roadmap_milestone: PA-ING-07`, terminal `status: done`, complete `closure` blocks, and no open or cancelled member. No record in `todo/` carries `batch_parent: '471'`. External prerequisite `467` (`type: batch`) is `done` in `done/`; `_check_prerequisites` returned OK.

| Member | Type | Executor | Terminal / location | Closure actor | Revision field | Role in batch |
| --- | --- | --- | --- | --- | --- | --- |
| 472 | research | researcher | `done`, done/ | implementor | `9c01174a` baseline | Observation-sources gate; `research_verdict: go-with-changes`, 9 residual items |
| 473 | implementation | frontend-implementor | `done`, done/ | implementor | `f1faf7fb` base | Typed projection, optional nullable `compressed_bytes`, allowlist diagnostics, processing-api doc |
| 474 | implementation | frontend-implementor | `done`, done/ | implementor | `64fbf088` base | Shared Import Monitor UI, upload-ui doc, THF-15 row |
| 475 | verification | independent-validator | `done`, done/ | validator | `4422bc1d` tested pin | Independent rerun verification; `verifies: ['473','474','476','477']`; durable report |
| 476 | implementation | frontend-implementor | `done`, done/ | implementor | `316e1e8a` base | F-475-01 rework, committed at `3ca30369` |
| 477 | implementation | frontend-implementor | `done`, done/ | implementor | `3ca30369` base | F-475-02 rework, committed at `4422bc1d` |

**Research disposition (472):** `type: research`, `research_verdict: go-with-changes`; `source_findings` `IM-02`, `IM-03`, `IM-04`, `IM-06` are each present in `residual_items` with a non-empty `disposition` and owner, alongside `F-472-01` through `F-472-05` (all nine entries validated by the helper; no `BATCH-MEMBER-UNDISPOSED`). Residual dispositions map to existing members 473 (`IM-02`, `IM-03`, `IM-04`, `F-472-01`, `F-472-02`, `F-472-05`), 474 (`F-472-03`) and 475 (`IM-06`, `F-472-04`); none is undisposed.

**Independence check:** member 475 (`executor: independent-validator`) verifies 473, 474, 476 and 477 (all `executor: frontend-implementor`); every verified executor differs from the verifier executor, so `_verifier_findings` returns `[]`. Parent `471` `closed_by: validator` differs from its batch `executor: tech-lead` and is an acceptance role (`ACCEPTOR_ROLES`), so `_acceptance_actor_findings` returns `[]`. Member 475's closure actor is `validator`, consistent with an independent verification lane.

---

## 3. Integrated-acceptance helper simulation (read-only)

Scratch script `.ai/tmp/acceptance-471/simulate_closure.py` loads `check_task_move` from `.agents/skills/implement-multiple-tasks/scripts/check_task_move.py`, derives members from `.ai/tasks/` using `_task_documents`/`_batch_members`, builds a hypothetical copy of parent 471 with the proposed closure (section 4), and calls `closure_findings`. Output saved at `.ai/tmp/acceptance-471/simulation-output.txt`; no repository file was written.

Results:

- `closure_findings(hypothetical, index, root, during_move=False)`: `[]` (clean) — settles the `BATCH-MEMBER-REOPENED` rule too.
- `closure_findings(hypothetical, index, root, during_move=True)`: `[]` (clean) — the move-time code (`BATCH-MEMBER-OPEN`) passes.
- `_criterion_findings`: `[]` — AC1, AC2 and AC3 each matched exactly once by an evidence entry beginning literally `AC1:`, `AC2:`, `AC3:`.
- `_acceptance_actor_findings`: `[]` — `closed_by: validator` vs `executor: tech-lead`.
- `_validation_artefact_findings`: `[]` — the AC evidence entries name existing `.ai/tasks/validation/471-shared-managed-import-monitor.md` (parsed token exists on disk).
- `_member_disposition_findings` (per member): clean — 472 disposes `go-with-changes` with every source finding and mapping residual item; others are non-research/audit types.
- `_verifier_findings`: `[]` — independent executors as above.
- `_cancelled_member_findings`: `[]` — no member has `status: cancelled`.
- `_open_member_findings`: `[]` — all six members are in `done/` with terminal status.
- `_check_prerequisites`: OK (`depends_on: ['467']`, 467 status `done`).

---

## 4. Exact proposed parent 471 closure (ready for the Implementor)

Lifecycle-only mutation: set `status: done` and append/insert the `closure` block below; no other field may change (protected digest must stay `c90fffb00fc19356e358777a5d38c72dd61c9ac28bc966a6094c362195117647`). Do not alter `acceptance_criteria`, `batch_context`, `description`, `depends_on`, `documentation_impact`, or any other protected field.

```yaml
closure:
  state: done
  closed_by: validator
  closed_at: '2026-12-16'
  revision: ddd3a3754353c481157ffb83159c605e04db047e
  evidence:
    - >-
      AC1: accepted at 4422bc1dd457bfe9668a9305fe100ee4c4d11175: durable validation report
      .ai/tasks/validation/471-shared-managed-import-monitor.md (task 475, ACCEPTED WITH
      ADVISORIES; byte-identical to .ai/tmp/475/rerun-report.md, SHA-256
      2b3a74f02c005a051b0f801482545c7e2c0e5b720660c3b26e71398f0123b683) maps AC1-AC3 and
      OBJ-025 C1-C3. Rendered at 1440x900 and 390x844: one dialog, one
      table[aria-label="Import files"], one stage timeline and one summary across empty,
      11-file/long-name/duplicate draft, active early, awaiting confirmation, cancelled,
      failed and completed states; fresh axe-core 4.12.1 runs show no definition-list and
      no scrollable-region-focusable violation, labelled focusable scroll region with
      visible 2px focus ring and keyboard horizontal scroll at 390px; derived theiss-small
      real-service fixture and frontend package_key fixtures prove package independence.
    - >-
      AC2: accepted at 4422bc1dd457bfe9668a9305fe100ee4c4d11175: durable validation report
      .ai/tasks/validation/471-shared-managed-import-monitor.md maps rendered and callable
      evidence: terminal completed/failed without a confirmation pause show no Action
      required or User wait claim (F-475-01 resolved by 476 at
      3ca303696e3104ee4222f25e181cb506f5629ee4), active awaiting_confirmation measures user
      wait 1m07s distinct from 3s service time, cancelled after observed wait shows only the
      real 1m42s interval; terminal closed spans survive stage=null (probe 4 closed spans);
      stale freeze at view.at and attempts/mixed-confirmation-span caveat pinned by
      model/component tests; fixed-allowlist diagnostics payload excludes
      filename/draftId/actor/digest and renders date-overlap notice; restoration boundary
      rendered (mounted lane hide/reopen retains with 0 requests, full page reload yields a
      new empty lane with 1 capability GET).
    - >-
      AC3: accepted at 4422bc1dd457bfe9668a9305fe100ee4c4d11175: durable validation report
      .ai/tasks/validation/471-shared-managed-import-monitor.md parity tables at the tested
      pin: status seam 6 SELECT admin / 7 non-admin, capability 9 / 10, zero forbidden
      source or retained-aggregate scans (probe forbidden scans [] and 2 retained-scan
      guard tests passed); rendered network capability GET 1 on cache miss then 0 on
      hide/reopen and terminal reopen, create 1, sequential member PUT 1 per 1-file run,
      finalize 1, status GETs only by the observation schedule with no /members/* GET,
      Cancel 1, no write replay, one dashboard metadata GET and one package-query per
      published revision (0 for non-publishing runs); 97 backend tests, 295 managed
      frontend tests, 32 extra contract/monitor tests, 171 legacy tests, frontend build,
      config-check --contracts and fe-lint passed; controller/API/observation/persistence
      and legacy UploadModal/uploadApi/UnmanagedDashboardView have no diff from
      9c01174a736bbec6c627702ba48a8ea27a85113e.
    - >-
      Batch membership and terminals: members 472, 473, 474, 475, 476 and 477 all carry
      batch_parent '471', objective OBJ-025, milestone PA-ING-07, sit in .ai/tasks/done/
      with terminal status done and complete closure blocks; no member is open; no member
      is cancelled; external prerequisite 467 is done. Current base
      ddd3a3754353c481157ffb83159c605e04db047e differs from the tested pin
      4422bc1dd457bfe9668a9305fe100ee4c4d11175 only in .ai task/report files,
      docs/ROADMAP.md and the tests/test_roadmap_render.py pin (no source or test
      behaviour change).
    - >-
      Research disposition: member 472 (researcher) records research_verdict
      go-with-changes with residual items disposing source findings IM-02, IM-03, IM-04,
      IM-06 and F-472-01 through F-472-05 to tasks 473, 474 and 475; durable research
      report .ai/research/472-verify-import-monitor-observation-sources.md is
      byte-identical to the signed .ai/tmp/472/report.md (SHA-256
      fc60ec294380f8591b5a09e9b6d15924e3ea25d2eca64af7cf640f6f05816872).
    - >-
      Acceptance independence: member 475 (executor independent-validator) verifies
      members 473, 474, 476 and 477 (executor frontend-implementor), so every verifier
      differs from the verified executor; parent 471 closed_by validator differs from its
      batch executor tech-lead.
    - >-
      Documentation and decisions: docs/07-frontend/upload-ui.md matches the implemented
      shared monitor, supported states, diagnostics and mounted-lane/hide-reopen versus
      full-page-reload restoration boundary; THF-15 appended append-only to
      docs/00-overview/decision-register.md citing finding THF-07 with existing THF-06/THF-14
      and all other rows byte-identical (numstat 1 insertion, 0 deletions);
      docs/03-processing/processing-api.md matches compressed_bytes
      provenance/unavailable semantics and attempts/stages wording; legacy UploadModal.tsx,
      uploadApi.ts and UnmanagedDashboardView.tsx are untouched since cycle baseline
      9c01174a736bbec6c627702ba48a8ea27a85113e.
    - >-
      Advisories carried and bounds: F-475-03 publication-indeterminate wording/gating
      during early or awaiting states remains a recorded non-blocking advisory with owner
      tech-lead and no task authored; prior blocking findings F-475-01 and F-475-02 are
      resolved by 476 and 477; pre-existing axe color-contrast (header Admin button) and
      heading-order (dropzone h6) violations are unchanged baseline; bounds recorded in the
      durable report include no second registered production package (TRUSTED_PACKAGES
      holds only theiss), no live transfer/publication fault injection, 11-file upload not
      rerun end-to-end in the rerun, no live expired/cancelled-without-wait view, clipboard
      success unproven in headless browser, and focused test selections only. Findings hold
      only at their observed revision.
```

The strings above are the exact strings passed to the simulated `closure_findings` check (folded only by YAML line wrapping); each of AC1/AC2/AC3 begins with the required `AC<n>:` prefix followed by non-empty evidence, and the durable report path is unadorned and resolves to an existing file.

---

## 5. Effective criteria and objective mapping at the pinned revision

Durable report: `.ai/tasks/validation/471-shared-managed-import-monitor.md` (task 475, rerun after rework 476/477), verified verdict `ACCEPTED WITH ADVISORIES` at `4422bc1d`. I re-read the report and spot-checked its load-bearing artefacts directly under `.ai/tmp/475/rerun/` (see section 6).

| Position | Requirement (summary) | Independent verification at `4422bc1d` | Result |
| --- | --- | --- | --- |
| Parent 471 AC1 | One package-independent, accessible import surface with one table and one stage timeline across the operator journey | Rendered one dialog, one `table[aria-label="Import files"]`, one `Stages` timeline and one summary across empty, 11-file/long-name/duplicate draft, active early, awaiting confirmation, cancelled, failed and completed states; fresh axe JSON has only pre-existing `color-contrast` (1 node) and `heading-order` (1 node) violations and **no** `definition-list` or `scrollable-region-focusable`; DOM summary extract keeps a valid `<dl aria-label="Import summary metrics">` with five `DIV` children `[DT,DD]` and notes inside `DD`; scroll region `role=region`, `aria-label="Import files table scroll area"`, `tabindex=0`, focus-visible outline `solid 2px rgb(25,118,210)`, keyboard ArrowRight moved `scrollLeft` to 45 at 390 px with an empty table; package independence via derived `theiss-small` real-service fixture (probe) and frontend `package_key` fixtures, no package-key branch in the dialog. | PASS |
| Parent 471 AC2 | Rendered result and safe diagnostics agree with accepted API and local observations during active, stale and terminal flows, including after supported restoration | Verified directly from snapshots/summaries: completed terminal (`render-16`) and failed terminal (`render-14`) contain no `Action required`, no `User wait`, no “waiting for your confirmation” lines; cancelled after observed wait (`render-12`) carries only the real observed `User wait (separate from service time)` line and no Action-required claim; active awaiting (`render-11`) shows Action required with measured user wait 1m 07s vs service time 3s and Append anyway/Cancel controls; early active (`render-10`) has no Action-required/user-wait claim. Probe confirms terminal closed spans with `stage=null` (`closed_spans: 4`, `attempts: 1`, `published_revision: 1`, `member_compressed_bytes: 333`); diagnostics extract shows only allowlisted keys (`batch_id`, `generation`, `status`, `phase`, `code`, `terminal`, `attempts`, `timing` with closed spans, `counts`, `result`, `errors`), no filename/`draftId`/actor/digest in the payload; restoration boundary, stale freeze, attempts caveat and level-2 notice verified in the durable report and model/component tests at HEAD. | PASS |
| Parent 471 AC3 | Publication and recovery authority preserved; equivalent command/status traffic, database reads, source scans and chart refresh within the existing contract | Probe summary: admin status 6 SELECT, non-admin status 7 SELECT, admin capability 9 SELECT, non-admin capability 10 SELECT, all `forbidden_scans: []`, member SELECT includes `compressed_bytes`; retained-scan guard run 2 passed; rendered network logs and report tables show capability GET 1 then 0, create 1, sequential PUT 1 per 1-file run, finalize 1, status GETs by schedule only with no `/members/*` polling, Cancel 1 POST, no write replay, one dashboard metadata GET + one package-query per published revision (0 non-publishing); controller/API/observation/persistence and `UploadModal.tsx`/`uploadApi.ts`/`UnmanagedDashboardView.tsx` have zero diff from baseline `9c01174a`; backend 97, managed frontend 295, extra 32, legacy 171 tests passed; build, `config-check --contracts`, `fe-lint` clean. | PASS |
| OBJ-025 C1 | One accessible managed upload dialog presents one file table and one stage timeline across draft, transfer, preparation, publication, confirmation and terminal outcomes | Matches Parent AC1 evidence: one dialog/table/timeline over all rendered states; prior accessibility violations resolved by 477; axe/keyboard evidence at desktop and narrow widths; 11-file/draft/active/awaiting/cancelled/failed/completed states rendered. | MET |
| OBJ-025 C2 | Status, member evidence, summary counts, durations and diagnostics distinguish measured, unknown and stale data, and preserve available settled evidence when the active stage clears | Matches Parent AC2: terminal closed spans survive `stage=null` (probe + rendered 4 closed spans); selected vs stored bytes distinct with `—` never `0` and complete-only total; stale freeze at `view.at` and attempts/mixed-confirmation caveat pinned by model/component tests; diagnostics fixed allowlist excludes filename/`draftId`/details/digests/actors; active and terminal action-required/user-wait truthfulness corrected by 476 and verified in fresh snapshots. | MET |
| OBJ-025 C3 | Callable upload and recovery commands retain authority and behavior, and equivalent upload scenarios introduce no extra network requests, database reads or source scans for the monitor | Matches Parent AC3: SQL baselines 6/7 status and 9/10 capability unchanged; zero forbidden source or retained-aggregate scans; rendered request budget and no-write-replay exactly as pinned; command/recovery suites passed; Append/Cancel/Refresh controls rendered and single-send. | MET |

**Prior-round finding disposition:** the prior report `.ai/tmp/475/report.md` (at `ea59a1df`, verdict `REQUIRES REWORK`) recorded blocking `F-475-01` (terminal action-required/user-wait truthfulness) and `F-475-02` (serious axe `definition-list` and `scrollable-region-focusable` violations), plus advisory `F-475-03`. `F-475-01` is resolved by member 476 at commit `3ca303696e3104ee4222f25e181cb506f5629ee4`; `F-475-02` is resolved by member 477 at commit `4422bc1dd457bfe9668a9305fe100ee4c4d11175`. Both were independently re-verified in the rerun report and spot-checked by this validator. Advisory `F-475-03` remains open as a recorded non-blocking advisory (publication-indeterminate wording/gating during early/awaiting states), owner `tech-lead`, no task authored, not absorbed by 476/477; the code at `managedBatchState.ts:2005-2012` still returns `indeterminate` for non-terminal views and `docs/07-frontend/upload-ui.md` is unchanged since `ea59a1df`. It is recorded, not hidden, and does not block acceptance per the plan and task acceptance wording.

No new blocking finding was established by this validator at HEAD.

---

## 6. Documentation, decision records, checks run and evidence spot checks

### 6.1 Documentation and decision records

| Item | Verification | Result |
| --- | --- | --- |
| `docs/07-frontend/upload-ui.md` | Managed dialog section (`:227+`) documents the shared Import Monitor over `resolveImportMonitor`, summary/stage timeline/local transfer/publication/one semantic files table/performance/quality/expandable copy-safe diagnostics; selected vs stored bytes with `—` unavailable fallback and complete-only totals; terminal closed spans independent of `view.stage`; stale freeze at `view.at`; attempts caveat; action-required wait separate from service time; callable Errors filter; supported presentation states; supported restoration boundary (`:563-581`: mounted lane and dialog hide/reopen expose the snapshot, full page reload creates a new lane with no prior batch/draft/transfer detail); THF-15 scoped ruling reference (`:718-723`). Implementation code at HEAD carries the same behavior (e.g. `ImportMonitorOverview.tsx` valid `<dl aria-label="Import summary metrics">` with notes inside `<dd>` and skipped/pending user-wait suppression; `ImportFilesTable.tsx` `role="region"`, `aria-label="Import files table scroll area"`, `tabIndex={0}`, `&:focus-visible` outline, table `aria-label="Import files"`; `managedBatchState.ts` `monitorUntimedStep` `userWait: false`, `monitorActionRequired`, `resolveImportMonitorDiagnostics`). No diff to upload-ui.md after `ea59a1df`. | MATCHES (recorded F-475-03 advisory only) |
| `docs/00-overview/decision-register.md` | `git diff 9c01174a..HEAD` is exactly `1 insertion, 0 deletions`: one new `THF-15` row appended at line 169 citing finding `THF-07` as scoped successor for the managed upload presentation; existing `THF-06` (line 166), `THF-14` (line 168) and all other rows byte-identical. | PASS |
| `docs/03-processing/processing-api.md` | Diff vs baseline is `3 insertions, 2 deletions` in "Managed batch stage and timing": `stages` now observed spans with preserved `confirmation_started_at` pause caveat, terminal closed spans retained when `stage=null`; `attempts` counts recorded claims including current claim (`0` before first claim, `null` unknown/legacy) and past-attempt timings not persisted; new `BatchMemberStatus.compressed_bytes` row with provenance, present from upload acknowledgement onward, `null`/absent unavailable never `0`, zero added SQL/read/scan/storage/migration, complete-only stored total distinct from selected sizes. Matches `src/mkobi/models/ingestion_batch.py` (`compressed_bytes: int \| None = Field(default=None, ge=0)` under `BatchMemberStatus`), `src/mkobi/services/ingestion_batch_service.py` mapping `compressed_bytes=m.compressed_bytes`, hand TS mirror optional field, and probe (`member_select_has_compressed_bytes: true`, 6/7/9/10 SELECT). Shared section with open task 448: task 448 record has no diff. | PASS |
| Legacy unmanaged files | `git diff --name-only 9c01174a..HEAD` contains none of `frontend/src/features/upload/ui/UploadModal.tsx`, `frontend/src/features/upload/api/uploadApi.ts`, `frontend/src/features/dashboards/ui/UnmanagedDashboardView.tsx`. Durable report and 475 closure record rendered legacy modal smoke with no managed monitor/table and 171 legacy tests passed. | PASS |

### 6.2 Cheap read-only checks executed by this validator at current HEAD

All commands ran from the worktree root; `git status --porcelain` was empty before and after (scratch under `.ai/tmp/` is ignored).

| Command / check | Result |
| --- | --- |
| `git rev-parse HEAD` / `git status --porcelain` | `ddd3a3754353c481157ffb83159c605e04db047e`; clean tree |
| `git diff --name-status 4422bc1d..HEAD` and filtered source/test diff | Only task 475 move, `.ai/tasks/validation/471-shared-managed-import-monitor.md`, `docs/ROADMAP.md`, `tests/test_roadmap_render.py`; zero source/test behaviour changes after filtering |
| `uv run --no-sync python .ai/tools/roadmap.py check` | `verdict: 0 fail, 51 warn (exit 0)` — warnings are pre-existing baseline items, none for batch 471 or members |
| `uv run --no-sync python -m pytest tests/test_roadmap_render.py -q` | `41 passed in 15.58s; EXIT=0` (confirms regenerated region and re-pinned `LIVE_REGION_SHA256` at HEAD) |
| `.agents/skills/implement-multiple-tasks/scripts/check_task_move.py snapshot .ai/tasks/todo/471-deliver-shared-managed-import-monitor.yaml` | No destination collision; record `ad7392e4...`; protected `c90fffb0...` |
| Read-only `closure_findings` simulation (`.ai/tmp/acceptance-471/simulate_closure.py`) | `[]` clean for `during_move=False` and `during_move=True`; criterion/actor/artefact/member-disposition/verifier/cancelled/prerequisite checks all clean; 6 members derived; report token exists |
| SHA-256 comparisons | Durable 475 report == `.ai/tmp/475/rerun-report.md` (`2b3a74f0...`); durable 472 research report == `.ai/tmp/472/report.md` (`fc60ec29...`) |
| `git diff --numstat` for decision register / processing-api / upload-ui / legacy files | `1 0` / `3 2` / no diff after `ea59a1df` / empty legacy diff |
| Evidence spot checks in `.ai/tmp/475/rerun/` | `probe-summary.json` (6/7/9/10 SELECT, `forbidden_scans: []`, completed `stage:null`, `closed_spans:4`, `attempts:1`, member `compressed_bytes:333`, `theiss-small` create/upload/finalize/finalize status queued, bytes equal payload length); `a11y-dialog-*.json` violation ids only `color-contrast` (1 node, serious) and `heading-order` (1 node, moderate), zero `definition-list`/`scrollable-region-focusable`; `dom-summary-and-scroll-region.json` valid `<dl>` structure and scroll region; `keyboard-narrow-scroll.json` focus-visible outline `solid 2px rgb(25,118,210)` and ArrowRight `scrollLeft` 45 at 390 px (clientWidth 276/scrollWidth 780); terminal/awaiting/cancelled snapshots match F-475-01 resolution; `render-11` summary shows active Action required with 1m 07s user wait vs 3s service time; diagnostics extract shows allowlisted-only payload; network JSON files present and sizes consistent with report; log tails show 97 passed (test-select), 295 managed frontend tests, 32 extra tests, 171 legacy tests, retained-scan 2 passed, build EXIT=0, fe-lint EXIT=0, config-check contracts clean |
| `src/mkobi/dashboard_packages/registry.py` `TRUSTED_PACKAGES` | Contains only `theiss` (bound recorded) |
| Todo queue scan for `batch_parent: '471'` / done queue scan for cycle files | No member in `todo/`; all six members in `done/`; 471 remains the only open record in this cycle |

---

## 7. Advisories carried, bounds and non-blocking observations

**Advisories carried:**

- **F-475-03 (advisory, non-blocking, open, recorded):** publication-indeterminate wording/gating during early and awaiting states differs from the wording in `docs/07-frontend/upload-ui.md`; owner `tech-lead`; no task authored; any future wording/gating alignment requires an owner decision. Not absorbed by 476/477. Does not block acceptance at this revision.
- **Pre-existing accessibility baseline:** `color-contrast` on the header `Admin` button (1 node) and `heading-order` on `BatchFileDropzone` `h6` (1 node) remain from the prior baseline and are not attributed to members 472–477. Three axe `incomplete` categories (`aria-hidden-focus`, `color-contrast`, `duplicate-id-aria`) are unchanged baseline/manual-review items.
- **Diagnostics extraction note:** `render-17-completed-diagnostics-extract.json` sets `bodyContainsFilename: true` because the extractor scanned the full page body that contains the selected-filename table; the diagnostics payload itself (the only copyable content) contains no filename/`draftId`/actor/digest, and allowlist exclusions are covered by unit tests and the payload key set. Non-blocking clarification only.
- **Closure revision convention:** members 473/474/476/477 record their pre-commit base revision in `closure.revision` with implementation commits named in evidence; 475 records the tested pin `4422bc1d`. Parent 471's proposed `closure.revision` is the current base `ddd3a375` with the tested pin `4422bc1d` stated in every AC evidence entry. Consistent with batch-parent precedents `461`/`467`.

**Bounds recorded (from the durable report; not silent passes):**

1. No second registered production package (`TRUSTED_PACKAGES` holds only `theiss`); alternate-package evidence is the derived `theiss-small` real-service fixture and frontend `package_key` fixtures; no live rendered second-package dashboard.
2. Full-page reload restoration boundary rendered as a new empty lane with no prior terminal detail; mounted-lane hide/reopen retains detail with 0 requests.
3. Live transfer/publication failure transports were not injected in the browser; covered by model/component tests at HEAD. Preparation failure, level-3 key overlap, level-2 date overlap notice, cancellation and terminal completion were rendered live.
4. 11-file upload was not rerun end-to-end in the rerun; 11-file draft/table/long-name/duplicate/narrow evidence rendered fresh, 1-file batches rendered end-to-end, controller/API unchanged from `9c01174a`, prior round rendered the 11-PUT run.
5. Stale/unknown observation freeze verified by pure projection/component tests with deterministic `view.at` and injected `now`; `view.at` freeze code unchanged by 476/477.
6. Clipboard success path unproven in headless browser; visible payload verified and copy feedback covered by mocked-clipboard component test.
7. Expired terminal view and cancelled-without-wait not rendered live; covered by the 476 regression tests over completed/failed/cancelled/expired.
8. Reduced motion not re-rendered in the rerun; prior round rendered media matching and computed `animationName: none`, `REDUCED_MOTION_SX` untouched by 476/477.
9. Rendered origin used a scratch app container mounting worktree `src` at `4422bc1d` over the dev DB/worker; three scratch batches were written to the local dev Theiss dashboard via the public API; scratch container/proxy/browser closed and dev containers left as found.
10. Focused test selections only (no full suite/coverage run); no direct `UploadModal` component test exists at HEAD (recorded fallback with legacy tests and rendered legacy modal); no task/plan/doc/Git edits by validator; findings hold only at their observed revision.

---

## 8. Rollout analysis, required fixes and next status

**Rollout sequencing:**

- The Implementor writes the lifecycle-only closure in the same commit as the move `.ai/tasks/todo/471-deliver-shared-managed-import-monitor.yaml` -> `.ai/tasks/done/471-deliver-shared-managed-import-monitor_DONE.yaml`, re-renders `docs/ROADMAP.md` and re-pins `tests/test_roadmap_render.py` (`RENDER-PIN-STALE` rule). Stage only those explicit paths; preserve protected fields byte-identically; make one conventional commit naming task `471` and milestone `PA-ING-07`.
- Record the exact proposed `closure` block in section 4 (or byte-equivalent evidence entries satisfying the helper). Do not edit any existing `docs/` contract, decision-register row or member record.
- Parent 471 is the sole external entry point for the batch; no member may be moved or reopened after the parent records `done` (`BATCH-MEMBER-REOPENED`). Member `472` residual dispositions are already mapped to terminal members; no new task is required.

**Required fixes:** none. No blocking finding exists at the pinned revision or current HEAD base; parent 471 closure is authorized.

**Advisory recommendations (optional, non-blocking):**

- When the owner next touches the monitor, decide whether to align the publication-indeterminate wording/gating with `docs/07-frontend/upload-ui.md` (`F-475-03`); until an owner decision exists, leave it recorded as an advisory and author no task.
- Pre-existing baseline axe findings (`Admin` button contrast, dropzone `h6` heading order) and the three `incomplete` categories can be addressed in an independent accessibility task, not this batch.
- Optional: in future batch closure records, keep the tested-revision pin in each AC entry when `closure.revision` is the acceptance base commit, as done here.

**Task graph / next status:**

- `467` (batch, done) -> `471` (batch, in-progress -> authorized to close `done` by this independent Validator report); members `472`–`477` are terminal in `done/`.
- Milestone `PA-ING-07` remains `in-progress` in `.ai/roadmap.yaml`; milestone acceptance is a separate gate (not part of this report, and this validator does not change milestone status).
- Objective `OBJ-025` C1–C3 are met at the pinned revision per the durable report and this validation; objective closure/milestone acceptance proceed through their own gate after the parent 471 closure lands.

---

**Signed:** independent Validator — 2026-12-16 — acceptance base `ddd3a3754353c481157ffb83159c605e04db047e`, tested/pinned revision `4422bc1dd457bfe9668a9305fe100ee4c4d11175` (clean tree; no source, test, task, plan, doc or Git mutation; only this report and scratch evidence under `.ai/tmp/acceptance-471/`).
