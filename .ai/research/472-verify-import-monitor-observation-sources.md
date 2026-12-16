# Research report — Task 472: Verify import monitor observation sources

- **Agent:** Researcher (read-only on code and Git; scratch/report only under `.ai/tmp/472/`)
- **Signed:** Researcher — 2026-12-16
- **Revision pinned for evidence:** `9c01174a736bbec6c627702ba48a8ea27a85113e`
  (`HEAD`, branch `worktree/mkobi-glowing-knight-9f0c1763`, date 2026-12-16 16:25:50 +0300,
  subject `chore(471, PA-ING-07): start the shared managed import monitor batch at dispatch`).
  `git status --porcelain=v1` was empty before scratch files were written under `.ai/tmp/472/`.
- **Revision relation to the audit pin:** the audit pinned
  `1d0d7a0cc089fc26751081dbc43975b4dffc1723`. The only difference between that revision and
  HEAD is the batch-start commit touching `.ai/tasks/todo/471-*.yaml`, `docs/ROADMAP.md` and
  `tests/test_roadmap_render.py` (`git diff --stat 1d0d7a0c..HEAD`); no source/test seam below
  changed. Every line reference and fixture in this report was observed at HEAD.
- **Task record:** `.ai/tasks/todo/472-verify-import-monitor-observation-sources.yaml`
- **Auditor report:** `.ai/tmp/audit-472.md`; shared batch audit: `.ai/tmp/audit-471.md`
- **Source plan:** `.ai/plans/107-managed-import-monitor.md` (baseline `4c85cb7d`)
- **Verdict:** **`go-with-changes`** — approve a frontend-only projection plus **one optional,
  additive, nullable `compressed_bytes` field on `BatchMemberStatus`**, sourced from the member
  row `IngestionBatchService.status` already loads. The additive field adds **0 SQL statements /
  0 reads / 0 source scans / 0 requests / 0 storage or migrations**. The fallback when the field
  is absent/null is an explicit unavailable state (`—`, never `0`, never a partial total presented
  as complete). The verdict needs attributed amendments to 473, 474 and 475 before those tasks
  are dispatched (section 8).
- **Baseline checks at HEAD:** both named checks pass (section 6).

Supporting evidence is under `.ai/tmp/472/`:
`probe/test_research_probe.py`, `probe-baseline.log`, `probe-confirm.log`,
`probe-capability.log`, `test-select-baseline.log`, `fe-test-fast-baseline.log`, and
`fixtures/` (`README.md`, `admitting-status.json`, `queued-status.json`,
`completed-status.json`, `awaiting-confirmation-status.json`, `member-rows.json`,
`status-sql-baseline.txt`, `capability-sql-baseline.txt`).

---

## 1. Answer to the gate question

### 1.1 Frontend-only projection from the accepted snapshot + local state

The existing accepted view (`BatchViewSuccess` in
`frontend/src/features/upload/model/managedBatchState.ts:922-976`) and snapshot
(`ManagedBatchSnapshot` in `useManagedBatchController.ts:457-516`) already support, with **no**
new read, write, storage, scan or request:

- server lifecycle state, phase, code, terminality, generation, `attempts`
  (`BatchStatus`; `managedBatchState.ts:1316-1448`);
- server `uploaded_members` / `prepared_members` plus total member count
  (`managedBatchState.ts:1392-1405`; `ingestion_batch_service.py:630-655`);
- server timestamps on the database clock: `created_at`, `finished_at`, `server_time`,
  `stage_started_at`, `stages[].started_at/ended_at`, per-member `preparing_started_at` /
  `prepared_at`, `admission_deadline`;
- terminal closed stage spans even when `stage` is `null`
  (`completed-status.json`: `stage:null`, four closed spans, `finished_at` set; the current
  `resolveStagePresentation` drops them because it returns early on `view.stage === null` at
  `managedBatchState.ts:1261`);
- measured active duration anchored to the accepted snapshot via
  `server_time` + local tick (`managedBatchState.ts:1207-1221`);
- confirmed publication result counts and `published_revision` only from `BatchStatus.result`
  (`managedBatchState.ts:1343-1349`; null in `awaiting-confirmation-status.json`, populated in
  `completed-status.json`);
- per-member preparation counts, failure code/detail, `blank_numeric_cells` diagnostics
  (`BatchMemberStatus` served by `ingestion_batch_service.py:656-670`);
- overlap report/confirmation tuple, cleanup, delivery, notices, command gates;
- local draft identity/order/file and transfer ledger (`ManagedBatchSnapshot.draft`,
  `.transfer`, `.progress`, `.phase`, `.observation`, `.uncertain`, `.capability`,
  `.overlap`; controller reads/writes in `useManagedBatchController.ts`).

It **cannot** support the following requested values from the accepted DTO and local state:

1. **Actual stored/observed bytes per file and an observed-byte total** once the local `File` is
   gone (terminal row, restored row, another device/session) or once a row is rendered from the
   authoritative member list. `IngestionBatchMember.compressed_bytes` is stored and populated at
   upload (`db/models/ingestion_batch.py:139-173`;
   `ingestion_batch_repo.py:278-302`), but `BatchMemberStatus` omits it
   (`models/ingestion_batch.py:1063-1090`; `ingestionBatch.types.ts:148-171`;
   `generated/api.ts:838-857`; `openapi.json:487-573`). Local `File.size` is only the selected
   file's local size and exists only while the draft/member file object is held; the controller
   publishes `member.file` as `null` because it never passes `fileForMemberId` to
   `resolveBatchView` (`useManagedBatchController.ts:1454-1460`; only declaration at
   `managedBatchState.ts:993`, use at `:1434`). Selected bytes and measured stored bytes are
   distinct quantities.
2. **Measured local transfer duration / overlap interval endpoints.** The snapshot exposes only
   per-member percent/state (`ManagedBatchMemberTransfer`, `useManagedBatchController.ts:535-546`)
   and aggregate percent (`transferEvidence`, `:1425-1429`). No local transfer start/end timestamps
   exist in the snapshot, and the admission internal clock (`AdmissionState.startedAt`, `:847-866`)
   is not published. Server `ADMITTING` spans are database-clock intervals from `created_at` to
   `queued_at` (`ingestion_batch_service.py:398-435`), so they overlap the client transfer and
   are not a replacement for a separate local transfer duration.
3. **Terminal detail after a full page reload / brand-new lane.** The lane lives per mounted
   dashboard (`useManagedBatchLane.ts:81-155`) and survives dialog hide/reopen, but a new lane
   starts with `batchId:null`, `view:null`, empty draft/transfer (`useManagedBatchController.ts:1024-1058`);
   no code path resumes `observeKnownBatch` from the stored write intent on mount, and
   `readWriteIntent` is read only when `snapshot.uncertain` is already true
   (`ManagedDashboardActions.tsx:130-135,424`; `BatchProgress.tsx:525-534`). Session storage
   intentionally carries no files, sizes, filenames, results or tokens
   (`managedBatchPersistence.ts:1-30,96-104,528-558`).
4. **Past-attempt stage history / exact attempt boundaries.** `attempts` counts recorded claims
   including the current one (created `0`; first claim `1`: `ingestion_batch_repo.py:178,322-352`;
   `completed-status.json` has `attempts:1`), while persisted stage instants are overwritten or
   cleared between attempts (`confirm_load` `:602-681`, `revoke_and_redeliver` `:872-938`). There
   is no per-attempt history row or attempt tag on timestamps. Additionally
   `confirmation_started_at` is preserved across confirmation retry/redelivery
   (`:654-665,923-934`) and `_stage_spans` always includes it when non-null
   (`ingestion_batch_service.py:398-435`), so the chain can contain a previous attempt's pause
   and stretch the `admitting` span rather than being strictly "current attempt only".
