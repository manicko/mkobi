# R3 acquisition ownership: independent design validation

Date: 2026-10-28. Disposition: **GO_WITH_CHANGES for implementation**. This is a
static design review, not implementation or runtime acceptance. It supplements
[the original lifecycle note](theiss-query-deadline-lifecycle-note.md).

## Evidence and reviewed baseline

Reviewed the uncommitted `DashboardQuerySessionOwnership`,
`get_dashboard_query_session`, `DashboardQueryService.query`, `_await_snapshot`,
`_drain_snapshot`, teardown configuration, and deadline tests before the new
acquisition hooks were implemented. The baseline still captured handles only
after `await db.connection(...)` and then awaited `get_raw_connection()`.

Inspected installed SQLAlchemy 2.0.50 source under
`.venv/Lib/site-packages/sqlalchemy/` and its lockfile entry:

- `pool/base.py::_ConnectionRecord.checkout` calls `pool._do_get()` before its
  failed-acquisition cleanup `try` block.
- `pool/impl.py::QueuePool._do_get` constructs a record and restores overflow
  accounting on failure; it does not close the adapter created by a constructor
  whose connection event subsequently fails.
- `pool/base.py::_ConnectionRecord.__connect` assigns the adapter returned by
  the creator before invoking connection events and their first-run mutex.
- `engine/create.py::connect` invokes `do_connect` listeners before this
  assignment; a non-None return bypasses later listeners and dialect fallback.
- The initialization connection uses `_AdhocProxiedConnection` rather than a
  checked-out pool proxy. Its invalidation is not a substitute for closing the
  underlying record's adapter.
- `pool/base.py::_ConnectionFairy._checkout` exposes the public proxy through
  `checkout`, after pre-ping; failures in that protected path invalidate/check in.
- `connectors/asyncio.py::AsyncAdapt_terminate.terminate` uses shielded graceful
  close inside a greenlet and synchronous force close outside one.

The failing native-initialization test and its observed open driver were reported
by the coordinator; this reviewer did not rerun it. No lost or interrupted runtime
probe is counted as evidence. Existing API documentation describes statement
timeout; it must only describe a whole-operation ceiling after runtime acceptance.

## Approved findings

- **SPEC-DEVIATION:** the baseline lacks ownership before `db.connection`
  returns and cannot discard a surviving adapter after constructor initialization
  failure. Early creation capture addresses this exact gap.
- **BEST-PRACTICE:** once-per-engine public `do_connect`, `checkout`, and `checkin`
  listeners, with a narrowly scoped ContextVar, provide one explicit acquisition
  lifecycle without per-request listeners, engine disposal, or a second pool.
- **BEST-PRACTICE:** capture the checkout proxy from its event and remove the
  later `get_raw_connection()` await. Keep the machinery within the existing
  session ownership abstraction and database module.

## Rejected findings

- A `connect(insert=True)` listener alone does not cover another cold creator
  waiting for the first-run connection-event mutex: that creator already owns an
  adapter before its listener can execute.
- Pool `checkedout() == 0` alone does not prove physical connection release.
- A pending task, retained driver, or record reference alone does not prove the
  request still owns a connection. Global pool/engine invalidation is unnecessary.

## Required fixes and execution conditions

1. Register hooks once on the actual engine's public synchronous event target,
   before any acquisition. Include independently created/injected test engines;
   do not register only on the application's global engine. No per-request hook
   installation or private SQLAlchemy attributes are needed. Prefer an explicit
   idempotent registration function called immediately after engine construction
   in `get_async_engine`; injected-engine fixtures call it explicitly. Public
   `event.contains` may guard this setup. Do not hide listener mutation in each
   `get_dashboard_query_session` acquisition.
2. Set/reset the ownership ContextVar in `try/finally` around `db.connection`
   only. An unmanaged `do_connect` returns None. A managed hook calls
   `dialect.connect(*cargs, **cparams)` and synchronously retains its returned
   adapter, driver, public record, and unique lease token before returning.
   Native connection establishment before an adapter exists remains governed by
   the inspected native cancellation behavior and must be tested.
3. Creation discard requires an active lease; exact namespaced `record_info`
   marker, owner, and token; `record.dbapi_connection is adapter`; and retained
   adapter/driver identity. Checkout promotes ownership to the public proxy and
   adds `raw.is_valid` plus `raw.driver_connection is driver`. Do not use a
   stale creation lease as a fallback after checkout ownership is revoked.
4. Checkin revokes the matching stored owner's lease and handles independently
   of the current ContextVar, before a subsequent checkout can reuse the record.
   Reconnection/retry must replace markers consistently. Stale callbacks or
   requests must never clear another owner's marker or terminate its driver.
5. An acquisition BaseException must synchronously discard a still-owned
   creation lease immediately after the acquisition await unwinds, even when
   the snapshot task already completed before grace handling. Perform native
   terminate and public hard record/proxy invalidation outside the greenlet.
   Never manually check in a failed record constructor: pool overflow accounting
   already unwinds its failed construction.
6. Document/enforce the supported `do_connect` registration contract: a managed
   non-None return skips later listeners, while an earlier non-None listener
   skips this hook. Current database production code has no competing creator
   hook. Future connection-creation customization must preserve early capture.
7. Preserve owned-task draining, the absolute shared grace, external
   CancelledError precedence, AppException preservation, and SQLSTATE 57014
   mapping. Read caller cancellation count at drain completion as well as in
   caught CancelledError paths, so completion at the next cancellation boundary
   cannot silently turn external cancellation into an owned 503.

## Rollout analysis and warnings

The change remains database lifecycle plumbing under the existing session/service
boundary. Keep the engine-wide listeners inert for unmanaged connections. Shared
record identity persists across physical replacements, so a namespace and unique
lease token are mandatory. Checkin is the ownership boundary, not coroutine
completion or delayed `AsyncSession.close` completion.

Pre-ping precedes the checkout event for reused connections. Its library-managed
failed-checkout cleanup must remain intact; early creation capture must not be
advertised as ownership of every pre-ping path. The present default grace exceeds
the inspected two-second native graceful-close allowance. No design can promise
finite completion for an arbitrary coroutine that suppresses cancellation forever.

## Execution validation and unresolved checks

Implementation may proceed with the above conditions. Final R3 acceptance remains
pending focused actual PostgreSQL tests, with finite harness waits and evidence:

- Existing first-initialization cancellation, including native driver closed,
  backend PID absent, restored pool accounting, and no pending cleanup tasks.
- Two concurrent cold creators: cancel each separately while the first holds the
  initialization mutex and the second has already created its native adapter.
- Healthy reuse without terminate; stale ownership after another request reuses
  the physical connection; unrelated concurrent unmanaged PID remains usable.
- Acquisition failure in checkout and isolation setup, plus reused-connection
  pre-ping cancellation and native connection-establishment cancellation.
- Repeated caller cancellation, completion-boundary cancellation, forced grace
  cleanup, and no pending snapshot/session/adapter-close tasks after return.
- Existing real sleep/lock release, delayed native rollback, cumulative deadline,
  assembly deadline, and server SQLSTATE 57014 behavior remain valid.

## Advisory recommendations

Use small explicit creation/checkout/revoked state transitions in the existing
ownership object. Avoid a generic listener framework or additional timeout layer.
Record exact runtime command, version, test counts, and elapsed ceiling separately
from this static review. No broad test run was performed for this design decision.
