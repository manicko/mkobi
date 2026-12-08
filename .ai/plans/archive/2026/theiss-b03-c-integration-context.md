# B03-C integration context

Independent Auditor, 2026-10-27. Static inspection after accepted A (`fbeb9eb4`), while B preparation is implemented. No code edits, tests or real-data reads. C remains gated on accepted B and independent readiness review.

## Integration anchors

- Request actor DI: `api/deps.py::get_managed_dashboard_guard`; VIEW/EDIT route conventions plus independent service authorization and batch/dashboard membership checks.
- Admission streaming reference: `api/routes/upload.py::upload_file_endpoint`. Preserve validation/rate checks; do not copy legacy per-user staging or unconditional cleanup of accepted inputs.
- Router registration requires `api/routes/__init__.py` exports and `app.py::create_app`. Explicitly own public models and service interfaces as required.
- A admission methods persist ownership before writes; acceptance requires fixed complete UPLOADED membership and commits before transport.
- A execution/member methods require current generation/token/live lease. B preparation must run outside SQL transactions and the event loop.
- A warning releases execution; `confirm_load` advances generation and invalidates outputs, requiring preparation again.
- A publication entry locks the batch row and terminal completion atomically completes members. Caller owns the aggregate transaction.
- A recovery uses observed status/generation/token/deadline CAS; recovery/cleanup candidates support keyset pagination.
- Transport expects `mkobi.workers.ingestion_batch_worker.process_ingestion_batch`, arguments `(str(batch_id), generation)`, no kwargs.
- Periodic integration: `workers/data_worker.py::start_stale_processing_cleanup_task`; its Redis coordination may fail open.
- RQ process lifecycle reference: `process_csv_background_sync` disposes engine in the same event loop.
- `StorageManager.save_aggregates(clear_old=False)` performs commit-free APPEND. Data-only deletion retains entity identity.
- Existing distinct-dimension storage query has no graph argument. C needs a graph-scoped uncapped represented-date query.
- Filter-value clear/save is commit-free, uses strings and owned filter names resolved by canonical fields.
- Publication refreshes guard authorization, binding, runtime IDs, processor/fingerprints and epoch under dashboard coordination, then batch row. Replace complete JSONB config for state changes.

## Research gates

1. Publication locks the batch row, blocking separate-session heartbeats while completion still requires a live lease. Settle bounded lease behavior, blocked heartbeat waits and rollback beyond the remaining lease.
2. Member references omit final merged/partial generation artifacts. Cleanup must cover owned namespaces and remain responsible for late files.
3. Cancelling an asyncio thread task does not stop its writer; admission expiry can race streaming. Cleanup success must not conceal later artifact creation.
4. Cleanup claims have a finite deadline and no renewal primitive. Choose bounded retry behavior explicitly.
5. One transaction commits data/options/state/revision/historical result/terminal outcome; no Redis/CSV work inside it.
6. Public status is a safe projection, never ORM context/server paths/raw errors/current aggregate-derived historical counts.
7. First nonempty revision is1; clear advances revision+epoch without resetting revision to null. Zero-eligible success changes neither prior dataset nor revision.
8. Bound scans despite updated_at changes during keyset paging; protect pending/running queue entries and live execution leases.

No new business uncertainty. These are C integration obligations, not new adverse findings against accepted A.
