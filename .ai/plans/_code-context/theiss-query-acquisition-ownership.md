# R3 acquisition ownership: independent design validation

Date: 2026-10-28. Final disposition: **GO for B04 backend repair implementation
and integration**, following the revisions and evidence below. Earlier design
reviews were GO_WITH_CHANGES and did not constitute runtime acceptance. It supplements
[the original lifecycle note](theiss-query-deadline-lifecycle-note.md).

Revised after coordinator runtime run `59625`: local driver closure and restored
pool accounting were insufficient. The independent observer still saw the
initialization backend active in `Timeout/PgSleep`, executing `SELECT pg_sleep(20)`.
The immediate-force creation cleanup proposal is withdrawn. Begin cleanup
immediately, but allow the public native cancellation/close path to finish within
the same absolute teardown grace before forcing transport termination.

Further revision after run `20731`: a partially constructed SQLAlchemy record
cannot safely be hard-invalidated even through its public method. Creation cleanup
must close/terminate the exact native driver and revoke ownership only; hard proxy
invalidation remains specific to an established checkout.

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
- `_ConnectionRecord.__init__` initializes `finalize_callback` only after
  `__connect` returns. Its `__close`/hard-invalidation path assumes that field
  exists. A failed constructor can therefore reject public record invalidation
  with AttributeError; public availability does not remove this precondition.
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

The subsequent runtime diagnosis was independently checked against installed
asyncpg source. `connection.py::Connection.terminate` calls `_cleanup`, whose task
cleanup cancels outstanding native cancellation tasks. A cancelled protocol waiter
schedules such a task to send PostgreSQL's separate CancelRequest. Immediate
termination can therefore prevent cancellation from reaching the server.
`Connection.close` is the supported public alternative: `protocol.pyx::close`
waits for cancellation transmission and completion before sending termination.
Its `timeout` argument is applied only after those preliminary waits, so the
entire public close await requires the existing outer absolute grace deadline.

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
5. An acquisition BaseException must immediately begin cleanup of a still-owned
   creation lease after the acquisition await unwinds. It must not immediately
   terminate the transport: doing so can cancel asyncpg's pending CancelRequest.
   Use the bounded public-close sequence below. Never invalidate, close, or
   manually check in a failed constructor's record: pool overflow accounting
   already unwinds its construction, and record finalization is not initialized.
6. Document/enforce the supported `do_connect` registration contract: a managed
   non-None return skips later listeners, while an earlier non-None listener
   skips this hook. Current database production code has no competing creator
   hook. Future connection-creation customization must preserve early capture.
7. Preserve owned-task draining, the absolute shared grace, external
   CancelledError precedence, AppException preservation, and SQLSTATE 57014
   mapping. Read caller cancellation count at drain completion as well as in
   caught CancelledError paths, so completion at the next cancellation boundary
   cannot silently turn external cancellation into an owned 503.

## Revised creation-failure cleanup sequence

Keep the existing record, adapter, driver, token, raw proxy, forced flag, and
absolute teardown deadline fields. No additional task or cancellation framework
is needed. Factor the synchronous identity predicate within the existing ownership
object if needed to avoid duplicating the discard gate.

1. After `db.connection` raises and its greenlet unwinds, reset the acquisition
   ContextVar and identify a creation lease using the exact existing ownership
   predicate and `raw is None`. Already checked-in/replaced ownership is inert.
2. Call `ownership.begin_teardown()` before awaiting native cleanup. This both
   starts or retains the one absolute grace deadline and signals the caller that
   teardown has started. The caller must not inject another work-cancellation
   into this close await merely because its work deadline expires meanwhile.
3. Recheck the exact creation predicate synchronously, then directly await the
   retained driver's public `close(timeout=remaining_grace)` in the same owned
   snapshot task, with the entire await inside
   `asyncio.timeout_at(ownership.start_grace())`. Use only a positive remaining
   timeout; an exhausted grace goes directly to the gated synchronous fallback.
   Do not create or shield a child close task. The timeout argument alone does
   not bound asyncpg's preliminary cancellation waits.
4. After successful native close, synchronously revoke the exact creation lease.
   On close timeout/error, use exact-owner native `terminate()` followed by lease
   revocation outside the greenlet. Do not invoke record invalidation/close/checkin
   for creation ownership or modify/inspect private constructor fields. The
   caller's grace-expiry path follows the same creation rule before cancelling
   the snapshot; repeated discard must remain harmless. An established checkout
   still uses its exact-owner public proxy hard-invalidation path. Pool accounting
   remains SQLAlchemy's responsibility while the owned acquisition task unwinds.
5. Preserve the original acquisition cancellation/error outcome while draining
   all owned work. Close errors must not replace an external CancelledError or
   an existing AppException. Owned work/grace expiry retains the existing 503
   mapping. Do not restart grace, retry asynchronous close after forcing, close
   a returned connection, or call private asyncpg cancellation APIs.

This permission to await public native close is specific to a surviving creation
lease. It does not justify terminating a healthy driver already returned by
SQLAlchemy after a checkout/isolation failure. Verify successful release/reuse and
revocation for those paths instead.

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
An observer poll is a verification bound, not a repair: the native-initialization
test must prove that server work stops within the accepted lifecycle bound, rather
than passing because the long injected statement eventually finishes naturally.

## Execution validation and unresolved checks

The following conditions were required for final R3 acceptance and are now covered
by the reviewed implementation and focused runtime evidence recorded below:

- Existing first-initialization cancellation, including native driver closed,
  backend PID absent, restored pool accounting, and no pending cleanup tasks.
  Retain a long initialization statement and independent backend state/query
  observation so premature cancellation-task termination cannot pass unnoticed.
