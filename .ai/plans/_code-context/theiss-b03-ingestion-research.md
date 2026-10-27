# Theiss B03 context_r

Researcher, 2026-10-26. Selected design; repository evidence HIGH, proposed integration contracts MEDIUM until B02 acceptance. No production edits/tests or CSV parsing; one bounded gzip byte-count probe below. Parent integrates this memo into plan23.

## Selection and alternatives

Choose two narrow PostgreSQL tables: ingestion batch and required member. Batch stores actor/dashboard, fixed membership, frozen validated definition/processor/runtime maps/fingerprints/epoch, phase/state, dates/decision revision, historical counts/result, delivery generation/job ID, execution fence/lease, expiry and cleanup outcome. Members store order, display filename, server-owned original/artifact references, measured sizes, preparation/count/error state. Use StrEnum statuses, permissions, RFC7807 and API/service/repository layering.

Alternatives: (1) ProcessingLog plus JSON manifests saves schema but weakens membership, ownership and conditional progress transitions; reject. (2) Generic outbox and parallel per-member jobs provide broader reuse but unnecessary coordination; reject. Batch rows themselves are the narrow durable delivery intent.

## Staging and admission

Use configured UploadSettings.temp_dir/batches/<batch UUID>, inside the existing shared /app/data mount. Both API/worker must verify writable visibility under actual container users. Keep immutable originals and generation-specific partial/output artifacts; client filenames never locate artifacts. B03 uses a dedicated staging helper; avoid changing legacy paths incidentally.

Persist ADMITTING batch/member ownership before writing files, with bounded admission lease/expiry. Stream each file, preserve MIME/extension/rate checks, close and atomically rename partial files, then transactionally accept all members and persist QUEUED plus delivery identity. A crash before acceptance expires the incomplete admission; a crash after acceptance is redelivered. Missing accepted inputs fail explicitly. Never remove accepted inputs because Redis submission fails.

## Delivery and execution recovery

Extend core/task_queue.py's transport with explicit job_id, unique=True and job_timeout; enqueue only batch ID/generation. RQ2.9.1 is installed/locked and implements unique enqueue atomically. Persist the identity before submission. The existing periodic reconciler retries unsent/uncertain deliveries using that identity; DuplicateJobError requires checking the stored job's function/arguments/state. Pending/started jobs remain protected regardless of age. Missing jobs redeliver; terminal RQ jobs without terminal DB outcomes advance a DB delivery generation through CAS and redeliver, with finite retry/expiry policy. Redis unavailability preserves ownership and retries later.

Worker conditionally claims current generation, creates an execution token and renewable DB lease, and commits. Heartbeat uses its own session while synchronous preparation runs outside the event loop. Reconciliation revokes an expired lease through CAS before reissuing work. Every member/result/status/publication write requires current generation/token/state; a stale worker cannot overwrite recovery, publish or delete shared originals. Completed DB outcome wins even if RQ completion is lost. No RQ automatic Retry is needed; DB reconciliation owns retry policy. Multiple reconcilers remain safe even when the existing Redis coordinator fails open.

## Preparation and publication

Add a checked lazy CSVLoader boundary reusing existing full gzip expanded-size/malformed validation, including multi-member gzip and narrow Polars panic handling; do not bypass it with bare scan_csv. Preserve bounded expanded-size/malformed checks; legacy100MiB rejects the measured representative, so B03 needs an explicitly configured managed-import limit. Read source fields as strings, apply B01 LazyFrame projection/eligibility/value barriers, reduce serial members into per-graph daily Parquet subtotals, then regroup all subtotals by exact graph/dims. Validate every member before publishing. Keep four exact measure IDs without _sum suffixes, raw source_channel and audience; no ingestion folding.

Require finite configurable member count, compressed/expanded bytes, intermediate bytes/rows, attempts/lifetime and explicit RQ timeout. Select64 members and512MiB compressed batch cap: these admit the observed35-file inventory. Withdraw512MiB expanded/1GiB intermediate and fixed runtime capacity proposals. Before real import, implementation verification must use bounded loader counters for all35 expanded sizes and measured intermediates/runtime, then configure finite per-member/total expanded, disk/row and timeout overrides sufficient for that set. The representative requires >100MiB;128MiB covers only that file. Enforce bounded sink/collection/serialization and test installed Polars IO compatibility. Do not infer all-file expansion from one compression ratio.

