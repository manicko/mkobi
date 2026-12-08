# Theiss B03 ingestion context

Independent Auditor, 2026-10-26. Static preparatory inspection only: no tests, real exports or production changes. B01 accepted as85b21f11; B02 not implemented at inspection. This records returned context_a for later Researcher/Planner; refresh only the listed B02 dependency seams after its accepted commit.

## Existing reusable boundaries

- `api/routes/upload.py::upload_file_endpoint`: streams one UploadFile in8KiB chunks, compressed size validation, per-user rate limit, unpredictable filenames.
- `DataService._execute_upload`: dashboard existence/EDIT check, processing settings, then `file_processing.process_upload_with_session`.
- Admission validates MIME/extension/size, creates STARTED/QUEUED, commits, moves input to log-ID path, enqueues. Serialized queue args include path, dashboard/log IDs, mode and processing settings. `core/task_queue.py::enqueue_job` is the single RQ submission seam; producer/worker use DEFAULT_QUEUE_NAME.
- `data_worker._process_csv_file_async`: PROCESSING commits separately; main transaction acquires dashboard rebuild lock, loads/transforms, reloads graph/filter config, writes aggregates/options/COMPLETED. Success unlinks after commit; failure/cancellation compensate and cleanup. Post-success cleanup failure does not rewrite success.
- `StorageManager.save_aggregates`: commit-free, graph ownership/canonical dims validation. APPEND replaces metrics on exact dashboard/graph/dims conflict. Filter-option clear/save participates in caller session.
- B01 supplies trusted registry and pure lazy preparation; it does not add admission, queue or publication behavior.

## Required B03 gaps

### Shared staging visibility - HIGH

`utils/file_utils.py::get_user_temp_dir` uses platformdirs user_cache_dir("mkobi", appauthor=False)/uploads/user for initial/final paths, ignoring UploadSettings.temp_dir. Production Compose shares only /app/data and sets UPLOAD__TEMP_DIR there, without XDG_CACHE_HOME. Production USER app has /nonexistent home and read-only root. The active path is therefore outside configured shared storage. Static evidence, not a runtime upload observation. Select one actually writable API/worker-visible namespace and aligned cleanup; native same-user tests alone cannot prove container visibility.

### Admission/delivery/recovery - HIGH

DB commit -> filesystem move -> Redis enqueue are separate effects. Crashes can leave QUEUED without artifact/job, or artifact without job. RQ job ID is only logged. ProcessingLog has no durable membership, manifest, artifact reference, queue identity or lease. Admission comments claim orphan reclamation, but `mark_orphaned_uploaded_logs_failed` deliberately excludes QUEUED and handles only legacy UPLOADED. Existing sweeps do not recover these windows. Recovery must be attributable and must not treat queue age alone as proof of orphaning.

### One numerical publication - HIGH

Current worker publishes one file. Separate OVERWRITEs lose earlier contributions; separate APPENDs replace overlapping member subtotals. Merge incoming100+150 to250 before one APPEND; an old exact-key100 becomes250, not350. Preserve absent old keys. Aggregate chunks, options, data state and terminal batch outcome must share one commit. Current AggregationService adds `_sum` metric suffixes and groups live graph/filter definitions; B03/B04 need an explicit base metric-name/grain contract rather than assuming source IDs survive. Retain raw source_channel in every daily graph grain; do not fold OTHERS at ingestion.

### Progress attribution - HIGH

Current status progress is fixed queued0/processing50/completed100. There is no durable membership or phase progress. Filename in status is display-only message text, never an artifact locator. `get_processing_result` reconstructs rows_processed from the dashboard's current aggregate count, so later imports/reset change historical results. Store operation-specific outcomes/counts, and distinguish member preparation from successful batch publication.

### Bounded preparation - HIGH

`CSVLoader._measure_decompressed_size` already probes the entire gzip stream in bounded chunks, checks expanded ceiling/malformed data and multiple gzip members. Preserve this protection; do not create a weaker alternate parser. Default expanded ceiling100MiB; current loader scan/eager branches both materialize DataFrame. B01 value validation occurs on collection, not plan creation. Add measured batch count/byte/intermediate budgets and explicit job timeout. Installed RQ defaults to180seconds, while dashboard advisory-lock wait is also180seconds; neither unlimited execution nor enough time for a real batch is established. No real sizing was measured.

### Recovery and cleanup ownership - HIGH

Current PROCESSING recovery uses started_at age, not execution liveness. Worker status writes by ID bypass transition checks; late workers can overwrite a terminal recovery outcome unless fenced. Stale-file sweep deletes flat/per-user `*.csv*` independently of accepted-job ownership; it can remove old legitimate queued inputs while their QUEUED state remains. Nested batch directories/new intermediate formats are not traversed. Cover cancellation, expiry, worker death, enqueue gaps and failed removals without deleting active inputs.

### Period warning - MEDIUM

No incoming-date presence/confirmation/cancellation flow exists. Compare actual incoming canonical dates against represented published dates without capped option lists. Load allows ordinary merged APPEND; Cancel publishes nothing. Resolve concurrent publication with the same period-only warning. No source hashes, audience/channel conflicts, tuple ledgers, completeness audits, preview tokens or automatic partition replacement.

### Reset epoch - HIGH

Aggregate/option deletion primitives exist, not a complete clear-data service/API. Dashboard DELETE removes the entity. Under shared coordination, keep dashboard/graphs/ACLs, clear data/options/date state and advance data epoch atomically. A batch with a pre-reset epoch cannot publish afterward. Publication winning first may subsequently be cleared; reset winning first stays empty. B02 typed state/guard interfaces are prerequisites, not implemented at audit time.

## Minimum durable semantics for Researcher to place

Batch ID/dashboard/actor, fixed required members, state/timestamps/publication outcome; frozen definition/processor/runtime IDs/contract fingerprint/epoch; member ID/order/display filename/server-owned path/compressed-expanded sizes/preparation status/counts/error; delivery/execution identity and recoverable interruption; incoming dates/warning/confirmation/cancel state; dataset revision and operation result counts; expiry and ownership-aware cleanup. These are semantics, not a prescribed schema or generic framework.

## Dependency refresh and verification

After accepted B02, refresh typed binding/data-state fields and JSON replacement, managed admission/worker fence, lock lifecycle, canonical filter/runtime option mapping and incompatible-read guards. Keep generic legacy upload rejection while introducing the managed batch path. B04 owns chart queries/options; B06 owns UI.

Required runtime proof later: all-member failure rollback, enqueue/crash windows, duplicate/late execution, reset versus publication, warning cancellation/concurrency, cleanup/expiry, budgets and actual API-worker artifact visibility. No runtime acceptance is claimed here.
