---
id: upload-ui
domain: frontend
tags:
  - file-upload
  - csv
  - react-dropzone
  - upload-modes
  - processing-status
  - api-integration
  - file-validation
  - modal-dialog
related:
  - frontend-security
  - processing-api
  - pages
  - frontend-architecture
---

# Upload UI

## Overview

There are **two** upload paths, and they do not share code:

| Path | Entry point | Transport | Status source |
| --- | --- | --- | --- |
| Legacy | "Upload Data" on `DashboardView` → `UploadModal` | `POST /api/v1/upload/{dashboard_id}` | polled `GET /api/v1/upload/status/{task_id}` |
| Managed (packaged dashboards) | `ManagedDashboardActions` in the V2 host → `ManagedBatchUploadModal` | the managed [ingestion-batch operations](../99-reference/api-capability-inventory.md#ingestion-batches-managed-eight-operations) (the host performs the capability read; the dialog issues no request) | the authoritative `BatchStatus` the server returns |

The rest of this page documents the **legacy** path. The managed path is
documented in [Managed batch dialog](#managed-batch-dialog) below.

The legacy upload feature (`features/upload/`) provides the UI and API integration for uploading CSV and CSV.gz files to a dashboard. Upload is implemented as a **modal dialog** (`UploadModal`) opened from the DashboardView page, rather than a separate page. This eliminates page navigation during upload and provides a smoother user experience.

**Access:** Restricted to users with `admin` or `editor` roles. The "Upload Data" button is only visible to these roles on the DashboardView page.

## Upload Modal

**Component:** `features/upload/ui/UploadModal.tsx`

The `UploadModal` is a reusable dialog component that accepts `open`, `onClose`, `dashboardId`, and `onUploadComplete` props. It is rendered inside `DashboardView` and opened via the "Upload Data" button.

### UI Elements

| Element | Type | Description |
| --- | --- | --- |
| Mode toggle | `ToggleButtonGroup` | "Overwrite" (reset all data) / "Append" (add new rows) |
| File dropzone | `FileDropzone` | Drag-and-drop area; accepts `.csv` and `.csv.gz` |
| File list | List | Selected files with remove buttons and file sizes |
| Upload queue | Paper section | Per-file progress bars with status indicators |
| Start Upload button | `Button` | Begins sequential upload of all files; disabled while uploading |
| Cancel/Close button | `Button` | Closes the modal; disabled while uploading, labeled "Close" when complete |
| Success alert | `Alert` | Shown when all files are processed successfully |

### Upload Modes

| Mode | Enum Value | Description |
| --- | --- | --- |
| Overwrite | `UploadMode.OVERWRITE` | Replaces all existing aggregated data for the dashboard |
| Append | `UploadMode.APPEND` | Adds new data rows to existing aggregated data |

## File Dropzone

**Component:** `features/upload/ui/FileDropzone.tsx`

Built on `react-dropzone` with the following configuration:

### Accepted File Types

- **Extensions:** `.csv`, `.csv.gz`
- **MIME types:** `text/csv`, `application/gzip`, `application/x-gzip`

### Client-Side Validation

1. **MIME type check:** Files are filtered by MIME type via the dropzone `accept` prop.
2. **Extension check:** Additional validation ensures the filename ends with `.csv` or `.csv.gz`.
3. **Rejection handling:** Invalid files trigger a toast error message.

### UI States

- **Idle:** "Drag & drop files here, or click to select"
- **Drag active:** Border and background highlight changes; "Drop files here..."
- **Files selected:** File list with name, size, and remove button for each file

## Upload Flow

```
User clicks "Upload Data" on DashboardView
        │
        ▼
UploadModal opens (Dialog)
        │
        ▼
User selects mode (overwrite/append)
        │
        ▼
User drags/drops files onto dropzone
        │
        ▼
Client validates file extensions and MIME types
        │
        ▼
Files appear in the upload queue
        │
        ▼
User clicks "Start Upload"
        │
        ▼
For each file:
  ┌─────────────────────────────────┐
  │ POST /api/v1/upload/:dashboard_id│
  │ Query: mode=overwrite|append     │
  │ Body: multipart/form-data        │
  │ Progress: tracked via callback   │
  └────────────────┬────────────────┘
                   │
                   ▼
  On success: { task_id, filename, dashboard_id, status: "uploaded", message, uploaded_at }
  On failure: error toast, file marked as ERROR
                   │
                   ▼
All files uploaded → poll processing status
        │
        ▼
GET /api/v1/upload/status/:task_id (polled via TanStack Query)
        │
        ▼
Status = 'completed'
  → toast success → onUploadComplete callback → modal closes
  → dashboard data invalidated and refetched
```

**Key difference from page-based flow:** There is no page navigation. The modal stays open during upload, shows progress inline, and closes automatically (or user clicks "Close") when processing is complete. Dashboard data refreshes via TanStack Query invalidation.

## API Integration

**Module:** `features/upload/api/uploadApi.ts`

| Function | Method | Endpoint | Description |
| --- | --- | --- | --- |
| `uploadFile` | `POST` | `/api/v1/upload/:dashboard_id` | Uploads a file with progress callback; query param `mode` |
| `useProcessingStatus` | `GET` | `/api/v1/upload/status/:task_id` | TanStack Query hook for polling processing status |

### Upload Request

```
POST /api/v1/upload/:dashboard_id?mode=overwrite
Content-Type: multipart/form-data
Authorization: Bearer <token>

File: <binary data>
```

**Response** (`200 OK`):
```json
{
  "task_id": "<uuid>",
  "filename": "data.csv",
  "dashboard_id": "<uuid>",
  "status": "uploaded",
  "message": "File uploaded successfully",
  "uploaded_at": "2026-05-31T12:00:00Z"
}
```

### Processing Status Polling

After all files are uploaded, the modal polls for processing status:

```
GET /api/v1/upload/status/:task_id
```

**Response:**
```json
{
  "task_id": "<uuid>",
  "status": "processing",
  "message": "Aggregating data..."
}
```

Polling continues until `status` is `'completed'` or `'failed'`. On `'completed'` a success toast is shown and the `onUploadComplete` callback invalidates the dashboard data cache; on `'failed'` the modal switches to the error state instead. A mid-job `'processing'` value is non-terminal and keeps the poll running.

## Backend Processing Pipeline

Once the file is uploaded, the backend executes the full processing pipeline:

```
Upload → Parse (Polars) → Transform (LoaderConfig) → Aggregate → Save to PostgreSQL
```

**Important:** Each upload triggers a **full recalculation** of aggregates for the dashboard. There is no incremental aggregation.

### Processing Status Lifecycle

| Status | Description |
| --- | --- |
| `started` | Task created, file upload initiated |
| `uploaded` | File saved to temporary storage, not yet picked up by a worker |
| `processing` | Pipeline execution in progress |
| `completed` | Processing completed successfully |
| `failed` | Processing encountered an error |

**Renderer note.** The modal stores the polled status into `FileUploadState.processingStatus` but no render branch reads it; the visible state comes from `FileUploadState.status` (`FileUploadStatus`: `PENDING`, `UPLOADING`, `SUCCESS`, `ERROR`). The mapping reacts to only two polled values (`failed` → `ERROR`, `completed` → success toast) and the progress bar uses the axios upload percentage, not `statusData.progress`. The `processing` state (now genuinely observable mid-job, with `progress=50`) is therefore non-terminal and rendered as the pre-existing "Success" display; `useProcessingStatus` simply keeps polling until `completed` or `failed`.

## File Upload Security

### Client-Side Checks

- File extension validation (`.csv`, `.csv.gz` only).
- MIME type filtering via `react-dropzone` accept configuration.
- User feedback via toast notifications for rejected files.

### Server-Side Enforcement

The backend independently enforces:

- **MIME type validation:** Only `text/csv`, `application/gzip`, `application/x-gzip` are accepted.
- **File size limit:** Maximum file size is enforced on the backend.
- **Rate limiting:** Upload endpoints are rate-limited.
- **Temporary file cleanup:** Files are deleted from temporary storage after processing.

**Note:** Client-side validation is a UX convenience. The backend is the security boundary — all validation is enforced server-side regardless of client behavior.

## Managed batch dialog

A packaged (managed) dashboard uses the managed ingestion batch instead of the
legacy upload loop. The dialog is `features/upload/ui/ManagedBatchUploadModal.tsx`,
mounted by `features/dashboards/ui/managed/ManagedDashboardActions.tsx` in the V2
host. It renders only the controller's snapshot; it creates no controller and
issues no request of its own.

### Effective upload policy

The client holds no member ceiling or size constant of its own. The host hook
`useManagedBatchLane` reads
`GET /dashboards/{dashboard_id}/ingestion-batches/capabilities` through
`batchCapabilitiesApi.read` and announces the five-field payload to the
controller: `max_members`, `max_member_compressed_bytes`,
`max_total_compressed_bytes`, `accepted_extensions` and
`admission_timeout_seconds`.

The server's effective policy is the authority. Its default is 64 members, 500 is
the operator candidate value whose end-to-end transfer qualification is still
pending (task 233), and 657 is the ceiling derived from the 2 MiB admission
request envelope; the browser never mirrors any of them. A draft is
validated against the advertised member ceiling and accepted input kinds, and the
advertised compressed bounds are shown beside the picker.

When the read cannot answer, the dialog states that the server's upload limits
could not be read, offers **Retry**, keeps the files already selected and
withholds Start. A missing, invalid or unavailable capability is never replaced
by a default policy.

A create's local admission budget derives from the advertised
`admission_timeout_seconds`. The server's `(server_time, admission_deadline)`
pair is anchored once on the client's monotonic clock from the first accepted
status that carries it; a later read never rebases it.

### Overlap warning and Load (three levels)

The server's typed `BatchStatus.overlap` report is authoritative. The dialog does
not infer an overlap from the incoming dates or the client's own inventory, and the
client inventory **no longer suppresses Load**: a `key_overlap` report requires a
decision even when the client sent every reported date.

- **Level 1 — `none`.** Dates do not overlap; the batch publishes silently, with no
  notice and no decision.
- **Level 2 — `date_overlap`, no matching key.** The batch shares stored dates but no
  aggregated key at the dashboard's overlap grain. The status carries an informational
  notice that those dates are added to rather than replaced; the batch proceeds
  **without** a confirmation.
- **Level 3 — `key_overlap`, at least one aggregated key matches.** The status stops in
  `AWAITING_CONFIRMATION` with the per-graph counts (aggregate rows, not source
  facts) and a `digest`. The warning states a possible double count because at
  least one aggregated key matches, whatever the metric values are — equal values do
  not make the upload a duplicate. Two controls are offered:
  - **Append anyway** calls `POST …/ingestion-batches/{batch_id}/load` with the observed
    `{generation, warning_revision, report_digest}` (`loadObservedWarning`), which adds
    the whole batch. A missing or stale tuple is refused with a problem+json `400`
    (`INVALID_TRANSITION`) carrying `details.current_report`, after which the dialog
    re-reads the status and shows the refreshed report.
  - **Cancel** calls the server cancel,
    `POST …/ingestion-batches/{batch_id}/cancel`, which writes no aggregate row and
    moves the batch to terminal `cancelled`. The published data, `published_revision`
    and `reset_epoch` are unchanged.

The check runs at the **most detailed appropriate aggregate grain the dashboard
declares** — for the current Theiss package the segment graphs (G05–G10), whose key
includes the segment dimension; the base graph and G11 are coarser and serve the date
step. The level is decided by keys, never by metric values: exact numeric equality may
serve only as a diagnostic, and `identical` counts stay in the report. A match is a
risk signal, not proof of duplication. The confirmation binds to the prepared batch and
the overlap report the operator saw, and the report digest covers only decision-relevant
content, so a drifting diagnostic count cannot re-prompt. If the published revision
changes before the write, the intersections are re-checked and the warning is shown
again only when a key still matches. The canonical contract is
[Processing API → Processing Modes](../03-processing/processing-api.md#the-append-overlap-contract-product-wide-standard).
The upload contract has no correction or rewrite step and does not route a user to
Reset; `Reset data` is a separate operation.

| Module | Role |
| --- | --- |
| `api/ingestionBatchApi.ts` | Typed callable per route: create, upload member, finalize, status, load, cancel, clear (`DELETE /data`). Captures the session revision before dispatch; no retry, no replay. |
| `model/managedBatchState.ts` | Pure draft and status rules. Member count is validated against the advertised capability ([Effective upload policy](#effective-upload-policy)), never a client constant; basenames 1–255 characters; extensions `.csv` and `.csv.gz`. `byte 100` of a local transfer is **not** completion. |
| `model/managedBatchPersistence.ts` | Write-intent record in authenticated session storage, plus separate unknown-create and unknown-clear sentinels so a lost response is reconciled, never re-sent. |
| `model/useManagedBatchController.ts` | `createManagedBatchController` — the single owner of one actor/dashboard/revision lane. Observation with bounded polling and backoff; admission, one create + sequential member uploads + one finalize; single-send Load and Cancel; confirmed clear. |
| `ui/BatchProgress.tsx` | Progress and recovery region. Renders the model's progress presentation: `view.progressLabel` normally, the transfer-only finalization line once every member is prepared (`resolveFinalizationPresentation`), and — when the producer published a `stage` — the named stage, its locally ticking measured elapsed and the frozen completed-stage durations (`resolveStagePresentation`). A genuine local byte ledger is the only value called `Transfer`; the producer's recorded ratio is the server channel. Renders the aggregate transfer count from the server's own counts (`view.counts.uploaded` / `view.counts.total`), never by counting member rows. |
| `ui/BatchFileDropzone.tsx` | Managed file selector for the draft. |

Behaviour that is deliberate and must not be "improved":

- **Completion is server-only.** A local transfer at 100 % while the server is
  still preparing is shown as *"N of N files transferred"* and is not success.
  Completion comes only from the committed `BatchStatus`.
- **Finalization is indeterminate, not a number.** Once the producer has prepared
  every member (`counts.prepared === counts.total`) but still reports `preparing`
  or `publishing`, `resolveFinalizationPresentation` in
  `model/managedBatchState.ts` withholds the server percentage. The region then
  shows a notice stating only the observed evidence — all files are prepared, the
  server is still finishing publication, and this step's progress is not measured
  — plus an indeterminate *Server finalization progress* bar carrying no
  `aria-valuenow`; the progress line keeps the transfer channel alone, or states
  that no transfer percentage is established when this client holds no byte
  ledger. The notice
  names no import step, claims no committed publication, and states no remaining
  percentage or time. It is a presentation of the already-published view: no extra
  read or write is introduced. A partly prepared batch, an
  `awaiting_confirmation` batch and every terminal outcome keep their own
  authoritative progress and controls.
- **Measured stages replace the guess without replacing 178.** Once the producer
  publishes `stage`/`stage_started_at`/`stages` (task 350), the region names the
  server's current stage — including `finalizing publication`, which the committed
  status cannot show — and renders the current stage's elapsed time, the total
  elapsed time, and the frozen durations of completed stages. The finalization
  notice described above stays visible **beside** a named `finalizing` stage: it
  explains why the server percentage is withheld, so naming the stage does not
  replace 178's presentation. Every duration is a measurement: the server's own
  span instants plus the local tick since the observation anchor
  (`view.server_time` paired with `view.at`, exactly the
  `admission_deadline` pattern). The clock is a local `setInterval` that re-renders
  the region only; it sends no request, starts no observation and adds no polling
  slot. When `stage` is absent (a legacy row, a terminal batch or a stalled lease),
  `resolveStagePresentation` returns the empty fallback and the region keeps the
  pre-existing phase chip and the 178 indeterminate finalization unchanged.
- **The transfer channel is the lane's own ledger.** `Transfer N%` is rendered only
  from the per-member byte ledger the controller projects into `resolveBatchView`;
  it is never the producer's recorded `progress`. When the client holds no ledger
  (for example after a reload) the recorded ratio is shown as the server channel
  alone, the transfer bar is not rendered, and no percentage is invented. During
  `finalizing` the server bar is indeterminate and carries no `aria-valuenow`; a
  measured local transfer may still show its own value, but the server ratio is
  never relabelled as transfer progress.
- **178 is superseded narrowly, and only here.** THF-07 supersedes task 178's
  "no telemetry, no weighted percent, no ETA, no new table" **for the managed
  upload path only**. 178's indeterminate presentation remains the required
  fallback whenever `stage` is absent. The retained rules are unchanged: no ETA,
  no locally invented or weighted percentage, no new table, and the existing
  bounded polling loop. This document is the operator-facing statement of that
  supersession; the publication atomicity fence is untouched.
- **The transferred count is the server's.** The aggregate is rendered from
  `BatchStatus.uploaded_members` (`view.counts.uploaded` of `view.counts.total`),
  not from counting member rows: a member the server received and then failed to
  prepare still counts as transferred, so a batch that stopped on an invalid row
  still shows *1 of 1*. Do not re-derive this count from per-member state. Member
  failure details and the per-member *"held by the server"* label remain
  member-derived, because they describe that one member's own state.
- **Unknown outcome is surfaced, not hidden.** A create or clear whose response
  was lost shows an explicit "could not confirm" state with no retry and no
  second Cancel. When the controller reports that reconciliation is available
  (`ManagedBatchSnapshot.readReconciliationAvailable` — an owned batch with a known
  id, the surface visible, a non-terminal status, current authority, neither
  revoked nor disposed, no write in flight and read budget remaining), the region
  offers a read-only **Refresh status** action that performs a fresh status read
  (`refreshStatus`). The action never replays the write. When there is no batch id
  or no read budget left, the region says that no status read can reconcile it and
  offers no Refresh. Load, Cancel and Start all stay unavailable while the write is
  unresolved.
  - **The warning clears when a status read settles it.** An alerted finalize is
    settled only by an authority-current status for the exact owned batch, and only
    when it proves the worker processed that batch: a worker-only batch state
    (`preparing`, `awaiting_confirmation`, `publishing`, `completed`), preparation
    evidence (`prepared_members` above zero, a member `preparing`/`prepared`/`completed`,
    or a committed `result`), or `failed` carrying a processing error code other than
    `INVALID_TRANSITION` (`provesWorkerProcessing`). Settlement clears the persisted
    write-intent record first and releases the in-memory uncertainty only after that
    write succeeded; if the storage write fails, both holds remain, so an uncertain
    write is never forgotten. No status read settles the write while the batch is
    `admitting` or `queued`, `cancelled`, `expired`, `failed` with no error at all
    (the reaper's shape), or `failed` with `INVALID_TRANSITION` (a delivery identity
    mismatch): the warning stays and the Refresh action is the only recourse.
- **A terminal outcome is always named.** A cancelled batch, and an expired
  batch that never published, show that outcome explicitly and keep the recorded
  *"N of M files transferred"* count; the progress line states that no transfer
  percentage is established instead of inventing `0 %`. An expired batch that
  already committed its publication keeps its publication counts and the
  producer's own recorded percentage on the server channel (the progress it was
  expired at, not `0 %`); a local byte ledger, when this client still holds one,
  is shown separately as the transfer channel. It is still not labelled
  "completed". A completed batch is the only terminal state shown at 100 %
  transfer.
- **A bounded server error is echoed verbatim.** A failed managed batch shows
  the server's reviewed detail, not a locally invented reason. An expanded-size
  refusal names the effective byte limit — the per-file allowance or the remaining
  batch-total allowance, whichever is smaller — as a fixed server construction.
  The number is the configured limit, not a measurement of the file, and the text
  never includes a path, filename or observed size. Other budget refusals
  (compressed size, intermediate bytes, aggregate rows, member count, and an
  exhausted batch total detected before a member is measured) keep the generic
  *"Managed batch could not be processed"* text.
- **Blank numeric cells raise a data-quality notice, not a failure.** When a
  member's status carries `blank_numeric_cells`, `ui/BatchProgress.tsx` renders one
  non-blocking warning per affected member naming the member file, the exact
  affected-record and blank-cell totals, and (when present) the affected column
  labels and a bounded list of one-based record ordinals. The text states that the
  import continued and that blanks are counted as **missing observations, not
  zero**. The same notice is published as a `blank_cells` entry in the controller's
  `notices` through the shared projection, so a programmatic caller reads exactly
  what the dialog shows. A member without the field, and a pre-125 response with a
  bare-counts payload, render no notice and are otherwise unchanged. The server
  bounds the details (50 columns, 3 records); the client echoes the server's own
  bounded labels rather than re-cutting them, and the exact totals stay exact even
  when the details are truncated. See
  [API capability inventory → Member blank-cell diagnostics](../99-reference/api-capability-inventory.md#ingestion-batches-managed-eight-operations).
- **No implicit writes.** Hiding or navigating away never issues Load or Cancel.
  Clear requires an explicit confirmation in `ClearDashboardDataDialog.tsx` and
  is gated to dashboard permissions EDIT or ADMIN (`canMutateDashboardData` in
  `ui/managed/managedDataActionsState.ts`); a VIEW-only user never sees either
  mutation control.
- **A publication outcome is stated, announced once and dismissed explicitly.**
  The success line persists until the user dismisses it; nothing removes it on a
  clock. [Managed publication outcome
  notification](#managed-publication-outcome-notification) is the full contract.

### Opening the dialog is not starting an import

"Upload data" opens the dialog for inspection and recovery; it does not admit a
batch. The two capabilities are decided separately, so an active or unresolved
import never loses its only visible route back to its progress:

| Situation | Upload data (open) | Start / draft / Reset |
| --- | --- | --- |
| Settled lane, known data state | enabled | enabled |
| Import in progress (`starting`/`uploading`/`finalizing`/`observing`) | **enabled** | Start and draft withheld; Reset withheld |
| Unknown outcome (a dispatched write never confirmed) | **enabled** | Start, draft, Load, Cancel and Reset withheld; the progress region offers a read-only *Refresh status* |
| Data state not read (`dataStatus` null) | enabled | Start withheld, Reset withheld |
| Authority expired (lane `revoked`) | withheld | withheld |
| Lane disposed | withheld | withheld |

The rules are pure functions in `ui/managed/managedDataActionsState.ts`
(`openBlockedReason`, `startBlockedReason`, `resetBlockedReason`,
`isKnownDataStatus`). Disabling is advisory: the controller still re-admits every
command and stays authoritative.

- **Opening replays nothing.** Reopening the dialog re-announces visibility
  (`setVisible(true)`) and reads the snapshot it already holds; it sends no
  create, PUT, finalize, Load, Cancel or clear. Only the controller's own
  eligible status reads resume.
- **The draft stays frozen while a batch is admitted.** `isDraftFrozen` in
  `ManagedBatchUploadModal.tsx` freezes the dropzone and the reorder/remove
  controls for `starting`, `uploading`, `finalizing`, `observing` and any
  uncertain lane, so a reopened dialog can never reshape an admitted inventory.
- **Reasons are stated, never internal identifiers.** A withheld action shows a
  short sentence: session expired, lane unavailable, data state unavailable,
  import in progress, unresolved previous import, or awaiting confirmation. The
  reason comes from the authoritative batch status the lane last read: an
  `awaiting_confirmation` batch is reported as waiting for confirmation, any
  other non-terminal status as an import in progress, and a terminal status
  reports no lane reason at all. Retryability never decides the reason. An
  active import points at the dialog as the progress and recovery route; an
  expired authority points at signing in again, never at a bypass.
- **Terminal status re-enables what is allowed.** After an authoritative
  `completed`/`failed`/`cancelled`/`expired`, Reset is offered again (subject to
  its own confirmation and single send) and Start is offered again under its own
  remaining rules: a known data state and the controller's own admission.
  Nothing is cleared, cancelled or reset merely to unlock the UI.
- **A settled attempt ends with its batch.** The lane outlives its batches — the
  mounted dashboard reuses one controller across dialog open and close — so the
  controller retires a finished attempt (`retireSettledAttempt` in
  `model/useManagedBatchController.ts`) before a new draft replaces the files or an
  explicit Start begins. The retired attempt's batch id, projected view, fault,
  overlap and indexed-date evidence, transfer ledger, progress, Load decisions and
  read budget are released, so choosing a new file and pressing Start begins a
  genuinely new attempt instead of being refused as *"The create response names
  another batch."*
- **Only a definitively terminal, settled attempt is retired.** The attempt must
  be `completed`/`failed`/`cancelled`/`expired` with nothing in flight, no
  dispatched write unresolved, no read in progress and the lane's authority still
  current. `awaiting_confirmation` is never terminal and releases nothing; the
  same holds for any non-terminal status, an unsettled or uncertain attempt, a
  revoked or disposed lane, and a lane whose intent persistence froze
  (`intentsFrozen`, permanent) — that last case refuses the transition truthfully
  rather than proceeding. When any term fails, nothing is released and the
  existing refusal path is unchanged.
- **Retirement preserves the lane's fences.** The monotonic epoch, operation id
  and observation sequence keep advancing. The lane's visibility, its spent clear
  tokens and its admission window belong to the lane, not to the attempt, and are
  kept.
- **A new draft is never the previous batch's outcome.** The settled attempt is
  retired before the new files replace the draft, so a finished batch's result,
  progress, fault and dates cannot keep rendering over the new selection.
- **A reset does not itself end the attempt.** The **Reset data** action
  (`DELETE …/data`) advances the generation and clears the retained data
  (`runClear` resolves the intent sentinel and returns the lane to its idle phase
  through `finishOperation`, which leaves `view` and `batchId` untouched), so the
  attempt remains settled and terminal. The next draft or explicit Start then
  retires it (`retireSettledAttempt` in `model/useManagedBatchController.ts`), so
  a reset followed by a new upload starts a fresh attempt without remounting the
  dashboard; an **unresolved** clear is the one case that keeps the previous
  identity — retirement requires `admission.ambiguous === null`, so an uncertain
  clear truthfully preserves the old intent and refuses the new admission rather
  than silently starting it.

- **After a data write** the host calls `refreshAfterBatch` /
  `acceptClearResult` / `reconcileCurrentData`
  (`features/dashboards/api/managedDashboardApi.ts`) so the charts and the cached
  filter options never describe the previous data. See
  [Frontend Architecture → Cache fence](architecture.md#cache-fence-after-a-data-write).

### Observation window

After queued admission or a settled Load the controller hands the lane to its
own read-only observer (`handOffToObservation`): it re-checks authority,
visibility, ownership and the terminal budget, sends the status `GET` only, and
never replays a write. Without that handoff the lane would settle into
`observing` with nothing armed and the surface would learn the outcome only on a
manual Refresh.

The observer's elapsed window is a recommendation the server sends, not a
deadline and not a completion promise:

| Element | Value | Behaviour |
| --- | --- | --- |
| `observation_window_seconds` | optional, positive integer | The server's hint: its managed `job_timeout_seconds` **+ 300 s** (`OBSERVATION_SETTLEMENT_ALLOWANCE_SECONDS`). Absent, `null`, non-numeric, non-finite or non-positive keeps the legacy window. Under the B07 overlay (2400 s managed deadline) the hint is **2700 s**. |
| Freeze point | first settled healthy foreground read | A valid hint replaces the legacy window for the whole run (`armFirstPoll`); later hints are ignored. Freezing after the read, not at run start, keeps the write that triggered the handoff out of the decision — only a healthy read is evidence. |
| Legacy fallback | **900 s** (15 minutes) | The window used when the producer advertises nothing usable (`OBSERVATION_LIMITS.pollBudgetMs`). |
| Clamp | **60 minutes** | The largest advertised window the client honours, whatever the producer sends (`maxAdvertisedWindowMs`). |
| Cadence | **2 s** for the first minute, **15 s** afterwards | The fast opening keeps a short import responsive; the steady cadence makes a long advertised window affordable inside the read cap. |
| Read cap | **300** reads (`maxPollReads`) | A per-run budget of 300 reads (`maxPollReads`), reset at the start of each observation run — `observeKnownBatch` sets `observation.reads = 0` — and **never raised** by an advertisement. Exhausting the window or the cap pauses observation, never fails the lane. |

- **Terminal UI.** A terminal status (`completed`, `failed`, `cancelled`,
  `expired`) renders the outcome explicitly and arms nothing further.
- **Foreground and authority fences.** A read is refused while the surface is
  hidden, the session is stale, a write holds the slot, the batch id is unknown,
  or the current view is terminal (`readAdmission`). Reconciling an unknown write
  outcome reuses the same fences: reads are allowed only while uncertainty
  remains and the view is non-terminal.
- **Read-only recovery without write replay.** Recovery is always a status
  `GET`. A dispatched write whose outcome is unknown is reconciled, never resent,
  so recovery can never accept a member or publication twice.

### Status-read authentication

The shared HTTP client omits an expired credential for **every** caller, managed or
not: the request-time check ([Frontend Security](frontend-security.md),
[Auth Flow](auth-flow.md)) returns no token and leaves the stored session
untouched, so no mounted authenticated view — the upload region included — is
revoked because a credential aged out mid-observation. Within the managed batch
client, however, only the status `GET` opts into the shared session refresh; the
six writes treat a `401` as terminal. The shared
[Frontend Architecture → HTTP Client](architecture.md#http-client) and
[Frontend Security](frontend-security.md) descriptions state the refresh-and-replay
behaviour without this carve-out; read both through this section. The reasons
are deliberate:

- **An expired access token is omitted for every caller, not a sign-out.** The
  shared request-time credential check returns no token when the remembered one
  has expired and leaves stored state untouched. This is the HTTP client's rule
  for all callers; it is not a managed-batch special case, so the mounted
  authenticated view is never revoked because a credential aged out.
- **Within the managed client, only the status read refreshes and replays.** The
  read is idempotent, so a `401` on the managed status `GET` may refresh the
  session and replay that read once, carrying the captured authority revision and
  abort signal. The six managed writes do not opt in.
- **Fences survive a failed refresh, logout and actor change.** A failed refresh
  that clears the credential, an explicit logout, a new authenticated session and
  an authority revision change all invalidate the pending read.
- **Managed mutations are never replayed.** A managed write uses terminal-`401`
  single-send admission: a write that may already have been accepted answers a
  `401` terminally, with no automatic resend and no refresh replay. The shared
  omission rule above is about the credential sent on a request; it never
  authorizes replaying a write.

See [Frontend Security](frontend-security.md) and
[Auth Flow](auth-flow.md) for the shared refresh contract; the managed carve-out
lives here.

The managed client mirrors those limits and adds none of its own; the server is
the authority for every status transition.

### Managed publication outcome notification

After a managed upload is published, the action row
(`ManagedDashboardActions.tsx`) states the outcome in one inline line backed by
a per-actor, per-dashboard session record. The maintainer ruled this lifecycle as
`THF-06` on 2026-12-10 ([decision register](../00-overview/decision-register.md));
the research record is `.ai/research/348-upload-success-notification-lifecycle.md`
§7. The contract:

- **Appearance and replacement.** The line is rendered whenever a `published`
  outcome record exists for the current `(actor, dashboard)` — including one
  restored from session storage at mount — and it appears immediately at the
  moment this surface records a new `published` outcome, visibly in the action row
  even while the upload dialog is still open (behind the modal). The text is
  `The upload published new data.` plus `Publication revision N.` when the
  revision is known. One line only: a newer published revision replaces that
  text in place rather than adding a second line.
- **An unsettled re-read is stated, never claimed away.** If the
  post-publication fence re-read did not settle, the same line appends
  `The dashboard could not be re-read yet; refresh the page to load it.`, and the
  stored record carries that fact (`published.refreshed: false`, mirroring
  `reset_accepted`'s `readOnlyRetry`). A record persisted before the field
  existed parses as unsettled, so an old record never claims a read it cannot
  vouch for. The record keeps the single key shape
  `mkobi:managed-data-action:v1:<actor>:<dashboard>`; there is no version bump and
  no second key.
- **No timer and no automatic removal.** Nothing hides the line on a clock: no
  interval, transition-driven hide or other automatic removal exists, which
  removes the WCAG 2.2.1 timing question instead of managing it. The line ends
  only by **Dismiss**, replacement by a later data action, tab close or actor
  change. A remount or reload before dismissal renders it again; signing out does
  **not** clear it, so the same actor sees their own line after signing back in.
- **Dismissal is success-only.** A success line (`published`, `reset_accepted`)
  carries exactly one control in the Alert action slot — a text **Dismiss** button,
  keyboard reachable, never an icon-only affordance. One activation deletes the
  stored transcript record through `clearDataActionRecord` and clears the component
  record in the same handler, so the line disappears and does not return after a
  remount, a reload or a route return; focus returns to **Upload data** (focus
  never moves to the message). Dismissal applies to the revision currently shown:
  a later revision shows again and is dismissible again, and the publication
  dedupe still prevents the same revision from being re-written or re-announced.
- **Failure and recovery records keep their lifetime.** `reset_unknown` renders no
  Dismiss — that record is what keeps the destructive **Reset data** control
  disabled after an unconfirmed write — and exposes only **Check again**;
  `reset_refused` exposes only **Try again**. Neither is ever announced, hidden,
  auto-dismissed or replaced by a success claim. A view-only user gets no line, no
  region and no announcement.
- **Announced exactly once, from a region mounted empty.** A newly recorded
  `published` outcome is announced politely through one always-mounted
  `role="status"` region with an explicit `aria-atomic="true"` that exists and is
  empty before the message (ARIA22 procedure step 1) and receives the text in a
  later commit on the same node. The visible transcript is not itself a live
  region (MUI's Alert is overridden to a labelled `region`), so there is exactly
  one announcement source and one utterance. Because the surface always observes a
  publication behind its own open modal, the emission is deferred until the upload
  dialog has completed its **exit transition** — the first moment the message is
  on an `aria-hidden`-free path — and is emitted immediately when the dialog is
  already closed. The dialog exposes that signal as
  `ManagedBatchUploadModal`'s optional `onExitComplete` (the `Dialog` transition's
  `onExited`); a fixed delay, a `setTimeout`, a `requestAnimationFrame` guess or an
  `aria-hidden` probe is not used. A record restored at mount, a re-render, a
  remount, a reload and the settled amendment of the same revision are visible but
  silent, and no `reset_*` outcome is ever announced.
- **R6 exception.** A restored unconfirmed write intent that is later reconciled
  and then publishes is a genuinely new fact: it is written and announced again.
  Nothing resumes observation of an acknowledged batch, so a dismissed record does
  not return.
- **Scope of the indication.** This line is currently the only persisted
  publication indication on the managed V2 path. The `P1` persistent
  `Updated at <time>` status line is a separate surface and is not part of this
  behaviour; the success line does not claim to be it. The text states only what
  the server returned — no countdown, percentage, spinner or stage names — so it
  adds no invented progress.

## Cross-References

- [Frontend Architecture → Managed V2 surface](architecture.md#managed-v2-surface) — export, batch controller and cache fence
- [Frontend Security](frontend-security.md) — File upload security details
- [Processing API](../03-processing/processing-api.md) — Backend legacy upload and processing endpoints
- [API capability inventory](../99-reference/api-capability-inventory.md) — every ingestion-batch route, gate and verifying test
- [Pages](pages.md) — DashboardView page with integrated upload modal
- [Data Flow](../00-overview/data-flow.md) — End-to-end upload-to-display pipeline
- [Task Queue](../03-processing/task-queue.md) — Background processing architecture
