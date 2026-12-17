# Theiss development import failure — 2026-12-03

## Verified incident

Dashboard `4e4c78e3-c50a-45f4-abaf-280e37207541`, batch `5f931aab-2851-4212-a35e-8c24b59cba5d`, generation 1. All 35 members reached uploaded status. Execution started at approximately 07:25:28 UTC and failed at 07:25:33 UTC, before any member completed preparation. Database result is null, error code is **FILE_TOO_LARGE**, cleanup is completed, and the dashboard has **zero aggregate rows**.

Member ordinal 0 is `data_table_20261023-114606_20.csv.gz`; the suffix is not its position in the batch. The other 34 members remain uploaded, not individually proven invalid. The worker reports a size-probe running total of **105,906,176 bytes** crossing a **104,857,600-byte (100 MiB)** expanded-input limit. That running total is a lower bound, not the full decompressed size.

Independent read-only verification of the original local file reached gzip EOF with a valid checksum:

| Quantity | Value |
| --- | ---: |
| Compressed bytes | 8,931,477 |
| Full expanded bytes | 127,968,087 |
| SHA-256 of compressed file | `99f28dbf07d1b6f33a58421b9a8560f3cdc5d2aed9bed7fedd532c6473ad67b7` |

This is an enforced deployment limit, not evidence of malformed CSV, invalid numeric cells, a slow chart render, database-write failure, timeout or OOM. No original source values were inspected or persisted in this report. Raw logs stay ignored in `.ai/tmp/theiss-dec03-worker.log` and `.ai/tmp/theiss-dec03-api.log`.

## Cause and affected boundaries

The live API and worker were created from **base + development override only**, without `docker-compose.b07.override.yml`. The worker resolves the deliberately small `ManagedBatchSettings` defaults. `prepare_batch` correctly constructs `LoaderConfig.max_file_size = min(max_member_expanded_bytes, remaining_total_expanded_bytes)`; both inputs initially equal 100 MiB. `CSVLoader.checked_scan` measures the gzip stream and correctly refuses it. The inspected live preparation module matches the checkout after newline normalization: SHA-256 `516cf252cb91e154739dcb4f5c16a4dc2a9fc6c0ea62f32479db41bbaf59899a` at source `27d8aae2`.

The second defect is diagnostic loss: the worker preserves `FILE_TOO_LARGE` but replaces every exception detail with `Managed batch could not be processed`. The API stores and returns that generic text. The frontend already renders both batch and member failure detail, so changing its messages alone would not recover the missing reason.

Independent existing lazy-loader checks: **12 passed** on 2026-12-03, including exact byte ceilings, multi-member gzip validation and deferred error handling. This confirms the intentional checked-reader contract; no application code or live container was changed. The new task YAMLs, scopes, dependencies and local planning links were validated.

| Runtime bound | Observed development | Existing approved B07 overlay |
| --- | ---: | ---: |
| Members | 64 | 35 |
| Per-member compressed | 100 MiB | 16 MiB |
| Total compressed | 512 MiB | 384 MiB |
| Per-member expanded | 100 MiB | 256 MiB |
| Total expanded | 100 MiB | 5 GiB |
| Intermediate bytes | 128 MiB | 2 GiB |
| Cumulative aggregate rows | 250,000 | 20,000,000 |
| Managed deadline | 900 s | 2,400 s |
| Worker memory / memory-plus-swap | 512 MiB / 1 GiB | 5 GiB / 5 GiB |
| Worker CPU | 0.5 | 4 |
| DB memory / memory-plus-swap | 1 GiB / 2 GiB | 2 GiB / 2 GiB |
| DB CPU | 1 | 2 |

Raising only one 100 MiB setting would encounter additional configured limits. Reuse the existing measured envelope as a whole; do not copy its numbers into global defaults, remove checks or invent new sizing values. This review does not reopen or extend the parallel agent's performance research.

## Development decisions and ready tasks

