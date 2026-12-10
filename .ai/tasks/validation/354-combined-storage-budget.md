# Implementation validation — 354 combined log and temporary-file budget

- **Scope id**: `354-combined-storage-budget`
- **Pinned revision**: `3b824504` (`docs(storage): document the enforced combined budget and rotation`), tree clean
- **Batch commits**: `7148c0fa` (353 research + task move), `9c3a0795` (plan 95 + 354 addendum), `62cd034e` (roadmap Now block), `3ebb4ad2` (354 implementation + task move), `8f6a6eff` (354 rework, six review findings), `3b824504` (354 docs pass)
- **Units**: task 353 (research), task 354 (implementation), G-354 gate evidence
- **Milestone**: TRR-02 — **not accepted in this review**; it remains `in-progress` (`.ai/roadmap.yaml:107`) and task 361 verifies 353/354 separately on one disposable stack
- **Verdict (batch)**: **REQUIRES REWORK** at `3b824504` — superseded by the revalidations at `a7d6b372` and `576c96c8` (final: **ACCEPTED WITH ADVISORIES**, R-2/AV-2 only)

## Per-unit verdicts

| Unit | Verdict | Basis |
| --- | --- | --- |
| **353** — audit of log and temporary-file retention | **ACCEPTED WITH ADVISORIES** | Report present at `.ai/research/353-log-and-temporary-file-retention.md`; measured inventory S1–S21 with owner/volume/bound/cleanup, deployment matrix, cumulative design §4, options comparison §6, cleanup-failure/restart §4.6, verdict `go-with-changes`, boundary table to 278/281/282/283/294/295 and plan 10 §9. Two process advisories only (AV-6, AV-7). |
| **354** — enforce the combined budget | **REQUIRES REWORK** | The budget setting, invariant, charge order, per-attempt charge, refusal split, rotation, compose bound, register row and generated artefacts are correct and gate-green; but the correcting walk can **publish an under-count** (reproduced), the admission-path reclamation is **unbounded on the reservation-caused branch**, the managed decrement can be **applied twice**, and the decisive acceptance proofs are **vacuous or absent**. |
| **G-354** | **NOT PASSED** | Suites/config/roadmap/compose gates are green, but the gate's own "four product documents agree with the shipped behaviour" and the §6 evidence rows are contradicted by F-04, F-05 and F-06…F-09. |
| **G-361** | **BLOCKED** — owner codex | Re-dispatch only after the 354 rework lands; it must re-run the five audit-354 §6 failure modes independently. |

## 1. Gates run by the Tech Lead (at `3b824504`)

| # | Command | Exact result |
| --- | --- | --- |
| 1 | `.\Makefile.ps1 test-select tests/test_file_cleanup.py tests/test_container_legacy_upload_residence.py tests/dashboard_packages/test_batch_capacity.py tests/dashboard_packages/test_batch_namespace_cleanup.py tests/test_staging_capacity.py tests/test_logging.py tests/test_config.py tests/test_starter.py tests/test_health.py` | **678 passed, 5 skipped in 92.34 s**. Skips: 4 × `git and a repository checkout are required…` (`tests/test_config.py:2909,2915,2922,2928`), 1 × `docker CLI not available in this lane` (`tests/test_config.py:3340`). No 354 test was skipped; the container stack (`mkobi-test-kind-meadow-112a1b27`) was healthy. |
| 2 | `.\Makefile.ps1 config-check --offline` | **exit 0**, `verdict: clean`; 8/8 checks pass, including `offline.catalog: the configuration catalog and both generated document blocks are current` and `offline.managed-batch-compose: app and rq-worker forward all 17 managed-batch keys`. |
| 3 | `.\Makefile.ps1 config` ; `.\Makefile.ps1 config-test` | both render, exit 0. |
| 4 | `docker compose -f docker/docker-compose.yml --profile production config` | exit 0 **after supplying** `ADMIN_USERNAME`, `ADMIN_PASSWORD`, `MKOBI_APP_PASSWORD`, `JWT__SECRET_KEY`, `DATABASE__PASSWORD` (the worktree `.env` carries none of them). Render captured at `.ai/tmp/validate-impl/354/compose-production.txt`. |
| 5 | `docker compose -f docker/docker-compose.yml -f docker/docker-compose.override.yml --profile production config` | exit 0 with `DATABASE__ADMIN_PASSWORD` added; render at `.ai/tmp/validate-impl/354/compose-base-override.txt`. |
| 6 | Renders parsed | `logging: {driver: local, max-size: 10m, max-file: 3}` on `app`, `rq-worker`, `migrate`, `queue-metrics`, `nginx`, `db`, `redis`; `frontend` only in the override; `UPLOAD__DATA_VOLUME_BUDGET_BYTES=53687091200` on `app` **and** `rq-worker`; `LOGGING__FILE_MAX_BYTES=10485760` / `LOGGING__FILE_BACKUP_COUNT=5` on `app`, `rq-worker`, `queue-metrics`. |
| 7 | `.\Makefile.ps1 roadmap-check` | **0 fail, 57 warn, exit 0**; every warn is `done-status` (pre-batch 56 + the one tolerated 354 move, as plan 95 R7 amended). `docs/ROADMAP.md:32` carries the rendered `TRR-02 … 13` Now block. |
| 8 | `python .agents/skills/implement-multiple-tasks/scripts/check_task_move.py verify .ai/tasks/todo/353-…yaml 0ad312ec… 7148c0fa` | `Verified task move in 7148c0fa0e6fe60072991a11051e29c45836a67d` |
| 9 | `… verify .ai/tasks/todo/354-…yaml cd76c990… 3ebb4ad2` | `Verified task move in 3ebb4ad2f4093369311b3c9a49d8f4436cbe14b7`; the done-file SHA-256 values equal the supplied digests, so the moved bytes are unchanged (HEAD included). |
| 10 | `git show --stat` per batch commit | six commits; **no** migration, model, OpenAPI, TypeScript or `.ai/roadmap.yaml` change. `tests/test_upload_capacity.py` is the regression update recorded in plan 95 §8 item 4. |

**Not run here** (named, not hidden): `config-check --contracts` (needs Docker + Node; not a G-354 condition), the full suite beyond the nine selected modules, and every runtime/disposable-stack check — G-361 owns those.

## 2. Approved findings

### F-01 — `[Major]` `[SPEC-DEVIATION]` The correcting walk can publish an under-count (reproduced)

- **Where**: `src/mkobi/utils/staging_capacity.py:897` reads `observed_before` **without** `volume_lock`; `publish_walk` (`:859-875`) rewrites exactly when `current == observed_before`.
- **Why it under-counts**: charge-before-write is deliberate (`src/mkobi/api/routes/upload.py:262-276`, `src/mkobi/services/ingestion_batch_service.py:291-317`): a writer holds the volume lock across `charge_staged` → write → flush. The tick's baseline read is lock-free while that critical section is in progress, so it can read a counter that already includes a block not yet on disk. The walk (also outside the lock) then measures disk without that block, finds `current == observed_before` afterwards, and rewrites the **lower** value.
- **Reproduced by the Tech Lead** (`.ai/tmp/validate-impl/354/repro_walk_undercount.py`, real helpers/lock/publish):

  ```text
  observed_before=1100 walked=100 published=100 actual_on_disk=1101 counter=100
  ```

