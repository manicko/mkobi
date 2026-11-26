# Theiss B07 sizing gate

**Current disposition at `798d7dc9` (2026-11-26):** [Review 69](69-dashboard-weekly-budget-validation.md) accepts 156/DV2-3C. 168 fixes the ordinary weekly capture but still ignores wider numeric/missing total labels; its existing criterion is reopened. MVP is 12/16 (75%). Codex completed production/development replay and artifact inspections; remaining visual/export/final gates wait on this single DeepSeek correction. No source-data reimport.

Use the [Theiss roadmap](theiss-roadmap.md) for current B07 status and blockers. The 2026-11-08 inventory recorded 35 gzip files totaling 352,112,434 compressed bytes. A byte-only check expanded one member to 116,349,395 bytes, above the then-current 100 MiB development limit. The worker-equivalent run below supplies the evidence for approved limits. [Original sizing record](23-theiss-dashboard-implementation-execution.md).

## Sizing and installed verification design

- Allocate and clean up a private scratch child. Keep report output and scratch in disjoint paths outside the input tree. [Probe](../../../tests/dashboard_packages/theiss_measure_sources.py).
- Measure actual cumulative Parquet writes and aggregate rows from both member parts and the final global merge. Call the worker's existing `prepare_batch` directly in a disposable staging root without publication. Use the legacy probe for byte diagnostics. [Worker preparation](../../../src/mkobi/data/processing/package_batch.py).
- The installed gate needs passing reports from the exact candidate, including a lock-verified offline wheelhouse and the API and worker role comparison. A repaired wheel build and synthetic role tests are evidence of code delivery. [Installed verifier](../../../tests/dashboard_packages/theiss_installed_release_check.py), [wheel repair evidence](../../tasks/done/030-fix-wheel-package-discovery_DONE.yaml).

## Dispatch and ownership

| Task | Owner | Ready when | Output |
| --- | --- | --- | --- |
| [042](../../tasks/done/042-isolate-sizing-workspace_DONE.yaml) | Implementor | Delivered | Private scratch ownership, regression tests and finite stop checks |
| [043](../../tasks/done/043-measure-worker-batch-preparation_DONE.yaml) | Implementor | Delivered | Callable worker-equivalent preparation report, tested with synthetic overlapping members |
| [044](../../tasks/done/044-add-bounded-sizing-command_DONE.yaml) | Implementor | Delivered | Manifest-based CLI and Linux isolation recipe with synthetic proof. Real-run follow-ups are 061–064. |
| [097](../../tasks/done/097-approve-b07-verification-candidate_DONE.yaml) | Codex | DV2-5 accepted on the same candidate, including the browser evidence and [109 rollback replay](../../tasks/done/109-scope-rollback-variant-build_DONE.yaml) | Approved B07 run authorization (`G-B07`) |
| [120](../../tasks/done/120-align-offline-wheel-verifier-with-installer_DONE.yaml) | DeepSeek implements, Codex validates | 086 and 095 delivered | Compatible wheel selection and runnable offline bootstrap |
| [045](../../tasks/done/045-verify-candidate-offline-wheel_DONE.yaml) | Implementor executes the approved verification | 097 approved and 120 accepted | Passing structured isolated-wheel report or bounded failure evidence |
| [121](../../tasks/done/121-run-role-probe-with-its-own-imports_DONE.yaml) | DeepSeek implements, Codex validates | 120 and 076 accepted | Runnable role script and non-masking handshake test |
| [122](../../tasks/done/122-recognize-docker-container-absence_DONE.yaml) | DeepSeek implements, Codex validates | Accepted | Case-insensitive Docker cleanup verdict with ownership and failure controls |
| [046](../../tasks/done/046-verify-b07-api-worker-parity_DONE.yaml) | Implementor executes the approved verification | Accepted (`G-INSTALLED`) | Passing pinned role comparison, paired cross-role staging evidence and verified container settlement |
| [047](../../tasks/done/047-measure-theiss-sizing-inventory_DONE.yaml) | Implementor executes the approved verification | Accepted on the exact 129 candidate. All 35 members and 11 graph merges completed. | Full sanitized sizing report, or typed stop evidence, and an unsigned decision record |
| [098](../../tasks/done/098-approve-measured-import-bounds_DONE.yaml) | Codex | Accepted. See the [approved B07 bounds](29-theiss-b07-approved-bounds.json). | Approved bounds manifest with exact settings, measured headroom and an owned override path (`G-SIZING`) |
| [028](../../tasks/done/028-apply-approved-import-bounds_DONE.yaml) | Implementor | Accepted. | B07 overlay matches the manifest and runtime worker limits |
| [136](../../tasks/done/136-serve-production-edge-on-ipv4_DONE.yaml) | Implementor | Done (`af7cd978`). | Shipped edge passes published IPv4 ingress and keeps IPv6 |
| [137](../../tasks/done/137-bound-auth-identity-queries_DONE.yaml) | Implementor | Done (`52715786`), independent of 136. | Login and status reads avoid aggregate relationship loading |
| [138](../../tasks/done/138-coalesce-managed-publication-writes_DONE.yaml) | Implementor | Done (`68e9d5ce`). | Bounded publication with fewer writes and matching persisted aggregates |
| [139](../../tasks/done/139-settle-managed-job-deadlines_DONE.yaml) | Implementor | Done (`3430b58c`). | Controlled timeout rolls back and exposes terminal failure |

