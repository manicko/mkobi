# B06 accepted-contract refresh

Date: 2026-10-28. Read-only Auditor context; no implementation or tests. C implementation is at5e242e11; the 2026-10-29 provenance audit leaves its complete independent acceptance unverified. B06 remains blocked until independent C validation and repaired B05/browser acceptance, then final frontend interface refresh/research/planning/independent GO. The API observations below are source-derived context, not integrated producer acceptance.

Subsequent status update: independent C/B03 validation is now complete with the configured-limit fix cf13d778 and interruption proofs f63d13a8; see [current producer acceptance](theiss-b03-independent-validation-2026-10-29.md). This does not retroactively change this Auditor's source-only provenance. Repaired B05/browser acceptance and the final frontend seam refresh remain prerequisites before B06 implementation.

## Actual API

Paths prefix /dashboards/{dashboard_id}. Create POST/ingestion-batches with closed JSON members(filename,extension) returns201 BatchStatus. PUT/ingestion-batches/{batch}/members/{member} multipart file returns200. POST finalize(no body)202; GET status200; POST load({generation,warning_revision})202; POST cancel(no body)200. DELETE/data(no body)200 BatchClearResult(dashboard_id,data_state). Extensions csv/csv.gz;1-64 slots; basename-only matching filename1-255 chars. Duplicate names allowed; UUID+ordinal identify slots.

BatchStatus: id,dashboard_id,generation,status,members,uploaded_members,prepared_members,progress,warning_revision?,incoming_dates,cleanup_status,cleanup_error?,error?,result?,delivery_uncertain?. Member: id,ordinal,filename,extension,status,counts?,error?. No reset epoch, frozen admission revision, response sequence, timestamps, public byte counts, paths, tokens, list recovery or idempotency API.

States: admitting,queued,preparing,awaiting_confirmation,publishing,completed,failed,cancelled,expired. Members: declared,uploaded,preparing,prepared,completed,failed. Cancel permits live admitting/queued/preparing/awaiting_confirmation; publishing/terminal/expired refuse INVALID_TRANSITION400. Load exact generation+warning revision increments generation, clears prepared counts and requeues/reprepares. Progress may decrease after generation change.

Only completed gives100; otherwise progress=min(99,(uploaded+prepared)*99//(2*members)). Uploaded count includes nondeclared failed members. Prepared is not published. Final merged aggregate count need not equal member subtotal counts. Incoming_dates at warning means overlapping dates. No automatic re-confirmation after concurrent revision change.

## Uncertainty and reset

Finalize/Load commit before broker submission; only their responses provide delivery_uncertain true/false. GET returns null, which does not confirm broker recovery. Known slot upload/finalize/Load/Cancel ambiguity requires GET before retry; create response loss has no public ID lookup. Never blindly replay mutation on network uncertainty. Hiding, aborting transport and server cancellation differ.

Result(counts,published_revision,incoming_dates) is immutable historical evidence. Clear advances published revision+reset epoch, sets empty/null contract fingerprint, preserves entity/graphs/access, and does not rewrite historical completed batches or synchronously cancel work. Old batch status alone cannot establish current dataset freshness. Refresh current dashboard generation independently and keep operation history separate; do not infer an unavailable frozen epoch.

VIEW reads; EDIT mutates. Incompatible data409 blocks create/finalize/Load; clear/status/cancel remain recovery paths. Other RFC codes:400 transition,403 permissions,404 missing,413 size,415 content,422 validation,429 rate.

## Frontend seams to refresh after B05 repair

DashboardView currently supplies no headerActions. ManagedHeaderActions/ManagedHeaderSeamContext expose dashboard/query/data-status context; buildExpectedGeneration carries definition revision,fingerprint,published revision,reset epoch. Header lives outside body error states; refreshGeneration rereads metadata. Internal resetAll is not exposed in header. Persistence keys definition fingerprint, which clear does not change.

useInvalidateDashboard cancels then invalidates managed prefixes, but does not await cancellation or remove cache. Global queries retry once/stale5min; axios supports signals/progress/skipErrorToast, no finite timeout and401 replay. Ingestion enum families are currently server-only. B06 needs serial response authority, bounded reconciliation/backoff, exact post-repair reset/cache boundary and client request budgets; no new backend recovery protocol is authorized.