- **Magnitude**: the in-flight block per overlapping writer (≤ 1 MiB; ≤ 2 writers in the shipped app/worker pair); healed at the next complete walk. Small against 50 GiB, but it breaks the normative rule "a stale value may only refuse early, never admit" (plan 95 D3/§2.2, `docs/03-processing/file-cleanup.md:499-502`) and criterion 1's "no window under-counts".
- **Second symptom (Windows only)**: a lock-free `read_staged_bytes` holding the counter open makes `_write_staged_bytes`'s `os.replace` fail with `PermissionError(13)`. `charge_staged` (`staging_capacity.py:626-631`) does not swallow it, and `api/routes/upload.py:282-288` maps only ENOSPC, so a charged block can raise an unmapped `OSError`. Lock-free read sites: `staging_capacity.py:897`, `workers/data_worker.py:1994`. Linux containers are unaffected.
- **Owner**: plan 95 §2.2/R3 (the rule) plus the 354 implementor (`utils/staging_capacity.py`).

### F-02 — `[High/Major]` `[SPEC-DEVIATION]` Admission-path reclamation is unbounded when the shortfall is reservation-caused

- **Where**: `src/mkobi/services/file_cleanup.py:178-204` takes the bounded, oldest-first, watermark-stopping pass **only** when `staged is None or staged >= budget_bytes`; otherwise it runs the pre-existing `_sweep_directory` (`:306-370`) — no entry budget, no seconds budget, no mtime order, no low-watermark stop. `src/mkobi/utils/staging_capacity.py:958-977` passes `staged=read_staged_bytes(root)`, so a refusal caused by `R*C_attempt + L + required` while `staged < B` (the normal pressure case) takes the unbounded branch **inside the caller's cross-process `volume_lock`** (`api/routes/upload.py:262-272`, `ingestion_batch_service.py:291-313`).
- **Also unbounded**: base discovery iterates every `users/<uuid>` (`file_cleanup.py:160-176`) before any deadline starts, even on the bounded branch.
- **Reproduced by lane C**: 10 stale files, `staged=100`, `budget=1000`, `entry_budget=1`, `seconds_budget=0.001` → all 10 deleted.
- **Contradicts**: plan 95 §2.2 R11 and `docs/03-processing/file-cleanup.md:528-536` ("one bounded pass per refusal … stops at `B × (1 − 0.10)`"). No test covers this branch (`tests/test_file_cleanup.py:1954-2004` uses `staged == budget`).
- **Impact**: an unbounded unlink pass under the volume lock can turn a refusal into a volume-wide stall (other writers receive the busy 503), and it over-reclaims past the low watermark. It deletes only age-eligible files, so active data is not at risk.
- **Owner**: 354 implementor (`file_cleanup.cleanup_stale_temp_files` / `_budget_ordered_sweep` + `staging_capacity.reclaim_eligible_bytes`).

### F-03 — `[Medium]` `[SPEC-DEVIATION]` The managed cleanup can decrement the shared counter twice for one claim

- **Where**: `src/mkobi/services/ingestion_batch_reconciliation.py:199-201` decrements whenever `removed_bytes > 0` regardless of the `finish_cleanup` CAS result; `:418-448` re-calls `_finish(..., removed_bytes=staging.last_removed_bytes)` from the `except` after a successful first `_finish` followed by a failing `_retire_completed_lock` (which catches only `AppException`/`OSError`, `:282-290`).
- **Impact**: the counter drops by one namespace size twice; the next tick's rewrite normally repairs it, but admissions between the two events read an under-count. If the tick aborts before step 6, the under-count persists for one interval.
- **Owner**: 354 implementor (`ingestion_batch_reconciliation.py`).

### F-04 — `[Major]` `[SPEC-DEVIATION]` The decisive acceptance proofs are vacuous or absent

Plan 95 §6/§7.5 and §7's rule "a proof weakened instead of met … is rejected by the validator" are not honoured:

| # | Required proof | Delivered evidence | Gap |
| --- | --- | --- | --- |
| a | `counter + R*C_attempt + L <= B` **at every decision**, `total_measured <= B` after settlement (`W = 0`) | `test_batch_capacity.py:519-576` asserts only `counter + 0 + 0 <= B` (`:570-572`); the named `TestConcurrentManagedWriters` (`:341-406`) runs with the budget disabled | `R`, `C_attempt`, `L` are hard-coded 0; no decision is instrumented; no filesystem total is taken |
| b | `W = 1` transient against a **nearly full** budget, then `<= B` after the tick | `:639-673` sets `B = 10 GiB` against a few-hundred-KB tree | Assertion cannot fail; `MANAGED_BATCH__MAX_ATTEMPTS` not set explicitly; the post-tick bound is not asserted (only `publish == walk`) |
| c | One batch through **two failed attempts and one success**, counter `+ 3 × C_attempt` | `:620-637` calls `_charge_attempt` three times directly | No batch, no attempt, no generation supersession; would pass with the worker's `finally` deleted |
| d | Pressure pass preserves a valid `batches/<uuid>` namespace | `tests/test_file_cleanup.py:1928-1939` covers only old/young legacy files | A regression adding `batches/` to the bases would pass the suite |
| e | `EACCES` counted, logged, **retried**, admission still refusing, `last_failed_count` observed | `tests/test_file_cleanup.py:593-651` exercises the plain path once | No retry, no pressure branch, no admission assertion, no `last_failed_count` |
| f | Deletion decrements on the managed **and** legacy paths | `test_batch_namespace_cleanup.py:279-296` asserts `last_removed_bytes` only; the tick decrement (`data_worker.py:2030-2033`) is untested | No test reads the counter after `_finish`; removing either decrement is silent |
| g | Walk entry budget covers the default **and** B07 planning trees (plan §2.2) | Runtime values are correct (1 414 992 / 2 763 472 entries, lane A) | No test locks the derivation against a limit change |
| h | `L` containment, symlink exclusion, primitive charge order, free-space-refusal inverse counter (S1/§6) | `log_bytes=55` is injected directly (`tests/test_health.py:463`); no other case | Four required assertions absent |

- **Owner**: 354 test author (`tests/dashboard_packages/test_batch_capacity.py`, `tests/test_file_cleanup.py`, `tests/dashboard_packages/test_batch_namespace_cleanup.py`, `tests/test_staging_capacity.py`, a tick-level case).

### F-05 — `[Medium]` `[SPEC-DEVIATION]` Criterion 2 "for each relevant deployment" is not met

- **Where**: `docs/03-processing/file-cleanup.md:436-572` and `docs/10-deployment/deployment.md:1215-1281` publish scope, `B`, `L`, `C_attempt`, owners, inspection and the external sinks for the default and B07 forms, but carry no per-deployment cleanup-controls row for the dev override, test or parity forms. The test tier's relaxed posture lives only in `tests/conftest.py:218-226` (`reserve=0`, `budget=0`); `docker/docker-compose.test.yml` declares no `logging:` block; `docs/11-guides/docker.md:443-464` documents ports only; `file-cleanup.md:560` generalises the stdout bound to all deployments.
- **Owner**: 354 documentation pass.