- Two concurrent cold creators: cancel each separately while the first holds the
  initialization mutex and the second has already created its native adapter.
- Healthy reuse without terminate; stale ownership after another request reuses
  the physical connection; unrelated concurrent unmanaged PID remains usable.
- Acquisition failure in checkout and isolation setup, plus reused-connection
  pre-ping cancellation and native connection-establishment cancellation.
- Repeated caller cancellation, completion-boundary cancellation, forced grace
  cleanup, and no pending snapshot/session/adapter-close or native CancelRequest
  tasks after return. Exercise delayed public native close to prove its preliminary
  cancellation waits cannot escape the shared grace.
- Inspect the actual snapshot task's terminal outcome in creation cancellation
  and forced-close tests. Assert the original cancellation/expected exception;
  an unexpected cleanup exception such as AttributeError must not pass merely
  because `_drain_snapshot` correctly gives the public 503/caller outcome priority.
- Existing real sleep/lock release, delayed native rollback, cumulative deadline,
  assembly deadline, and server SQLSTATE 57014 behavior remain valid.

## Advisory recommendations

Use small explicit creation/checkout/revoked state transitions in the existing
ownership object. Avoid a generic listener framework or additional timeout layer.
Record exact runtime command, version, test counts, and elapsed ceiling separately
from this static review. No broad test run was performed for this design decision.
A warning with exception details for an unexpected native-close error before its
gated fallback can aid diagnosis. Do not log every drained task exception as a
cleanup defect: ordinary owned cancellation and SQLSTATE 57014 are expected paths.

## Final backend implementation validation

The independent reviewer inspected the final production source and settled tests;
the coordinator executed and collected the runtime/check results. This reviewer
did not duplicate those runs. Reviewed final SHA256 identities:

| File | SHA256 |
| --- | --- |
| `src/mkobi/db/session.py` | `81483F3167F30A5A85C617521F9CAD6728B3CA797F27258AD739EB8362FCB478` |
| `src/mkobi/services/dashboard_query_service.py` | `B81933051855030DCE319EE492F9B844C6D1E549CBF4FDD1CA2F249F7B8624E5` |
| `src/mkobi/config.py` | `E96233C533707B761F414C56F0171FF2E155C5F148CCA79EDD1A16122CD3EAAE` |
| `tests/dashboard_packages/test_dashboard_query_deadline.py` | `7D4A30BC8C784508F19F95EE6EFF436A229375E2C3BF86AC5693F23C4DAA6B58` |

The final creation path directly awaits native close within the shared absolute
grace and revokes creation ownership without touching incomplete record lifecycle
methods. Exact checkout ownership still gates hard proxy invalidation. Explicit
engine setup, inert unmanaged creation, checkin revocation, ContextVar reset,
token/record/adapter/driver identity, and final caller cancellation-count handling
match the revised design. No production private-library fields, per-request
listener mutation, engine disposal, dedicated pool, or new dependency was added.

Meaningful test coverage includes native initialization with a long PostgreSQL
sleep and independently observed backend disappearance; both concurrent cold
creators; native pre-adapter handshake and reused-connection pre-ping cancellation;
healthy reuse; complete stale-lease replay against a new owner; checkout and
isolation failures; repeated caller cancellation and completion-boundary
cancellation; delayed native/session teardown; SQLSTATE 57014; cumulative and
assembly deadlines; advisory-lock release; unaffected unmanaged checkouts; and
absence of pending session/adapter/native cancellation tasks. The original
initialization test and both forced creation-close cases assert the snapshot's
actual CancelledError outcome, preventing hidden cleanup errors from passing under
the caller's selected 503. The isolation-failure case correctly proves healthy
release/reuse and restored isolation instead of requiring unnecessary termination.

Coordinator-observed evidence:

- Final focused lifecycle run `66991`: **25 passed in 8.05 seconds**, exit 0.
- Final integrated compatibility run `81790`: **445 passed in 176.19 seconds**,
  exit 0; only the read-only pytest-cache warning was reported.
- Scoped Ruff passed for session, service, config, and deadline tests; mypy passed
  for the three production sources; diff whitespace check passed.

Exact integrated command, from the repository root:

```text
docker compose -p mkobi-test -f docker/docker-compose.test.yml run --rm --no-deps test-app uv run --no-sync pytest tests/dashboard_packages/test_dashboard_query_api.py tests/dashboard_packages/test_dashboard_query_calculations.py tests/dashboard_packages/test_dashboard_query_options.py tests/dashboard_packages/test_dashboard_query_snapshot.py tests/dashboard_packages/test_dashboard_query_deadline.py tests/test_config.py -q -x --no-cov
```

The accepted integration comprises R1 commit `a8c39376`, R2 commit `40017a69`, and
the reviewed uncommitted R3 source identified above. R3 consistently awaits the
helpers converted to cooperative assembly and inserts deadline checkpoints without
changing R1/R2 formulas or repository count/fetch relations. Earlier failed runtime
attempts are diagnostic evidence for the two corrected lifecycle defects, not
successful acceptance runs.

The coordinator subsequently committed those reviewed R3 files as `893d9097`.

No unresolved backend implementation blocker remains in this review. This GO does
not complete D01's API prose/wire-example update or claim that existing domain
documentation already describes the operation-plus-teardown contract. Remaining
B05 slices, browser verification, B06/B07, and final operational acceptance retain
their separate gates. The tested ceiling applies to the inspected cooperative
paths and configured shared grace; it is not a guarantee for arbitrary
non-cooperative coroutines or remote failure modes outside those paths.
