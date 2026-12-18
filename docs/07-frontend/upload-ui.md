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
  - ui-pages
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
legacy upload loop. The dialog is `features/upload/ui/ManagedBatchUploadModal.tsx`;
`ManagedDashboardView` owns the lane from `useManagedBatchLane` and injects its
controller into `ManagedDashboardActions.tsx`, which opens the dialog. The
dialog is package-independent, creates no controller and issues no request of
its own: every value comes from the controller snapshot and the typed
presentation projection `resolveImportMonitor` in
`src/features/upload/model/managedBatchState.ts`. The unmanaged legacy
`UploadModal.tsx` path is separate and unchanged.

### Shared Import Monitor surface

The dialog hosts one accessible, responsive Import Monitor
(`ui/BatchProgress.tsx`, region "Import monitor batch progress") built over the
473 typed projection. It replaces the former duplicate draft/member lists and
the dual global progress bars with:

- **Summary.** The settled state title, server phase wording, elapsed or
  settled duration from `createdAt`/`finishedAt` or the server-anchored active
  tick, files received (or selected before admission), selected bytes versus
  stored/observed compressed bytes, and the recorded attempt count. The metric
  labels, values and notes form one labelled description list
  (`Import summary metrics`). Selected file sizes remain distinct from observed
  stored bytes: selected sizes exist only while a local `File` is retained;
  absent or `null` stored bytes render as unavailable (`—`), never `0`; and a
  stored-byte total is shown only when every member has a non-null observed
  value. The selected total and stored total are separate quantities, and
  neither partial sum is presented as a complete total.
- **Responsive stage timeline.** An ordered semantic list of server stages
  (`admitting`, `queued`, `preparing`, `awaiting_confirmation`, `finalizing`)
  with per-step state, frozen closed-span durations and active elapsed time.
  Terminal closed spans come from `view.stages`/`createdAt`/`finishedAt`
  independently of `view.stage`; a cleared terminal stage therefore still
  shows the measured closed spans and frozen durations. A non-healthy
  observation freezes active elapsed at `view.at` and stops the local ticker
  until a new accepted snapshot arrives. The recorded `attempts` count
  includes the current claim; past-attempt timings are unavailable and spans
  are observed timing, not a complete per-attempt history (a preserved
  confirmation pause can appear in the chain). An active action-required
  confirmation wait, and a real observed confirmation-wait interval, are marked
  as user wait and displayed separately from service time; a skipped or pending
  confirmation step never carries the user-wait label, and a terminal outcome
  never claims Action required. Server admission overlapping local transfer is
  stated qualitatively and the two clocks are never added.
- **Local transfer and publication activity.** One measured local transfer
  indicator remains, rendered only from the retained client byte ledger's
  actual percentage (`Transfer progress`); local transfer duration is
  unavailable because the ledger carries no start/end timestamps. Publication
  is shown as indeterminate activity with elapsed time until the server
  commits a result: no server progress ratio, weighted percentage or ETA is
  emitted, and no global byte-bar pair is reintroduced. Byte 100 of a local
  transfer is never completion.
- **One semantic files table.** ONE table (`Import files`, `Table` with a
  sticky header inside its own scrolling container) renders every row from
  local selection through outcome, ordered by ordinal with stable keys. The
  scroll container is a labelled, keyboard-focusable region
  (`Import files table scroll area`) with a visible focus ring, and contains
  horizontal overflow at narrow widths so keyboard scrolling works even when
  the table is empty. Duplicate basenames remain independent rows; identity
  never comes from parsing a filename or draft id. Complete filenames are
  rendered. The table has distinct **Selected size** and **Stored size** columns
  plus separate **Transfer** and **Processing** statuses, per-file preparation
  time and in-row file errors (code and reviewed detail). One batch-level
  failure alert stays distinct from per-row errors.
  The callable **Errors** filter (`All files` / `Errors (N)`, `aria-pressed`)
  narrows the same table to failed/uncertain rows. Local remove and
  move-up/move-down controls appear on every row that still holds a local draft
  member and are disabled while the draft is frozen by admission or an
  unresolved write; a row with no retained draft shows `—` in place of the
  controls. Empty states are explicit.
