# B03 independent integrated validation

Date: 2026-10-29. Validator. Reviewed baseline: `9b9b1909ada05c790b308043f5c04245b24cf09c`.

## Purpose

Validate the current B03-C producer against [THEISS-B03-C and VERIFY-THEISS-B03](completed-task-contracts/THEISS-B03-C.yaml), accepted A (`fbeb9eb4`) and B (`96895c44`), and the [acceptance evidence gap](theiss-b03-acceptance-gap-2026-10-29.md). Implementation commits `e73c97a8` and `5e242e11` alone do not establish independent integrated acceptance. This report does not alter earlier records or later accepted B04 repairs/B05 work.

## Execution validation

Disposition: **GO for complete C/B03 producer acceptance, including VERIFY-THEISS-B03**, on 2026-10-29. No unresolved correctness/security blocker or mandatory producer proof remains in the assigned scope. The configured-limit repair is accepted at `cf13d778`; the reviewed recovery-test additions pass focused and complete module checks. This decision follows independent source/test review plus actual parent-controlled runtime evidence, not the earlier implementation-commit acceptance claim. Production and tests were inspected read-only; the parent coordinator owns execution and commit operations. The report is the validator's sole output file.

The review resolved the semantic methods and functions in the task against the current source, rather than applying historical line numbers. Public operations resolve to `IngestionBatchService.create/upload_member/finalize/status/load/cancel/clear`, route adapters, guard authorization, repository CAS methods, `run_ingestion_batch/publish_prepared/store_prepared`, and `IngestionBatchReconciler.recover/cleanup/tick`.

## Approved findings and verified source conclusions

**Resolved SPEC-DEVIATION — configured member-count refusal escaped the public validation contract.** Original pre-repair state was confirmed by source; its HTTP failure was not separately reproduced. `BatchCreateRequest.members` accepts up to 64 while `ManagedBatchSettings.max_members` supports any value 1–64. Previously `IngestionBatchService.create` forwarded a larger otherwise-valid inventory to `IngestionBatchRepository.create_admission`, which raised bare `ValueError("Managed batch member limit exceeded")`. The service rolled back and rethrew. `add_exception_handlers` has no ValueError handler: its generic Exception handler produces `ErrorCode.INTERNAL_ERROR`/500. Thus a configured limit below 64 exposed a client-error classification defect. Default 64 was unaffected; no persisted partial admission was asserted.

Repair ownership: `src/mkobi/services/ingestion_batch_service.py::IngestionBatchService.create` and `tests/dashboard_packages/test_batch_api.py`. The implemented fix validates the configured count at the public service boundary and raises existing `AppException(ErrorCode.VALIDATION_ERROR, ...)`, which maps to 422, while retaining the repository invariant and request model's hard ceiling. Its regression configures the injected service to `max_members=1`, posts two valid CSV declarations through ASGI, asserts all required Problem Details fields and observes zero new batch/member rows in an independent session. A one-member control creates successfully. No new ErrorCode, model redesign, test weakening or migration was introduced.

**Repair review, 2026-10-29:** the inspected fix adds precisely that guard after `managed_target` performs fresh authorization/coordination and before server identity generation or admission. Existing rollback remains intact. The new `test_configured_member_limit_returns_problem_without_durable_admission` checks all required Problem Details fields and independent-session zero rows, then verifies the exact persisted batch/member IDs for the one-member control. Source and test review: PASS. Parent focused run 65686 passed the new regression plus five fresh-authorization parameters: 6 passed, 9 deselected, 12.41 seconds, exit 0. The configured-limit finding is resolved and accepted at `cf13d778`.

The following independently reviewed source conclusions are corroborated by the runtime ledger below. Test counts in different runs overlap and must not be added into a claimed unique-suite total.