5. **Current stage when the server publishes none.** A dead lease, legacy row or terminal batch
   publishes `stage:null` and (for dead lease) `stages:()` (`ingestion_batch_service.py:362-395`;
   `test_batch_stage_timing.py:326-349`); only terminal rows with `finished_at` retain closed
   spans (`:640-645`). Those values must render unavailable/fallback, not be invented.
6. **Local selected file size after reload** (no `File` retained) and **stored-byte total without
   a complete set of member observations** (partial sum must not be shown as total).

### 1.2 Additive optional `BatchMemberStatus.compressed_bytes` from the already-loaded member rows

**Approved as the sole contract addition.** Recommended shape:

- Pydantic `BatchMemberStatus` (`models/ingestion_batch.py:1063-1090`):
  `compressed_bytes: int | None = Field(default=None, ge=0)` with a short docstring: the measured
  stored/uploaded compressed bytes the producer recorded for this member; `None` when not
  observed (declared, failed before storage, legacy row). `BatchContract` is `extra="forbid",
  frozen=True` (`:53-57`); an optional field with default `None` keeps legacy payload validation
  and existing construction sites valid.
- `IngestionBatchService.status` (`ingestion_batch_service.py:656-670`) maps
  `compressed_bytes=m.compressed_bytes` while building the existing tuple. The member rows are
  already loaded at `:625`; the captured member SELECT already includes
  `ingestion_batch_members.compressed_bytes` (`fixtures/status-sql-baseline.txt`, statement 5).
- Frontend contract seams: regenerate `.ai/context/openapi.json` from the live app in the pinned
  `test-app` image (`.ai/tools/export_openapi.py`) and regenerate
  `frontend/src/shared/api/generated/api.ts` (`npm --prefix frontend run generate`), then verify
  with `npm --prefix frontend run check` and `.\Makefile.ps1 config-check --contracts`. Add the
  optional nullable field to the hand mirror `BatchMemberStatus` in
  `frontend/src/shared/types/ingestionBatch.types.ts:148-171` (prefer deriving its type from
  `components['schemas']['BatchMemberStatus']`, as `BatchStatus` already does for timing fields
  at `:32,220-247`); `apiDtoContract.test.ts` currently pins no `BatchMemberStatus` members and
  can add type/optional-property assertions in 473. `BatchStatus.additionalProperties` is
  already `false` on the response schema; adding one optional property is additive, not required.
- **Availability proof:** `record_uploaded_member` writes `compressed_bytes=size` when the PUT is
  accepted (`ingestion_batch_repo.py:278-302`), and `_invalidate_outputs` clears prepared
  outputs on retry while preserving `compressed_bytes` (`:576-600`). `member-rows.json` shows
  stored `compressed_bytes=333` after completion while `completed-status.json` currently lacks
  the field. Therefore observed bytes are available for uploaded/preparing/prepared/completed
  (and failed-after-upload) rows and unavailable only for declared/never-uploaded/legacy rows;
  the UI must render `null`/absent as unavailable, never `0`.
- **No new read/storage/scan/request proof:** measured status SQL at HEAD is 6 SELECT statements
  total for an admin caller (2 `SELECT set_config` guards, authorization `users`, batch row,
  member rows [already including `compressed_bytes`], and `clock_timestamp()`):
  `fixtures/status-sql-baseline.txt`; a non-admin adds one `DashboardAccess.permission` SELECT
  from `managed_dashboard_guard.authorize` (`managed_dashboard_guard.py` authorize path).
  The mapped value is an in-memory attribute of the already-loaded `Member`; no statement,
  connection, lock, file read, scan, response request or write is added. No migration/storage
  change is needed: the column exists with `ck_ingestion_compressed_bytes` (`db/models/ingestion_batch.py:139-184`).
  Payload growth is one integer/null per member (roughly ~28 bytes per member in JSON; ~0.3 KB
  for 11 members), far below the existing 2 KB stage-payload budget pinned by
  `test_batch_stage_timing.py:610-666`.
- **Fallback when absent:** `undefined` or `null` is an unavailable per-file size; a total is
  shown only when every member has a non-null observed value, labeled as a measured stored total
  distinct from the selected total. Selected `File.size` remains available for rows still joined
  to a retained draft `File`; it is never substituted for stored bytes.

**Chosen path:** frontend-only projection **plus** the one optional additive field. The field is
the only requested value not supported by the current snapshot; every other requested value is
either supported by existing accepted fields, or must honestly render an unavailable state
(past attempts, local transfer duration, reload terminal detail, absent stage).

---

## 2. Revision-pinned source matrix (per display value and state)

Legend: `S` = supported from existing accepted fields; `U` = must be unavailable/fallback;
`F` = requires the additive optional measured stored-bytes field; `L` = local-only evidence
(absent after reload). "Clock" identifies the authoritative clock origin; distinct origins are
never subtracted or summed.