- **Performance breakdown.** CSS bars proportional only to measured closed
  service-stage durations, with the slowest measured stage named only from
  measured intervals. Service measured time excludes user wait and action
  time; unknown durations render `—`; attempts caveats stay visible.
- **Data quality.** Committed publication counts only (`source`, `eligible`,
  `excluded`, `aggregate` rows) from the server result; the eligible share
  appears only for a confirmed nonzero source-row denominator, excluded rows
  stay neutral (not errors), and aggregate rows stay separate from the share.
  A zero-eligible publication is stated explicitly; unpublished or unavailable
  results never invent zeros.
- **Expandable copy-safe diagnostics.** A native expandable Diagnostics
  section renders and copies only the payload produced by the 473 fixed
  allowlist callable serializer `resolveImportMonitorDiagnostics`. The copy
  action gives accessible success/failure feedback through the monitor's one
  polite status region and offers the visible payload for manual selection on
  failure. Raw notices, failure details, filenames, `draftId` (which embeds a
  filename), local `File` objects and sizes, blank-cell column headers or
  samples, overlap/load digests and tokens, business dates, and scope/auth
  identifiers never enter the payload or clipboard.

### Supported presentation states

| State | Summary / timeline / table behavior |
| --- | --- |
| Draft selected | Summary "Ready to import", local selected sizes, stored `—`, local row actions and removable/reorderable rows; no server stage evidence. |
| Admitting / uploading / queued / preparing | Server phase label, open stage elapsed, closed spans, measured local transfer indicator when the lane holds a byte ledger, indeterminate publication notice, per-row transfer and preparation states; Start and draft changes withheld while frozen. |
| Awaiting confirmation | Action-required state, confirmation wait shown as user wait separate from measured service time, server warning tuple, **Append anyway** and **Cancel upload** for a warning (or **Load** / **Cancel** for a non-warning load) exactly under the controller's authority. |
| Stale / paused read | Last accepted snapshot retained, elapsed frozen at `view.at`, explicit stale/pause or transport-unknown alert; no invented failure state. |
| Unknown write | Unknown-create or unconfirmed-write warning, no replay, read-only **Refresh status** only when the controller permits reconciliation. |
| Failed / cleanup warning | One batch-level failure alert with reviewed detail when batch-level, per-row file errors, cleanup warning kept separately; no Cancel/write after a terminal failure. |
| Cancelled / expired | Terminal outcome named; cancelled or unpublished-expired batches claim no percentage; an expired-after-publication batch keeps its committed counts and revision. |
| Completed / committed result | Settled counts, publication revision and frozen terminal spans remain visible while the dialog stays open; settled results are not replaced by a dashboard success chip. |
| Restored lane with partial evidence | Present values render; absent selected/stored bytes, timings, counts, attempts or stage evidence render `—` or unavailable notes instead of being synthesized. |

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
could not be read, offers **Retry**, keeps the files already selected (still
visible in the files table) and withholds Start. A missing, invalid or
unavailable capability is never replaced by a default policy.

A create's local admission budget derives from the advertised
`admission_timeout_seconds`. The server's `(server_time, admission_deadline)`
pair is anchored once on the client's monotonic clock from the first accepted
status that carries it; a later read never rebases it.

### Overlap warning and Load (three levels)

The server's typed `BatchStatus.overlap` report is authoritative. The dialog does
not infer an overlap from the incoming dates or the client's own inventory, and
the client inventory **no longer suppresses Load**: a confirmation-requiring
report requires a decision even when the client sent every reported date.

- **Level 1 — `none`.** No represented date overlaps; the batch publishes
  silently, with no notice and no decision.