| Obligation | Executing path and concrete existing test controls |
|---|---|
| Durable membership, frozen context and broker independence | Service `create` commits server-generated fixed inventory before filesystem work. `upload_member` checks admission and exact member again after acquiring the namespace mutex. `finalize` commits acceptance before `_deliver`. API tests exercise real gzip/plain CSV admission and closed payloads; recovery tests retain accepted input through broker failure. |
| Exact preparation and atomic APPEND | Worker records serial B callbacks through short fenced sessions, then `publish_prepared` locks dashboard and enters publication. `store_prepared` passes explicit graph UUID/dims/metrics to commit-free `StorageManager.save_aggregates(clear_old=False)`. Options, replaced dashboard state JSON, immutable result and all member completion share the single publication commit. Publication tests exercise real two-member global merge, 11 graphs, absent-key retention, and root-session rollback observations. |
| Canonical options and year identity | `rebuild_options` resolves runtime-owned control names, selects a retained graph by canonical field, derives year from canonical date, reads `limit+1` distinct values and refuses overflow. Publication tests check years 2024/2025 without persisted `dims.year`, and option overflow rollback. Accepted B preparation tests separately exercise all four measures and every grain. |
| Zero-eligible and historical progress | `publish_prepared` skips data/options/config mutation for zero eligible rows but commits source/excluded counts and terminal completion. `status` reads persisted member/result values and caps every nonterminal batch at 99. Existing tests assert zero-eligible preservation and immutable old result after later upload/clear. |
| Warning, reprepare and clear races | Date overlap is graph-scoped and uncapped. Warning persists without data changes. Load advances generation and invalidates manifests. Dashboard lock serializes clear/publication; epoch and complete frozen binding are rechecked afterward. Existing tests cover audience/channel-independent overlap, changed revision, Cancel, both clear lock orders and definition/processor/runtime/epoch changes. |
| Current authorization and RFC7807 | Service checks current scalar user role/activity/password flags and dashboard ACLs. Status requires VIEW; mutation requires EDIT. Publication reauthorizes after waiting for dashboard coordination. Route methods return closed response contracts and global `AppException` handlers provide Problem Details. API tests cover permission classes, foreign identities, malformed requests, MIME and compressed bounds, rate refusal and safe payload fields; publication tests revoke a user while awaiting the lock. |
| Lease handoff and stale execution | External heartbeat is joined before batch-row entry; publication uses same-session renewal around bounded operations. Repository renewals cannot revive expired claims and clamp deadlines to absolute lifetime. A final DB-clock check after completion rolls back a completion returning after its live deadline. Existing tests cover long publication, chunk lease loss, late completion, blocked heartbeat, reader drainage after SQL rollback, duplicate workers and competing renewal/revocation. |
| Durable reconciliation | Recovery observes Redis outside SQL locks and uses exact status/generation/token/deadline CAS. Live DB claims win over Redis; missing jobs reuse persisted identity; terminal transport can advance generation; broker uncertainty cannot delete input. `tick` captures a DB upper timestamp and enforces fixed per-tick keyset caps. Existing tests cover protected pending/running jobs, stale observations, concurrent fail-open sweepers and cursor movement. |
| Actual writer exclusion and cleanup | Stable native lock metadata lives outside the removable batch root. Actual thread writers hold the mutex, and a late writer must pass a fresh DB fence before creating files. Cleanup commits its claim first, tries the mutex without blocking, renews between bounded native operations, validates owned shape/paths and retains the mutex through claim finish. Existing tests exercise independent-process exclusion/death release, cancellation, late writers, partial outputs, expired cleanup claims, other-batch sentinels and symlink refusal. |
| Legacy preservation | Existing stale processing/orphan/file sweeps remain before the additive managed tick. MIME helper keeps its comma default; C supplies only its frozen trusted separator. Legacy upload/worker guards and APPEND semantics remain separate. The requested scoped legacy and package-boundary regressions are listed in the runtime ledger. |

## Rejected and merged findings

No input finding identifiers were supplied and no findings were merged or renumbered. The historical assertion of earlier independent complete B03 GO remains **unsettled**, not confirmed by implementation commit provenance. The existing preliminary C record and later handoff counterclaim remain separate evidence, as described in the acceptance-gap report. This report establishes a new independently evidenced current acceptance; it does not retroactively prove the historical claim.

## Rollout analysis

The inspected implementation preserves the accepted A/B boundaries and exposes retained bases, revision/epoch and access-checked batch/decision/reset contracts for B04/B06. Existing B04 repairs and active B05 edits were not modified. A producer acceptance decision here concerns local synthetic behavior only. Real 35-file capacity, API/worker shared-volume visibility, deployment and browser acceptance remain future B07 gates.

## Warnings and scope boundaries

1. Initial C integration, full API, A/B boundaries, Linux and native Windows namespace, scoped legacy/package tests, Ruff, 17-source-file mypy and package CLI checks passed as recorded below. Existing unchanged configuration evidence from parent run 81790 is reused; no new configuration source change requires a repeat.
2. The new admission interruption parameters directly exercise the service before its first mkdir and after real final rename before `record_uploaded_member`, then drive DB-clock expiry and real reconciler cleanup. Focused run 27176 and complete recovery run 4818 passed. This is controlled cancellation seam evidence, not literal process-kill injection.
3. The new lost-response case directly performs real successful enqueue followed by an injected response failure, then real inspection/reconciliation/idempotent ensure and worker publication. Focused run 27176 and complete recovery run 4818 passed. This is controlled response-loss evidence; actual RQ daemon execution and deployment/container visibility remain later gates.
4. The configured-member-limit repair and regression passed independent source review and runtime and were committed as `cf13d778`.

