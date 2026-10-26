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