Tasks 042–044 use synthetic data. Task 097 records the approved candidate and run inputs. Codex accepted the paired 045 and 046 reports and closed `G-INSTALLED`. Rerunning 047 requires the [numeric blank policy](55-managed-import-blank-cells.md) and new candidate evidence in 129. Task 098 turns a complete 047 report into the approved values consumed by 028. Codex owns setting decisions and changes to run ceilings.

086 delivers the derived tools image and offline bootstrap. The 095 cleanup ownership repair is complete. 087 provides private inventory preparation and 089 corrects test startup. Real inventory execution and bounds still require candidate approval and measurement. [095 evidence](../../tasks/done/095-protect-offline-bootstrap-container-ownership_DONE.yaml).

The 097 read-only inventory preflight reconciled all 35 compressed members. Codex accepted DV2-5 on `d28dc1a3` and approved that candidate for isolated B07 verification. [Authorization](49-b07-approval-readiness.md#approved-b07-verification-run)

## Acceptance evidence

Use an operator-owned directory under `.ai/tmp/theiss-b07/<candidate-id>/` for local evidence. Keep source paths and inventory entries in the private run manifest. The sanitized result records a digest of the ordered, verified input contents and identifies the candidate, wheel and worker image. Keep raw inputs, rows, entity names, host paths and credentials out of shared evidence.

- **Complete inventory.** All 35 expected inputs match the authorized ordered manifest. Record compressed and expanded maxima and totals, source and eligible rows, final output rows, exact cumulative intermediate rows and Parquet bytes, observed scratch and RSS high-water marks, CPU and wall time. Count both staged originals and intermediates at peak. Record process RSS and cgroup peak separately when available.
- **Bounded execution.** Use one isolated Linux process/container with read-only inputs, no network and dedicated quota-bounded scratch. Set hard memory and wall ceilings outside Python. Record any timeout, OOM, disk refusal, incomplete inventory or cleanup failure as a failed run. Probe ceilings are explicit temporary measurement inputs. Use the packaged definition and the pinned worker runtime. Record any cap hit and stop for a Codex decision.
- **Approval.** Codex records `schema_version`, `artifact_id`, `wheel_sha256`, `worker_image_digest`, `inventory_sha256`, `report_sha256`, `compose_project`, `override_path`, `managed_batch_overrides`, `infrastructure_overrides`, per-limit measured basis and headroom, `approved_by` and `approved_at`. The planned override path is `docker/docker-compose.b07.override.yml`. Task 028 owns creating it after approval. A verified no-change result is allowed if the evidence supports current settings.
- **Limit mapping.** Size `max_members`, per-member and total compressed and expanded limits, cumulative intermediate bytes and aggregate rows against the measured counters. Use observed runtime and headroom for the preparation part of job timeout. Check production configuration coherence for chunk, lease, heartbeat and DB timeouts. Match API and worker settings and check shared staging capacity, worker memory, effective API upload size and edge request size. Preparation evidence covers preparation. Browser transfer deadlines, queue behavior, DB publication, total job time and end-to-end import remain `G-REAL-DATA` checks.

## Codex review of the 047 cap hit

Codex verified both digests of the stopped report, the 35 staged inputs and cleanup. The worker refused the next write that would exceed the 1 GiB cumulative intermediate-write ceiling. The adapter drops unfinished batch counters, including progress through successfully processed members. Its empty member list identifies neither the failing member nor whether the refused write was for a member part or the global merge. Scratch high-water includes staged originals and cannot recover the exact counter.

| Isolated diagnostic | Member part writes | Global merge writes | Total intermediate writes | Elapsed |
| --- | ---: | ---: | ---: | ---: |
| First member | 12,551,379 B | 12,566,245 B | 25,117,624 B | 11.3 s |
| Two largest compressed members | 47,713,808 B | 48,485,767 B | 96,199,575 B | 26.1 s |

Both diagnostics passed with the same pinned candidate and clean teardown. The largest sampled member wrote 25,018,092 B of parts. Charging that amount for every member and allowing the same amount for merge gives a planning scenario of 1,751,266,440 B. This supports a **bounded diagnostic rerun** with 2 GiB cumulative intermediate writes, 3 GiB tmpfs scratch and 5 GiB cgroup memory. At the new byte cap the staged compressed inputs and intermediate writes sum to about 2.33 GiB. Keep 4 CPUs, swap disabled, the 1,800-second preparation deadline, the 1,860-second hard kill and the other ceilings. A read-only decompression check across all 35 inputs measured 4,212,736,734 B total and 136,517,912 B maximum for one member, within the existing expanded limits.

Codex used the exact installed and parity evidence from 129 to authorize the rerun in a fresh workspace. The verified result is recorded below.

[Revised authorization](../../tmp/codex-129-19038507-135/sizing/codex-retry-authorization/authorization.json)

## Codex acceptance of 047 and 098

The isolated run completed 35 members and merged 11 graphs in 476.72 seconds. Codex independently checked the canonical and file digests, candidate identity, ordered inventory, and cleanup. Intermediate charges reconciled to 1,441,799,151 bytes and 14,279,226 rows across member parts and global merge. The report supports a preparation capacity decision.

The B07 overlay allows 35 members, 16 MiB compressed per member and 384 MiB compressed total, 256 MiB expanded per member and 5 GiB expanded total, 2 GiB of intermediate writes, and 20 million cumulative written rows. The expanded total measured 4,212,736,734 bytes, leaving 1,155,972,386 bytes under the 5 GiB ceiling. Keep the 1,800-second job timeout for the isolated live run. The measured preparation time leaves about 1,323 seconds in that budget for publication and other in-job work. Publication time remains unmeasured.

Use a 4 CPU and 5 GiB worker with swap disabled. Keep the base API upload and edge ceilings at 100 MiB and 512 MiB respectively. The managed route accepts one multipart member per request with its own 16 MiB ceiling. Set the API multipart spool directory to the shared writable staging path. Codex verified a 16 MiB spool as the non-root image user with a read-only root, and verified equality of effective managed settings for both roles. Before the live run, require 4 GiB free on the shared staging filesystem. That operational floor covers one batch's capped originals and intermediate output and one upload spool, with additional space for filesystem overhead. Verify database and WAL space separately for publication.

Run G-REAL-DATA after 028 passes. Stage a pinned, isolated API, worker, edge, broker and database with the edge bound to a dedicated loopback port. Verify the applied limits, free space and ownership before uploading. Use the public managed batch API through the edge to transfer the same authorized 35 inputs, finalize once and measure transfer, queue, preparation and publication through terminal state. If the browser pauses automatic observation during publication, use its read-only Refresh status action. Verify persisted diagnostics, a published revision, representative coverage results and clean teardown. Record sanitized evidence. This gate covers the remaining publication and end-to-end limits before D01/V01.

[Approved settings and measured headroom](29-theiss-b07-approved-bounds.json)

## Codex acceptance of 028 and live edge preflight

028 matches the approved manifest in the production Compose projection. The running worker confirmed 4 CPUs and equal 5 GiB memory and memory-plus-swap limits. The shared staging volume exceeded the 4 GiB free-space floor, and 58 focused preparation and configuration tests passed.

The reported period caveat does not apply to the expanded-byte charge. Both 047 and the live worker call prepare_batch. For each member, checked_scan counts the complete decompressed stream before the aggregate pipeline runs. Dashboard date selection occurs at query time. The verified 4,212,736,734-byte measurement therefore supports the approved 5 GiB ceiling for the same inventory.

The shipped Nginx template listens only on `[::]:80`. Container IPv6 loopback returned HTTP 200 and Docker reported healthy, while container IPv4 refused the connection and the published host IPv4 port returned an empty reply. Adding an IPv4 listener to a temporary copy in the isolated run restored HTTP 200 through the published port. Task [136](../../tasks/todo/136-serve-production-edge-on-ipv4.yaml) repairs the shipped template and makes readiness check the IPv4 listener. The temporary copy can gather browser, transfer and publication evidence while the shipped edge remains blocked.


The representative browser upload committed revision 1 with 132,104 aggregate rows. Status returned HTTP 502 after publication and fresh logins for the owner timed out. A direct identity lookup with the candidate's database role found the user and verified the password promptly. A guarded reproduction of the actual ORM lookup intercepted an aggregate relationship SELECT before execution. The same lookup with relationships suppressed returned the same identity in one query. Task [137](../../tasks/todo/137-bound-auth-identity-queries.yaml) fixes the repository boundary while preserving normal authentication and access checks. Its files and evidence are independent of 136. [Query proof](../../tmp/codex-b07-live-19038507/identity-loader-proof.json)

A diagnostic run used a fresh test actor and a higher API memory limit after the original actor's timeouts. This was a troubleshooting envelope. On that run all 35 approved files transferred in 51.38 seconds through the browser and exactly one finalize request queued the batch. These diagnostic results leave the shipped edge and authenticated terminal checks open. Re-pin the repaired candidate before final acceptance. Reuse the completed preparation measurement only after verifying that the worker preparation path, package resources, inventory and effective bounds are unchanged.


## Full-size live diagnostic

The browser transferred all 35 approved files in 51.38 seconds and finalized once. Public status reported all 35 prepared at 418.44 seconds. The worker reached the 1,800-second RQ deadline in the set-based PostgreSQL aggregate writer. The publication transaction rolled back and the full batch had no published revision. Its generation still read preparing at teardown. The representative import alone held revision 1. Worker peak memory was 2,112,839,680 bytes with zero swap.

Use [138](../../tasks/todo/138-coalesce-managed-publication-writes.yaml) to reduce per-write overhead within the existing atomic publication path. Use [139](../../tasks/todo/139-settle-managed-job-deadlines.yaml) to give the worker time to persist a controlled failure before the RQ hard deadline. Keep the existing B07 job allowance until another measured run supports a decision. Tasks 138 and 139 own separate publication and deadline sections in the worker.

This was an isolated diagnostic with a temporary IPv4 template and a 2 GiB API envelope. The full batch failed, and the project, volumes, network and temporary credentials were removed. Retest under the approved profile after validation of the four fixes, including a full public status and chart check.

[Sanitized evidence](../../tmp/codex-b07-live-19038507/live-evidence.json) with SHA-256 `d83f3134743cd65c2632260f0fe63c6000a74cb6cc165d963e36c0fe6cdb8d24`.

## Addendum — 2026-11-16: deadline handling after Task 139

**Scope: this addendum corrects only the *deadline description* above. It does not rewrite, delete or supersede any other original text, measurement or acceptance evidence; the sizing measurement cited above (envelope, intermediate bytes, memory, scratch) stands as recorded.** Authority: Task 139 (`3430b58c`, `.ai/tasks/done/139-settle-managed-job-deadlines_DONE.yaml`), audit `.ai/tmp/audit-139.md`, validation `.ai/tmp/validate-123-128.md` §21 (M-21-1).

### Three deadlines, precisely

Task 139 split the single shared number — previously `config.managed_batch.job_timeout_seconds` fed *both* the worker's internal deadline and the RQ broker ceiling — into three distinct values:

| Deadline | Value under B07 | Source of truth |
| --- | ---: | --- |
| Managed execution deadline (worker-internal) | **1800 s** | `config.managed_batch.job_timeout_seconds` (unchanged) |
| RQ `job_timeout` at the managed delivery seam | **1860 s** | `managed_delivery_timeout(1800)` = managed + 60 |
| Effective non-cooperative ceiling (RQ monitor margin) | **1920 s** | RQ `get_heartbeat_ttl` = `job.timeout + 60` |

**Why the 60 s grace exists.** Before 139 the two deadlines were the *same* number, derived from the one field. RQ therefore force-killed the work-horse process (SIGKILL, no Python exception) at the exact instant the worker's own `asyncio.timeout` would have self-cancelled — so the worker's `except BaseException` block never ran and the still-owned generation was never committed as a terminal failure. PostgreSQL rolled the open publication transaction back on disconnect, but the batch row stayed `preparing` with `error = null` and `result = null` (the live evidence: `deadline_phase: "store_prepared"`, `open_publication_transaction_after_timeout: false`, batch `preparing`). The finite 60 s grace makes RQ fire **strictly after** the worker's controlled deadline, so the worker has a bounded window to roll back publication and commit a terminal `failed` (with a non-null error) for the generation it still owns, before the broker force-kills a non-cooperative execution.

### The approved bounds manifest is unchanged

`.ai/plans/codex/29-theiss-b07-approved-bounds.json` `managed_batch.job_timeout_seconds: 1800` remains **correct and must not be changed**. That field is the *managed execution deadline* — the worker-internal bound — and it is still 1800. The 60 s grace is a **delivery-layer** value (`MANAGED_DELIVERY_GRACE_SECONDS` in `core/task_queue.py` applied at the managed-delivery seam); it is **not** a new import bound, not a new manifest field, and not a change to any measured headroom. No re-approval of `G-SIZING` is implied.

### The 047 sizing envelope's 1860 s hard kill is superseded for deadline handling only

The earlier statement that the bounded diagnostic keeps "the 1,860-second hard kill" described the **pre-grace candidate**: at that time the RQ ceiling equalled the managed deadline, so the broker-visible hard kill was 1800 + RQ's own 60 s monitor margin = 1860. After 139 the delivery seam sets the RQ ceiling to managed + 60 = 1860, and RQ's own monitor margin pushes the effective non-cooperative bound to 1920. **The 1860 s figure is therefore superseded as a *deadline-handling* description.** The **sizing measurement itself is unaffected**: the 047 envelope (2 GiB cumulative intermediate writes, 3 GiB tmpfs scratch, 5 GiB cgroup memory, 4 CPUs, swap disabled), the measured intermediate bytes and rows, the measured RSS high-water mark and every expanded/compressed byte limit stand exactly as recorded. Only the sentence naming the hard-kill duration is corrected here.

### Reconciliation fallback and the controlled-deadline budget

- **A non-cooperative execution remains covered by the hard-kill reconciliation fallback.** The grace is finite and additive to a finite per-job timeout; it does not set `job_timeout = -1` and does not change the queue default (`enqueue_job` for legacy worker jobs still passes no `job_timeout`). RQ still executes `death_penalty_class(timeout, JobTimeoutException)` and its monitor still force-kills the horse at `job.timeout + 60`. A managed execution that ignores cooperative cancellation is therefore bounded at 1920 s and recovered exactly as before by `IngestionBatchReconciler` (`revoke_and_redeliver` after the lease lapses). The lease (`execution_lease_seconds`, default 120 s) is **not** extended by the grace, so the fallback sweep still applies.
- **A controlled deadline now has a 60 s budget to commit `failed`.** On the worker's own deadline, `asyncio.timeout` cancels publication; `publish_prepared` / `store_prepared` roll the open transaction back before the failure path opens a fresh session; the ownership guard (`generation` + `execution_token`) and the `_terminal` CAS restrict the write to the still-owned generation; the worker then commits a terminal `failed` with a non-null error. If that bounded rollback + `stop_heartbeat` + failure-commit cannot finish inside 60 s (e.g. a hung database), RQ kills the process and the batch stays `preparing` — the reconciliation fallback then applies, precisely as before. This is the intended trade: a bounded attempt at a terminal failure instead of none. The 60 s must exceed the worst case of the failure path, so it is coupled to `db_statement_timeout_seconds` and must be raised if that setting is configured far above its default.

### Code and verification anchors

- `src/mkobi/core/task_queue.py` — `MANAGED_DELIVERY_GRACE_SECONDS = 60` and `managed_delivery_timeout(managed_deadline_seconds)`; the grace is applied at the single seam `_ensure_batch_delivery` (the one path initial delivery and redelivery both pass through), so the service, the reconciler and the worker cannot drift apart.
- `src/mkobi/workers/ingestion_batch_worker.py` — `run_ingestion_batch` keeps `config.managed_batch.job_timeout_seconds` as the internal deadline; the grace is **not** added there (adding it to both would recreate the coincidence).
- `tests/test_task_queue.py` — `test_grace_is_finite_and_added_once`, `test_delivery_seam_sets_the_graced_timeout` (asserts the fetched RQ `timeout == 1800 + MANAGED_DELIVERY_GRACE_SECONDS`), and `test_hard_broker_ceiling_still_bounds_a_managed_execution` (pins `worker.get_heartbeat_ttl(job) == graced + 60`, i.e. the 1920 s ceiling, and that the timeout is never `-1`).
- `tests/dashboard_packages/test_batch_publication.py` re-derives the graced deadline in the controlled-deadline test, proving the terminal `failed` and untouched prior revision within the grace.

Original acceptance evidence above is unchanged; this addendum is a dated correction of the deadline description only.

— Planner