## Required fixes

None outstanding for C/B03 producer acceptance. The configured member-count regression is verified. The two prior proof gaps were closed by the new direct C service/reconciler interruption tests below, in addition to the existing component contracts. No new production defect was inferred from those former test gaps.

The agreed test ownership was only `tests/dashboard_packages/test_batch_recovery.py`, reusing `managed_case` and current publication helpers. The implemented acceptance semantics are:

- One parameterized admission interruption test with `before_write` and `rename_before_record` checkpoints. Create a real one-member admission, then raise `asyncio.CancelledError` at the first `BatchStaging.create_parent` before mkdir, or at `record_uploaded_member` after asserting the final original exists. From a fresh session establish ADMITTING/DECLARED ownership and that finalize cannot accept it. Set the admission deadline to DB clock minus one second, run `recover` on the fresh candidate, assert EXPIRED, then `cleanup` on the fresh terminal candidate. Assert cleanup COMPLETED, namespace absent and an unrelated-batch sentinel preserved. Do not sleep or use a new harness.
- One lost enqueue response test using the existing real Redis `coherent_config` fixture. The real `queue.enqueue` succeeds before its narrow wrapper raises `ConnectionError` once. Finalize through the real delivery adapter and assert QUEUED plus `delivery_uncertain` and retained original. Reconcile with real transport inspection; assert unchanged persisted batch/generation/job identity, exactly one owned queue occurrence and preserved input. Run the worker and assert COMPLETED. Remove only this exact job in `finally`, following the existing transport fixture pattern.

Both tests above are now implemented in `test_batch_recovery.py` and pass independent source review. Admission interruption uses fresh sessions to establish ADMITTING/DECLARED ownership, refusal to finalize, EXPIRED status and cleanup completion while preserving an unrelated sentinel. Lost-response injection calls the real queue enqueue before raising; the test verifies real adapter uncertainty, real inspection/recovery/repeated ensure, one persisted identity and queue occurrence, exact callable/arguments, retained original and `publication.run` completion. Teardown removes only that exact owned job. Production deadlines and Redis transport bounds apply; no sleeps or unbounded test-side waits were introduced.

Parent run 27176 passed all three parameterized cases in 6.56 seconds, exit 0. Parent run 4818 then passed the complete recovery module: 15 passed in 24.77 seconds, exit 0. Updated-file Ruff check eb70d5 passed. This proves controlled interruption seams, not literal process-kill fault injection, and adds no product behavior or architecture. No remaining producer repair or extra broad rerun is required.

## Advisory recommendations

None beyond the existing contract. No redesign, new architecture or additional product specification is proposed.

## Runtime and residual ledger

| Check | Evidence/status |
|---|---|
| Linux C integration: `test_batch_api.py`, `test_batch_publication.py`, `test_batch_recovery.py` | Parent run 3132: **50 passed in 186.35s, exit 0**, isolated Linux Docker. This precedes the configured-limit repair/new regression. |
| Configured member-count API regression and fresh authorization | Parent run 65686: **6 passed, 9 deselected, 12.41s, exit 0**; independent source/test review PASS. |
| Full API, Linux A/B compatibility, namespace, scoped legacy and three package modules | Parent run 50292: **302 passed in 184.03s, exit 0**. Includes all 15 API tests; repository/staging/transport/preparation/lazy-loader; all five Linux namespace tests; scoped legacy excluding unchanged configuration tests; and package concurrency/data-boundaries/provisioning API. Uses dedicated Redis. |
| Native Windows namespace | **4 passed, 1 symlink skip in 3.79s** using the focused `--noconftest` invocation. Native independent-process exclusion/death-release and actual-thread cancellation ran; the skip is not Windows symlink proof. |
| Linux namespace including symlink | **All 5 passed** within run 50292, covering actual symlink refusal and target preservation. |
| Unchanged configuration regression evidence | Parent run 81790 reused by coordinator; configuration source was unchanged by the narrow repair. No new counts are inferred in this report. |
| Scoped Ruff and mypy | Parent checks 8196ed/48aba6: full C-scoped Ruff PASS and mypy PASS for 17 source files. |
| Package validation CLI | Parent check 8bab1c PASS, exit 0: Theiss 1.0.0, 11 charts, 8 controls, 4 measures. |
| New integrated crash-window cases | Parent run 27176: **3 passed in 6.56s, exit 0**; independent source review PASS. Controlled service cancellation/response-loss injection, not literal process kill. |
| Complete recovery module and updated-file Ruff | Parent run 4818: **15 passed in 24.77s, exit 0**; updated-file Ruff eb70d5 PASS. |
| Real supplied exports/deployment/UI | Not exercised; outside this producer acceptance. |