| Task | Owner | Status | Scope |
| --- | --- | --- | --- |
| [204](../../tasks/done/204-configure-managed-import-capacity-through-env_DONE.yaml) | DeepSeek V4.1 Flash; Codex acceptance | Accepted at `be7bb111` | Env/resource implementation and corrected PowerShell/deployment guide pass. |
| [205](../../tasks/done/205-preserve-safe-managed-expanded-limit-failures_DONE.yaml) | Codex | Accepted at `af1691ae` | Typed boundary, worker persistence, existing UI projection and live controlled refusal pass. |
| [206](../../tasks/done/206-validate-managed-expanded-limit-against-loader-ceiling_DONE.yaml) | DeepSeek V4.1 Flash; Codex acceptance | Accepted at `be7bb111` | Shared existing 1 GiB member ceiling, boundary and actual Settings/env refusal pass; 5 GiB total remains valid. |
| B07 incident acceptance | Codex | Accepted, 2026-12-03 | Effective env/resources, safe refusal, 35-member recovery, eleven charts and final bounded revisions pass. |

Tasks are independent: deployment configuration/documentation and bounded failure translation have separate production ownership. A small domain exception is justified only to distinguish reviewed client-safe text from arbitrary loader/driver exception text. Keep the existing BatchFailure JSON shape and error code. No source/provider/column names belong in these policies.

## Environment-based configuration decision

The user confirmed that capacity should be configurable through environment variables in both development and production. **This supersedes the initial `up-b07`/`config-b07` proposal.** Task 204 retains its ID with the revised scope. No new launcher or profile selector is needed. Partial old-draft launcher/test/guide edits appeared in the shared workspace during this revision; the revised task explicitly requires their implementor to reconcile their own work with the new scope. The reviewer left those implementation files untouched.

The application already supports nested `MANAGED_BATCH__...` environment variables through the existing validated settings. The missing boundary is Compose's explicit service environment mapping. Pass the same capacity keys to app and rq-worker in base Compose; the dev override must not mask them. The developer's repository `.env` and the production deployment's explicit env file supply the same variable names.

Keep conservative behavior when variables are unset. Provide this copyable full-import example in the guides, derived from the existing approved overlay, together with units and resource requirements:

```dotenv
MANAGED_BATCH__MAX_MEMBERS=35
MANAGED_BATCH__MAX_MEMBER_COMPRESSED_BYTES=16777216
MANAGED_BATCH__MAX_TOTAL_COMPRESSED_BYTES=402653184
MANAGED_BATCH__MAX_MEMBER_EXPANDED_BYTES=268435456
MANAGED_BATCH__MAX_TOTAL_EXPANDED_BYTES=5368709120
MANAGED_BATCH__MAX_INTERMEDIATE_BYTES=2147483648
MANAGED_BATCH__MAX_AGGREGATE_ROWS=20000000
MANAGED_BATCH__CHUNK_ROWS=2000
MANAGED_BATCH__JOB_TIMEOUT_SECONDS=2400
WORKER_MEMORY_BYTES=5368709120
WORKER_MEMORY_SWAP_BYTES=5368709120
WORKER_CPUS=4.0
DB_MEMORY_BYTES=2147483648
DB_MEMORY_SWAP_BYTES=2147483648
DB_CPUS=2.0
```

The six resource variables are Compose-only deployment settings, separate from application byte/row admission. Memory-swap is **combined memory plus swap**; equality disables swap. Tie duplicate Compose memory/CPU declarations to the same env key. Do not infer available RAM from expanded file size, auto-increase resources or add a settings service. Arbitrary coherent custom values must work, not just a pair of presets.

Preserve `docker-compose.b07.override.yml` and the sizing manifest as fixed historical acceptance artifacts. The normal configurable deployment uses base or base+dev with env values, omitting that overlay. Adding the frozen overlay last deliberately pins its historical values and supersedes configurable base entries; document this precedence rather than silently ignoring env edits.