Only publication takes the existing dashboard advisory transaction lock, then freshly reloads authorization/binding/state and batch claim. Reject frozen definition/runtime/contract/epoch mismatch and reupload_required until explicit clear. Merge100+150=>250, call existing APPEND once: old exact-key100=>250; absent old keys remain. Aggregate chunks, rebuilt options, compatible data state/revision and durable completed outcome share one transaction. No per-member completion means batch completion; historical counts never query current dashboard totals.

## Warning, reset and cleanup

Before publication query uncapped represented canonical dates from the frozen mapped base graph. Any incoming-date intersection enters AWAITING_CONFIRMATION. Load records the observed dataset revision; after concurrent revision changes recompute and present the same period-only Load/Cancel warning when overlap exists. Cancel publishes nothing. No hashes, tuple ledger, preview tokens or partition replacement.

Clear-data takes the same dashboard lock, rechecks EDIT, deletes aggregates/options/coverage and atomically advances epoch/revision while preserving dashboard/graphs/ACLs. Old batches cannot resurrect data. Cleanup consults DB ownership: protect queued/running/waiting inputs until explicit expiry; fence terminal/expired work before removal, retry failed removal, and clean only owned generation outputs. Keep B03 directories outside legacy age glob sweeps.

## Evidence and remaining gates

Repository anchors: authoritative ingestion-context memo; CSVLoader._measure_decompressed_size; StorageManager.save_aggregates; prepare_source/charts.json; get_user_temp_dir; cleanup_stale_temp_files; enqueue_job; start_stale_processing_cleanup_task. Existing admission's orphan-reclamation comment contradicts the QUEUED-excluding sweep. Default RQ timeout is180seconds.