### F-06 — `[Low]` `[DOC-UPDATE]` "A decrement cannot under-count" is false during the `W` transient

- **Where**: `docs/03-processing/file-cleanup.md:520-524` and plan 95 §2.2 state the counter is an upper bound. A preparation killed before its attempt charge is on disk but absent from the counter; removing that namespace decrements bytes the counter never held (`ingestion_batch_reconciliation.py:199-200`, clamped at zero in `staging_capacity.py:634-639`). Lane C reproduced counter 500 → 0 with 502 B of other artefacts remaining.
- **Impact**: wording, not the published residual (`B + W*C_attempt` covers it and the same tick rewrites). Correct the absolute claim.
- **Owner**: plan 95 + `docs/03-processing/file-cleanup.md`.

### F-07 — `[Low]` `[DOC-UPDATE]` The runbook omits the plan-§7 fail-open bound

- **Where**: plan 95 §7 requires "the additive guard fails open with no prior `R` … an admission may exceed `B` by up to `N_preparing × C_attempt` … bound it in the runbook". `file-cleanup.md:495-504` documents the degraded mode but not that bound; the code path is `ingestion_batch_service.py:174-202` (fault with no prior count returns 0).
- **Owner**: 354 documentation pass.

### F-08 — `[Low]` `[DOC-UPDATE]` `deployment.md` still labels processing logs "the dominant reclaimed term"

- **Where**: `docs/10-deployment/deployment.md:1229-1240`. The bullet's own body states the default installs **zero** rotating file handlers and the term is **0 MB**, and it conflates the 90-day `processing_logs` rows (`postgres_data`) with the rotating file family (`app_data`). This is the residual of audit-354 finding 3.
- **Owner**: 354 documentation pass.

### F-09 — `[Low]` `[DOC-UPDATE]` `LOGGING__LOG_FILE` documentation overstates reachability

- **Where**: `docs/06-backend/logging.md:306-315`, `docs/06-backend/configuration.md:407-414` and `docs/11-guides/docker.md:1163` state no compose service sets it and that an operator enables it in `.env`. The dev override sets it to `""` (`docker/docker-compose.override.yml:208`), and neither compose file projects the key (base `docker/docker-compose.yml:252-256` is a comment; no `env_file:`), so a `.env` value is not delivered to `app`/`rq-worker`. Default behaviour (zero handlers) is correct.
- **Owner**: 354 documentation pass.

### F-10 — `[Low]` `[BEST-PRACTICE]` Unwired or misleading budget observability