| Display value / state | Authoritative source & clock | Draft / selected | Active server state | Terminal | Restore/reload | Result |
| --- | --- | --- | --- | --- | --- | --- |
| Batch state / phase / terminal code | `BatchStatus.status`, `generation`, `attempts`; server state machine | n/a | S | S (phase completed/failed/cancelled/expired) | S only after a status read; new lane has no batch id -> U | S |
| Attempt boundaries / attempt count | `BatchStatus.attempts`; DB clock/state; `claim_execution` increments on each claim; `generation` increments on redelivery/confirm | n/a | S count; **not** past attempt history; attempted wording "preceded" is wrong (`managedBatchState.ts:956`; `processing-api.md:508` vs `:178,322-352`) | S count (current included) | U without snapshot; no persisted attempt history | S count, U per-attempt timings; caveat in section 4 |
| Total elapsed since creation | `created_at` to `finished_at` (DB clock) or server-anchored tick (`server_time` + local delta from `view.at`; `managedBatchState.ts:1216-1221`) | n/a | S measured, freezes on stale observation (must use `view.at`; current `BatchProgress` tick does not freeze: `BatchProgress.tsx:515-523,536-538`) | S frozen if `created_at` + `finished_at` parse | U without snapshot | S active/terminal; U missing timestamps/legacy |
| Current stage & elapsed | `stage`, `stage_started_at`; DB clock; `measuredServerNow` | L: local phase `starting/uploading/finalizing` (`ManagedBatchPhase`) is separate, no duration | S when `stage` non-null and lease live; U when server stage absent (dead lease/legacy) | U — terminal batches have `stage:null` (`BatchStatus` validator forbidden stage on terminal; `completed-status.json`) | U without snapshot | S active only; terminal shows closed spans instead |
| Completed stage durations / closed terminal spans | `stages[]` (`started_at`/`ended_at`) DB clock; `finished_at` bounds last terminal span (`ingestion_batch_service.py:398-435,640-645`) | n/a | S for closed spans; current open span ticks; caveat mixed confirmation pause (section 4) | S closed spans exist even when `stage:null`; current `resolveStagePresentation` drops them (`managedBatchState.ts:1261`) — 473/474 must read `view.stages` independently | U without snapshot | S after 473 projection; spans not attempt-tagged |
| Overlap: admission vs transfer | Server `ADMITTING` span from `created_at` to `queued_at` (DB clock) includes sequential client PUT time; local progress percent has no timestamps | L: percent/state by ordinal; no start/end timestamp | S to show both channels active separately; **U measured transfer duration**; never subtract DB + client clock | S closed spans; any overlap already reflected in server intervals | U local transfer ledger; server spans only after read | S qualitative/percent; U measured local transfer interval |
| Queue wait | `queued_at` start to next stage start / `finished_at`; DB clock | n/a | S | S if spans present | U without snapshot | S |
| Member preparation time (per file) | `BatchMemberStatus.preparing_started_at` / `prepared_at` (DB clock; validator restricts `prepared_at` to prepared/completed, `models/ingestion_batch.py:1071-1090`) | n/a | S elapsed from `preparing_started_at` via server-anchored tick; end unavailable until `prepared_at` | S both timestamps for prepared/completed (`completed-status.json`) | S from status if row has them; U legacy/missing | S with U when either instant absent; failed may have start only |
| Server uploaded/prepared counters | `uploaded_members` = count(status != DECLARED); `prepared_members` = count(PREPARED or COMPLETED) computed from loaded rows (`ingestion_batch_service.py:630-655`) | L transfer state/percent per ordinal | S server counters; `view.counts` also completed/failed member counts (`managedBatchState.ts:1392-1398`) | S; uploaded count includes a received-then-failed member by design (`upload-ui.md:363-369`) | S after status read | S |
| Per-file transfer status | Local `snapshot.transfer` states (`not_sent/uploading/transferred/failed/uncertain`, `useManagedBatchController.ts:519-546`) vs server member status/decoded `transferred` (`managedBatchState.ts:445-455`) | L exact local state; server member rows not yet created before create | S both channels kept distinct; failed member's server transfer amount cannot be assumed from `FAILED` alone (MEMBER_CODES marks failed `transferred:false`, while `uploaded_members` counts it; `F` non-null stored bytes proves bytes were stored) | S server member status; L local ledger if lane retained | server status S after read; local transfer L gone; mapping draftId->memberId U | S with honest distinction; `F` improves failed/stored proof |
| Local selected file size | `File.size` on `BatchDraftMember.file` (modal renders at `ManagedBatchUploadModal.tsx:417`) | L S while file retained; controller view does **not** expose it (`member.file` null; `fileForMemberId` unused) | L S if projection joins retained draft via accepted inventory mapping (ordinal/draftId/memberId in `snapshot.transfer`) | U without retained file | U after reload/new lane (files deliberately not persisted, `managedBatchPersistence.ts:1-30`) | L only; never substituted for stored bytes |
| Actual stored/observed compressed bytes per file | `IngestionBatchMember.compressed_bytes` set at accepted PUT (`ingestion_batch_repo.py:278-302`), preserved across retry (`:576-600`); not in current DTO | U until server upload acknowledgement (declared rows null after upload error) | F from already-loaded member row: `null` before upload, value from UPLOADED onward | F (`member-rows.json` 333 bytes; `completed-status.json` omits it today) | F after status read when row carries value; U legacy/null; no snapshot -> U | **F required**; unavailable fallback for null/absent |
| Total stored bytes | Sum of member `compressed_bytes` only if every member is non-null | n/a | F; partial total -> U (never a complete sum) | F same rule | F when status read; U missing/partial | **F** with complete-only rule |
| Stage counter / localized progress | Server counts and `BatchStatus.progress` (member-milestone ratio, `ingestion_batch_service.py:653-655`); local per-member percent | L local transfer percent; never completion | S labelled per channel; byte 100 not completion (`upload-ui.md:315-317,348-355`) | S authoritative percent/results; cancelled/no-publication expired unestablished | L gone; server percent only | S |
| Publication indeterminate / settled | `status` PREPARING/PUBLISHING + all prepared -> `resolveFinalizationPresentation` (`managedBatchState.ts:1108-1134`); completion only `status=completed` + `result` | L progress only | S indeterminate notice/no server ratio (no ETA) | S result counts + `published_revision`; `stage=null` but closed spans frozen | S from status if snapshot exposed; reload new lane U | S |
| Result counts (source/eligible/excluded/aggregate) | `BatchStatus.result.counts` (`BatchPublicationResult`, `BatchCounts` invariants `models/ingestion_batch.py:300-315,464-468`); member `counts` separate population | U (unknown until server reports; show placeholder) | U while `result=null` (`awaiting-confirmation-status.json`) | S only `result` present (`completed-status.json`: 1/1/0 aggregate 8); distinguishable from member aggregate rows | S after status read; U without result | S; never infer from prepared members |
| Published revision | `BatchStatus.result.published_revision` (`int|null`, `ge=1`; `BatchPublicationResult`) | U | U | S (`completed-status.json`: 1); publication evidence only; warning revision/digest are not publication revision | S after status read if snapshot exposed; otherwise U | S only from result |
| Per-file quality (counts + blank diagnostics) | `BatchMemberStatus.counts` / `blank_numeric_cells` (`ingestion_batch_service.py:665-667`; `managedBatchState.ts:1301`); `isPreparedEvidence` restricts notices to PREPARED/COMPLETED (`:867-890`) | U before preparation | S when served; null means no published evidence, not "no blanks" (`ingestionBatch.types.ts:127-145`) | S from `completed-status.json` counts; diagnostics optional | S from status; U legacy/missing | S; blank totals exact, bounded columns/records; do not copy raw labels/samples into diagnostics payload |
| Data quality ratio / aggregate rows | `BatchCounts`: `eligible_rows + excluded_rows == source_rows`; `aggregate_rows` separate (`models/ingestion_batch.py:300-315`); denominator `source_rows` | U until confirmed | U/placeholder until eligible rows confirmed; no ratio if source_rows == 0 | S (source 1 eligible 1 excluded 0; aggregate rows 8) | S from result/member counts; U missing | S with zero-denominator U |
| Pause / user action-required ("wait") | `AWAITING_CONFIRMATION` status/stage; `confirmation_started_at` (DB clock) sets stage start (`ingestion_batch_service.py:391-394`); open span until user Load or terminal cancel (`ingestion_batch_service.py:398-435`); Load tuple/digest in `overlap` (`managedBatchState.ts:572-623`) | n/a | S active user wait; must be separated from service time in performance breakdown; `awaiting-confirmation-status.json` open awaiting span | If cancelled, terminal spans exist; if confirmed, pause span preserved (caveat mixed chain section 4) | S from status if snapshot exposed; reload U | S wait distinct from service; no double count |
| Stale / paused observation | `ManagedBatchObservationSnapshot`: `signal` (`healthy|transient|transport_unknown|null`), `stop` (`hidden|transient_exhausted|budget|terminal|not_found|forbidden|disposed|revoked`), `retries`, `reads`, `uncertainReadsRemaining` (`useManagedBatchController.ts:557-588`); view kept through failures (`readOnce` `:2211-2254`) | n/a | S status stays last accepted; freeze elapsed at `view.at` when not healthy; `TransportUnknown` alert (`BatchProgress.tsx:430-438`); current tick does not freeze (`:515-523,536-538`) -> 473/474 must fix | S terminal stops observation; no further reads | U no snapshot; storage intent read only when uncertain | S with view-at freeze; no invented FAILED from transport |
| Batch/member/cleanup failure | `BatchFailure {code: ErrorCode, detail}` (`models/ingestion_batch.py:470-474`), batch/member/cleanup error, `failureSource` (`managedBatchState.ts:1332-1342,1438-1442`); cleanup status | L cap failure/startFailure messages (`ManagedBatchUploadModal.tsx:361-396`; `BatchProgress.tsx:448-503`) | S coded failure + reviewed detail display; presentation keeps batch error distinct from member error (plan IM-05) | S if persisted terminal status read; cleanup warning independent | S from status; U missing | S display; diagnostics copy uses **code only** |
| Diagnostics payload fields | Fixed allowlist over view/snapshot (section 5): batch id, state, timing, stage spans, counts, revision, stable error codes | actor/dashboard ids, session revision, draftId (contains filename!), `File` objects, draft/member filenames excluded | Safe subset S; raw `failure.detail`, `fault.message`, capability failure text, notices text, `blankNumericCells.columns/samples`, overlap digest/load tuple excluded | Safe subset S; same exclusions | U without view; never read storage/auth tokens into payload | S through fixed allowlist serializer (473) rendered by 474 |
| Capability limits / retry | `snapshot.capability` (`status ready|loading|unavailable|unset`, policy five fields, failure) from host capability read (`useManagedBatchLane.ts:133-149`; `batchCapabilitiesApi.ts:172-200`) | n/a | S policy + unavailable/Retry state; failure message display only, not copied into diagnostics payload | n/a | Host may re-read on dialog open (cache per origin/actor/session/dashboard; `batchCapabilitiesApi.ts:16-19,129-162`) | S; capability GET baseline section 5 |