The reviewed control set comprises the C task matrix, three C integration test modules, the namespace module, accepted A/B test modules and targeted legacy/package controls. Existence and assertion scope were checked; runtime success is deliberately recorded separately. No validation-level `VAL-` identifier is minted for an unverified suspicion. Audit-output template/namespace adjudication is not the assigned work item; no audit finding namespace or shared template was changed.

## Verified bounded runtime groups

These are the bounded groups used for the evidence above, with generated isolated PostgreSQL run IDs and dedicated Redis for the broader/new-proof runs. The parent controlled execution through the existing Linux test-app environment using `uv run --no-sync pytest --no-cov -q -x`. No further broad run is requested.

1. `tests/dashboard_packages/test_batch_api.py tests/dashboard_packages/test_batch_publication.py tests/dashboard_packages/test_batch_recovery.py` — initial 50-test group completed as 3132; the changed API and complete updated recovery module were separately rerun as recorded above.
2. `tests/dashboard_packages/test_batch_repository.py tests/dashboard_packages/test_batch_staging.py tests/dashboard_packages/test_batch_transport.py tests/dashboard_packages/test_batch_preparation.py tests/dashboard_packages/test_batch_lazy_loader.py`.
3. `tests/dashboard_packages/test_batch_namespace_cleanup.py` on Linux, including actual symlink coverage.
4. `tests/test_upload_api.py tests/test_mime_admission_contract.py tests/test_upload_error_classification.py tests/test_data_worker.py tests/test_file_cleanup.py tests/test_storage_set_based_write.py tests/test_filter_values_consistency.py tests/test_task_queue.py tests/test_advisory_lock.py` — unchanged `tests/test_config.py` evidence reused from 81790.
5. `tests/dashboard_packages/test_package_concurrency.py tests/dashboard_packages/test_package_data_boundaries.py tests/dashboard_packages/test_package_provisioning_api.py`.

Native Windows focused command: `uv run pytest --noconftest tests/dashboard_packages/test_batch_namespace_cleanup.py --no-cov -q`. This module uses no project fixtures, database or MIME path; bypassing unrelated conftest imports retains the real OS/subprocess behavior. Supply the existing synthetic test settings if configuration startup requires them. Do not install or stub libmagic. The Windows symlink test deliberately skips for missing privileges, so Linux must independently exercise it. Normal invocation is also suitable if its unrelated imports start successfully.

Static commands are the C task's exact scoped Ruff and mypy source lists plus `uv run python -m mkobi.dashboard_packages validate theiss`. The parent supplied passing Ruff/mypy/CLI results above. No runtime/static command was executed directly by this validator.

## Redis safety check for the broader run

Read-only inspection found no `flushdb`, `flushall` or queue-wide `empty` call in the proposed test groups. `test_batch_transport.py::delivery_case` creates a random UUID identity and removes only that exact job with `queue.remove(job_id)` and `Job.fetch(job_id).delete()`. `test_task_queue.py::coherent_config` preserves the supplied `REDIS__DB` and only clears process-local settings/queue caches. The other recommended modules do not override the Redis database; worker lease cases use `FakeAsyncRedis`, and ordinary fixtures mock the application's Redis clients.

One legacy cleanup requires isolation: `test_task_queue.py::TestQueueReceivesJob.test_enqueue_job_delivers_to_queue` records the starting default queue length and tears down with `RPOP` while the queue is longer than that length. A concurrent unrelated producer could have its appended job removed. Therefore the full legacy group must use an explicit exclusive per-run Redis database or a dedicated test Redis instance with no other publisher/worker. A generated PostgreSQL `MKOBI_TEST_RUN_ID` does not isolate Redis. Do not flush or claim a nonempty shared Redis database; preserve all existing keys. The parent controls selecting/verifying an unused logical database and ensuring no concurrent task shares it. This run-safety constraint requires no production/test edit in this validation scope.

The completed broader/new-proof runs used the owned dedicated Redis container `mkobi-c-proof-redis-20261029-6e1b` (`ae561f...`), without host ports, on the exclusive test network. The parent settings probe confirmed that container as HOST, PORT 6379 and DB 0. The parent owns its lifecycle and may retire it after recording the results. No shared Redis flush or global deletion is required.

Crash-test review confirmed narrow scope: only `test_batch_recovery.py` was extended, with real lost-response transport, exact-job teardown and the dedicated broker above. Admission interruption changes no production code, patches DB deadlines instead of sleeping and reloads candidates between expiry and cleanup. Both former proof gaps are closed. B04/B06 may rely on the accepted producer contracts; real-export, deployment and browser acceptance remain B07 work.
