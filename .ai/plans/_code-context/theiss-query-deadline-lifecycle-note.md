# R3 owned query task and bounded teardown

Date: 2026-10-28. Revised after independent GO_WITH_CHANGES. Static installed-runtime proposal; renewed Validator approval and actual-runtime proof are required before acceptance.

Current gate: reopened after runtime testing. The native first-connection initialization test disproves the acquisition-cleanup assumption below: cancellation can leave a live driver before a raw checkout handle exists. Retain this note as the original reviewed proposal; a separately reviewed acquisition supplement must resolve that case before R3 acceptance.

## Ownership

Keep manual SessionLocal() and one request-owned snapshot task. Retain the session, public AsyncConnection, raw pool proxy from get_raw_connection(), and raw.driver_connection only while this request owns the checkout. Force-discard only when raw is not None, raw.is_valid, and raw.driver_connection is retained_driver, checked synchronously. Then call retained_driver.terminate() and raw.invalidate(error, soft=False) outside a SQLAlchemy greenlet. An unfinished task does not prove the connection is still owned. Never raw.close() early or invalidate the global engine/pool.

## Finite sequence

1. The caller shields the owned snapshot task. Work timeout or external cancellation records the outcome and cancels it once; further caller cancellations do not keep cancelling that task.
2. Normal teardown directly awaits rollback then close, with one absolute grace deadline shared with draining. Avoid AsyncSession.__aexit__, which creates a shielded close task.
3. On grace expiry, force-discard through the ownership gate before interrupting a pending rollback/close await.
4. The owned task's forced-cleanup exception branch performs public db.sync_session.invalidate() outside a greenlet AFTER its async/greenlet operation unwinds. All owned proxies have already been invalidated, so session bookkeeping must not issue new SQL awaits or a shielded graceful-close child. Do not retry await db.close() after forced expiry.
5. Drain the same owned task. Preserve cancellation semantics: an owned work deadline maps to503; caller cancellation propagates CancelledError after cleanup. Clear handles immediately after normal release. Healthy completion never terminates its connection.

Before handles exist, cancel acquisition once and let the inspected library path unwind. Installed pool checkout catches BaseException and checks failed acquisition in; asyncpg closes cancelled connection transport. Acquisition cleanup can use its two-second native graceful termination allowance; choose a finite default grace exceeding it, such as three seconds. Do not deliver a second cancellation into an unowned native shield or invent a driver handle.

## Required actual-runtime proof

Healthy completion and reuse without termination; stale handle after another request reuses the checkout; real pg_sleep deadline plus independent advisory-lock release and pool count restoration; delayed cooperative rollback/close triggering forced cleanup without asynchronous retry; acquisition cancellation; a second caller cancellation during drain; no pending snapshot/cleanup/adapter close task; unrelated checkout remains usable. Include work completed exactly at the cancellation boundary.

The guarantee is for inspected cooperative paths. Python cannot forcibly finish an arbitrary coroutine that suppresses cancellation while also guaranteeing no orphan. Unsupported behavior must fail validation, not be hidden behind a timeout report. No runtime success is claimed from source inspection alone.