- **Date warning — `date_overlap` with `confirmation_required=true`.** The
  dashboard's template declares the date-only APPEND policy (Theiss and the
  managed Demo). The server compares stored and incoming date bounds first:
  disjoint ranges exit without evaluating exact dates; intersecting bounds
  compare exact represented dates only inside the intersection, and an
  intersection with no represented date in common proceeds normally. A
  represented date in common stops the batch in `AWAITING_CONFIRMATION` with
  `overlapping_dates`, `incoming_dates`, a zero-filled `aggregate_rows` and every
  chart in `excluded_chart_ids` (no segment-key, full-key or hash probe runs in
  date mode). The warning states **"Some dates in this upload already exist in
  the dashboard. Appending may double-count data for those dates."** Two
  controls are offered:
  - **Append anyway** calls `POST …/ingestion-batches/{batch_id}/load` with the observed
    `{generation, warning_revision, report_digest}` (`loadObservedWarning`), which adds
    the whole batch. A missing or stale tuple is refused with a problem+json `400`
    (`INVALID_TRANSITION`) carrying `details.current_report`, after which the dialog
    re-reads the status and shows the refreshed report.
  - **Cancel upload** calls the server cancel,
    `POST …/ingestion-batches/{batch_id}/cancel`, which writes no aggregate row and
    moves the batch to terminal `cancelled`. The published data, `published_revision`
    and `reset_epoch` are unchanged.
- **Informational notice — `date_overlap` with `confirmation_required=false`.**
  A legacy or non-date policy shared date is shown as an informational notice
  that those dates are added to rather than replaced; the batch proceeds
  **without** a confirmation.
- **Key warning — `key_overlap` with `confirmation_required=true`.** A
  key-checking policy (the reserved future `full_key` contract; no current
  template declares it) stops in `AWAITING_CONFIRMATION` with the per-graph
  counts (aggregate rows, not source facts) and a `digest`, offering the same
  **Append anyway** and **Cancel upload** actions. The warning states a possible
  double count because at least one aggregated key matches, whatever the metric
  values are — equal values do not make the upload a duplicate.