- **Where**: `src/mkobi/core/reconciler_lease.py:226-233` adds `staged_bytes`, `budget_reserved_bytes`, `budget_probe_failures` that are **never assigned**; its comment claims `/health/detailed` reads them, but `app.py:654-668` reads `staging_capacity.capacity_observation()`. `staging_capacity.py:314-316` `record_budget_measurement` has no caller. Every measurement calls `record_decision(published, budget, L)` (`:913`), so `budget_reserved_bytes` collapses to `L` after each tick/startup even while `PREPARING` rows reserve `R*C_attempt` (D7 defines the field as the last decision's reservation).
- **Impact**: operators under-read `staged + reserved` and may misdiagnose aggregate pressure; dead fields invite future wiring errors.
- **Owner**: 354 implementor.

### F-11 — `[Low]` `[BEST-PRACTICE]` `BatchStaging.usage_bytes` is dead and less strict than `cleanup_pass`

- **Where**: `src/mkobi/utils/batch_staging.py:452-498`; only `tests/dashboard_packages/test_batch_namespace_cleanup.py:299-311` calls it. It recurses any directory and does not enforce the `originals`/`generations` shape `cleanup_pass` refuses (`:370-448`).
- **Owner**: 354 implementor (use it in the reconciler as planned, or remove it).

### F-12 — `[Low]` `[BEST-PRACTICE]` The starter cap test can hang instead of failing and does not assert the `LIMIT`

- **Where**: `tests/test_starter.py:1332-1394` — the fake `execute` always returns a full chunk, so removing the `deleted_total < PROCESSING_LOG_PURGE_MAX_ROWS_PER_RUN` bound (`db/starter.py:871-896`) loops forever; the fake only asserts `"DELETE FROM processing_logs"` appears, so dropping `id IN (SELECT … LIMIT :chunk)` still passes.
- **Owner**: 354 test author.

### F-13 — `[Low]` `[SPEC-DEVIATION → accepted direction]` `R` fallback is a monotone high-water mark, not the plan's expression

- **Where**: `src/mkobi/services/ingestion_batch_service.py:174-202` keeps `_LAST_PREPARING_ROWS = max(prev, rows)`; plan 95 S2 says `max(last_successful_rows, 0)`. This was the deliberate fix for review finding 2 and is the safe direction, but a one-time spike makes every later fault reserve `spike × C_attempt` for the life of the process, and that availability cost is unrecorded. The comment "it can only refuse early" is also imprecise when reality has grown since the last successful count (bounded by `N × C_attempt`, already recorded as W3).
- **Owner**: planner (align the text) + implementor (comment).

### F-14 — `[Low]` `[Process]` Task-file / plan drift and undeclared write scope

- **Where**: the 354 addendum `files_added` (`.ai/tasks/done/354-…_DONE.yaml:108-254`) omits seven documents changed in `3b824504` (`docs/00-overview/data-flow.md`, `docs/03-processing/processing-api.md`, `docs/06-backend/architecture.md`, `docs/08-security/error-format.md`, `docs/11-guides/docker-capacity.md`, `docs/11-guides/docker.md`, `docs/99-reference/error-handling-guide.md`) and `tests/test_upload_capacity.py` (`3ebb4ad2`, recorded only in plan 95 §8 item 4). Plan 95 §8 was itself edited in `8f6a6eff` without mirroring that edit into the task addendum. Every path is related to 354's behaviour; no unrelated code changed.
- **Owner**: planner (mirror the amendment; add the eight paths).

### Nits (recorded, non-blocking)

- **N-1** `staging_capacity.py:612-623` leaves `.staged_bytes.<pid>.tmp` if a process dies between create and `os.replace`; it matches no sweep or walk (~32 B per distinct PID).
- **N-2** The pressure enumeration re-scans from the first entry each pass (`file_cleanup.py:238-271`) although the docstring promises "resumes from the oldest remaining candidate". With more young entries than `entry_budget` ahead of the eligible ones, a pass makes no progress.
- **N-3** Step 6 of the tick (counter rewrite) is not ownership-checked (`workers/data_worker.py:2409-2428`, contrast `:2346,2380`); the rewrite is a non-destructive snapshot, so this is a W4 wording weakness.
- **N-4** The budget `valid_range` embeds `536870912 + 3 x 134217728 = 939524096` (`config.py:1223-1229`, `docs/99-reference/configuration-reference.md:231-232`), which goes stale when the derived value changes; reference `Settings.per_batch_ceiling_bytes` only. `DERIVED_SETTINGS` carries no `consumers` although D1 asks for them.

## 3. Rejected findings

| Claim | Rationale (verified) |
| --- | --- |
| "The rotation test asserts a looser family bound than the plan" (lane D-1) | **Rejected as a defect.** `RotatingFileHandler` writes a record and then rolls, so the active file may exceed `maxBytes` by one record; `tests/test_logging.py:353-357`'s `+ one record` allowance is honest. The imprecise side is plan 95 §6's `total <= file_retention_bytes` sentence — record it as an advisory (AV-1), not a 354 defect. |
| A milestone status was changed | `.ai/roadmap.yaml` is untouched by the batch (last change `1717e54a`); `TRR-02` is still `in-progress`. |
| The task move / digest is wrong | `check_task_move.py verify` passes for both tasks; done-file SHA-256 equals the supplied digests; the todo paths are gone. |
| `status: pending` inside the done files is a defect | Project convention across `.ai/tasks/done/` (also warned by `roadmap-check`); the research/implementation status lives in the roadmap, not here. |
| Generated `configuration.md` was hand-edited | The edit at `:407-414` is prose outside the generated markers; `config-check --offline` reports the catalogue and both generated blocks current. |
| A new table/migration/sink/lock/sweeper/process was added (D11) | No migration/model/OpenAPI/frontend diff; the existing `volume_lock` and the existing reconciler tick are reused; the counter matches neither sweep glob and is excluded from the walk. |
| The DB purge moved onto the tick (D6) | `cleanup_old_logs` is called only from `startup` (`db/starter.py:306`); no `PROCESSING_LOG_RETENTION_INTERVAL_SECONDS` exists in code; the chunked `DELETE … LIMIT` keeps the `<= 0` guard and the age rule. |
| The nginx tmpfs was resized (D12) | Documented as an external kernel/cgroup bound and deliberately not resized (`file-cleanup.md:561`, `deployment.md:1261-1263`). |
| The legacy sweep can delete `batches/`, the volume lock, stripes or the counter | Bases are the flat root plus `users/<uuid>` only; the glob is `*.csv*` over regular files; `batches/`, `batch_locks/`, `.staging_volume.lock` and `.staged_bytes` are unreachable (`file_cleanup.py:160-176, 241-269`). |
| `tests/test_upload_capacity.py` was weakened | The only diff widens a recording wrapper with `**kwargs` and forwards them to the real preflight (`tests/test_upload_capacity.py:216-223`); assertions and fakes are untouched. |
| The early, unlocked preflight must reclaim | Rejected by design: it is refuse-only (`api/routes/upload.py:207-220`) and the rework proves it deletes and decrements nothing. |

## 4. Merged findings

- **F-01** merges lane A1's publish-rule under-count, its Windows `os.replace` symptom and the false doc sentence "a concurrent charge can never be lowered away" — one root cause: the baseline counter read is not serialized with the charge critical section.
- **F-02** merges lane A10 / lane B-F1 / lane C-F-C1 with N-2 and the unbounded `users` base discovery — one root cause: the R11 bound is applied only inside `_budget_ordered_sweep`, not to the branch selected when `staged < B`, and not to enumeration.
- **F-03** merges lane A11 / lane C-F-C2 — one root cause: `_finish` decrements without an exactly-once guard.
- **F-04** merges lane A2/A3, lane B F2/F3/F4/F5 and lane C F-C3/W-C5 — one root cause: the suite was authored narrower than plan 95 §3(d)/§7.5 while §6 claims the coverage.
- **F-06/F-07/F-08/F-09** merge the four documentation contradictions (budget upper-bound claim, fail-open bound, "dominant reclaimed term", `LOGGING__LOG_FILE` reachability) into the docs pass.

## 5. Rollout analysis

- **No schema or data migration.** Deployment is code + settings + compose + docs; rollback is a revert. The `.staged_bytes` counter is additive bookkeeping, ignored (`budget=0`) in a non-guarded tier and harmless if the code is reverted.
- **Upgrade behaviour change (operator-visible, not in the runbook):** `UPLOAD__DATA_VOLUME_BUDGET_BYTES` is positive by default, so the aggregate guard becomes **enforced** on the day the release lands. A volume already retaining more than `B`, or holding only <24 h artefacts that D4 forbids evicting, starts refusing uploads; there is **no supported disable switch** in production/staging. The only mitigation is raising `B` and recreating **both** `app` and `rq-worker` (the compose pair is now asserted in `tests/test_config.py`). This belongs in the deployment runbook's upgrade note.
- **Cold-start cost:** the baseline walk runs in `lifespan` before readiness with a 60 s ceiling and a derived entry budget of ≈1.4 M (≈2.8 M under B07). It is fail-open and cannot abort startup, but a cold large tree can delay readiness by up to the ceiling; there is no measured evidence that 60 s suffices (G-361 should measure it).
- **Locking/order:** decision and charge remain one critical section per writer; batch → volume order is unchanged; the walk stays outside the lock (except its publish), the decrement is inside it, and step 6 runs last in the tick. F-02 is the one place where the lock-hold is not bounded.
- **361 scenarios to add:** (a) reservation-caused shortfall with a `PREPARING` row, asserting the reclamation obeys the entry/second bound and the watermark; (b) `_retire_completed_lock` raising after a successful `_finish`, asserting exactly one decrement; (c) a charge-before-write block in flight during the baseline walk, asserting the counter is not lowered; (d) one non-zero-`R` admission asserting the full invariant.

## 6. Execution validation

- Semantic anchors named by plan 95 and the 354 addendum all exist at `3b824504` and are the only enforcement points: `UploadSettings.data_volume_budget_bytes`, `LoggingSettings.file_max_bytes|file_backup_count|file_retention_bytes`, `Settings.per_batch_ceiling_bytes|budget_enabled|validate_upload_budget_covers_one_batch|validate_guarded_data_volume_reserve`, `staging_capacity.require_capacity|charge_staged|decrement_staged|rewrite_staged_bytes|staged_usage|publish_walk|ensure_staged_baseline|ensure_usable_counter|preparing_reservation|reserved_log_bytes|reclaim_eligible_bytes`, `IngestionBatchRepository.count_preparing`, `preparing_batch_count`, `_preflight_staging_capacity`, `_write_admitted_block`, `_preflight_member_capacity`, `_write_admitted_member_block`, `_preflight_intermediate_capacity`, `prepare_owned`, `run_ingestion_batch`, `cleanup_stale_temp_files`, `_budget_ordered_sweep`, `BatchStaging.cleanup_pass|usage_bytes`, `IngestionBatchReconciler.cleanup|_finish|_apply_removed_bytes`, `DatabaseStarter.cleanup_old_logs`.
- **Not execution-ready.** F-01, F-02, F-03 and F-04 are blocking; F-05 and the documentation findings must close in the same rework. A rework has to target the functions above, never line numbers, and must re-run the nine-module gate, `config-check --offline`, the two config renders, both compose renders and `roadmap-check`.
- The verdict is per revision `3b824504`; a re-based finding must be re-run, not carried forward.

## 7. Warnings

1. **Criterion-1 wording vs mechanism.** The runbook and the publish rule both claim a concurrent charge is never lowered away; F-01 shows it can be. Code **and** text must be reconciled (AGENTS.md 14).
2. **The `W` acceptance sentence as written** ("`<= B` after the tick rewrite") can only hold if the same tick's managed cleanup removed the namespace; the test must simulate cleanup + rewrite, or the plan sentence must say so.
3. **Per-process counters.** `budget_refusal_count` and `staged_bytes` on health are the API process's view (D7). Worker-only pressure is invisible until the next rewrite; operators will read the counters as deployment-wide.
4. **Fail-open residual.** A database fault with no prior `R` returns 0 and lets admission exceed `B` by up to `N_preparing × C_attempt` before the next measurement (plan W3). It is bounded but currently unpublished (F-07).
5. **Walk completeness unproven.** 60 s for ≈1.4 M / ≈2.8 M entries is a derivation, not a measurement; if it cannot complete, the additive guard stays degraded to the reserve on that host.
6. **Pressure-pass progress.** Without a cursor (N-2), a base whose first `entry_budget` entries are all young can never reach its eligible files.
7. **Windows dev hosts.** A lock-free counter read can make an in-flight charge fail with `os.replace` sharing violation (F-01, second symptom). Containers are Linux and unaffected.

## 8. Required fixes (mandatory; owner named)

1. **F-01** — read the baseline counter under `volume_lock` before the walk (or introduce a monotone counter generation), correct `publish_walk`'s docstring and `docs/03-processing/file-cleanup.md:499-502`, and add a test where an in-flight charge is not lowered. *Owner: 354 implementor + plan text.*
2. **F-02** — make every admission-path reclamation bounded and progressing even when `staged < B` (force pressure ordering/watermark, apply the entry/second bound to the age branch and to the `users` scan); add the reservation-shortfall test. *Owner: 354 implementor.*
3. **F-03** — apply the managed decrement exactly once per claim (consume/reset `last_removed_bytes`, guard `_finish`, or drop it from the exception path); add the retirement-failure test. *Owner: 354 implementor.*
4. **F-04** — deliver the eight missing proofs (non-zero `R` invariant at every decision, real `W` transient with both bounds, retry through one batch, valid namespace preserved, failed-unlink retry + still-refusing + `last_failed_count`, decrements on both paths, walk budget covers both trees, `L` containment/symlink/charge-order/inverse counter). *Owner: 354 test author.*
5. **F-05** — add the per-deployment cleanup-controls matrix (base / dev / B07 / test / parity) or state why the harness tiers are out of scope. *Owner: 354 documentation pass.*
6. **F-06 / F-07 / F-08 / F-09** — correct the "cannot under-count" claim to the `B + W × C_attempt` residual, publish the fail-open bound, fix the "dominant reclaimed term" bullet, and correct the `LOGGING__LOG_FILE` reachability text. *Owner: 354 documentation pass.*
7. **F-10** — wire or remove the three `ReconcilerStatus` fields and `record_budget_measurement`, and stop collapsing `budget_reserved_bytes` to `L` on a measurement (or document the snapshot semantics). *Owner: 354 implementor.*
8. **F-11 / F-12** — use or remove `usage_bytes` (enforcing the `cleanup_pass` shape if kept) and harden the starter cap test so a removed cap fails fast and the `LIMIT` is asserted. *Owner: 354 implementor / test author.*
9. **F-13** — align plan 95 S2's `R` fallback text with the delivered high-water mark (or restore the plan expression) and record the availability cost. *Owner: planner.*
10. **F-14** — mirror plan 95 §8 item 4 and the seven extra documents into the 354 addendum `files_added` so the declared write scope matches the delivery. *Owner: planner.*

## 9. Advisory recommendations

- **AV-1** Reword plan 95 §6's `total <= file_retention_bytes` to "≤ the family ceiling plus one in-flight record" — the current sentence is unachievable with `RotatingFileHandler` and invites a flaky test.
- **AV-2** Add a cursor or sort-before-cut to the pressure enumeration (N-2), as plan §4.6's "cursor order" promises.
- **AV-3** Add `_require_ownership(lease)` before the tick's step 6, or state why the rewrite is exempt (N-3).
- **AV-4** Reclaim `.staged_bytes.<pid>.tmp` on the next atomic write or a startup pass, or use one fixed temp name under the lock (N-1).
- **AV-5** Add the symlink-exclusion, `L`-containment and primitive charge-order cases (F-04 h) to the container lane where symlinks are creatable.
- **AV-6 (353)** The audit asked for `docs/10-deployment/deployment.md` in 353's `files`; the report cites it thoroughly but the task file was not amended. No research defect; record for the planner.
- **AV-7 (353)** The research's MEDIUM-confidence claims (per-batch residual, POSIX spool unlink) and the empty-namespace gap (§4.6) remain owner questions for a later task; neither blocks 354.
- **AV-8** Add the upgrade note (budget enforced by default; no disable switch in guarded tiers) and the cold-start walk latency to `docs/10-deployment/deployment.md`.
- **AV-9** Replace the hardcoded ceiling arithmetic in the budget's `valid_range` with a reference to `Settings.per_batch_ceiling_bytes`, and give `DERIVED_SETTINGS` a `consumers` field (or drop the claim from plan D1).
- **AV-10** Reset `_LAST_PREPARING_ROWS` in the `tests/test_staging_capacity.py` fixture; the current test leaves the module global at 3 for the session.
- **AV-11** Name `core/logging_config.py`, `app.py`, `rq_worker_wrapper.py` and `queue_exporter.py` as consumers of the two rotation keys, matching plan R6's intent.

## 10. Closure ledger

| Item | State |
| --- | --- |
| Task 353 | **Accepted with advisories (AV-6, AV-7)**; research committed at `7148c0fa`, task moved, digest verified. |
| Task 354 | **Requires rework** — F-01…F-05 blocking, F-06…F-14 to close in the same pass; task file remains in `.ai/tasks/done/` untouched by this review. |
| G-354 | **Not passed.** Green: suites, config-check, config renders, compose renders, roadmap-check, task moves, generated artefacts, decision register. Failing: bounded reclamation, under-count-free walk, exactly-once decrement, criterion-1/2 evidence. |
| G-361 | **Blocked** behind the 354 rework; owner codex; must re-run audit-354 §6 failure modes plus the four scenarios in §5. |
| Milestone TRR-02 | **Remains `in-progress`**; no status was written by this review. |
| Evidence labels | Gates: runtime on this host/container lane. Findings: static code/test/doc review, plus three independent runtime reproductions (walk under-count, unbounded reclamation, double decrement). |

---

# Revalidation at `a7d6b372` (task 354 rework 2)

- **Pinned revision**: `a7d6b3725d8797e113e18b58430a240d79fa0331` (`fix(storage): close the 354 validation findings (task 354 rework 2, TRR-02)`), parent `3b824504`, tree clean apart from this report
- **Scope**: one commit, 25 files, +978/−171, all 354-related (no migration/model/OpenAPI/frontend/`.ai/roadmap.yaml` change; the done 354 task file is untouched)
- **Verdict**: **ACCEPTED WITH ADVISORIES** — every previously blocking finding (F-01…F-05) and every documentation/observability finding (F-06…F-14) is closed and independently verified; all advisories are closed or explicitly dispositioned. One **new, non-blocking** defect (R-1) was introduced by the F-01 serialization and is reported for a small follow-up.

## R1. G-354 gates re-run at `a7d6b372`

| # | Command | Result |
| --- | --- | --- |
| 1 | nine-suite `test-select` (same selection as §1) | **691 passed, 5 skipped in 73.20 s** (696 collected; the same 5 environmental skips: 4 × git-checkout-only `tests/test_config.py`, 1 × docker-CLI). The new cases all ran and passed: `test_publish_does_not_erase_an_inflight_charge`, `test_w_transient_against_a_nearly_full_budget`, `test_reservation_shortfall_forces_the_bounded_pressure_pass`, `test_pressure_pass_never_enters_a_managed_namespace`, `test_pressure_eacces_is_counted_logged_and_retried`, `test_tick_decrement_reduces_the_counter`, `TestNonZeroReservationInvariant`, `TestRealRetryChargesEveryAttempt`, `TestCleanupDecrementIsOncePerClaim`, `TestPrimitiveChargeOrder`, the hardened chunked-purge case. |
| 2 | `.\Makefile.ps1 config-check --offline` | **exit 0**, `verdict: clean`; 8/8 including `offline.catalog` (the regenerated catalogue matches). |
| 3 | `.\Makefile.ps1 config` ; `config-test` | both render, exit 0. |
| 4 | `docker compose … --profile production config` | exit 0 with the same supplied secrets; render at `.ai/tmp/validate-impl/354/compose-production-r2.txt`. |
| 5 | `docker compose … -f …override.yml --profile production config` | exit 0; render at `compose-base-override-r2.txt`. |
| 6 | renders parsed | `logging:` 10 MiB × 3 on `app`, `rq-worker`, `migrate`, `queue-metrics`, `nginx`, `db`, `redis` (+ `frontend` in the override); `UPLOAD__DATA_VOLUME_BUDGET_BYTES=53687091200` on `app` and `rq-worker`; `LOGGING__FILE_*` on `app`, `rq-worker`, `queue-metrics` — unchanged and correct. |
| 7 | `.\Makefile.ps1 roadmap-check` | **0 fail, 57 warn, exit 0** (all `done-status`; no new warn). |
| 8 | `check_task_move.py verify` 353 / 354 | both **pass** (`7148c0fa…`, `3ebb4ad2…`); the done 354 SHA-256 is still exactly `cd76c990ddb6cd9f89e1bb954b9158bf90070fe2b5c252126a5aa7bf2218c7cb`. |
| 9 | `git show --stat a7d6b372` | 25 paths, all attributable to F-01…F-14/AV dispositions; no unrelated path, no schema/migration/OpenAPI/frontend/roadmap change. |

**Independent reproductions by the Tech Lead** (scratch at `.ai/tmp/validate-impl/354/`):

1. **F-01 discriminates.** The exact `test_publish_does_not_erase_an_inflight_charge` scenario run with the *old* unlocked baseline sequence publishes `42` (the under-count) while the delivered code publishes `1042` (`repro_f01_discriminates.py`). The regression test genuinely fails if the fix is reverted.
2. **F-02 is bounded end to end.** `require_capacity` → `reclaim_eligible_bytes` with `cleanup_entries_per_pass=4` on 30 aged files deletes **2** files, leaves 28, decrements the counter `100 → 80`, and still refuses (`repro_f02_bounded.py`). The pre-rework path deleted all 30 from the same input.
3. **R-1 (new).** `ensure_usable_counter` with a busy `volume_lock` lets `VolumeLockTimeout` **escape** (`repro_r1_timeout_mapping.py`), because the serialized usability read sits outside its `try`.

## R2. Per-finding disposition

| Finding | Disposition | Evidence / note |
| --- | --- | --- |
| **F-01** walk under-count | **CLOSED** | `staging_capacity.py:916-942` reads `observed_before` under `volume_lock`, walks outside, publishes exact/max under the lock (`:859-875` unchanged); `ensure_usable_counter` (`:946-977`) and the tick's read (`data_worker.py:1990-2040`, new `_read_counter_locked`) are serialized too. Doc corrected (`file-cleanup.md:499-516`). Test proven discriminating (R1.1). |
| **F-02** bounded admission reclamation | **CLOSED** | `cleanup_stale_temp_files` gains `pressure`/`target_bytes` (`file_cleanup.py:77-79, 193-210`); all three call sites pass `pressure=True` and the shortfall via the `reclaim(target)` callback (`staging_capacity.py:484-496, 979-1020`; `upload.py:168-174`; `ingestion_batch_service.py:310-316`; `ingestion_batch_worker.py:618-625`); `users/` discovery is bounded (`file_cleanup.py:168-181`); `stop_level` honours the shortfall and the watermark (`:266-274`). Unit + end-to-end bounded (R1.2), namespace-preservation and EACCES tests added. |
| **F-03** double decrement | **CLOSED** | One-shot `BatchStaging.take_removed_bytes()` (`batch_staging.py:452-461`) consumed at both `_finish` sites (`ingestion_batch_reconciliation.py:427, 449`); the retirement-failure test asserts exactly one 100-byte decrement (500 → 400). |
| **F-04(a)** non-zero `R`/`L` at every decision + filesystem total | **CLOSED** | `TestNonZeroReservationInvariant` commits a real `PREPARING` row, asserts `reservation == 3 MiB` and `log == 60 MiB` on the recorded decisions, the invariant on each, and a measured tree `<= B`. Not vacuous: removing either term fails the term assertion. |
| **F-04(b)** `W = 1` against a nearly full budget | **CLOSED** | `test_w_transient_against_a_nearly_full_budget`: `B = originals + residue − 1` (overage exists), `max_attempts` set explicitly, asserts `usage > B`, `usage <= B + C_attempt`, `published == measured truth`, and `<= B` after the residue is removed. The plan's impossible "rewrite alone restores ≤ B" is replaced by "after cleanup", matching §7's failure routing. |
| **F-04(c)** real two-fail/one-success retry | **CLOSED** | `TestRealRetryChargesEveryAttempt` drives one batch through two failing `prepare_batch` invocations, the real `revoke_and_redeliver` CAS between attempts, and a success; asserts 3 calls, `COMPLETED`, and a counter delta of exactly `3 × max_intermediate_bytes`. |
| **F-04(d)** namespace preserved | **CLOSED (advisory strength)** | The pressure pass leaves `batches/<uuid>/originals/a.csv` intact; it would not detect a regression that only *scans* a `batches` base (nested file), so it proves survival, not unreachability. Non-blocking. |
| **F-04(e)** EACCES retried, admission refusing, `last_failed_count` | **CLOSED** | `test_pressure_eacces_is_counted_logged_and_retried`: failure counted/logged, survivor preserved, `ReconcilerStatus.last_failed_count == 1`, refusal while over budget, then a successful retry. |
| **F-04(f)** both decrements | **CLOSED** | Managed: the F-03 test reads the counter after `_finish`. Legacy: `test_tick_decrement_reduces_the_counter` asserts 500 → 300. |
| **F-04(g)** walk derivation default/B07 | **CLOSED** | `test_walk_entry_budget_covers_the_planning_trees` asserts `>= 1 400 000` / `>= 2 700 000` (actual 1 414 992 / 2 763 472). A floor, not an exact value — sufficient as the plan's guard. |
| **F-04(h)** `L` containment / symlink / charge order / inverse counter | **CLOSED** | `test_reserved_log_bytes_containment`, `test_walk_skips_a_symlinked_file` (container lane), `test_the_block_is_charged_before_the_write` (counter 8 observed inside `write`), `test_a_free_space_refusal_leaves_the_budget_counter_flat`. |
| **F-05** per-deployment matrix | **CLOSED** | `file-cleanup.md:596-615` publishes base/dev/B07/test/parity with `B`/reserve, file log, stdout bound, spool and DB retention; the harness tiers are explicitly non-operational. Defensible reading of "each relevant deployment". |
| **F-06** "cannot under-count" | **CLOSED** | Replaced by "upper bound on **charged** bytes" plus the `W` residual and same-tick correction (`file-cleanup.md:530-544`; plan §2.2). |
| **F-07** fail-open bound | **CLOSED** | `R = 0` with no prior count fails open by at most `N_preparing × C_attempt`; a prior high-water count reserves higher (`file-cleanup.md:511-516`). |
| **F-08** "dominant reclaimed term" | **CLOSED** | The bullet now reads "The optional rotating file-log family (0 MB by default)" and separates the `postgres_data` rows (`deployment.md:1229-1243`). |
| **F-09** `LOGGING__LOG_FILE` reachability | **CLOSED** | `logging.md:306-318`, `configuration.md:408-419`, `docker.md:1163` now say the path is not projected, the dev override blanks it, and an explicit compose `environment:`/`run -e` is required. |
| **F-10** dead/misleading observability | **CLOSED** | Three `ReconcilerStatus` fields removed (`reconciler_lease.py`), `record_budget_measurement` replaced by `record_measurement` (`staging_capacity.py:314-328`), which preserves the last decision's `budget_reserved_bytes`; `test_a_measurement_preserves_the_last_reservation` asserts 340 is kept. |
| **F-11** dead `usage_bytes` | **CLOSED** | Removed from `batch_staging.py` and its test; no production or test reference remains. |
| **F-12** starter cap test | **CLOSED** | The fake fails fast after the expected 10 calls and asserts `id IN (SELECT …` and `LIMIT` (`test_starter.py:1338-1372`); a removed cap now fails, not hangs. |
| **F-13** `R` fallback text | **CLOSED** | Plan S2 records the running high-water mark and its availability cost; the code comment now states the fail-open bound. |
| **F-14** declared-scope drift | **CLOSED by plan mirror** | Plan 95 §8 items 5–6 list the seven documents and `tests/test_upload_capacity.py`, plus the AV disposition. The done 354 task cannot be amended without breaking the verified move digest, so the plan is the recorded mirror — acceptable. |
| **N-1** counter temp orphan | **CLOSED** | One fixed `.staged_bytes.tmp`, truncated/replaced by the next locked write (`staging_capacity.py:628-643`). |
| **N-2 / AV-2** pressure cursor | **ACCEPTED ADVISORY** | Documented limitation: the bounded pass re-scans from the first entry; a young prefix can delay progress until it ages out (`file-cleanup.md:552-560`; plan §8 item 6). See the adjudication below. |
| **N-3 / AV-3** rewrite ownership | **CLOSED** | `_require_ownership(lease)` before step 6 (`data_worker.py:2416-2425`); `None` leases are handled by the existing helper. |
| **N-4 / AV-9** derived metadata | **CLOSED (with recorded schema limit)** | `valid_range` now references the derived ceiling; the derived register's missing `consumers` field is recorded as a schema limitation in plan §8 item 6. |
| **AV-1 / AV-4 / AV-5 / AV-8 / AV-10 / AV-11** | **CLOSED** | Plan §6 wording (family plus one in-flight record); fixed temp name; the four extra assertions; upgrade + cold-start notes (`deployment.md:1283-1298`); `monkeypatch` reset of `_LAST_PREPARING_ROWS`; rotation consumers named in the field metadata, catalogue and reference. |
| **AV-6 / AV-7** (353) | **UNCHANGED** | 353 remains accepted with these two process advisories; the research was not touched by this rework. |

## R3. New residual findings (non-blocking)

- **R-1 `[Minor]` [SPEC-DEVIATION] The serialized counter-usability read bypasses the retryable-busy mapping.** `ensure_usable_counter` now takes `volume_lock` at `staging_capacity.py:959-960` *outside* its own `try` (`:963-976`), so a `VolumeLockTimeout` escapes instead of being recorded as a probe failure — contradicting its docstring ("A lock timeout or I/O fault is a probe failure"). At all three admission sites the call sits before the `except VolumeLockTimeout` block (`upload.py:256-261`, `ingestion_batch_service.py:289-294`, `ingestion_batch_worker.py:605-607`), so a busy lock during that read yields a raw `RuntimeError` (HTTP 500) instead of the documented retryable `503 UPLOAD_STORAGE_UNAVAILABLE`. Reproduced: `repro_r1_timeout_mapping.py` → `escaped: VolumeLockTimeout`. The existing busy-lock tests pass only because they omit `config` (budget `0` short-circuits before the read). *Fix*: move the `with volume_lock(...)` inside the `try` (or the whole body), and add a budget-enabled busy-lock case. *Owner*: 354 implementor; **does not block G-354** (edge, no data effect, client retry still safe).
- **R-2 `[Nit]`** The removed-byte total is consumed before `_finish` applies it (`ingestion_batch_reconciliation.py:427`); if `_finish` raises before the decrement, those bytes are never decremented (counter stays high, corrected by the next tick). Safe direction; document or move the consumption after the commit.
- **R-3 `[Nit]`** `health-api.md:269-273` still describes `staged_bytes`/`budget_reserved_bytes` as "the last budget decision"; after F-10 a measurement updates the bytes while preserving the last decision's reservation. One sentence would make the two facts explicit.
- **R-4 `[Nit]`** `test_pressure_pass_never_enters_a_managed_namespace` proves the namespace survives but not that `batches/` is unreachable; a nested-scan regression would pass. Optional hardening.

## R4. AV-2 adjudication (pressure cursor)

**Accepted as a documented limitation; not blocking G-354.** The admission-path pass is now bounded by construction (entry/second budget, base discovery included) and only ever deletes age-eligible legacy files; the budget itself still refuses, so growth remains controlled — criterion 1 is met. The residual is *progress*, not safety: a base whose first `entry_budget` entries are all young can delay reclamation until they age past `STALE_FILE_THRESHOLD_HOURS` (≤ 24 h). A durable cursor would add a new bookkeeping artefact, which plan D11 deliberately discourages, so it belongs in a follow-up owned by the cleanup lane. G-361 should assert the bounded-and-refusing behaviour, not a guaranteed reclaim per pass. Recorded as a follow-up, not a rework item.

## R5. Revalidation closure ledger

| Item | State |
| --- | --- |
| Task 353 | **Accepted with advisories** (unchanged): AV-6, AV-7. |
| Task 354 | **ACCEPTED WITH ADVISORIES** at `a7d6b372`: F-01…F-14 closed and verified; R-1 (Minor) and R-2/R-3/R-4 (Nits) are follow-ups that do not block G-354; AV-2 accepted as a documented limitation. |
| G-354 | **PASSED** on the re-run gate set (suites 691/5, config-check clean, both config renders, both compose renders with the required blocks/projections, roadmap-check 0 fail/57 warn, task moves and digest intact, commit scope clean). |
| G-361 | Still **separate**; owner codex. It verifies the two tasks independently on one disposable stack and should carry R-1, R-2, the AV-2 limitation and the four §5 scenarios as named checks. |
| Milestone TRR-02 | **Remains `in-progress`**; no status was written by this review. |
| Evidence labels | Gates: runtime on this host/container lane. Revalidation: static diff/test/doc review plus three independent runtime reproductions (old-vs-new publish, bounded admission reclaim, R-1 timeout escape). |

---

# Revalidation at `576c96c8` (task 354 rework 3 — final)

- **Pinned revision**: `576c96c817fb671253c86f0583c16367d43ffdb7` (`fix(storage): map the counter-probe lock timeout to the retryable refusal (task 354 rework 3, TRR-02)`), parent `a7d6b372`, tree clean apart from this report
- **Scope**: one commit, 6 files, +109/−19 — `staging_capacity.py`, `health-api.md`, plan 95 §8, and three test modules. No schema/migration/OpenAPI/frontend/roadmap change; no prior commit amended (`3b82450488cec14528c35c5ace12d8600616a1e1` and `a7d6b3725d8797e113e18b58430a240d79fa0331` unchanged); the done 354 file is still byte-identical (`cd76c990ddb6cd9f89e1bb954b9158bf90070fe2b5c252126a5aa7bf2218c7cb`).
- **Final verdict**: **ACCEPTED WITH ADVISORIES** (R-2 and AV-2 only, both accepted and recorded; no new finding).

## R6.1 Gates re-run at `576c96c8`

| # | Command | Result |
| --- | --- | --- |
| 1 | nine-suite `test-select` (same selection as §1) | **693 passed, 5 skipped in 73.23 s** (698 collected; same 5 environmental skips). The two new R-1 cases pass: `test_a_busy_lock_probe_is_a_probe_failure_not_a_raw_timeout`, `test_a_busy_probe_lock_maps_to_the_retryable_refusal`; the budget-disabled `test_a_busy_volume_lock_maps_to_the_capacity_problem` cases (both modules) still pass. |
| 2 | `.\Makefile.ps1 config-check --offline` | exit 0, `verdict: clean`, 8/8. |
| 3 | `.\Makefile.ps1 config` ; `config-test` | both render, exit 0. |
| 4 | production and base+override compose renders | both exit 0; parsed: `logging: local 10m×3` on the seven base services (+`frontend` in the override), `UPLOAD__DATA_VOLUME_BUDGET_BYTES=53687091200` on app+rq-worker, `LOGGING__FILE_MAX_BYTES=10485760` on app/rq-worker/queue-metrics. Renders at `compose-production-r3.txt` / `compose-base-override-r3.txt`. |
| 5 | `.\Makefile.ps1 roadmap-check` | **0 fail, 57 warn, exit 0**. |
| 6 | `uv run --no-sync ruff check` on the four touched Python files | `All checks passed!` (exit 0). |
| 7 | `git show --stat 576c96c8` | 6 paths, all attributable to R-1/R-3/R-4 and the R-2/AV-2 recording; nothing unrelated. |

**Independent runtime check (Tech Lead).** With a volume lock **really held** by another thread, `ensure_usable_counter` returns after the 10 s lock timeout, records `budget_probe_failures += 1` and does **not** raise (`repro_r1_real_hold.py`). Combined with the container test (probe and locked writer both contended → `AppException` `UPLOAD_STORAGE_UNAVAILABLE`), the busy lock maps to the retryable 503 rather than a raw `RuntimeError`/500.

## R6.2 Disposition of the residual findings

| Finding | Disposition | Evidence |
| --- | --- | --- |
| **R-1** probe lock timeout escaped as a raw 500 | **CLOSED** | `staging_capacity.py:955-976`: the serialized `counter_is_usable` read and the baseline walk are both inside the `try` that catches `VolumeLockTimeout`/`OSError`, records the probe failure and returns; the log text states the caller proceeds to its locked decision. `test_a_busy_lock_probe_is_a_probe_failure_not_a_raw_timeout` (direct probe) and `test_a_busy_probe_lock_maps_to_the_retryable_refusal` (probe + locked writer → 503) cover both halves; the budget-disabled busy-lock tests are unchanged and green. Real contention verified independently. |
| **R-3** health wording | **CLOSED** | `docs/05-health/health-api.md:271` now says `budget_reserved_bytes` is the reservation held by the last **decision**, and that a measurement updates `staged_bytes`/`budget_bytes` while preserving it — matching `record_measurement` (`staging_capacity.py:314-328`). |
| **R-4** namespace test strength | **CLOSED** | `test_pressure_pass_never_enters_a_managed_namespace` records every `os.scandir` path the pressure pass opens and asserts none has `batches` in its parts, in addition to the survival assertion. A regression that scans `batches/` now fails. |
| **R-2** safe over-count on a failed `_finish` | **ACCEPTED ADVISORY** | Recorded in plan 95 §8 item 6: the one-shot handoff can leave removed bytes undecremented if `_finish` fails after the handoff; the next tick's measurement heals it and the counter never under-counts from this path. No code change, as agreed. |
| **AV-2** pressure cursor | **ACCEPTED ADVISORY** | Plan 95 §8 item 6 and `file-cleanup.md:552-560`: the bounded pass re-scans and a young prefix can delay progress until it ages out; owned by the cleanup lane (a durable cursor would be a new bookkeeping artefact). Not a G-354 blocker. |

## R6.3 Final closure

| Item | State |
| --- | --- |
| Task 353 | **Accepted with advisories** (AV-6, AV-7), unchanged. |
| Task 354 | **ACCEPTED WITH ADVISORIES** at `576c96c8`: R-1, R-3, R-4 closed; R-2 and AV-2 are the only accepted advisories; no new finding. |
| G-354 | **PASSED** on the final gate set (suites 693/5, config-check clean, both config renders, both compose renders with the required blocks and projections, roadmap-check 0 fail/57 warn, ruff clean, task moves and digest intact, commit scope clean). |
| G-361 | **Separate**, owner codex; it verifies 353/354 on one disposable stack and should carry R-2, the AV-2 limitation and the four §5 scenarios as named checks. |
| Milestone TRR-02 | **Remains `in-progress`**; no status was written by this review. |
| Evidence labels | Gates: runtime on this host/container lane. Revalidation: static diff/test/doc review plus one real-contention runtime check of the probe timeout. |