### 2.1 Terminal closed spans versus current stage (sampled evidence)

`fixtures/completed-status.json` (HEAD probe) is the decisive sample:

- `status = "completed"`, `stage = null`, `stage_started_at = null`;
- `stages` = four closed spans: admitting -> queued -> preparing -> finalizing, last `ended_at`
  equals `finished_at` (`13:45:54.071061Z`);
- `attempts = 1`, member `preparing_started_at` / `prepared_at` present, member counts present,
  `result.counts` and `published_revision = 1` present.

At HEAD, `resolveStagePresentation(view, now)` returns `NO_STAGE_PRESENTATION` whenever
`view.stage === null` (`managedBatchState.ts:1257-1261`), and `BatchProgress` only mounts the
stage timer when `view.stage !== null` (`BatchProgress.tsx:536-538`). A frontend-only projection
can fix this by reading `view.stages`/`createdAt`/`finishedAt` independently of `view.stage`; no
backend change is required for IM-02.

---

## 3. Identity and interval trace

### 3.1 Draft identity -> accepted member identity

- **Draft identity:** `draftMemberId(dashboardId, index, filename)` =
  `draft:<dashboardId>:<index>:<filename>` (`managedBatchState.ts:179-188`). The ordinal at
  admission is part of the identity, so **duplicate basenames are distinct rows** (test
  `managedBatchState.test.ts:261-288` uses `[part.csv, other.csv, part.csv]` and maps all three
  to distinct server slots by ordinal). The test at `:409-418` asserts same-list re-admission
  produces the same local ids (identity is reuseable across attempts for identical lists, so a
  row key across attempts must include the batch id/attempt, not just `draftId`).
- **Canonical binding:** create takes the frozen draft order as `BatchInput[]`
  (`controller.ts:1890-1892`; `batchInputs` `managedBatchState.ts:269-271`). The server creates one
  `IngestionBatchMember` per declaration with `ordinal=i` and a fresh UUID
  (`ingestion_batch_repo.py:152-198`). `resolveBatchInventory` (`managedBatchState.ts:342-373`)
  validates all-or-none: count equality, ordinals `0..n-1` in order, unique server ids, and each
  `filename`/`extension` equals the draft at the same index; it then maps `draft[index].id ->
  batch.members[index].id` by **ordinal**, never by basename. The controller immediately stores
  that mapping in `state.transfer` (`ordinal`, `draftId`, `memberId`) after the accepted create
  (`controller.ts:1897-1916`), and each PUT uses `slot.memberId` from the validated inventory
  (`:1920-1955`). The server `BatchStatus.members` is ordered by ordinal
  (`ingestion_batch_repo.py:126-134`).
- **Duplicate basenames:** safe because binding is ordinal and server ordinals are unique
  (`uq_ingestion_member_order`) with per-member UUIDs; filenames may repeat. No basename-based
  join is permitted.
- **Reordered drafts:** `reorderDraftMembers` moves the array and `applyDraft` re-assigns
  `ordinal` to each entry while keeping the entry's `id` (`controller.ts:1658-1703`). Thus the
  stale index embedded inside `draftId` can differ from the current ordinal; the projection must
  key draft rows by `id`/current `ordinal`, not parse `draftId`. Reorder is refused once a
  transfer/uncertain phase begins (`draftAdmission`, `:1647-1655`), so an accepted batch's order is
  frozen; the server echoes the sent order.
- **Removed/rejected files:** `removeDraftMember` filters by `draftId` and re-applies ordinals
  (`:1684-1689`); removed entries never reach create. `setFiles` refuses a list with a bad name
  or extension (`rejection('stale_draft', { result: {reason, entries} })`) and leaves the existing
  draft unchanged (`:1669-1682`; tests `:301-319`); empty files resets to empty draft. A refused
  member PUT marks only that slot `failed`; the batch may still have other slots accepted.
- **New attempt:** only a definitively terminal, settled, non-ambiguous, authority-current lane
  retires its batch (`retireSettledAttempt`, `controller.ts:1275-1319`), clearing `batchId`,
  `view`, `overlap`, `indexedDates`, `transfer`, progress, load decisions and read budget; the
  next create mints new server member UUIDs. If the previous attempt is unsettled/uncertain, the
  attempt cannot be retired and Start refuses. Row identity therefore must namespace draft ids
  by the current batch/attempt when admitted.
- **Session storage restore:** the persisted write intent stores only actor/session/dashboard
  scope, `known.batchId` (nullable for unknown create), `known.memberIds` (draft ids in order),
  optional Load tuple and stage sentinels (`managedBatchPersistence.ts:1-30,96-120,311-331`). It
  explicitly excludes files, filenames, sizes, tokens, results and hashes. After a full reload
  there is no draft `File`, no draftId->memberId mapping, no transfer ledger and no batch
  snapshot; a new controller starts with `batchId:null/view:null`, and nothing resumes the prior
  batch from storage. So a reloaded lane can only show an unresolved write warning while the
  current in-memory lane is uncertain; it cannot show terminal detail/timings for the previous
  batch. Dialog hide/reopen within the mounted dashboard keeps the same lane snapshot and is
  supported (`ManagedBatchUploadModal.tsx:222-246`; `ManagedDashboardView.tsx:2164-2195`).

### 3.2 Authoritative instant per claimed interval (no clock-origin mixing)

All server instants share the PostgreSQL `clock_timestamp()` origin:

| Interval / value | Start instant | End instant | Notes |
| --- | --- | --- | --- |
| Admission (`ADMITTING`) span | `created_at` from `create_admission` `now` (`ingestion_batch_repo.py:152-181`) | `queued_at` from `accept_admission` (`:304-316`) or terminal `finished_at` if never queued | Includes the client's sequential transfer time; DB clock only. Do not add local transfer duration to it. |
| Queue wait | `queued_at` | next stage start (`preparation_started_at` or terminal) | DB clock. |
| Preparation | `preparation_started_at` set at `claim_execution` (`:322-352`) | next stage start (`finalizing_started_at`/`confirmation_started_at`) or `finished_at`; `preparation_completed_at` exists but is not projected into spans (`_stage_spans` candidates `ingestion_batch_service.py:407-420`) | DB clock; best-effort `finalizing` marker (`:697-721`). |
| Finalization | `finalizing_started_at` | next stage start/finished_at | DB clock; may be absent if marker failed -> preparation span runs to next boundary; committed status may still read `preparing` while stage is `finalizing` (`_current_stage` `:379-390`). |
| User confirmation wait | `confirmation_started_at` in `await_confirmation` (`:518-539`) | `queued_at` after `confirm_load` (`:640-665`) or terminal `finished_at` if cancelled/expired | DB clock; must be displayed as user wait/action-required, separate from service time; no double counting. |
| Member preparation | `preparing_started_at` (set when member enters PREPARING; `BatchMemberStatus` docs `models/ingestion_batch.py:1074-1079`) | `prepared_at` (only PREPARED/COMPLETED enforced `:1081-1090`) | DB clock; unavailable if null. |
| Batch total elapsed | `created_at` (DB clock) | `finished_at` (DB clock) or `server_time` + local tick | For the active case use `measuredServerNow(view, now) = server_time + max(0, now - view.at)` (`managedBatchState.ts:1216-1221`): `server_time`/`view.at` are the accepted pair; never subtract a DB instant from `Date.now()` directly. |
| Current stage elapsed | `stage_started_at` (DB clock) | same measured server-anchored `now` | Freeze at observation when stale (`now = Date.parse(view.at)` effectively), resume on a new accepted snapshot; never tick stale evidence as current progress. |
| Local transfer / upload progress | Client local progress callbacks; no timestamps in snapshot (`onUploadProgress`, `controller.ts:1934-1940`) | n/a | Percent is a client milestone; it is not a duration, not completion, and cannot be converted to DB-clock interval. |
| Admission deadline countdown | Persisted `admission_deadline` (DB clock) | `server_time` (DB clock) pair observed in one status transaction (`ingestion_batch_service.py:626-629,687-688`) | Remaining window = `deadline - server_time`, anchored once on monotonic clock (`anchorAdmissionDeadline`, `controller.ts:1481-1490`); local duration budget from advertised timeout. Do not mix with local clock. |
| History row (`view.history[].at`) | local injected clock `now()` (`managedBatchState.ts:1318,1383-1390`) | local | Local observation time only; never treated as server time. |
| Overlap confirmation tuple | `generation`, `warning_revision`, `report_digest`; digest from server report | n/a | Confirmation binding; not timing; digest is a report token excluded from copied diagnostics. |

