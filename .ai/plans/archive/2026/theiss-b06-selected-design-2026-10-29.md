---
id: theiss-b06-selected-design-2026-10-29
domain: code-context
tags: [theiss, b06, research, selected-design, recovery]
related:
  - theiss-b06-current-interface-audit-2026-10-29.md
  - theiss-b03-independent-validation-2026-10-29.md
  - theiss-handoff-repair-verification.md
---

# B06 selected implementation design

## Purpose and status

Research handoff for [THEISS-B06-GATE](../../tasks/THEISS-B06.yaml), 2026-10-29. This is a selected design, not implementation or acceptance. Production, tests, tasks and prior plans were read only; this new note is the sole research edit. No tests, services, Git commands, real exports, deployment, schema or dependency changes were performed. AGENTS.md, researcher permissions and documentation maintenance rules were read. No applicable skill was separately assigned to this research slice. Context7 is unavailable; installed primary library source and official documentation were used instead.

Accepted producer provenance: C implementation `5e242e11`, configured-count repair `cf13d778`, interruption evidence `f63d13a8`; B04 interface acceptance `893d9097`; B05 source integration `c672b6f7` plus source/control repair `a235c20c`. B05 actual browser and overall GO remain pending. Research does not lift that prerequisite, replace refreshed Planner slices, or replace independent high-risk preimplementation Validator GO. A/B/C implementation stays sequential after all gates pass.