The level is decided by the declared policy, never by metric values: in date
mode the decision evidence is the exact shared represented dates; in key mode
exact numeric equality may serve only as a diagnostic. A match is a risk signal,
not proof of duplication. The confirmation binds to the prepared batch and the
overlap report the operator saw, and the report digest covers only
decision-relevant content, so a drifting diagnostic count cannot re-prompt. If
the published revision changes before the write, the overlap is re-checked under
the publication lock and the warning is shown again only when a represented date
(or key) still overlaps. A `date_overlap` report with
`confirmation_required=true` is the date warning; `confirmation_required=false`
keeps the informational notice for non-date or legacy paths. The canonical
contract is
[Processing API → Processing Modes](../03-processing/processing-api.md#the-append-overlap-contract-product-wide-standard).
The upload contract has no correction or rewrite step and does not route a user to
Reset; `Reset data` is a separate operation.

### Command and module seams

| Module | Role |
| --- | --- |
| `api/ingestionBatchApi.ts` | Typed callable per route: create, upload member, finalize, status, load, cancel, clear (`DELETE /data`). Captures the session revision before dispatch; no retry, no replay. |
| `model/managedBatchState.ts` | Pure draft, status and Import Monitor rules: `resolveBatchView`, `resolveImportMonitor` (473 typed projection over the accepted view plus retained draft/transfer ledger and observation snapshot), and the fixed-allowlist diagnostics serializer `resolveImportMonitorDiagnostics`. Member count is validated against the advertised capability, never a client constant; basenames 1–255 characters; extensions `.csv` and `.csv.gz`. `byte 100` of a local transfer is **not** completion. |
| `model/managedBatchPersistence.ts` | Write-intent record in authenticated session storage, plus separate unknown-create and unknown-clear sentinels so a lost response is reconciled, never re-sent. |
| `model/useManagedBatchController.ts` | `createManagedBatchController` — the single owner of one actor/dashboard/revision lane. Observation with bounded polling and backoff; admission, one create + sequential member uploads + one finalize; single-send Load and Cancel; confirmed clear. |
| `ui/ManagedBatchUploadModal.tsx` | Dialog shell: capability states/retry, dropzone, Start/Hide, refusal note and the shared monitor. No controller creation and no direct API import. |
| `ui/BatchProgress.tsx` | Shared Import Monitor and recovery region over the projection: summary, timeline, one files table, performance, quality, expandable diagnostics, preserved alerts/notices and controller-gated Load/Cancel/Refresh controls. |
| `ui/ImportFilesTable.tsx`, `ui/ImportMonitorOverview.tsx`, `ui/ImportMonitorMetrics.tsx`, `ui/ImportMonitorDiagnostics.tsx`, `ui/importMonitorFormat.ts` | Presentation-only monitor parts: one semantic files table with Errors filter and local actions, summary/timeline, performance/quality, allowlist diagnostics with copy feedback, and unavailable-value/state formatting. |
| `ui/BatchFileDropzone.tsx` | Managed file selector for the draft. |

Behaviour that is deliberate and must not be "improved":

- **Completion is server-only.** A local transfer at 100 % while the server is
  still preparing is shown as *"N of N files transferred"* and is not success.
  Completion comes only from the committed `BatchStatus`.
- **Publication is indeterminate, not a number.** Once every member is prepared
  while the server still reports preparing or publishing, the monitor states
  that publication is still running, shows activity and elapsed time, names no
  import step, claims no committed publication and renders no server ratio,
  weighted percentage or ETA. The old finalization notice stating only the
  observed evidence (all files prepared, publication still finishing, progress
  not measured) remains alongside the indeterminate activity. A partly prepared
  batch, an `awaiting_confirmation` batch and every terminal outcome keep their
  own authoritative progress and controls.
- **Measured stages stay evidence-backed.** The timeline uses the producer's
  stage spans and the server-anchored local tick; closed terminal spans remain
  after `stage` clears. A stale observation freezes elapsed at `view.at`; only
  a new accepted snapshot resumes the tick. Past-attempt timings are
  unavailable; `attempts` counts recorded claims including the current one.
- **The transferred count is the server's.** The aggregate is rendered from
  `BatchStatus.uploaded_members` (`view.counts.uploaded` of `view.counts.total`),
  not from counting member rows: a member the server received and then failed to
  prepare still counts as transferred, so a batch that stopped on an invalid row
  still shows *1 of 1*. Do not re-derive this count from per-member state.
- **Unknown outcome is surfaced, not hidden.** A create or clear whose response
  was lost shows an explicit "could not confirm" state with no retry and no
  second Cancel. When the controller reports that reconciliation is available
  (`ManagedBatchSnapshot.readReconciliationAvailable`), the region offers a
  read-only **Refresh status** action that performs a fresh status read
  (`refreshStatus`). The action never replays the write. When there is no batch
  id or no read budget left, the region says that no status read can reconcile
  it and offers no Refresh. Load, Cancel and Start all stay unavailable while
  the write is unresolved. Settlement rules for an alerted finalize are
  unchanged: only an authority-current status proving worker processing clears
  the persisted intent first and releases uncertainty after that write; a
  failed storage clear keeps both holds.
- **A terminal outcome is always named.** A cancelled batch, and an expired
  batch that never published, show that outcome explicitly and keep the recorded
  *"N of M files transferred"* count without inventing `0 %`. An expired batch
  that already committed its publication keeps its publication counts and
  revision. It is still not labelled "completed". A completed batch is the only
  terminal state shown as complete.
- **A bounded server error is echoed verbatim.** A failed managed batch shows
  the server's reviewed detail, not a locally invented reason. An expanded-size
  refusal names the effective byte limit — the per-file allowance or the
  remaining batch-total allowance, whichever is smaller — as a fixed server
  construction. The number is the configured limit, not a measurement of the
  file, and the text never includes a path, filename or observed size. Other
  budget refusals keep the generic *"Managed batch could not be processed"*
  text.
- **Blank numeric cells raise a data-quality notice, not a failure.** When a
  member's status carries `blank_numeric_cells`, the monitor renders one
  non-blocking warning per affected member naming the member file, the exact
  affected-record and blank-cell totals, and (when present) the affected column
  labels and a bounded list of one-based record ordinals. The text states that
  the import continued and that blanks are counted as **missing observations,
  not zero**. The same notice is published as a `blank_cells` entry in the
  controller's `notices` through the shared projection, so a programmatic caller
  reads exactly what the dialog shows. A member without the field, and a
  pre-125 response with a bare-counts payload, render no notice and are
  otherwise unchanged. The server bounds the details (50 columns, 3 records);
  the client echoes the server's own bounded labels rather than re-cutting
  them, and the exact totals stay exact even when the details are truncated. See
  [API capability inventory → Member blank-cell diagnostics](../99-reference/api-capability-inventory.md#ingestion-batches-managed-eight-operations).
- **No implicit writes.** Hiding or navigating away never issues Load or Cancel.
  Clear requires an explicit confirmation in `ClearDashboardDataDialog.tsx` and
  is gated to dashboard permissions EDIT or ADMIN (`canMutateDashboardData` in
  `ui/managed/managedDataActionsState.ts`); a VIEW-only user never sees either
  mutation control.
- **A publication renders no success line.** After a managed upload publishes,
  the dashboard shows the refreshed data with no chip, badge, icon, toast or
  `Updated at` line. A post-publication re-read that does not settle records a
  distinct non-success warning; [Managed publication refresh
  feedback](#managed-publication-refresh-feedback) is the full contract.

### Opening the dialog is not starting an import

"Upload data" opens the dialog for inspection and recovery; it does not admit a
batch. The two capabilities are decided separately, so an active or unresolved
import never loses its only visible route back to its progress:

| Situation | Upload data (open) | Start / draft / Reset |
| --- | --- | --- |
| Settled lane, known data state | enabled | enabled |
| Import in progress (`starting`/`uploading`/`finalizing`/`observing`) | **enabled** | Start and draft withheld; Reset withheld |
| Unknown outcome (a dispatched write never confirmed) | **enabled** | Start, draft, Load, Cancel and Reset withheld; the monitor offers a read-only *Refresh status* when permitted |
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
- **The draft stays frozen while a batch is admitted.** `isManagedDraftFrozen`
  freezes the dropzone and the table's remove/reorder controls for `starting`,
  `uploading`, `finalizing`, `observing` and any uncertain lane, so a reopened
  dialog can never reshape an admitted inventory.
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
  rather than proceeding.
- **Retirement preserves the lane's fences.** The monotonic epoch, operation id
  and observation sequence keep advancing. The lane's visibility, its spent clear
  tokens and its admission window belong to the lane, not to the attempt, and are
  kept.
- **A new draft is never the previous batch's outcome.** The settled attempt is
  retired before the new files replace the draft, so a finished batch's result,
  progress, fault and dates cannot keep rendering over the new selection.
- **A reset does not itself end the attempt.** The **Reset data** action
  (`DELETE …/data`) advances the generation and clears the retained data, so the
  attempt remains settled and terminal. The next draft or explicit Start then
  retires it (`retireSettledAttempt`), so a reset followed by a new upload starts
  a fresh attempt without remounting the dashboard; an **unresolved** clear is
  the one case that keeps the previous identity and refuses the new admission
  rather than silently starting it.

- **After a data write** the host calls `refreshAfterBatch` /
  `acceptClearResult` / `reconcileCurrentData`
  (`features/dashboards/api/managedDashboardApi.ts`) so the charts and the cached
  filter options never describe the previous data. See
  [Frontend Architecture → Cache fence](architecture.md#cache-fence-after-a-data-write).

### Supported restoration boundary

The controller lane is created per mounted dashboard actor/session scope. Within
that mounted lane, hiding and reopening the dialog (`setVisible(false)` then
`setVisible(true)`) exposes the same accepted snapshot: the summary, stage
timeline, one files table, settled result and diagnostics remain available
without replaying any write. The persisted write intent also holds only the
actor/session/dashboard scope, known batch/member ids, optional Load tuple and
stage sentinels; it intentionally stores no files, filenames, sizes, tokens or
results.

A **full page reload** (or any new mount that creates a new lane) starts with no
batch id, no projected view, no draft `File` objects, no draft-to-member mapping
and no transfer ledger. Session storage never restores that evidence and no
mount path resumes observing a previous batch; the new lane can therefore show
only a new selection or an unresolved-write warning if the current lane itself is
uncertain. Terminal detail, timings and stored/selected bytes are shown only
when the current lane exposes a snapshot; every absent restored value renders as
unavailable (`—`) rather than being synthesized.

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

### Managed publication refresh feedback

After a managed upload is published, the action row
(`ManagedDashboardActions.tsx`) renders no success line and introduces no
replacement badge, icon, toast or `Updated at` line. The maintainer instruction
of 2026-12-15 retired the persisted publication success line; the scoped
successor ruling `THF-14` ([decision
register](../00-overview/decision-register.md#presentation-and-frontend))
supersedes the visible success-line and published-outcome lifecycle obligations
of `THF-06`, while `THF-06`'s no-timer, failure-record-preservation and
sign-out-retains rules continue for the remaining records.

- **Publication refreshes data once per revision.** A newly published revision
  is handed once to the existing post-batch fence (`fencePublication` →
  `refreshAfterBatch`) under the existing stale-response guards, so the charts
  and cached filter options stop describing the previous data. A repeated
  observation of the same revision refreshes nothing a second time. A successful
  publication writes no transcript record and renders nothing after publication,
  remount, navigation or reload.
- **A failed post-publication re-read is a distinct warning.** The
  `refresh_failed` outcome is written only when the post-publication fence
  re-read does not settle (`refreshed !== true` or rejected), never at
  publication time. It renders in the action transcript Alert
  (`managed-data-action-transcript`, `role="region"`,
  `aria-label="Last data action"`) with warning severity — never success styling
  or publication wording — and the exact text `The dashboard could not be re-read
  yet; refresh the page to load it.`. It persists under the existing transcript
  key shape `mkobi:managed-data-action:v1:<actor>:<dashboard>`; there is no
  version bump and no second key. It is dismissible through one labelled
  **Dismiss** button that clears the stored record and returns focus to
  **Upload data**, never auto-hides, is never announced, and does not gate
  **Reset data**. It is cleared by dismissal or a later reset outcome. A late
  failure from an older revision or session is suppressed by the stale-response
  and supersession guards, so it cannot overwrite a later publication, a reset
  outcome or a dismissal.
- **Legacy published records render nothing.** A stored `published` record
  (settled, unsettled or missing `refreshed`) from before this change is not a
  renderable outcome; restoring the transcript ignores it, so an old key cannot
  resurrect a success line after the upgrade.
- **Reset outcomes are unchanged.** `reset_accepted` keeps its success Alert and
  single **Dismiss** control with focus returning to **Upload data**;
  `reset_refused` keeps **Try again**; `reset_unknown` keeps **Check again** and
  no **Dismiss**, and still keeps **Reset data** disabled while ambiguous. These
  records keep the `THF-06` no-timer lifetime: nothing auto-hides, failure
  records stay visible and are never announced. A view-only user gets no line, no
  region and no announcement; the action surface owns no `role="status"`
  announcement region.
- **Failed upload feedback is unchanged.** Failures and recovery for an upload
  itself remain in `ManagedBatchUploadModal` (`managed-batch-start-failure`,
  `managed-batch-capability-recovery`) and the shared Import Monitor; no
  transcript success line is involved. A reconciled unconfirmed write that later
  publishes follows the same rule: no success line is written, and only a failed
  re-read records the warning.
- **Scope of the indication.** No persisted publication-success indication
  remains on the managed path. The `P1` persistent `Updated at <time>` status
  line is a separate surface and is not part of this behaviour; it remains
  unscheduled and is not introduced here. The warning text states only the
  recovery action — no countdown, percentage, spinner or stage names — so it
  adds no invented progress.

### Scoped presentation successor to THF-07

`THF-07` is the stage-observability finding that superseded task 178's "no
telemetry" rule for the managed upload path only. The shared Import Monitor's
scoped presentation ruling is recorded as `THF-15` in the [decision
register](../00-overview/decision-register.md#presentation-and-frontend): one
accessible monitor surface in the existing dialog, one semantic files table from
selection through outcome, stored versus selected bytes with unavailable
fallbacks, terminal closed spans/frozen durations and stale freeze, separate
user wait, allowlist-only diagnostics, and the supported restoration boundary
above. The legacy unmanaged `UploadModal`, `uploadApi` and
`UnmanagedDashboardView` path stays unchanged.

## Cross-References

- [Frontend Architecture → Managed V2 surface](architecture.md#managed-v2-surface) — export, batch controller and cache fence
- [Frontend Security](frontend-security.md) — File upload security details
- [Processing API](../03-processing/processing-api.md) — Backend legacy upload and processing endpoints
- [API capability inventory](../99-reference/api-capability-inventory.md) — every ingestion-batch route, gate and verifying test
- [Pages](pages.md) — DashboardView page with integrated upload modal
- [Data Flow](../00-overview/data-flow.md) — End-to-end upload-to-display pipeline
- [Task Queue](../03-processing/task-queue.md) — Background processing architecture