Primary sources: [RQ unique enqueue/options](https://python-rq.org/docs/), [RQ executions/heartbeats](https://python-rq.org/docs/jobs/), [abandoned jobs](https://python-rq.org/docs/exceptions/), [Polars lazy sources/sinks](https://docs.pola.rs/user-guide/lazy/sources_sinks/), [SQLAlchemy transaction/session ownership](https://docs.sqlalchemy.org/en/20/orm/session_basics.html). Context7 unavailable; no inferred RQ3 features used.

Refresh accepted B02 typed state/guard/freshness/mapping signatures before planning. Required proof: crash at every admission/delivery/commit boundary, duplicate/late work, lease revocation, concurrent confirmation/reset/publication, member failure rollback, budgets, active-input cleanup protection, immutable historical progress and actual shared-container visibility. B04 owns chart queries; B06 owns UI.

## Supplied-input sizing evidence (HIGH)

Metadata only:35 gzip files,352,112,434 compressed bytes (335.8006MiB), range2,252,015..11,827,524. Common prefix `data_table_20261023-114606_`; suffix-to-byte inventory:

```text
1:9268301 2:9662775 3:9991031 4:10282610 5:10025238
6:9105525 7:8737324 8:9046433 9:9733084 10:10244322
11:10600645 12:10841184 13:10327044 14:10750383 15:11786765
16:11555447 17:10637658 18:10079750 19:9470501 20:8931477
21:9802608 22:11176485 23:11483614 24:10804315 25:10878862
26:11681210 27:11680411 28:11827524 29:11352042 30:9998033
31:9158437 32:9525793 33:9428611 34:9984977 35:2252015
```

Only `_1.csv.gz` was opened: stdlib gzip,1MiB chunks,1GiB/45second ceilings, EOF reached after116,349,395 expanded bytes (110.9594MiB),0.08seconds. No decoding, CSV rows or materialization; other file contents untouched. Expanded total/max for the35 remain unknown.512MiB expanded cannot be justified;100MiB per-file demonstrably rejects this representative. Queuing/recovery design unchanged.

## Accepted-B02 refresh and executable handoff, 2026-10-27

The original selected design remains applicable. This refresh is static repository and installed-library evidence, not runtime acceptance. No production changes, CSV parsing, tests or new real-file sizing were performed. Context7 is unavailable; installed source is the primary evidence for version-specific behavior.

### Confirmed dependency seams — HIGH

- `models/dashboard_package.py::DashboardPackageBinding` now persists the complete `snapshot`, `runtime_ids`, processor identity/version, complete/data-contract fingerprints and positive `definition_revision`.
- `DashboardPackageDataState` has nullable positive `published_revision`, nonnegative `reset_epoch`, published-contract fingerprint and EMPTY/COMPATIBLE/REUPLOAD_REQUIRED status. Keep replacing the enclosing JSON config through a new dictionary so SQLAlchemy notices state changes. Publication advances the dataset revision; clear advances both revision and epoch, clears the published-contract fingerprint and sets EMPTY. Revision is a cache/decision generation even when the resulting dataset is empty; do not rewind it to null after a clear.
- `services/managed_dashboard_guard.py::ManagedDashboardGuard.lock_dashboard` is commit-free, acquires the shared advisory lock before `populate_existing` reload, and accepts EDIT permission. Invoke `authorize` with an authenticated actor and required authorization after locking; the generic guard deliberately permits a missing actor when `required=False`, which is unsuitable for externally initiated managed ingestion.
- `canonical_filter_fields` maps instance-owned filter names to canonical fields. The managed path must use the frozen mappings and canonical fields when rebuilding options. Its measure/brand/profile-year/threshold controls do not become ingestion row predicates.
- `ManagedDashboardGuard.legacy_upload` intentionally rejects managed instances at legacy admission and again under the worker lock. Preserve that guard while adding the new managed batch routes.
- `data/storage/manager.py::StorageManager.save_aggregates` is commit-free and already chunks set-based writes internally. Repeated bounded calls in one publication transaction are acceptable only when the incoming merged exact keys are globally unique, every call uses APPEND, and the surrounding transaction commits once. Never split an exact key across these calls.
- `services/file_cleanup.py::_sweep_directory` only visits direct `*.csv*` children. A dedicated `UploadSettings.temp_dir/batches/<UUID>/...` subtree stays outside legacy deletion. Its cleanup must remain DB-owned.

### Transport contract — HIGH source evidence, runtime checks required

Locked/installed RQ is2.9.1 (`uv.lock`; `rq/version.py::VERSION`). `rq/queue.py::Queue.enqueue` extracts `job_id`, `unique` and `job_timeout` as queue options. `_enqueue_async_job(unique=True)` calls `rq/scripts.py::save_unique_job`; its Lua script checks the job hash, saves it and pushes its ID atomically. `DuplicateJobError` means an existing hash, not proof that the expected job is running.

The current `core/task_queue.py::enqueue_job` catches every Exception and converts it to FILE_PROCESSING_ERROR. Do not weaken legacy behavior to expose raw transport errors. Add a narrow batch transport operation in the same module that owns the unique enqueue, lookup and identity/status verification. Return a typed transport observation, using project StrEnum vocabulary; services never import RQ. Match the expected worker function, exact batch ID/generation arguments and default queue. Reject an identity mismatch explicitly. Transport failure leaves committed accepted ownership and delivery intent intact.

Persist deterministic job ID and delivery generation before transport. Submit only batch ID and generation with an explicit positive timeout. No RQ automatic retries. A reconciler observes transport outside DB locks and applies its conclusion through generation/state CAS. A stale transport observation cannot overwrite a newer DB claim. Existing matching pending/started work is protected. Missing jobs can be resubmitted with the same ID; terminal RQ state without terminal DB state advances generation before redelivery. A terminal DB outcome wins over Redis uncertainty. Once a worker has a DB execution token, an unexpired DB lease protects it even if Redis temporarily loses its record; an expired claim is revoked through CAS before retry, and every later write checks generation/token.

`workers/data_worker.py::start_stale_processing_cleanup_task` is the existing periodic integration seam. Its Redis coordinator deliberately fails open, so all batch reconciliation and cleanup claims must be safe with concurrent sweepers. Do not rely on the coordinator for correctness. Do not hold SQL transactions while waiting on Redis or scanning CSVs.

### Bounded Polars bridge — HIGH API evidence, MEDIUM execution behavior

Locked Polars is1.41.2. Installed `polars/io/csv/functions.py::scan_csv` supports `infer_schema=False`, explicit separator/encoding and a lazy return. `polars/lazyframe/frame.py::collect_batches` supports explicit `chunk_size` and `engine="streaming"`, returns DataFrame batches and is explicitly marked unstable. Native `sink_parquet` is preferred for uncomplicated sinks, while bounded `collect_batches` is justified when every output chunk needs row/byte budget accounting or conversion into bounded database records. Keep that dependency localized and cover it with actual installed-runtime tests; do not claim a streaming memory guarantee from the signature alone.

Add a checked loader boundary which preserves `_validate_file_size`/full gzip EOF measurement, malformed-archive classification and the narrow Polars PanicException conversion. Scan text fields, invoke the trusted frozen processor and reduce before materializing. Catch deferred reader/panic errors at the execution boundary as well as schema discovery. `prepare_source` validation barriers deliberately disable predicate/projection/slice pushdown, so malformed retained values cannot disappear under the grouping projection. Test that behavior through the actual lazy execution and multi-member gzip paths.

Prepare members serially outside the dashboard lock. Emit per-graph daily exact-key subtotals with the four unchanged measure IDs. Globally regroup the member subtotals before publication; source_channel and audience remain in every required grain. Stream the merged result into bounded parts and then bounded DB chunks. Count rows/bytes cumulatively and stop at configured limits; do not first collect the entire raw file, all member frames, all merged records or all aggregate JSON dictionaries. Isolate every execution's partial/output paths so a revoked worker cannot overwrite a new generation's result. A member may become PREPARED, but COMPLETED/publication remains a batch-terminal fact.

### Configuration decision and real-data gate

The metadata-backed64-member and512MiB compressed-batch caps remain selected. Preserve the existing100MiB upload/loader default for expanded per-member input until measured deployment overrides are set; it is knowingly insufficient for the representative file and therefore cannot be described as real-export support. New total-expanded/intermediate-row/intermediate-byte/timeout/lease/expiry/attempt settings must be positive and finite, with coherent validation (heartbeat shorter than lease; lease shorter than lifetime; timeout explicit). Finite conservative defaults are operational refusal limits, not sizing evidence. Do not add the previously withdrawn512MiB-expanded or1GiB-intermediate proposals as a promise to accept all35 files.

Planner/Implementor may select conservative configurable numeric defaults for synthetic development within current process limits. B07 must measure all35 expanded sizes and representative/full intermediate rows/bytes/runtime before configuring actual import capacity. It must record these overrides and actual API-worker shared-path visibility. This research does not authorize removing bounds, weakening archive validation or claiming that arbitrary defaults establish the memory/time acceptance criterion.

Selected development refusal limits for the immediate Planner handoff:64 members,512MiB compressed batch,100MiB expanded per member and100MiB expanded total,128MiB total intermediates,250,000 total aggregate rows,2,000-row preparation/publication chunks,900-second job timeout,120-second admission/execution leases,20-second heartbeat,86,400-second lifetime and3 execution attempts. These are deliberately conservative configurable limits for synthetic implementation checks; they reject the known110.96MiB representative. No multiplied64-times-expanded capacity is inferred. Narrow transport observations are MISSING/PENDING/RUNNING/TERMINAL after expected identity verification; identity mismatch is an explicit failure, while Redis unavailability preserves durable ownership for reconciliation.

### Concurrency and API constraints

When an operation needs both dashboard and batch locks, acquire dashboard coordination first and the batch row second. Claim/heartbeat/reconciler operations that need only the batch row commit before attempting dashboard work. This avoids a clear/confirmation/publication lock-order inversion. Frozen epoch, full definition/runtime IDs, processor identity/version and effective actor authorization are checked freshly at publication. Definition incompatibility is refused until explicit clear, which preserves the entity/graphs/access.

Any incoming-date intersection is the only warning. Obtain distinct canonical dates without display caps. Confirmation records the observed dataset revision; if publication finds it changed, recompute overlap and return to the same Load/Cancel state when appropriate. Initial preparation and a new concurrent overlapping publication follow this same rule. No row-level source/channel/audience ledger, hash conflicts or implicit whole-period deletion.

Public responses expose display names, member preparation state, batch phase and immutable operation counts, never server artifact paths or raw internal errors. Every status/confirm/cancel/clear operation checks dashboard permissions. VIEW can read status; EDIT performs upload/decision/cancel/clear consistent with existing upload capability. A foreign batch ID cannot bypass its dashboard access check.

### Preferred semantic execution slices

1. **B03a durable foundations:** new batch/member migration and ORM models; Pydantic contracts and StrEnum states; commit-free repository/CAS primitives; finite managed-ingestion settings; owned staging paths; narrow transport observation/unique enqueue helpers. Tests cover constraints, ownership/path rejection, state/fence CAS and real Redis unique identity. No managed route becomes available and legacy behavior remains guarded.
2. **B03b checked preparation:** loader lazy boundary, pure serial member preparation, generation-owned bounded Parquet parts, exact-key multi-member regrouping and immutable preparation statistics. Tests use independent synthetic CSV/gzip inputs,100+150=>250, all four measures, mandatory eligibility, malformed retained values, raw channels/audiences, zero duration and all finite budget failures. No dashboard data is published in this slice.
3. **B03c lifecycle integration:** access-checked service/DI/routes, worker claim/heartbeat and atomic publication, period-only decisions, clear/reset, delivery/lease reconciliation and terminal/expired cleanup on the existing periodic loop. Tests prove transaction rollback, durable crash windows, duplicate/late workers, fresh authorization, revised confirmation, concurrent reset/publication, retryable cleanup and historical truthful results.

These are implementation sequencing units inside B03, not additional product requirements. Keep one implementor at a time; Planner creates semantic tasks, Validator reviews each high-risk handoff, and each locally verified slice can be committed independently. B03 is accepted only after B03c and independent cross-slice verification prove its complete behavior. B04/B06/B07 remain separate scope.

## B03-C integration decisions, 2026-10-27

Narrow refresh against accepted A (`fbeb9eb4`) and B's preparation contracts. Static proof only; no tests, real files or source edits. Prior durable-table/serial-preparation/one-APPEND design remains selected.

### Publication lease and lock boundary

HIGH source proof: `IngestionBatchRepository._claim` permits PREPARING and PUBLISHING, always requires current token/generation, DB-clock live lease, live target/actor and batch lifetime. `enter_publication` takes the batch-row lock through the publication transaction; external heartbeat updates then wait behind that same row. `complete_publication` still requires a live lease, so relying on an external heartbeat during a long publication can deadlock teardown or guarantee late failure.

Select this sequence: keep the separate-session heartbeat running through preparation and dashboard-lock acquisition. After dashboard coordination is acquired, stop and join the bounded heartbeat before taking the batch row via `enter_publication`. Renew execution through the SAME publication session immediately before entry and between bounded aggregate/option operations. Renewals are visible to the transaction and the row lock excludes recovery; a reconciler using an old expired deadline rechecks after the publisher commits/rolls back and cannot revoke a completed outcome. Do not release the dashboard lock or commit partial publication to expose heartbeat updates.

Use finite per-statement/lock timeouts shorter than remaining lease margin, plus the overall job timeout. If iteration, a DB statement, final CAS or lease renewal outlives the deadline, fail/rollback the complete data/options/state/result transaction. Do not renew an already expired lease or waive `_claim` during completion. After rollback, use a fresh observed claim for fenced failure/recovery; stale workers do not overwrite terminal state. Required tests force several renewal cycles, a blocked heartbeat shutdown, lease expiry during a chunk and late completion failure, proving no partial aggregate/option/revision/result commit.

### Artifact ownership versus actual late writers

A persists original/member subtotal references; B additionally emits globally merged and partial files. Recorded member references therefore cannot be a complete cleanup inventory. Cancelling an `asyncio.to_thread` await does not stop its thread; a terminal cleaner can otherwise delete a root before a still-running writer recreates it.

Select one narrow, stable, per-batch filesystem namespace mutex, outside the removable root: `UploadSettings.temp_dir/batch_locks/<batch UUID>.lock`. This is server lock metadata, never uploaded input or raw-data retention. Keep the lock inode/file with durable batch history; deleting/replacing it introduces a split-inode lock race. No extra database table, queue framework or dependency is needed.

Every actual admission/preparation writer acquires the mutex, then revalidates its ADMITTING deadline/current execution claim using a short DB transaction BEFORE creating directories/writing. It retains the mutex for its entire actual writing lifetime. The guard belongs inside the synchronous preparation closure, so cancelling an outer async await cannot release it while its thread still writes. On normal async cancellation, set B's cooperative cancellation event and shield/drain the actual writer future before releasing resources. Process death closes its file descriptor. A waiting old/new invocation must revalidate after acquiring the mutex; terminal/stale work cannot recreate a cleaned root. If acquiring a busy writer mutex is retried, bound that wait by admission/job limits while maintaining the applicable DB heartbeat.

Cleaner first commits its terminal DB cleanup claim, then tries the same namespace mutex without blocking. Busy means an observable retryable cleanup outcome; it does not delete anything or rewrite publication success. Once acquired, no accepted writer can create late artifacts, so enumerate the entire validated owned namespace, including unregistered merged/partial paths. Keep DB locks out of filesystem operations. Preserve dashboard-before-batch ordering for transactions needing both.

Localize platform primitives in BatchStaging: Unix `fcntl.flock(LOCK_EX | LOCK_NB)` and Windows `msvcrt.locking(LK_NBLCK, 1)` over a stable descriptor/byte region. [Python flock documentation](https://docs.python.org/3/library/fcntl.html#fcntl.flock) documents nonblocking exclusive locks; [Python msvcrt documentation](https://docs.python.org/3/library/msvcrt.html#msvcrt.locking) documents nonblocking byte-region locking. Their shared-filesystem enforcement in the deployed API/worker volume remains a B07 runtime gate, not a claim from these APIs.

Cleanup runs bounded entry/time passes over the known originals/generations/token shape, validating every absolute target stays in the immutable owned root; never follow directory symlinks or use unbounded recursive deletion. A partial pass retains retryable cleanup responsibility. Add narrow cleanup-lease renewal CAS between bounded operations/passes if needed; do not renew a replaced/expired cleanup token. Complete only after the namespace is empty and `finish_cleanup` still wins its live token. Keep the mutex held until filesystem work/claim finish ends; no global lock file deletion. Failed removal preserves ownership for later reconciliation.

Required independent-process tests cover writer-vs-cleaner exclusion, process-death release, stale writer waiting until terminal cleanup then refusing any mkdir, cancelled to_thread continuing while cleaner refuses deletion, unregistered merged/partial cleanup, busy/error/expired-claim retry and preservation of another batch/generation sentinel. Run Windows locally and Linux in the available test container; B07 adds the actual shared-volume API/worker check.

### Other C handoff anchors

- Service enforces VIEW for status and EDIT for admission/decision/cancel/clear, plus batch-to-dashboard membership; repeat fresh uploader ACL/binding/runtime/processor/epoch checks under publication coordination.
- Persist ADMITTING ownership before managed streaming; commit complete QUEUED delivery intent before Redis. No SQL transaction/lock is held during transport or preparation.
- Worker callable/args must match A's transport expectation exactly: `mkobi.workers.ingestion_batch_worker.process_ingestion_batch(str(batch_id), generation)` without kwargs.
- Confirmation uses A's generation advance and invalidation, then reparses/prepares; do not reuse retired output manifests. Warning remains only the uncapped incoming/published canonical-date intersection and revision comparison.
- Add a graph-scoped, uncapped canonical-date lookup; current StorageManager distinct-dimension helper lacks a graph argument. Derive options as strings under owned filter names/canonical fields from accumulated retained bases; keep them in the one publication transaction.
- Entirely zero-eligible APPEND completes with immutable source/excluded counts and the current nullable revision, changing no aggregates/options/data state/revision.
- Register new route exports in `api/routes/__init__.py`, request DI and public service/contracts as required; periodic integration remains `workers/data_worker.py::start_stale_processing_cleanup_task` using bounded candidate keyset pagination.