**Attempt-span caveat (material F-472-01):** `attempts` counts claims started (including the
current claim), and persisted stage instants are not attempt-tagged. `confirm_load` and
`revoke_and_redeliver` clear preparation/finalization instants and reset `queued_at` but keep
`confirmation_started_at`; a later `_stage_spans` call includes the preserved
`confirmation_started_at` entry and orders it with `created_at` and the new attempt's instants,
so spans can merge the old pause/admission boundary with the new attempt. A projection must not
describe `stages` as a complete per-attempt history or label `attempts` as "previous attempts";
show the available closed spans as observed evidence with the known caveat, and mark past attempt
durations unavailable. Also correct the inaccurate wording in `processing-api.md:508` ("how many
runs preceded it") and the comment in `managedBatchState.ts:956` ("preceded the current
attempt") when 473 touches that contract/document.

---

## 4. Host path, alternate package fixture, legacy modal

- **Normal package-independent host path (verified):** `ManagedDashboardView.tsx:2164` calls
  `useManagedBatchLane` and injects the resulting `controller` into `ManagedDashboardActions`
  (`:2183-2195`). `useManagedBatchLane.ts:81-155` creates/disposes the lane per actor/session/
  dashboard scope and owns `reloadCapabilities` (the capability read) plus `readWriteIntent`;
  it has no package-key branch. `ManagedDashboardActions.tsx:124,130,420-425` is composition
  only, opens `ManagedBatchUploadModal`, passes `controller`/`readWriteIntent`/
  `onReloadCapabilities`, and forwards the fence; only the chart palette label branches on
  `package_key === 'theiss'` at `ManagedDashboardView.tsx:2348`. `ManagedBatchUploadModal.tsx`
  renders one controller snapshot through `useSyncExternalStore` and sends no request of its own
  (session visibility calls at `:222-246`; draft/reorder/remove/start callbacks `:293-306`;
  progress region `:435`). Frontend host tests already mount this chain with non-Theiss fixture
  package keys (`ManagedDashboardView.test.tsx` uses `package_key: 'fixture'`;
  `managedDashboardInteractionContract.test.tsx` uses `'contract-fixture'`; also
  `marked-fixture`), confirming structural package independence.
- **Alternate managed package fixture (resolved):** production
  `src/mkobi/dashboard_packages/registry.py:43-45` registers only `theiss` in
  `TRUSTED_PACKAGES`; no second production package should be added for this cycle (plan line 47
  keeps existing package rules). A real alternate definition fixture exists in
  `tests/dashboard_packages/test_batch_runtime_verification.py:131-198`: `_small_definition()`
  derives a valid `theiss-small` definition (four charts, filters, layout, manifest key/version/
  title updated) and `small_package_env` provisions it through the real
  `DashboardPackageService.apply` with only `_load_definition` monkeypatched, yielding real
  graph/filter/layout/processing/binding rows. I ran a read-only probe of this fixture through
  the managed batch service: `create` -> `upload_member` -> `finalize` succeeded with
  `package_key = "theiss-small"`, `status` `admitting -> uploaded -> queued`
  (`probe-baseline.log`: `PROBE_SMALL_PACKAGE_BINDING`,
  `PROBE_SMALL_PACKAGE_STATUS`). It works because the derived manifest keeps
  `processor = "theiss_v1"` / `processor_version = 2`, which resolves in the registry's
  processor table; the managed target only revalidates the stored dashboard binding, not a
  package registry key. **Resolution for 474/475:** use this derived fixture pattern for the
  alternate backend package path (reuse or reproduce in the test module; no production registry
  change), and for the frontend host prove package independence with an existing/new fixture
  `package_key` test (the component receives the controller, not a package identity). If a live
  rendered second-package dashboard is needed for browser capture, the fallback is to record
  that no second registered package exists and use the derived fixture at the service/component
  boundary; do not add a test-only package to `TRUSTED_PACKAGES`.
- **Legacy unmanaged modal (separate regression path):** `UnmanagedDashboardView.tsx:41-42`
  lazy-loads `UploadModal` and opens it via its own `uploadModalOpen` state (`:274,404,508-513`);
  `UploadModal.tsx:40-70,143-145,217-224` uploads files sequentially through
  `uploadApi.uploadFile` (`POST /api/v1/upload/{dashboard_id}`, legacy mode toggle) and polls a
  per-file `useProcessingStatus` (`uploadApi.ts:13-68`; docs `upload-ui.md:28,34-40,86-186`).
  It uses no managed batch id, no `BatchStatus`, no gap/atomic batch result and is not mounted
  by `ManagedDashboardView`. Backend `ManagedDashboardGuard.legacy_upload` refuses legacy upload
  on dashboards carrying a package binding (locked separation), so the two paths are independent.
  No direct `UploadModal.test.tsx` exists; existing `UnmanagedDashboardView`/`DashboardView`
  tests mock the modal, while backend legacy cases live in `tests/dashboard_packages/test_batch_api.py`
  (`test_legacy_upload_*`) and legacy upload suites. 475 must keep this smoke check separate from
  managed monitor checks and confirm no source edit reaches `UploadModal.tsx`, `uploadApi.ts` or
  `UnmanagedDashboardView.tsx` (474 `files` targets only managed modal/progress/dropzone).

---

## 5. API/DB baselines, diagnostics allowlist and parity recipe for 475

### 5.1 Measured baselines at HEAD (fixtures)

Commands used (`Makefile.ps1 test-up` first; test stack is worktree project
`mkobi-test-glowing-knight-9f0c1763`):

```powershell
.\Makefile.ps1 test-up
.\Makefile.ps1 test-select tests/dashboard_packages/test_batch_api.py tests/dashboard_packages/test_batch_runtime_verification.py
.\Makefile.ps1 fe-test-fast managedBatchState.test.ts managedBatchObservation.test.ts
# read-only research probe (not a repo test; scratch under .ai/tmp/472)
docker compose -p mkobi-test-glowing-knight-9f0c1763 --env-file .env.example `
  -f docker/docker-compose.test.yml run --rm --no-deps test-app `
  python -m pytest -o cache_dir=/tmp/pytest_cache -p tests.conftest -s -q `
  .ai/tmp/472/probe/test_research_probe.py
```

`IngestionBatchService.status` (admin actor, one call; `fixtures/status-sql-baseline.txt`):
**6 SELECT statements**: 2 `SELECT set_config(...)` timeout guards, `users` authorization read,
`ingestion_batches` row read, `ingestion_batch_members` rows read (columns already include
`compressed_bytes`, `expanded_bytes`, `intermediate_bytes`, counts, error, preparation instants),
`SELECT clock_timestamp()`. A non-admin caller adds one `DashboardAccess.permission` SELECT in
the guard (7 SELECT statements). There is **no** aggregate/retained-data read and no scan on the
status path. Adding `compressed_bytes=m.compressed_bytes` to the existing projection changes none
of these statements.

`IngestionBatchService.capabilities` (admin actor, one call; `fixtures/capability-sql-baseline.txt`):
**9 SELECT statements**: 2 `set_config`, `dashboards` row, `users` authorization, and the five
runtime verification reads (`graphs`, `filters`, `dashboard_filters`, `layouts`,
`processing_configs`); non-admin adds the `DashboardAccess` SELECT (10). The host caches the
capability per `(origin, actor, sessionRevision, dashboard)` and clears it on token events
(`batchCapabilitiesApi.ts:129-162`), so opening/reopening the dialog in one session issues 1
capability GET on a miss, then 0 while cached.

HTTP/write baseline (from typed client and controller):
`GET …/ingestion-batches/capabilities` (cache miss on dialog open; no per-poll capability read);
`POST …/ingestion-batches` (1); `PUT …/members/{member_id}` (N, sequential in ordinal order,
`controller.ts:1920-1955`); `POST …/finalize` (1); `GET …/ingestion-batches/{batch_id}` for
observation/refresh; `POST …/load` (1 on confirmation); `POST …/cancel` (1 on Stop/Cancel);
`DELETE …/data` (1 on confirmed reset). Each write response is already a `BatchStatus`; no
per-file polling or additional read is added. Observation bounds remain:
300-read cap, first-minute 2 s cadence then 15 s, frozen advertised window (2700 s default
contract; legacy 900 s; clamp 3600 s), hidden pauses and resumes on one foreground read,
transient 2/5/10 s backoff, 3 reconciliation reads per 45 s (`managedBatchObservationPolicy.ts`,
`useManagedBatchController.ts:210-258,2154-2457,2480-2495`; tests in
`managedBatchObservation.test.ts`). `managedBatchObservation.test.ts` and
`managedBatchState.test.ts` passed 143 tests at HEAD.

Chart refresh baseline: `ManagedDashboardActions.tsx:217-243` keeps `publishedRevision` in a ref
and calls `fence.refreshAfterBatch({})` only when a completed `result.published_revision` differs
from the last one; `refreshAfterBatch` coalesces concurrent fences (`managedDashboardApi.ts:1453-1499`)
and forces one metadata GET plus the scoped chart/options reads per published revision.
`managedDashboardFence.test.tsx:216-263` pins one metadata GET and one replacement chart read,
and coalescing; `managedDashboardActions.test.tsx:400-426` pins exactly one fence per committed
publication without recording a success outcome. Repeated status reads of the same revision must
trigger zero additional refreshes; a new revision triggers exactly one.

Legacy smoke baseline: `UploadModal` path is independent (section 4); `test_batch_api.py`
includes legacy upload capacity/reserve cases; UI `UnmanagedDashboardView`/`DashboardView` tests
exist with a mocked `UploadModal`; no direct `UploadModal` component test exists at HEAD (note
as a verification gap/fallback for 475).

### 5.2 Safe diagnostics allowlist versus excluded values

The view/snapshot carry both safe metadata and values that must never enter a copied payload.
Recommended fixed allowlist for 473's callable serializer (only fields observable at HEAD):

**Include (fixed keys):**
- `batch_id` (UUID), `generation`, `status`, `phase`, `code`, `terminal`, `attempts`;
- confirmed timing: `created_at`, `finished_at`, `server_time`, `observed_at` (`view.at`),
  `stage`, `stage_started_at`, `stages[]` with `{stage, started_at, ended_at}` and derived
  measured `duration_ms` (only when both instants parse);
- confirmed aggregate counters: `counts {total, uploaded, prepared, completed, failed}` and, when
  `result` exists, `result {published_revision, counts {source_rows, eligible_rows,
  excluded_rows, aggregate_rows}}`;
- stable error codes only: batch `error.code`, per-member `{ordinal, error.code}` (or member row
  ordinal + code, not names), cleanup `cleanup_error.code`, plus `cleanup_status` and `delivery`
  state if included in the fixed schema.

**Exclude (verified present in view/snapshot and unsafe for copy):**
- all filenames and paths: `draft[].filename`, `view.members[].filename`, `transfer[].filename`,
  `notices[].message` (blank-cell notice text embeds filename/headers), member failure
  `detail`; **also `draftId`** because `draftMemberId` embeds the filename
  (`managedBatchState.ts:186-188`);
- file objects/contents/local sizes (`draft[].file`, `File.name/size`), source rows/sample
  values (not present in status; `blank_numeric_cells.columns[].header` and
  `samples[].columns[]` are file metadata/values and must stay out of copied diagnostics);
- raw error/free-text strings: `BatchFailure.detail` (batch/member/cleanup),
  `snapshot.fault.message`, `capability.failure.message`, `view.failure.detail`,
  `snapshot.observation`/`failure` messages and `startFailure` text;
- auth/scope/report tokens and digests: `actorId`, `dashboardId`, `sessionRevision`, any
  session/auth token, `overlap.digest`, `overlap.tuple.reportDigest`, `view.load` tuple,
  `warning_revision`/`confirmed_revision` if treated as confirmation tuple (safe to omit; never
  include digest or tokens), `overlap.incomingDates`/`overlappingDates` business data, raw
  `overlap` report/per-graph rows;
- local draft/transfer identity/counters not needed by the allowlist (`draftId`, member ids if
  only ordinals/codes are needed; local percent is not operational metadata for copy).

### 5.3 Parity baseline recipe suitable for task 475

1. **Pin revision and fixture:** record HEAD commit, branch and clean tree; use the same
   disposable dashboard fixture (Theiss and derived `theiss-small`) for before/after runs and
   the same accepted controller settings/read schedule.
2. **HTTP/request count:** spy on `ingestionBatchApi.create/uploadMember/finalize/getStatus/load/
   cancel/clear` and `batchCapabilitiesApi.read` (or a faithful API port double) with a
   deterministic clock/scheduler. Count: capability GET (cache miss once per session), create 1,
   member PUT N, finalize 1, status GET by observation schedule, load/cancel/clear 1 each. Run the
   same scripted scenario before and after 473/474; assert equality of counts and command order,
   no replay after ambiguous writes, and no per-file polling.
3. **SQL statement counts at the status and capability seams:** attach SQLAlchemy
   `before_cursor_execute` (engine in the test fixture) around one `service.status` and one
   `service.capabilities` call; assert the HEAD baselines in 5.1 (status 6 SELECT/4 non-guard
   reads admin; capability 9 SELECT/7 non-guard reads admin; non-admin +1 `DashboardAccess`).
   Also assert the member SELECT contains `compressed_bytes` and that adding the projection does
   not change statement count. For write routes compare statement counts with the same status
   sequence; no new status read or member query may be introduced by the monitor.
4. **Source scans:** with the same engine listener, assert no SELECT touches
   `aggregated_data`, retained aggregate rows, or source-loading paths from status/capability
   reads; use existing guard tests `test_batch_publication.py::test_heartbeat_and_target_freshness_never_select_retained_aggregate_rows`
   and `test_managed_preview_and_target_freshness_never_select_retained_aggregates` as baseline
   patterns. The monitor must add 0 source scans.
5. **Chart refresh once per published revision:** with the real `refreshAfterBatch`/query client
   test harness or a spy, publish one completed batch and feed repeated identical status
   snapshots; assert exactly 1 metadata + scoped chart refresh per new `published_revision` and 0
   for repeated same-revision observations. Reference existing `managedDashboardFence.test.tsx`
   and `managedDashboardActions.test.tsx` semantics.
6. **Alternate package and legacy:** run the derived `theiss-small` fixture through managed
   create/upload/finalize (and a frontend fixture `package_key` render) plus a separate legacy
   `UploadModal`/unmanaged smoke; record the absence of a second registered production package.
7. **Contract lane:** after the optional field lands run
   `.\Makefile.ps1 config-check --contracts` and `npm --prefix frontend run build`; verify
   OpenAPI/generated module drift clean and Pydantic legacy payload acceptance.

---

## 6. Baseline checks executed at HEAD

| Command | Result |
| --- | --- |
| `.\Makefile.ps1 test-select tests/dashboard_packages/test_batch_api.py tests/dashboard_packages/test_batch_runtime_verification.py` | **84 passed in 244.03s** (log `.ai/tmp/472/test-select-baseline.log`) |
| `.\Makefile.ps1 fe-test-fast managedBatchState.test.ts managedBatchObservation.test.ts` | **2 test files passed, 143 tests passed in 21.46s** (log `.ai/tmp/472/fe-test-fast-baseline.log`) |
| Read-only research probe (status SQL/capability SQL/sample statuses/derived `theiss-small` admission) | **3 probe tests passed in 5.15s**; follow-up capability probe **1 passed** (logs `.ai/tmp/472/probe-baseline.log`, `probe-confirm.log`, `probe-capability.log`) |

Both named checks were run with the test stack healthy; `test-up` was executed first. No
repository test/source/document/task file was edited; probe and fixtures are scratch under
`.ai/tmp/472/`.

---

## 7. Findings (material) and residual dispositions

All residual dispositions use only the closed vocabulary of `development-process.md#closure`.
Every entry below is an open material finding carried to a named open task via an attributed
amendment (or, where noted, a verification detail). `owner` names the Tech Lead for the
attribution; the target task/executor is stated in `detail`. The `reopen <task id>` entries target
tasks that are open (`pending`), so the finding is amended in place before dispatch; they are
not claims that a closed task was delivered.

| id | disposition | owner | detail (checkable fields) |
| --- | --- | --- | --- |
| IM-02 | `reopen 473` | tech-lead | Carry the terminal/closed-span and stale-freeze obligations explicitly in 473 `acceptance_criteria`/`acceptance_evidence`: read `view.stages`/`createdAt`/`finishedAt` independently of `view.stage`; freeze elapsed on stale observation using `view.at` + `snapshot.observation.signal`; add the attempt-semantics caveat and doc wording correction (F-472-01). Target task: 473 (frontend-implementor). |
| IM-03 | `reopen 473` | tech-lead | Approve and pin the optional additive `BatchMemberStatus.compressed_bytes` mapping from already-loaded `m.compressed_bytes` (no SQL/read/request/storage change; fallback unavailable for null/absent; selected vs stored totals distinct); update Pydantic/OpenAPI/TS mirror/generated module and add schema/query-count tests; define projection input for retained draft/transfer (F-472-02) and diagnostics exclusions (F-472-05). Target task: 473. |
| IM-04 | `reopen 473` | tech-lead | Implement the fixed allowlist serializer from section 5.2 with tests excluding every observed leakage carrier: filenames, `draftId` (embeds filename), `File`/sizes, blank-cell headers/samples, `failure.detail`/`fault.message`/`capability.failure.message`, notice message text, overlap/load digest and tokens, scope/auth ids; 474 renders only the callable allowlisted payload. Target task: 473 (and dependent 474 rendering). |
| IM-06 | `reopen 475` | tech-lead | Pin the independent verification to the measured baselines and recipes in section 5: status SQL 6 SELECT/4 non-guard reads admin (non-admin 7), capability SQL 9 SELECT/7 non-guard reads admin (non-admin 10), no source scans, one chart refresh per published revision, legacy smoke, and the derived alternate package fixture (F-472-04); include `managedDashboardFence.test.tsx` and the legacy smoke in its verification evidence. Target task: 475 (independent-validator). |
| F-472-01 | `reopen 473` | tech-lead | Attempt/stage-span semantic mismatch: `attempts` counts the current claim too (created 0, first claim 1; `completed-status.json` 1) while `processing-api.md:508` and `managedBatchState.ts:956` say "preceded"; preserved `confirmation_started_at` can put a prior-attempt pause into the new chain and stretch `admitting`. 473 must not label spans as strictly current-attempt history, must treat past-attempt timings as unavailable, and correct the contract/comment wording in its conditional `docs/03-processing/processing-api.md` action (coordinate with open task 448 on the same section). Target task: 473. |
| F-472-02 | `reopen 473` | tech-lead | Projection input gap: controller never passes `fileForMemberId` (`see managedBatchState.ts:993,1434` vs `useManagedBatchController.ts:1454-1460`), so `view.members[].file` is always null; snapshot has transfer percent/state but no local transfer timestamps. 473 must define the pure projection over accepted view + retained draft/transfer ledger (or add `useManagedBatchController.ts` to its `files` if it edits the controller); selected file sizes only while `File` retained; transfer duration unavailable without a local-only measurement; never mix clocks. Target task: 473. |
| F-472-03 | `reopen 474` | tech-lead | Restoration boundary: same mounted lane/dialog hide-reopen exposes the snapshot, but a full page reload creates a new lane with no batch id/view/draft/transfer; session storage excludes files/sizes/filenames/results/tokens and no mount path resumes a known batch. 473 must render unavailable for absent restored values; 474 must document this supported-restoration boundary in `docs/07-frontend/upload-ui.md` (not claim terminal detail after full reload) and 475 must verify the boundary. Target task: 474 (documentation/presentation). |
| F-472-04 | `reopen 475` | tech-lead | Alternate package fixture resolution: only `theiss` is registered in `TRUSTED_PACKAGES`; the derived `theiss-small` definition (`test_batch_runtime_verification.py:131-198`) was probed and successfully provisions a real binding whose managed create/upload/finalize works; the frontend host is package-independent with existing non-Theiss `package_key` test fixtures. 475 must use this derived fixture pattern (or record the fallback if a live rendered second package is unavailable) and must not add a test-only registry entry. Target task: 475. |
| F-472-05 | `reopen 473` | tech-lead | Diagnostics leakage carrier detail: `draftMemberId` (`managedBatchState.ts:186-188`) embeds the filename, `notices`/blank-cell text embeds filenames/headers, and `overlap.digest`/load tuple are confirmation tokens; add explicit serializer tests asserting these, `failure.detail`/`fault.message`/capability failure text, member/draft filenames and blank column/sample labels never appear in the copied payload. Target task: 473 (serializer) and 474 (clipboard presentation). |

No finding is `rejected`, `bounded_deferred` or `pending_decision`: the plan already fixes the
out-of-scope instrumentation/storage/pipeline boundaries, and the additive field is explicitly
authorized conditionally by 473's description and plan line 43. The only scope-level bound is
the absent full-reload restoration and the absent second production package; both are recorded
as explicit fallbacks to be documented/verified rather than silently assumed.

---

## 8. Required attributed amendments before dispatch (go-with-changes)

Apply as appended, attributed `amendments` entries (precedent: tasks 462/463/466/469/470) with
`actor: tech-lead`, date, `field`, `rationale` citing this report and the fixtures above; keep
original task text intact.

1. **Task 473 (frontend-implementor)** — amend `description` and `acceptance_criteria` (and
   `files` only if the controller is touched):
   - replace the conditional sentence with the research decision: **add**
     `BatchMemberStatus.compressed_bytes: int | None = Field(default=None, ge=0)` mapped from the
     already-loaded member row (`IngestionBatchService.status`), **no** migration/read/request,
     fallback unavailable for null/absent, selected vs stored totals distinct;
   - require the projection to accept retained draft/transfer inputs (or add
     `frontend/src/features/upload/model/useManagedBatchController.ts` to `files`), read terminal
     closed spans independently of `view.stage`, freeze stale elapsed at `view.at` using
     `observation.signal`, treat `attempts`/mixed confirmation spans honestly, render unavailable
     for absent restored values, and use the fixed diagnostics allowlist from section 5.2
     excluding `draftId`/filenames/details/digests/samples;
   - update `documentation_impact.affected` for `docs/03-processing/processing-api.md` to include
     the field provenance/unavailable semantics **and** the correction of the `attempts`/`stages`
     wording in the existing "Managed batch stage and timing" section, coordinating with open
     ready task 448 (shared section, auditor advisory);
   - extend `tests_to_run`/evidence to include the field's schema/query-count proof, the
     `apiDtoContract.test.ts` `BatchMemberStatus` parity assertion, and the OpenAPI/TS
     regeneration/contracts lane (`config-check --contracts`) if the field ships.
2. **Task 474 (frontend-implementor)** — amend `description` and `acceptance_criteria`:
   - display stored/observed per-file bytes and complete-only total with the unavailable
     fallback, distinct from selected/local sizes; keep the one semantic files table over the
     473 projection (covering selected drafts, authoritative members, duplicate basenames and
     reorder by ordinal);
   - render terminal closed spans/frozen durations and stale freeze from the 473 projection; keep
     user action-required wait separate from service time; label the slowest measured stage only
     from measured intervals; show publication indeterminate until settled;
   - copy diagnostics only from the 473 allowlisted serializer with accessible success/failure
     feedback; never copy raw notices/details/files/names/digests;
   - document the restoration boundary (same lane/dialog reopen supported; full page reload new
     lane unavailable unless snapshot exposed) in `docs/07-frontend/upload-ui.md`, append the
     THF-07 successor register row in `docs/00-overview/decision-register.md` (absent row, per
     audit), and keep `UploadModal.tsx`/legacy path untouched.
3. **Task 475 (independent-validator)** — amend `acceptance_criteria`, `acceptance_evidence`, and
   `tests_to_run`:
   - pin the measured SQL/API/chart baselines from section 5.1 and the parity recipe from 5.3
     (before/after request counts, status 6 / capability 9 SELECT baselines admin, no source
     scans, one chart refresh per published revision, no write replay);
   - pin the alternate package fixture to the derived `theiss-small` pattern (real apply +
     monkeypatched `_load_definition`; managed create/upload/finalize proven) and the
     package-independent frontend fixture; record the absence of a second registered production
     package as a bound rather than adding one;
   - cover terminal closed spans, stale freeze, attempts caveat, wait separation, restoration
     boundary, diagnostics allowlist exclusions, and legacy `UploadModal` smoke; add
     `managedDashboardFence.test.tsx` and the legacy smoke to `tests_to_run` (or record the
     fallback for the missing direct `UploadModal` component test).
4. **Coordination note (advisory, not an amendment target):** open task 448 targets
   `docs/03-processing/processing-api.md` "Managed batch stage and timing" too; serialize 473's
   documentation edit with 448 or include only a non-conflicting wording correction. Plan 107
   line 15 says `ManagedDashboardActions` obtains the lane; code has `ManagedDashboardView` own
   `useManagedBatchLane` and pass `controller` (auditor advisory; docs/report wording only).

---

## 9. Unresolved risk / honest limits

- **Local transfer timing is not measurable from the accepted snapshot.** If 474 requires a
  measured local transfer duration rather than percent/state, 473 needs a local-only timestamp
  measurement in the controller (no network/read, but a code change) or the UI must show it as
  unavailable. I recommend showing the local percent/state and the server intervals separately
  and labeling transfer duration unavailable unless that local-only instrumentation is accepted.
- **Attempt history is inherently incomplete** (no per-attempt table and preserved confirmation
  pause in spans). The projection can be truthful with the caveats in section 3.2; it cannot
  reconstruct past attempt durations without new telemetry, which plan 107 excludes.
- **Full page reload restoration is unavailable at HEAD.** The plan's wording ("only when the
  current lane exposes the snapshot") permits this; the risk is a task or test assuming reload
  restores terminal timings. The F-472-03 amendment/doc obligation must keep that bound visible.
- **Alternate package live browser fixture** is not a registered production package; the derived
  service fixture and frontend component fixture prove package independence, but a full live
  browser capture on a second package would require a test-only host fixture and should be
  recorded as a bound if 475 cannot produce it.
- **Diagnostics payload safety** depends on following the fixed allowlist; the observed
  `draftId` embeds filenames and `notices`/`failure.detail` carry free text, so a literal
  serialization of the view would leak. 473's serializer tests must pin the exclusions.
- **Shared doc section with open task 448** remains a coordination risk for 473's conditional
  processing-api edit; no code risk.

**Signature:** Researcher — 2026-12-16 — revision `9c01174a736bbec6c627702ba48a8ea27a85113e`
(evidence observed at this revision; code-identical to audit pin `1d0d7a0c`) — verdict
**`go-with-changes`**.