The [current interface audit](theiss-b06-current-interface-audit-2026-10-29.md) is the source contract inventory; do not duplicate or downgrade it to the older provisional refresh. The [product specification](../../problems/01_theiss_real_data_dashboard_spec.md#first-load-regular-additions-and-clear-all) already settles ordinary APPEND, only date-overlap Load/Cancel, backend-owned calculations, all-file completion and data-only clear. No technical decision requires another business question.

## Options and selection

| Feasible path | Assessment | Decision |
| --- | --- | --- |
| Independent mutations, polling query and dialog-local state | Few initial files, but competing response owners, lost state when hidden, same-generation status races and repeated completion effects need separate repairs. | Reject. |
| One feature controller, pure reducer, explicit operation lane and existing QueryClient | Fits current stack; one authority handles fixed inventory, reads, writes, uncertainty and visibility. Dashboard view retains its control/reset ownership. | Select. |
| Generic workflow/state-machine framework, global operation service or new backend list/idempotency/resume API | Could support wider workflows but exceeds this task and adds contracts/dependencies unsupported by accepted C. | Reject. |

Select `useManagedBatchController`, one mounted instance per actor/dashboard in `ManagedDashboardActions`. Pure `managedBatchState.ts` contains transitions/projections; API contains typed HTTP functions and status-key factory. Dialogs render the controller and own no transport/polling. This is a domain-specific reducer/hook, not a general workflow engine. Keep byte transfer sequential with one request at a time. Keep legacy `uploadFile`, `useProcessingStatus`, `UploadModal` and unmanaged host behavior intact.

## Agent-first action parity

The current `AGENTS.md::Agent-First / API Parity Rule` applies to this design: every user-facing action has an API or callable equivalent, UI/API share business logic, and filters/sorting/pagination/search are testable without a browser. Existing C routes and `IngestionBatchService` remain the sole business authority for authorization, admission, lifecycle, overlap, APPEND and clear. Client orchestration must not reimplement those rules or introduce a browser-only way to change data.

Export a concrete `createManagedBatchController` callable from `model/useManagedBatchController.ts`, alongside its thin React hook adapter. It owns the already-selected reducer, single lane, finite timers and scoped storage; it accepts the existing typed API/QueryClient plus narrow storage and clock functions for deterministic tests. Its public commands return settled promises or typed refusal/outcome state and its read-only snapshot supplies progress/errors. The hook subscribes to that same controller; buttons call the same commands. No generic command bus, workflow framework, agent-only endpoint or new CLI is needed. File-bearing commands accept supplied `File`/`Blob` handles; automated clients can also call the accepted multipart endpoint directly.

| User-facing action | Programmatic equivalent / shared authority | Required test without a browser |
| --- | --- | --- |
| Select files, remove/reorder draft members | Controller `setFiles`, `removeDraftMember(localId)`, `reorderDraftMembers(localIds)`; pure draft transitions in `managedBatchState.ts`. | Plain TypeScript reducer/controller tests: suffix/basename/count constraints, duplicate names, stable IDs and immutable admitted inventory. |
| Start upload / transfer whole fixed set | Controller `start()` orchestrates `ingestionBatchApi.create/uploadMember/finalize`; existing C `create/upload_member/finalize` own acceptance. | Callable controller with deferred API/clock/storage: one declaration, ordinal slot mapping, sequential transfers, all-uploaded guard, one finalize, pre-dispatch persistence failure and unknown writes. Existing API tests exercise real service validation independently. |
| Observe status, refresh/retry observation, reopen known operation | Controller `observeKnownBatch(batchId)`, `refreshStatus()`; `ingestionBatchApi.getStatus` / C `status`. | Headless scope, generation, polling-budget, reconciliation, reload, auth-loss and late-response tests. QueryClient uses actual5min defaults. |
| Load overlapping period | Controller `loadObservedWarning()` captures the current tuple; `ingestionBatchApi.load` / C `load`. | Exact generation/revision payload, no duplicate tuple, repeated warning requires new explicit command; server overlap/APPEND tests remain authoritative. |
| Cancel/Stop | Controller `cancel()` performs the selected abort/read/cancel sequence; `ingestionBatchApi.cancel` / C `cancel`. | Deferred upload/cancel/publish race and unknown-cancel tests, including server refusal; transport abort never reports server cancellation. |
| Hide/reopen dialog, release operation view | Controller `setVisible(boolean)` and `dispose()`; presentation changes do not mutate server data. | Callable commands prove hide preserves ownership/observation, dispose revokes local responses and sends no Cancel. |
| Acknowledge unknown create and explicitly begin a new attempt | Controller `acknowledgeUnknownCreate()` clears only the disclosed local sentinel; a subsequent `start()` is a new explicit operation. | Headless test proves acknowledgment itself sends no request and creates no recovered/fabricated batch ID. |
| Open/dismiss clear confirmation; confirm Delete all data | Pure confirmation state plus scoped `confirmClear({dashboardId})` command; `ingestionBatchApi.clearData` / C `clear`. Direct API invocation is the programmatic destructive action. | Callable tests for scope capture, no request on dismissal, one DELETE on confirm, refusal/unknown outcomes and no automatic retry. Confirmation is a local intent boundary, not duplicated backend business logic. |
| Retry post-publication/reset dashboard refresh | Existing typed seam callbacks `refreshAfterBatch`, `acceptClearResult`, `reconcileCurrentData`; shared scoped QueryClient barrier. | Real-hook/QueryClient tests without an actual browser prove current metadata network read, awaited cancellation, reset controls and no mutation replay. |
| Reset controls; choose rating/audience/date/filter; load more/Select all/retry options | Existing `useManagedDashboardControls` callable methods/pure normalization plus `requestManagedQuery`, `useManagedOptionPage` transport and `enumerateAllOptionValues`; C/B04 query service owns calculation/filter validity. | Pure context/default/reset tests and existing transport/enumeration tests cover filtering, stable selection order, offset/limit, total bounds and cancellation. Test any newly added sorting/search by pure transforms/request payloads; B06 adds neither search nor sorting endpoints. |
| Inspect per-file/overall progress, failures, historical counts | Read-only controller snapshot and pure `managedBatchState.ts` projections of BatchStatus. | Headless status fixtures prove byte/phase/publication distinction, generation reset, zero-eligible result and historical completion authority; visual components consume the same projections. |

Every implemented command must be exported through the upload feature's narrow public seam and usable without clicking or rendering a modal. Headless callable/API tests establish behavior; component and actual synthetic browser acceptance still verify presentation/integration and remain required gates.

## Exact API and vocabulary

Create `shared/types/ingestionBatch.types.ts` with wire interfaces named `BatchInput`, `BatchCreateRequest`, `BatchLoadRequest`, `BatchCounts`, `BatchFailure`, `BatchMemberStatus`, `BatchPublicationResult`, `BatchStatus`, `BatchClearResult`. Mirror `models/ingestion_batch.py` field names and required/default/null behavior; UUID/date values are strings, tuples become arrays. In particular `published_revision: number | null`, `delivery_uncertain: boolean | null`, nullable warning/error/result/counts remain explicit. `BatchFailure.code` is existing `ErrorCode`; clear uses existing `DashboardPackageDataState`. Do not add bytes, deadlines, reset epoch, frozen context, response sequence or idempotency fields to BatchStatus.

Mirror whole consumed const/type families `IngestionBatchStatus`, `IngestionMemberStatus`, `IngestionCleanupStatus`, `FileExtensionEnum` in `shared/types/enums.ts`, remove precisely those four from `SERVER_ONLY_FAMILIES`, and register all four in the bidirectional parity test. Keep `IngestionDeliveryStatus` server-only. File extensions are exactly `csv` and `csv.gz`. Derive terminal/cancellable sets from the actual mirrored members, not legacy ProcessingStatus.

`features/upload/api/ingestionBatchApi.ts` exports:

```ts
interface BatchRequestOptions { signal: AbortSignal }
interface MemberRequestOptions extends BatchRequestOptions {
  onUploadProgress?: (event: AxiosProgressEvent) => void
}
batchStatusQueryKey(actorId: string, dashboardId: string, batchId: string)
// Returns ['ingestionBatch', actorId, dashboardId, batchId] as const.
ingestionBatchApi.create(dashboardId, request, options): Promise<BatchStatus>
ingestionBatchApi.uploadMember(dashboardId, batchId, memberId, file, options): Promise<BatchStatus>
ingestionBatchApi.finalize(dashboardId, batchId, options): Promise<BatchStatus>
ingestionBatchApi.getStatus(dashboardId, batchId, options): Promise<BatchStatus>
ingestionBatchApi.load(dashboardId, batchId, request, options): Promise<BatchStatus>
ingestionBatchApi.cancel(dashboardId, batchId, options): Promise<BatchStatus>
ingestionBatchApi.clearData(dashboardId, options): Promise<BatchClearResult>
```

Routes/status codes/permission/refusal semantics remain exactly the audit's seven-operation table. Multipart field is `file`; let Axios/browser set the multipart boundary. Every request uses `axiosInstance`, `skipErrorToast: true`, finite timeout, AbortSignal and the selected auth opt-out below. No managed Overwrite parameter or client aggregate computation. Preserve reviewed RFC7807 details inline; managed errors must not reuse the legacy hardcoded “maximum 100 MB” copy as a server capacity promise.

## Single response and operation authority

Controller scope is immutable `{actorId, dashboardId, batchId | null, sessionId}`; each async operation captures scope, monotonically increasing local operation ID, lane epoch and AbortController. A scope change immediately revokes authority, aborts local reads/transfers and discards late responses. JWT refresh is not actor change. Auth identity must finish resolving before restoration; initial missing production memory token during cookie-backed reload must not erase the stored batch.

Keep exactly one lane for status reads and batch writes. Before a write: synchronously mark the lane busy/increment epoch, disable scheduled reads, abort/await the earlier status request and `cancelQueries` for the exact actor/dashboard/batch key, then send once. Requests queued in the client must recheck authority before sending. No same-generation state ranking is invented. A delayed poll from the previous epoch cannot commit even when its generation equals the mutation response.

Status observation uses controller-owned self-scheduling and `queryClient.fetchQuery({queryKey, queryFn: ({signal}) => getStatus(...), staleTime: 0, retry: false})`. Start the next timer only after the previous read settles. The reducer receives status only after scope/operation/epoch guards; then update the accepted status cache. Do not mount a second autonomous polling hook or render unguarded cached query data. Replace the provisional `useIngestionBatchStatus` requirement with this controller-owned observer in Planner; a second transport owner adds no value.

Validate response dashboard/batch/member identity and ordinal inventory before accepting it. Generation lower than accepted generation is discarded and causes explicit status-unavailable/recheck behavior if it came from the current serialized read; do not silently loop on a replica-like stale response. Higher generation replaces generation-scoped member counts, phases, warnings, progress and pending Load acknowledgment; progress can fall. Same-generation later reads may update cleanup; do not impose a fabricated monotonic phase ladder. HTTP refusal and transport uncertainty are separate from server FAILED.

Finalize/Load response `delivery_uncertain=true` remains a diagnostic until observed progress makes that delivery attempt obsolete. GET null cannot establish broker recovery. Completed publication always outranks an older transport error; failed cleanup never becomes failed publication. On terminal status stop active polling. Offer one bounded explicit status refresh for later cleanup observation; do not poll completed batches indefinitely.

## Inventory, progress and visibility

Draft items are `{localId, file, filename, extension}`. Generate localId independently of filename; remove/reorder only before create. Validate only known declaration constraints locally: 1–64 files, supported suffix, display basename length <=255. Server enforces configured lower count, MIME, compressed/expanded/cumulative limits, schema and deadlines. On configured-count 422 preserve draft and show returned limit/detail; user adjusts before a new explicit admission. No invented capabilities endpoint or unmeasured 35-file promise.

Freeze declaration ordinal on create and verify the returned contiguous inventory before binding local items to server member IDs. Sequential transfer updates local byte values by local/member identity. Finalize only after authoritative statuses establish every member UPLOADED; do not trust byte callbacks as upload acknowledgment. A definite validation refusal pauses the admission and offers server cancellation/observation; never finalize a partial set.

Byte100 means transferred. Member PREPARING/PREPARED/COMPLETED labels come from the server; no fabricated preparation percentage. Overall progress uses the server progress, with a phase label and uploaded/prepared count labels; explain that uploaded count is processed transfer slots, since FAILED is counted server-side. Success100 requires batch COMPLETED and all members COMPLETED. An internally inconsistent COMPLETED payload is a contract error requiring refresh, not success. Display immutable server source/eligible/excluded/aggregate counts, without summing aggregate member counts into a merged total. Zero-eligible completion says no eligible rows were added and does not say the dashboard was cleared or revision advanced.

Only AWAITING_CONFIRMATION displays date-period overlap and Load/Cancel. Load captures exact `{generation,warning_revision}` and sends once. Remaining non-null warning fields outside that state do not render decisions. A repeated warning with new generation/revision requires fresh explicit Load. PUBLISHING has no Cancel action. Hide keeps the outer controller and status badge alive and lets accepted transfer/processing continue. Navigation/unmount aborts local transport, preserves known ID, and does not send server cancellation. Explicit Stop aborts/settles transfer, reconciles GET, then sends one admissible server Cancel if state allows it. A failed/uncertain Cancel retains the operation/error; closing is never relabeled as cancellation.

## Recovery decisions without write replay

All requests are single-send. A completed HTTP response with a reviewed business refusal is reported as that refusal. Timeout, network loss, aborted in-flight write, and unexpected 5xx after a mutating request are treated as possibly committed; HTTP status alone does not make a 500 safe to replay. Distinguish a client abort before dispatch, which sent nothing. No automatic mutation retry exists in controller or QueryClient.

| Attempt with unknown outcome | Fresh GET/metadata can establish | Selected next behavior |
| --- | --- | --- |
| Create, no ID received | Nothing: no public lookup/list route exists. | “The server may have created this upload, but its ID was not received. It cannot be recovered here.” Retain explicit unknown-create state; do not automatically create again. An explicitly acknowledged new attempt is a new operation and may leave the former admission to server expiry; disclose that limit, without claiming deduplication. |
| PUT known member | UPLOADED or later means that slot advanced. DECLARED does not prove that an earlier handler cannot still finish. | Skip an observed uploaded slot; continue remaining untouched slots only with still-owned in-memory Files and a resolved attempted slot. Otherwise observe or cancel; never resend the ambiguous slot. |
| Finalize | Beyond ADMITTING proves acceptance occurred. ADMITTING alone does not prove nonexecution. | Observe accepted processing; unchanged state remains uncertain. Never finalize again automatically. |
| Load | Higher generation/non-warning proves advancement; a later warning can require a new explicit decision. | Do not repeat the attempted generation/revision. Unchanged warning remains uncertain; observe or cancel. Fresh later warning permits a newly captured explicit Load. |
| Cancel | CANCELLED proves cancellation; another terminal state is its actual outcome. | Until then show cancelling/outcome unknown; observe, never claim data unchanged based solely on the click. PUBLISHING may win the race. |
| Clear | Fresh current metadata proves current dataset state/epoch, not who executed a particular lost DELETE. | Refresh current dashboard and reset presentation if an observed epoch advanced; keep “clear outcome unknown” instead of success. Do not automatically DELETE again. A later reset requires a new confirmation against fresh current context. |

After known-ID uncertainty, reconciliation precedes every next operation. Use the read budget below; exhaustion retains unknown state and offers explicit Refresh status. A 400 transition or generation refusal is followed by a status read before updated actions are enabled. A fresh 403/404 stops reads and mutations, clears unauthorized identity/cache and shows reviewed access/not-found copy. Do not fall back to legacy upload for incompatible managed data; status/cancel/clear remain available recovery paths according to permissions.

## Local reload persistence and logout

Use sessionStorage, not localStorage/IndexedDB/File serialization. `managedBatchState.ts` owns validation of a small versioned record: `{version:1, actorId, dashboardId, batchId, pendingWrite?}` for known admissions. `pendingWrite` is only attempted operation identity: upload/memberId, finalize, Load/generation/warningRevision, or Cancel. Write it before dispatch; clear it only on a definite refusal/non-dispatch or observed authoritative resolution. This tiny discriminator is necessary because ID alone cannot preserve unknown-write ownership across reload; it stores no resume data. A separate actor/dashboard action sentinel records `create_outcome_unknown` or `clear_outcome_unknown` before dispatch, replacing/removing it when definitely resolved; it cannot overwrite an existing known batch record. Store no files, bytes, filenames, JWT, server paths, result cache, frozen epoch or source hashes.

**Storage failure policy:** before every managed write, synchronously persist and validate its minimal attempted-operation identity/sentinel. If that step throws or cannot be read back, do not dispatch HTTP; return typed `persistence_unavailable` client state with “The request was not sent because upload recovery state could not be saved.” Draft edits and observation remain available; an explicit retry repeats persistence first, never a previously dispatched write. Do not downgrade silently to an untracked admission/Load/clear. If a successful create response arrives but replacing its prewritten sentinel with the known ID fails, retain the ID in memory, stop further transfer/finalize writes, display the known ID and storage error, and continue observation; reload conservatively finds the existing unknown-create sentinel. If removing a resolved pending marker fails, keep it conservatively until a later successful persistence/read reconciliation. Noncritical saved-control/storage cleanup failures do not fabricate server failures or undo completed publication/clear. Programmatic controller calls use the same policy; existing server API stays usable directly under its established authorization/lifecycle contract.

Restore only after the current actor is known, for the exact dashboard. GET the ID before showing actionable state and reconcile any pendingWrite first. Files are gone after reload: an ADMITTING batch with DECLARED members offers observe/cancel and a new batch after terminal cancellation; it does not request same-name files as a purported byte resume. A fully uploaded admission can offer explicit finalize when its validated record has no unresolved finalize; a record lacking the current version/operation discriminator is observation-only until cancelled. Existing processing/warning states remain observable; Load is enabled only for a fresh warning with no unresolved attempt of that exact tuple. Unknown Cancel stays observation-only until terminal or a definite refusal is known. The persisted clear sentinel causes a fresh metadata read and unknown-outcome copy, never another DELETE or a success claim.

For deterministic cleanup even after the dashboard unmounts, add a small shared auth storage boundary: `shared/auth/sessionStorage.ts` exports an authenticated-session key prefix and `clearAuthenticatedSessionStorage()`, which removes only keys with that prefix. Batch/control storage uses that prefix; `shared/auth/actions.ts::logout` clears it in finally. This is two constants/helpers, not a callback registry or global workflow service. Controller also removes its record/cache on confirmed identity loss/access loss and revokes old authority. Do not clear on transient token rotation. New actor cannot read another actor's key or cache. Legacy control storage is ignored by the new restoration format and removed for that dashboard when resetting.

## Finite transport and observation defaults

These are selected client budgets, not claims about server limits; constants are centralized in the controller/API, tested with fake timers and adjustable without a new protocol.

| Work | Default bound |
| --- | --- |
| Status/metadata GET | 10 seconds timeout plus AbortController deadline; retry false. |
| Create/finalize/Load/Cancel/clear | 15 seconds timeout plus deadline; single send. |
| Member PUT | 30 seconds maximum, clipped to remaining local admission budget. |
| Whole local admission/transfer/finalize | 110 seconds from create dispatch; do not begin another transfer/finalize when budget is exhausted. Preserve known ID and observe/cancel. Server may configure a shorter deadline, which remains authoritative. |
| Healthy active observation | Every 2 seconds after previous request settles, foreground only; no overlapping request. Stop after 300 automatic reads or 15 minutes per observation session, whichever comes first. Offer Refresh status to begin another explicit observation session. |
| Consecutive transient read errors | Retry at 2/5/10 seconds, then pause with explicit Refresh status. No retry on fresh 401/403/404 or other reviewed business refusal. 429 respects a finite Retry-After <=30 seconds; otherwise pauses. |
| Reconcile uncertain known write | At most 3 GET attempts, using same timeouts/backoff and at most 45 seconds overall; unchanged responses do not authorize replay. |
| Focus/reopen | One fresh GET through the same lane, coalesced with pending read; never enqueue duplicate reads or revive an unauthorized/terminal polling loop. |

Axios timeout alone does not bound shared 401 refresh/queue time. Add opt-in `skipAuthRefresh?: boolean` in `shared/api/axiosRequestConfig.ts`; check it at the start of the interceptor's 401 branch, before queue/refresh/replay, and reject the original 401 unchanged. Every new B06 request sets it. This preserves legacy auth replay behavior and prevents every B06 write from being replayed under the interceptor. B06 surfaces reauthentication and pauses observation; after established auth returns, GET reconciles a known batch before actions. Initial cookie-backed identity restoration remains owned by existing auth. Do not add a second silent refresh loop. Metadata refresh calls made by B06 must also carry the bounded opt-out configuration.

## Fresh header seam and module ownership

Keep `ManagedDashboardView` as owner of controls, option enumeration and coherent dataset transitions. Extend its existing `ManagedHeaderSeamContext` in `managedDashboardViewState.ts` with these narrow capabilities, preserving dashboard/query/dataStatus fields:

```ts
interface ManagedDataActions {
  refreshAfterBatch: (batch: Pick<BatchStatus, 'id' | 'generation' | 'status' | 'result'>) => Promise<void>
  acceptClearResult: (result: BatchClearResult) => Promise<void>
  reconcileCurrentData: () => Promise<void>
  dataTransitionPending: boolean
}
// ManagedHeaderSeamContext extends ManagedDataActions.
```

Callbacks validate current dashboard/actor scope and own the refresh barrier. They do not expose mutable controls or raw resetAll to upload feature. Mount `ManagedDashboardActions` in `DashboardView` through the existing render-function headerActions seam. Place this composition component in `features/dashboards/ui/managed/ManagedDashboardActions.tsx`; it combines `ClearDashboardDataDialog` with the upload feature public export. It receives current seam context and mounts `useManagedBatchController` once. Upload feature exports controller/modal/types through a narrow `features/upload/index.ts`; upload modules never import dashboard feature internals. Shared wire types carry the callback payloads. VIEW may observe known status; EDIT/ADMIN may mutate, with system ADMIN authority reflected from current shared identity. Fresh server authorization still wins.

Planner must expand B06 file ownership beyond provisional lists: upload controller and public index; dashboard host/actions/seam/state hook; metadata API and managed query enablement; shared auth request config/interceptor and narrowly scoped auth storage cleanup; tests for those seams. No production edit is authorized by this research note.

## Awaited dashboard generation barrier

Add `dashboardApi.getDashboard(id, options?: {signal?: AbortSignal; skipAuthRefresh?: boolean; timeout?: number})`; `useDashboard` passes its query signal. All force-refresh paths, including existing `refreshGeneration`, use `fetchQuery` with `staleTime:0`, `retry:false`, consumed query signal and finite B06 options when invoked by the action barrier. This fixes the concrete fresh-cache path under app `staleTime=5min`; invalidation alone is insufficient as a freshness contract.

For accepted clear or observed completion, the managed view serializes one barrier:

1. Claim actor/dashboard transition authority synchronously; gate managed chart/options hooks and disable direct option actions. Abort current direct Select-all/page operation, revoke its operation identity, clear candidate/accepted metadata authority and pending failures. This must happen before awaiting cancellation.
2. Await `cancelQueries` for exact dashboard metadata key and both scoped managed prefixes. Consumed signals and the existing request guard prevent late response commits. Include prior refreshGeneration/detail reads; do not leave untracked metadata requests that can overwrite clear state.
3. Remove scoped managed chart/options cache entries, rather than leaving same-fingerprint rows fresh for five minutes. Do not touch another dashboard, unmanaged aggregates/filter cache or definition/layout caches.
4. On confirmed DELETE200, validate returned dashboard ID and EMPTY data state; patch only `config.package_data_state` in existing dashboard detail with returned revision/epoch. This is authoritative immediate reset state, not optimistic clearing. Reset controls/debounce/storage in the view before fresh data requests are allowed. Then force GET current metadata; it can show a newer concurrent valid publication and must not be overwritten by a late replay of the clear patch.
5. On completion, force GET metadata before enabling new managed reads. Never stamp BatchStatus.result into dashboard metadata; result is historical and lacks reset epoch. On lost clear, force GET only; do not stamp a hypothetical clear response. Apply reset behavior if the observed metadata epoch changes.
6. Commit only the newest barrier's metadata for the still-current actor/dashboard, invalidate scoped managed caches with `refetchType:'none'`, release the gate, and let current hooks issue current-context/current-generation reads. Existing full-generation comparison remains a second defense. If refresh fails, keep charts/options withheld with an inline retry action; do not bring stale data back.

`useInvalidateDashboard` managed helpers become async and await cancellation. Add a small combined scoped cancel/remove helper as needed; view owns control cancellation and metadata ordering. Refuse concurrent local clear/upload mutations while a barrier is pending. Clear may be requested during known background work when no local HTTP mutation is pending; accepted server epoch fencing, not client Cancel, protects the reset.

Extend `UseManagedDashboardControlsParams` with actorId and resetEpoch. Persist `{fingerprint, resetEpoch, selections}` under an actor/dashboard key; restoration requires both fingerprint and epoch. Reset epoch change cancels pending 300ms debounce, drops stored selections, invalidity and data-derived controls, then restores declared defaults. Old fingerprint-only storage does not restore. Empty data cannot silently select a nonexistent audience; retain declared default policy and require choice when options cannot establish it. Publication with the same epoch preserves valid choices and uses existing returned validity. This also handles externally observed clear and reload, not just the local button callback.

## Completion versus current data

Historical `COMPLETED` plus immutable counts is always displayed as operation history. It never alone says “dashboard currently contains these rows.” On initial restore whose first GET is terminal, treat it as history and do not fire a new success effect. On a nonterminal-to-COMPLETED observation in the mounted controller, consume `(actor,dashboard,batch,generation)` once before starting the barrier; repeated polls/effects cannot restart it. Cache refresh failure offers retry of the read barrier, not replay of publication. On remount, first-terminal restoration again stays history, so a persistent success-consumption ledger is unnecessary.

For a live locally created operation, record the locally observed resetEpoch in memory only as UI authority, never label it the server's frozen epoch. After fresh metadata, suppress current-upload success copy if that local epoch is no longer current. A restored operation has no such authority and uses neutral “Batch completed” history copy, even if it completed while this observer was open. A zero-eligible completion can legitimately retain the same revision; still consume counts and refresh once. An old completed batch after clear never patches metadata, resets EMPTY to compatible, or restores old chart cache. An old nonterminal batch after clear is observed through server fencing; an unexpected later completed result remains history while metadata controls the current body.

## Clear confirmation and recovery copy

Confirmation names the current dashboard and says imported chart data, imported options and coverage will be removed, while dashboard configuration, charts and access remain. Buttons are Cancel and Delete all data. Closing/Cancel sends no request; confirm sends exactly one DELETE data, with no dashboard-delete call. Capture the dashboard scope on open, invalidate that confirmation when scope changes, and disable duplicate confirms while pending. A reviewed refusal leaves current data displayed with inline detail. An unknown outcome preserves current metadata until a fresh read resolves current state, clearly marks uncertainty, and offers refresh; no automatic destructive retry. Once a clear200 is accepted, an unavailable later metadata GET may show the returned EMPTY state plus refresh error, but cannot claim reset failed or undo completed deletion.

## Meaningful verification handoff

Use current Vitest/Testing Library and real QueryClient with production `staleTime: 5*60*1000` in integration tests. Avoid a wrapper that globally sets staleTime0 and hides the actual defect. Use deferred promises and fake timers for raced responses; test observed public behavior, not reducer implementation copies.

| Scope / proposed files | Required behavioral proof |
| --- | --- |
| `ingestionBatchApi.test.tsx`, enum parity and shared Axios tests | Exact seven request contracts, auth/no-toast config, multipart slot identity, finite timeout/signal, all four consumed enum families. A real interceptor 401 path must not enter refresh queue or replay B06 writes; legacy request still follows existing behavior. |
| `managedBatchState.test.ts`, new `useManagedBatchController.test.tsx` | Deferred pre-write same-generation poll cannot overwrite mutation; old actor/dashboard/batch and lower generation discarded; newer generation clears prepared/count/warning projection and can decrease progress. Accepted COMPLETE beats late transport errors; cleanup failure stays separate. |
| Controller uncertainty fixtures | Inject response loss after simulated create/PUT/finalize/Load/Cancel commit. Assert one write, GET reconciliation, unchanged GET stays unknown, advanced slot is not resent, broker-null GET does not erase delivery diagnostic. Cancel race with PUBLISHING/COMPLETED stays truthful. |
| Modal/progress | Duplicate filename independent removal/bytes/member IDs by ordinal; frozen membership; file1 PREPARED plus file2 PREPARING cannot show completed; byte100 never means server publication; repeated warning requires fresh explicit Load; merged counts and zero-eligible counts are consumed unchanged. |
| Reload/visibility/auth | Same known ID restored once after actor identity resolves; DECLARED member with missing File cannot resume; hide/reopen preserves owner; unmount abort does not Cancel; unknown-create/clear sentinels and attempted operation identity survive reload without replay; logout cleanup runs even if dashboard already unmounted; different actor cannot see cache/ID. VIEW versus EDIT/ADMIN, fresh403/404/401 stop behavior. |
| `ManagedDashboardActions.test.tsx`, `ClearDashboardDataDialog.test.tsx` | Confirmation scope/copy/cancel/no-delete/double-click/refusal/unknown outcome. Barrier retry never repeats DELETE. Terminal restored history causes no new success mutation or body resurrection. |
| Real-hook `ManagedDashboardView.test.tsx` and state tests | Seed fresh metadata/chart/options under real5min defaults; defer old detail/chart/page/Select-all and pending debounce; clear same fingerprint with new epoch; resolve old reads last. Returned reset state wins, old rows/options/selections cannot return; actual network metadata GET occurs despite fresh cache. Also test metadata read failure, external clear, concurrent newer publication, zero-eligible no-revision-change completion and historical result after clear/remount. |
| Host/legacy regression | Managed action mounted through typed seam, no unmanaged modal for managed binding; existing unmanaged upload and scoped legacy invalidation remain compatible. |

Run focused slice tests, current lint/build scripts, and accepted backend contract checks according to canonical task using isolated synthetic services. Use parent-established maxWorkers2 when full frontend evidence is required; do not infer browser GO from component tests. Actual synthetic API/worker/browser journey afterward must include >=2 files, real transfer/preparation/publication, overlap Cancel/Load, malformed member, hide/reopen/reload and confirmed data-only clear with preserved IDs/access and old-job fence. Real35-file capacity/deployed RQ/shared-volume/real exports remain B07 boundaries.

## Evidence, confidence and unresolved boundaries

**HIGH facts:** Source contracts and architectural seams above are corroborated by `models/ingestion_batch.py::{BatchInput,BatchStatus,BatchClearResult}`, `models/enums.py::{FileExtensionEnum,Ingestion*Status}`, `ingestion_batch_service.py::{create,status,upload_member,finalize,load,cancel,clear}`, `ingestion_batch_worker.py::publish_prepared`; frontend `DashboardView`, `ManagedDashboardView::{refreshGeneration,cancelOptionOperation,operationRef,seamContext}`, `managedDashboardViewState.ts::ManagedHeaderSeamContext`, `managedDashboardState.ts::{persistSelections,loadStoredSelections,resetAll}`, `dashboardApi.ts::{getDashboard,useDashboard,useInvalidateDashboard}`, `axiosInstance.ts`401 branch, `axiosRequestConfig.ts`, `shared/auth/{identity,actions,tokenStore}`, `app/providers.tsx`, and enum parity tests. Acceptance runtime provenance belongs to the linked C/B05 records, not a rerun here.

**HIGH library facts:** Installed `@tanstack/query-core`5.101.0 `src/queryClient.ts::{fetchQuery,cancelQueries,invalidateQueries}` confirms fresh cached fetchQuery may return without network, cancellation is awaitable, and invalidate supports no immediate refetch. Installed Axios1.16.0 `index.d.ts` exposes timeout/signal/upload progress. [Official QueryClient documentation](https://tanstack.com/query/latest/docs/framework/react/reference/classes/QueryClient) confirms freshness controls; [query cancellation](https://tanstack.com/query/latest/docs/framework/react/guides/query-cancellation) requires consuming the signal to abort transport. [Axios cancellation](https://axios-http.com/docs/cancellation) supports AbortController; [request configuration](https://axios-http.com/docs/req_config) documents timeout/progress options. These references support library mechanics, not project-specific recovery claims.

**MEDIUM selected engineering inferences:** serialized authority, budgets, auth opt-out, minimal sentinel, history-first remount behavior and the reset barrier are maintainable choices derived from those verified constraints. Their correctness must be proved by the targeted deferred-request/controller tests and independent validation; they are not claimed to exist today. Client110s admission budget intentionally cannot guarantee an unknown configured server deadline or real35-file throughput.

**Contradictions resolved:** generic AGENTS stack prose says React18, while installed frontend is React19/MUI9; use installed APIs. Earlier prose implying fingerprint-only protection/no full-generation rejection is stale; existing full signatures remain. Existing comments claiming fetchQuery rereads metadata do not override the verified5min cache path. GET `delivery_uncertain:null` is not broker recovery, and uploaded_members includes FAILED rather than a strict successful-upload count. Old specification observations saying no clear endpoint describe pre-C source and are superseded by accepted producer implementation.

**Remaining evidence/gates:** current B05 actual browser/overall acceptance; refreshed exact Planner slice ownership; independent preimplementation Validator GO; all B06 implementation/runtime/browser verification. Unknown create ID recovery and proof of a lost DELETE's causal execution are unavailable by contract and remain explicit product recovery limits, not requested backend repairs. No unresolved business choice or new producer implementation is required by this selected path.