Existing `.\Makefile.ps1 config` and `up` remain the dev entry points. Production continues to select its env file explicitly. Applying env/resource changes requires service recreation through `compose up`; `restart` is insufficient and env-only edits do not require image rebuilding. Never copy all of `.env` into every service's environment or expose its credentials through committed resolved configuration.

The boundary and update behavior were checked against current [Compose environment loading](https://github.com/docker/compose/blob/main/cmd/compose/compose.go), [multiple-file precedence](https://github.com/docker/compose/blob/main/docs/reference/compose.md) and [restart behavior](https://github.com/docker/compose/blob/main/docs/reference/compose_restart.md), retrieved through Context7 on 2026-12-03. In the current code, `Settings` already configures `.env` and nested env parsing; this task wires container delivery without changing the application configuration model.

205 wraps only the loader's expanded-input refusal, at its managed preparation call site, using the effective LoaderConfig limit. The worker may expose the safe typed exception's constructed detail; raw exception details remain private. The message must acknowledge that the effective bound may be either the member allowance or the remaining batch-total allowance. It must not report the stream's first over-limit chunk as the file's exact size.

## Acceptance and operational constraints

- B07 was reopened for this development setup/diagnostic gap and is now accepted after recovery and final revisions. Theiss functional progress is **16/16 (100%)**; historical evidence remains below.
- Do not restart, reconfigure, clear, retry, delete or reimport the user's live dashboard while implementing either task. Use owned disposable verification resources and synthetic credentials. No source data, volume or image was changed during this investigation.
- After delivery, Codex verifies one recovery flow with the correct profile and unchanged budgets. The failed batch is terminal and cleaned up; recovery needs a **new batch and fresh transfer**, not Load or replay of the failed finalize. Scope any authorized live writes to the exact incident dashboard or an explicitly owned reproduction dashboard.
- Before a full-data run, check the existing 4 GiB free-space preflight and resource headroom. Reuse the current performance-approved source rather than pinning an obsolete image. Measure success, counts and atomic publication; no new speedup target or optimization campaign.
- Keep the parallel architecture/performance plan and task queue untouched. API/CLI parity is preserved: the same bounded preparation and typed status result serve UI and programmatic clients.

```mermaid
flowchart TD
    N["No open Theiss recovery tasks or gates<br/>Codex · Review complete"]
```

## Independent review of 204 and 205

Reviewed delivery `cad96365`, `3bb67d3d` and `af1691ae` on 2026-12-03. API and worker have identical explicit env mapping; resource interpolation preserves defaults, and the frozen B07 overlay/manifest remain unchanged. The exception change is narrowly scoped to `checked_scan`, uses the effective loader allowance and preserves generic handling for other exceptions. No schema or business arithmetic changed.

Independent checks: **55 host render/lazy/preparation tests**, **41 PostgreSQL publication tests**, **36 BatchProgress UI tests**, changed-file Ruff and a fresh production frontend build pass. Additional configuration/guard checks are recorded with the closing result below. The implementor's full-suite run was not repeated; it remains reported evidence, separate from these independent runs.

An owned target `mkobi-b07-204205` uses actual base+development Compose plus an isolation override for image, distinct stage ports, frontend carrier and synthetic credentials. The B07 overlay is **not** included. All fifteen capacity/resource values come from the committed guide's env example. Runtime Settings agree across API and worker; Docker inspect confirms worker **4 CPU / 5 GiB / no swap**, DB **2 CPU / 2 GiB / no swap**. Source `af1691ae` is baked over the attributed local dependency image into `sha256:b6adf04d87b24d30949b0f6d058e298944058f454490164c6ca384ff30214883`; a fresh frontend bundle is mounted read-only. This is functional acceptance, not a new speed comparison.

**205 accepted:** a real synthetic gzip with effective expanded allowance **1,024 bytes** failed via the public upload/finalize/GET flow. Batch and member both expose `FILE_TOO_LARGE` with the fixed reviewed 1,024-byte sentence; uploaded=1, prepared=0, result=null. No source values, raw loader text or path appear. The full-data recovery creates a different batch on this same owned dashboard after env recreation.

**204 returned for a documentation-only revision:** `docs/11-guides/docker-capacity.md` labels multiple command blocks `powershell` but uses Bash `\` continuation. A controlled PowerShell execution with a fake `docker` function sends a literal `\` as the last Docker argument, then fails with **The term '-f' is not recognized**. No real Docker action ran in that reproduction. Correct the examples, align the normal production example with its edge profile and distinguish env-only recreation from installing new application code. The existing task carries exact revision instructions; no new implementation task or profile work is needed.

The broader reported follow-ups do not justify a documentation split or architecture work here. In particular, the architecture guide's 512 MiB references describe a historical loader experiment, not necessarily the new deployment limit. Scope any later synchronization to verified stale statements rather than replacing measured history.

The user's existing long-lived dev/test/unmanaged persistent data services were not reconfigured or stopped. Standard isolated tests used the existing test services; live acceptance used only the new owned project. The user's `.env`, source files and failed incident batch were not edited. Local raw evidence is ignored under `.ai/tmp/codex-204205-*`; durable outcomes are recorded here.

## Unsupported expanded-limit configuration

The existing CSV loader has a hard supported maximum of **1,073,741,824 bytes (1 GiB)** per file. The new env path exposes a pre-existing configuration mismatch: `ManagedBatchSettings(max_member_expanded_bytes=2147483648, max_total_expanded_bytes=3221225472)` validates, but the exact `LoaderConfig(max_file_size=min(member, remaining))` that preparation must construct refuses it with `less_than_equal`, bound 1,073,741,824. This was independently reproduced using only model construction, without allocating a large input.

[206](../../tasks/done/206-validate-managed-expanded-limit-against-loader-ceiling_DONE.yaml) aligns startup validation with that existing ceiling using one shared bound. It does not increase or lower the loader's supported size or restrict the multi-file total to 1 GiB. The approved 256 MiB member / 5 GiB total run remains valid; no additional large import or performance research is needed. 204's guide revision records the current supported maximum. These two follow-ups are independent and narrowly within import configuration/error recovery.

## Live recovery result and closing disposition

**Functional recovery passed on `af1691ae`.** Owned dashboard `df4dc551-99f9-4277-b66c-5f305ae39298` first refused a synthetic member under the 1,024-byte test limit, then completed a new batch `12d36f26-86a4-4a35-91b9-939ba03638f7` after env recreation. The new batch transferred the original 35-file corpus in the incident order: `_20` through `_35`, then `_1` through `_19`. The previously rejected `_20` passed preparation under the documented settings. No mutation was retried or replayed.

| Verified quantity | Result |
| --- | --- |
| Transfer | 35/35, 352,112,434 compressed bytes, 17.785 s |
| Accepted-finalize response to observed terminal state | 1,385.997 s (23 min 6 s); one correctness run, no performance percentage or SLA |
| Terminal state | completed, error=null, published revision 1 |
| Source / eligible / excluded rows | 3,421,233 / 2,152,877 / 1,268,356 |
| Stored aggregate rows / graphs | 7,112,420 / 11, independently counted in PostgreSQL |
| Stored rows with coverage metadata | 7,112,420; presence check, not a fresh all-value arithmetic oracle |
| Peak sampled worker cgroup memory | 2,288,254,976 bytes (about 2.13 GiB of 5 GiB) |
| Swap and worker lifetime | every swap sample zero; no OOM or restart |
| Input identity | every compressed hash matches the prior accepted corpus and remains unchanged after the run |

During publication, an external read saw status preparing/result=null and no visible aggregate rows. The first failed attempt remains failed with its stored safe detail after the new publication; history was not rewritten.

**Browser consumption:** the fresh bundled client opened the completed dashboard, selected the actual `all 18+` option and rendered all eleven Plotly figures with no error alert. The natural initial options request took 7.709 s; market and structure completed sequentially in **14.046 / 20.338 s**, HTTP 200, every chart status complete, peak one active managed read. These reads preceded the independent full-table reconciliation query; no hidden analytic warmup was performed. The server deadline stayed 30 seconds. The browser was closed after consumption.

**Independent quality checks:** 135 host tests (55 render/lazy/preparation plus 80 configuration/env-guard/vocabulary), 41 real PostgreSQL publication tests, 36 frontend progress tests, changed-file Ruff, 148-file typecheck and a fresh frontend build pass. The implementor's reported 3,660-test backend gate remains separate evidence and was not relabelled as an independent rerun.

**Cleanup:** all containers, volumes and networks bearing the exact `mkobi-b07-204205` project label are absent after scoped teardown. The attributed local image is retained. The user's original app/worker image IDs are unchanged; its original incident batch is still failed/FILE_TOO_LARGE with result=null and the dashboard still has zero rows. This acceptance does **not** mean the user's dev `.env` or image deployment was changed automatically. Env activation and deploying the new 205 error text are distinct operator steps, covered by 204's guide revision.

**Disposition:** The previously requested 204 guide correction and 206 startup guard were delivered and accepted in the final review below. The valid 256 MiB full-run result remains applicable; neither fix warrants repeating this 35-file run. No other ready Codex check remains in the Theiss branch, and no performance task is added.


## Final review of 204 and 206

**Accepted on 2026-12-03 at `be7bb111`: B07 closed; Theiss functional MVP 16/16 (100%).** Reviewed `5ec633d5` and `be7bb111` guide revisions plus `40a28f66` production/configuration change. Task 205's earlier acceptance, recorded by `f20c8ecf`, remains valid. Task records now say done/passed and retain the earlier 204 finding as review history.

Independent verification on this revision:

- **90 passed**: managed settings (68), lazy loader (12), real Compose/template guards (10), including exact 1 GiB acceptance, +1 rejection and actual Settings/env refusal with a coherent 5 GiB total.
- **Five Docker blocks / seven invocations** executed through a controlled PowerShell stub. No real deployment action ran. Arguments remain together, no literal Bash continuation reaches Docker, production includes its explicit env file and edge profile, and API-only usage is separate. The sanitized configuration pipeline executes successfully.
- Changed-file **Ruff clean**; **mypy src/** succeeds over **147 source files**. Frozen B07 overlay and manifest hashes remain unchanged. Local guide/planning links and YAML statuses checked during closure.

The shared IntEnum keeps the existing loader maximum unchanged and adds the same bound to managed-member settings; total-expanded bytes remain independent. The startup refusal therefore removes an unsupported configuration without altering parsing, arithmetic, publication, data contracts or defaults. The guide correctly distinguishes container recreation from upgrading the code image.

The prior independently verified 35-member recovery and eleven-chart browser consumption above apply unchanged; no repeat import was run. The implementor's 3,664 passed / 49 skipped full backend result remains reported evidence, not an independent rerun by this review. No production code was edited by Codex.

Dependency walk: 204 and 206 accepted → B07 accepted → no open functional MVP gate. The active roadmap graph removes the accepted nodes; task links and this record preserve their dependency history. The only displayed repository CI branch still requires CI-maintainer runner/PR inputs and is outside this chat's Theiss execution scope. No additional implementation task is justified by these changes. Legacy upload-setting constraints and broader documentation housekeeping are pre-existing follow-ups, not newly introduced Theiss blockers; parallel architecture/performance work remains with its owner.

Acceptance does not modify the user's existing dev stack or failed batch. Operators still apply capacity through their selected env file and recreate services; showing the new failure detail requires an image containing 205. No ETA or performance improvement is claimed by this review.
