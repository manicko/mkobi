# Task 282 — joint ingestion release validation (PA-ING-06)

| Field | Value |
| --- | --- |
| Task | `.ai/tasks/done/282-validate-joint-ingestion-release_DONE.yaml` (moved from `todo/` unmodified; SHA-256 of the moved file `6168e2e18b3501d2c6f8009232e28852dc6d91d8220e06b9e58b9f3501b6ab12`) |
| Milestone | PA-ING-06 |
| Executor | DeepSeek V4.1 Flash |
| Verification owner | Codex (this report is a hand-off, not an acceptance) |
| Date | 2026-12-11 |
| Working tree | `C:\py_dev\mkobi\.worktrees\cosmic-eagle`, HEAD `92d8b843` (`chore(tasks): separate gate 282 from the PA-ING-06 milestone inputs`) |
| Verdict | **PASS** on all four verification steps and all five pass criteria |

**Scope statement.** This task is a gate. No source, test, configuration or documentation file was
changed by it. The only two tracked paths in the commit are this report and the task file moved from
`todo/` to `done/`.

**What passing this gate does *not* mean.** Passing task 282 accepts neither PA-ING-06 nor the
production staging reserve value. `X-3` (plan 11's capacity measurements, PERF-208/PERF-209, which
supply the reserve derivation) and `X-8` (the maintainer's operations reserve value) remain
outstanding, mandatory inputs to *milestone* acceptance, per `.ai/roadmap.yaml` PA-ING-06
`accepts_when` ("Container and constrained-volume acceptance passes with plan 10 and plan 11") and
the plan 86 rows `X-3`/`X-8`. Nothing in this report discharges, waives or closes them. The 4 GiB
reserve exercised below is the base default the deployed shape carries today
(`docker/docker-compose.yml:301`), not a derived production value.

---

## 1. Effective configuration

Rendered with the lane's own compose invocation (commands in §2) and cross-checked against what the
containers actually ran; the runtime row is the authoritative one for the non-root/read-only claims.

| Fact | Value | Source |
| --- | --- | --- |
| Compose files | `docker/docker-compose.yml` + `docker/docker-compose.acceptance.yml`, `--profile production` (plus `--profile acceptance` when the runner is created) | `Makefile.ps1` `$AcceptanceCompose` |
| Project | `mkobi-acceptance-cosmic-eagle-97a59c66` (worktree-derived; not `mkobi`) | preflight output |
| Image tag | `acceptance-mkobi-cosmic-eagle-97a59c66` (distinct from the development tag `local-mkobi-cosmic-eagle-97a59c66`) | preflight output |
| Build target | `prod` for `app` and `migrate` (`config` render, `target: prod`); `rq-worker`, `queue-metrics` and `nginx` reuse the `prod` artefacts; the runner is the Dockerfile `test` stage | `docker/docker-compose.acceptance.yml`, render |
| Non-root | Runtime `user=app` on `app`, `rq-worker`, `queue-metrics`; image `Config.User=app` (`docker/Dockerfile:269`, `FROM prod-base AS prod`); lane verification measured `euid=100` inside both `app` and `rq-worker` | runtime evidence, `euid` facts |
| Read-only root filesystem | Runtime `read_only_rootfs=true` for `app`, `rq-worker`, `queue-metrics`, `nginx` (and the runner); `false` for the two stateful services `db` and `redis`, which is the base file's own definition | runtime evidence |
| Edge network | Derived from the worktree seed: `EDGE_SUBNET=172.31.39.0/24`, `NGINX_EDGE_IP=172.31.39.10`; `FORWARDED_ALLOW_IPS=172.31.39.10` on `app`; no overlap with any of the 11–12 Docker networks on the host | preflight, render, runtime |
| Edge ports | Docker-assigned dynamic loopback ports per run (443/80 → e.g. `127.0.0.1:50881`/`50880`, `55890`/`55891`, `60447`/`60448`, `60487`/`60488`); no fixed host port claimed | runtime evidence |
| Parser spool | `UPLOAD__SPOOL_PARSER_SLOTS=2`, `UPLOAD__SPOOL_CAPACITY_BYTES=268435456`, `TMPDIR`/`UPLOAD__SPOOL_DIR=/run/mkobi-upload-spool` as a 256 MiB tmpfs (`size=268435456,uid=100,gid=101,mode=0700`) | render (`docker-compose.yml:245,252,256,164`) |
| Staging reserve — live | `MKOBI_ACCEPTANCE_STAGING_RESERVE_BYTES=4294967296` (4 GiB), forwarded as `UPLOAD__DATA_VOLUME_RESERVE_BYTES` to **both** `app` and `rq-worker` | render, run log |
| Staging reserve — constrained | `33554432` (32 MiB, positive and strictly below the bound), forwarded to both services | run log |
| Bounded staging volume | external named volume `mkobi-cosmic-eagle-97a59c66-acceptance-staging`, `tmpfs`, `size=134217728` (128 MiB), `uid=100,gid=101,mode=0700`, label `com.mkobi.acceptance.worktree=mkobi-acceptance-cosmic-eagle-97a59c66`; in the **constrained** configuration it is mounted at `/app/data/tmp_uploads` in `app`, `rq-worker` and the runner, while the **live** configuration mounts `acceptance_live_staging` at the same bucket instead | provisioning transcript |
| Live staging | `mkobi-acceptance-..._acceptance_live_staging` host-backed volume at the same bucket; filesystem total `1081101176832 B`, free `885456998400 B` at the module's first read | module log |
| Platformdirs | No platformdirs patch reaches the deployed shape: `app`/`rq-worker` receive only the compose-declared environment, and the residence module's third test makes `platformdirs.user_cache_dir` raise for the upload path and still passes | run log, module source |

---

## 2. Scenario inventory actually executed

Exact commands, in order, from `C:\py_dev\mkobi\.worktrees\cosmic-eagle`. `--no-build` was used
because the acceptance images are content-current with HEAD, which was verified rather than assumed:

* `mkobi/acceptance-runner:acceptance-mkobi-cosmic-eagle-97a59c66` — the image's
  `/app/tests/test_live_joint_upload_acceptance.py` and `/app/tests/test_constrained_volume_acceptance.py`
  sha256-match this worktree's files;
* `mkobi/app:acceptance-mkobi-cosmic-eagle-97a59c66` — `/app/src/mkobi/api/multipart_spool_slots.py`
  and `/app/src/mkobi/app.py` sha256-match this worktree;
* `git diff --stat 9a9fd14f..HEAD -- src tests docker frontend pyproject.toml` is empty.

| # | Command | Result |
| --- | --- | --- |
| A | `.\Makefile.ps1 test-acceptance --no-build --scenario joint-ingestion` | **6 passed**, lane exit 0 |
| B | `.\Makefile.ps1 test-acceptance --no-build --scenario joint-ingestion-constrained` | **5 passed**, lane exit 0 |
| C | `.\Makefile.ps1 test-acceptance --no-build tests/test_container_legacy_upload_residence.py` | **5 passed**, lane exit 0 |
| D | `.\Makefile.ps1 test-acceptance --no-build tests/test_constrained_volume_acceptance.py` | **5 passed**, lane exit 0 |
| E | `.\Makefile.ps1 test-select tests/test_container_legacy_upload_residence.py tests/test_staging_capacity.py` | **47 passed**, exit 0 |
| F | `.\.venv\Scripts\python.exe -m pytest tests/test_error_code_vocabulary_guards.py -q --no-cov` | **10 passed**, exit 0 |
| G | `npm --prefix frontend run test -- src/shared/types/__tests__/enums.test.ts src/features/upload/model/__tests__/errorMessages.test.ts` | **2 files / 43 tests passed**; vitest exit 1 only because a filtered run cannot meet the global coverage threshold (recorded, not a failure) |
| H | `docker compose ... --profile production --profile acceptance config` (render of §1) | exit 0 |

Scenario A runs exactly the six live node ids the dispatcher names
(`test_the_client_reaches_only_the_tls_edge`, `test_both_routes_accept_below_and_above_the_rollover`,
`test_accepted_uploads_reach_terminal_state_and_persist`,
`test_parser_slots_saturate_with_real_concurrency`,
`test_excess_admission_is_refused_with_retryable_problem`, `test_slots_and_resources_are_released`).

Scenario B runs exactly the five constrained node ids
(`test_the_client_reaches_only_the_tls_edge`,
`test_known_size_and_streamed_rejection_are_distinct`, `test_rejection_leaves_no_side_effects`,
`test_recovery_follows_capacity_return`, `test_constrained_mount_is_the_admission_filesystem`).

The task's `tests_to_run` also lists a module-path run of the joint module
(`test-acceptance tests/test_live_joint_upload_acceptance.py`). It was **not repeated** because
scenario A already executes that module's whole live subset through the same dispatcher (the
constrained-only tests are `skipif`-excluded by `MKOBI_ACCEPTANCE_STAGE_MODE=live`); repeating it
would reproduce A's transcript, not add evidence. This is a recorded equivalence, not a gap.

---

## 3. Resource limits and the measured envelope

The lane's published model, recorded by its own preflight: VM `3916 MiB`, declared service limits
`db 1024 + app 1024 + redis 256 + rq-worker 512 + queue-metrics 128 + nginx 128` plus a transient
unbounded `migrate` and the `1024 MiB` runner, declared reservations `1536 MiB + 512 MiB runner =
2048 MiB` (the start floor). The bounded staging bound is sized from measured headroom, 32–128 MiB,
`tmpfs`.

| Moment | Live container working set | Available | Decision |
| --- | --- | --- | --- |
| First attempt, 23:38 (manual samples 23:40–23:42: 1927–2040 MiB available) | 1886 MiB / 14 containers | **2030 MiB** | **Refused**: below the 2048 MiB floor; nothing built, started or removed (the staging headroom was −18 MiB, so the bounded scenario was refused too) |
| Scenario A | 1706 MiB / 11 containers | 2210 MiB | Admitted; bounded staging 128 MiB + 32 MiB reserve, headroom 162 MiB |
| Scenario B | 1655 MiB / 11 containers | 2261 MiB | Admitted; headroom 213 MiB |
| Scenario C | 1197 MiB / 11 containers | 2719 MiB | Admitted; headroom 671 MiB |
| Scenario D | 819 MiB / 7 containers | 3097 MiB | Admitted; headroom 1049 MiB |

No container belonging to another checkout, and no volume, network or image, was stopped, pruned or
altered by this gate. The first refusal is recorded rather than hidden: the host envelope is
marginal (the floor is 52 % of the VM), and the lane refuses *before* building or starting anything,
which is the behaviour task 367 designed. The refusing measurement was re-taken, not lowered; the
admitting measurement is the lane's own.

Host disk: 47.08 GiB free at the first admitting preflight, 45.46 GiB after the runs (above the
8 GiB floor throughout).

---

## 4. Measurement results

### 4.1 Multipart rollover (both routes, both sides)

The threshold is imported at runtime from the shipped parser, never hardcoded:
`MultiPartParser.spool_max_size = 1048576 B`. Payloads: **below = 524288 B** (half the threshold,
stays in memory), **above = 2097152 B** (twice the threshold, spooled to a real file).

| Route | Below the rollover | Above the rollover |
| --- | --- | --- |
| Legacy `POST /api/v1/upload/{dashboard_id}` | `201` → terminal `completed`; `processing_logs=1`, members `0`, aggregates `3`, served rows `3` | `201` → `completed`; `processing_logs=1`, members `0`, aggregates `3`, served rows `3` |
| Managed `POST .../ingestion-batches` + `PUT .../members/{id}` + `POST .../finalize` | member `200`, batch `completed`; `processing_logs=0`, members `1`, aggregates `8`, member state `["completed"]` | member `200`, batch `completed`; `processing_logs=0`, members `1`, aggregates `8`, member state `["completed"]` |

All four requests crossed the real nginx/TLS edge (`https://nginx`, certificate minted per run and
verified with `--cacert`); the module greps its own source to prove neither an in-process ASGI
transport nor an `app:8000` bypass exists.

### 4.2 Parser-slot occupancy (read from `/health/detailed`, never assumed)

Published at `components.stale_processing_reconciler.multipart_spool`:

| Field | Value |
| --- | --- |
| `slots` | **2** (the configured `UPLOAD__SPOOL_PARSER_SLOTS`) |
| `peak_in_use` before the burst (from the four accepted uploads) | 1 |
| `peak_in_use` after the burst | **2** — equal to `slots`, never above it |
| `in_use` after the burst and after the drain | 0 |
| `refusals` delta | 1, equal to the module's own ledger of slot refusals it saw |
| Requests per burst attempt | 3 (`slots + 1`), attempt 1 of a maximum of 8 |
| `in_use <= slots` on every read | Yes, asserted on every recorded read |

The whole-run peak is therefore **2 of the declared 2 slots, measured**: the burst drove real
concurrent admissions until the extra admission was refused, and the record shows the peak equal to
the bound rather than a claimed number. Counter continuity (`refusals`, `peak_in_use`, `sweep_count`,
`capacity.refusal_count` never decreasing) proves no process restart invalidated the run.

### 4.3 The excess-admission refusal (live)

The third concurrent admission of 256 KiB was refused while two held slots:

* status **503**
* `code` **`UPLOAD_STORAGE_UNAVAILABLE`**
* `type` **`https://api.mkobi.com/errors/upload_storage_unavailable`**
* `detail` `Upload storage cannot currently accept the upload: every multipart parser slot is in use. Retry after 30 seconds.`

This is the *slot* refusal, not the byte-reserve refusal: the detail names the parser slots and does
not contain "byte reserve" (asserted). The module asserts the code and type on the slot refusal and
asserts the `Retry-After` header value (> 0) on the capacity refusals of §4.5; the retry horizon
reaches the client in the detail text of the slot refusal and in the header of the capacity
refusals.

### 4.4 Release after success, refusal and a cancelled request

* after the burst and the accepted uploads: `in_use` returned to the baseline **0**;
* no retained partial anywhere under the staging bucket (`_retained_partials` empty; the accounting
  files `.staging_volume.lock`, `.staged_bytes`, `.staged_bytes.tmp` are excluded by the module's
  own contract, and no `users/` or `batches/` residue was found);
* the client-disconnect probe: a chunked upload was started and cancelled mid-body. **In this run the
  probe did not observe the slot held before the cancel** (`disconnect_held_observed=false`, the
  poll window is 5 s), so the assertion that stands is the one the module actually makes — `in_use`
  returned to the baseline and no partial remained after the cancelled request. A slot *observed*
  held and then released by a cancellation was not demonstrated by this run; recording it as
  observed would be false.

### 4.5 Constrained staging volume — effective capacity and the two refusal seams

The lane verified the volume with the real services before the module ran, and the module re-measured
it from its own process:

| Fact | Measured |
| --- | --- |
| Declared bound | `134217728 B` (128 MiB) |
| Filesystem-reported total at the bucket, `app` | `134217728 B` — equal to the bound |
| Filesystem-reported total at the bucket, `rq-worker` | `134217728 B` — equal to the bound |
| Device identity | `app` and `rq-worker` report the *same* `st_dev` (174 / 150 / 112 across the three runs) and a different one from `/app/data` (2096): the bound is a nested mount at the bucket, not the data-volume root |
| Writer identity | `euid=100` for both services |
| Shared file | written by `app`, read by `rq-worker` as `written-by-app` |
| Non-preflighting writer (lane probe) | real `ENOSPC` (errno 28) after writing `134205440 B`; `free_after=0` |
| Free space after the lane's probe was freed | `134205440 B` |
| Reserve | `33554432 B` (32 MiB), positive and strictly below the bound |

**Streamed (mid-write) refusal** — produced by two concurrent real uploads contending for
`8 MiB` of headroom in `_write_admitted_block`:

* status **503**, `code` **`UPLOAD_STORAGE_UNAVAILABLE`**, `type` `.../upload_storage_unavailable`,
  `Retry-After` present and `> 0` (asserted);
* `required = 1048576 B` — exactly one capacity block, and `< 6291462 B` (the declared part), which is
  what distinguishes the block seam from the known-size seam;
* `available = 33554432 B` before the refusal (< reserve + one block, asserted);
* the competing request was admitted (`201`) and its processing log reached `completed`.

**Managed known-size refusal** — `_preflight_member_capacity`, before any partial exists:

* status **503**, `code` **`UPLOAD_STORAGE_UNAVAILABLE`**, `type` `.../upload_storage_unavailable`;
* `required = 4194379 B` — equal to the declared member size (asserted), i.e. the preflight reserves
  the whole part rather than one block;
* batch status `admitting`, member states `('declared',)`, `batches/**/*.partial` empty.

The two seams are therefore distinguished by the byte arithmetic and the recorded seam name, not by a
flag or a substituted double.

### 4.6 Absence of side effects after each refusal

| Check | Result |
| --- | --- |
| Refused legacy dashboard: completed logs / batch members / aggregates | `0 / 0 / 0` |
| Refused legacy upload: retained partials under the staging bucket | `[]` |
| Reserve still held after the refusal | `available = 41934848 B >= reserve 33554432 B` |
| Refused managed member state | `('declared',)` — never `uploaded`/`failed` |
| Refused managed member: retained partials | `[]` |
| Refused managed dashboard: logs / members / aggregates | `0 / 1 / 0` (the batch row is the declared member, nothing was published) |
| Parser `in_use` after the refusals | `0` |

No stranded row and no retained partial appeared in any scenario. The module's partial scan
deliberately excludes the staging accounting files (`.staging_volume.lock`, `.staged_bytes`,
`.staged_bytes.tmp`), and no split lock identity was **observed**; that absence is derived from the
single lock path being fixed by construction — the one shared filesystem both services mount (same
device, same total) writes the same `.staging_volume.lock` — rather than asserted by a dedicated
check.

### 4.7 Recovery

Freeing the module's own filler (never app data, never another module's bytes) restored the path with
no manual repair and no restart:

* `available` after freeing: `134197248 B`, i.e. `>= reserve + 6291456 B`;
* a fresh legacy upload was accepted (`201`) and processed to `completed`, `processing_logs=1`,
  aggregates `3`;
* the occupancy record stayed continuous (`refusals`, `peak_in_use`, `sweep_count` never moved
  backwards) and `in_use` was unchanged across the recovery.

The independent lane also proved the same contract at the filesystem seam
(`tests/test_constrained_volume_acceptance.py`, 5 passed): the bound matches the declared value, the
`app` container's direct write hit `ENOSPC`, the module's own direct write hit `ENOSPC`, an ordinary
upload was refused with the retryable problem, and freeing space restored uploads without repair.

---

## 5. Pass criteria — evidence

| # | Criterion | Evidence | Verdict |
| --- | --- | --- | --- |
| 1 | Every verification step passes on the base production path | Steps 1–3 ran through `test-acceptance` against `docker/docker-compose.yml` under `--profile production` (§1, §2); step 4 is the reuse record (§7). Runtime inspection shows `user=app`, `read_only_rootfs=true`, prod targets; all four runs exited 0 | **Pass** |
| 2 | No retained partial, stranded row or split lock identity in any scenario | §4.4, §4.6: `_retained_partials` empty after the burst, the disconnect and both refusals; refused dashboards `0/0/0`; managed member `declared` with no partial; one shared filesystem (`st_dev` equal for `app` and `rq-worker`, different from `/app/data`) | **Pass** |
| 3 | The published frontend error code and the API problem schema agree on `UPLOAD_STORAGE_UNAVAILABLE` | Backend guard `tests/test_error_code_vocabulary_guards.py::TestUploadStorageUnavailableContract` (503 status + stable title) — **10 passed** (job F). Frontend: `frontend/src/shared/types/enums.ts:171` + `frontend/src/shared/types/__tests__/enums.test.ts:437`, and `frontend/src/features/upload/model/errorMessages.ts:24` + its test at `frontend/src/features/upload/model/__tests__/errorMessages.test.ts:24` — **2 files / 43 tests passed** (job G). OpenAPI/generated client: `.ai/context/openapi.json:3476` (enum member) with the 503 + `Retry-After` response at `:12554-12562`, `frontend/src/shared/api/generated/api.ts:2156`. Live: the observed 503s in §4.3 and §4.5 carry exactly that code and `https://api.mkobi.com/errors/upload_storage_unavailable` | **Pass** |
| 4 | `tests/test_container_legacy_upload_residence.py` exists, is exercised through this lane, and fails if the per-user residence is wrong | The module is in the tree (5 tests) and ran **through the acceptance lane**, job C: 5 passed against the production-shaped stack. Red-run evidence (the deliberately wrong residence repointed at the platformdirs base, failing on the residence assertion) is recorded at `.ai/tasks/done/318-cover-container-upload-residence_DONE.yaml` (`acceptance_note`, under "The red run with `_configured_users_root` repointed at the platformdirs base failed on the residence assertion"). Component regression also green at its own level, job E: 47 passed including the module's five | **Pass** |
| 5 | The independent spool stays within the declared `spool_parser_slots` for the whole run, measured; an over-capacity admission returns the documented retryable problem | §4.2/§4.3: `slots=2`, measured `peak_in_use=2`, `in_use <= slots` on every read, `refusals` delta 1 = the module's ledger; the excess admission returned 503 `UPLOAD_STORAGE_UNAVAILABLE` with the parser-slot reason. The spool's byte envelope is bounded separately at startup (`spool_capacity_bytes=268435456` tmpfs, validated by `UploadSettings.validate_spool_capacity`); the *count* bound is what was measured here | **Pass** |

---

## 6. Scenarios that could not run

None of the required tests_to_run scenarios is unverified. Two things were not run and are recorded
so nobody reads an absence as a pass:

| Not run | Reason | Owner |
| --- | --- | --- |
| Module-path repeat of the joint module (`test-acceptance tests/test_live_joint_upload_acceptance.py`) | Its live subset is exactly scenario A's six node ids; the run would duplicate A's transcript. Recorded as an equivalence, not a weakening | Tech Lead, if a literal transcript is required |
| `tests/test_container_legacy_upload_residence.py` exercised at an *incorrect* residence inside this gate (a deliberate red run) | The red run is diagnostic evidence owned by task 318 and cannot be produced by a gate without editing the module or the harness; it is cited from the 318 acceptance record instead | Task 318's record (already accepted) |

---

## 7. Reuse of task 271's lifecycle evidence

Verification step 4 is a *reuse* instruction; the lifecycle scenarios were **not** repeated.

* **Fixture identity.** The acceptance fixture is the production-shaped base stack started by the
  lane: project `mkobi-acceptance-cosmic-eagle-97a59c66`, base `docker/docker-compose.yml` under
  `--profile production`, PostgreSQL `postgres:18-bookworm@sha256:3725f4e2499eef5134592b3b4ab79a543ed7f8e533b05b5b637af926630f6650`,
  Redis `redis:7.4-alpine@sha256:858f009f9709ce576febc734aa78b8f6d624b82571f9ddb6bda4377c833b3499`,
  edge `172.31.39.0/24` with `NGINX_EDGE_IP=172.31.39.10`, real RQ worker (`rq-worker`, `user=app`,
  `read_only_rootfs=true`).
* **Revisions.** Tree `92d8b843`; `app`/`queue-metrics` image
  `sha256:1e547f565c2c0e1a88918e43154ad127b2907af42be34219343bd1745322ba94`,
  `rq-worker` image `sha256:2bea1ce395b080bc6793a1a5450575b3e26130863e50da8d178210a5f94571b8`,
  `nginx` image `sha256:2eef6b8dd95dc7c4c58f649aa08661d835774b890412e0fd29759bb3651d108a`, runner image
  `mkobi/acceptance-runner:acceptance-mkobi-cosmic-eagle-97a59c66` (Dockerfile `test` stage,
  `/app/tests` sha256-equal to this tree).
* **Reserve value.** `4294967296 B` (4 GiB) in the live configuration, forwarded to `app` and
  `rq-worker`; `33554432 B` (32 MiB) in the constrained configuration. **Neither is an accepted
  production value** — see the scope statement.
* **Receipts.**
  - `.ai/tasks/done/271-verify-legacy-delivery-lifecycle_DONE.yaml` — the accepted record,
    `acceptance_note` and its `record_correction`.
  - `.ai/plans/86-ingestion-artifacts-execution-plan.md:944` — the surviving B07 "Accepted with
    fixes" line (33 lifecycle tests plus focused suites green on PostgreSQL and real Redis/RQ).
  - `tests/test_legacy_delivery_acceptance.py` — `TestDefiniteRefusalIsCompensated`,
    `TestAmbiguousDeliveryIsRetained`, `TestAdmissionGateBeforeAcceptance`, `TestRowLockDiscipline`.
  - `tests/test_legacy_delivery_claim.py` — `TestConditionalStatusTransition`, `TestWorkerClaim`,
    `TestProductionPolicyPrecedesTheClaim`.
  - `tests/test_legacy_delivery_settlement.py` — `TestInertWithoutACohort`,
    `TestSettlementOfAbandonedRows`, `TestSurvivingDeliveriesAreLeftAlone`,
    `TestClaimAndSettlementRace`, `TestCandidateScan`, `TestSettlementCounters`.

  Cited by path and named class, never by commit id: the history was rebased and the ids the original
  record cites do not resolve against this tree.

What this gate *did* observe live, in its own scenarios, is the delivery half of the same invariant:
every accepted legacy upload reached a terminal `completed` state with exactly one processing log and
its persisted aggregates, the managed path reached `completed` with one member and no legacy log, and
no refused upload left a row (§4.1, §4.6). That is corroboration of 271's invariant in the deployed
shape, not a re-run of its scenarios.

---

## 8. Cleanup and inventories

Every acceptance container, network, volume, secret and TLS artefact was removed after the runs, and
verified by inventory afterwards:

* containers `name=mkobi-acceptance` → none;
* volumes and networks matching `acceptance` → none (the external bounded staging volume
  `mkobi-cosmic-eagle-97a59c66-acceptance-staging` is removed by the lane's own labelled cleanup);
* `docker/secrets/` reduced to its pre-run contents (`test_redis_password`, `test-redis.conf`);
  `acceptance.env`, `acceptance-tls/`, `acceptance-staging-probe.json`, `acceptance-redis.conf` and
  `acceptance_redis_password` were removed after the last run;
* this checkout's own `test-select` stack was torn down with `.\Makefile.ps1 test-down`; its
  persistent test DB/Redis volumes pre-existed the gate and were left untouched;
* other checkouts' stacks (`mkobi-neon-pixel-926ae853-*`, `mkobi-gentle-planet-f484d788-*`,
  `mkobi-test-gentle-planet-f484d788-*`, `mkobi-*`) were never stopped, and no volume, network or
  image outside this checkout's acceptance identity was removed.

`git status` after the gate showed only the two pre-existing, content-empty stat differences in
`docs/06-backend/configuration.md` and `docs/99-reference/configuration-reference.md`, which this
task did not stage or alter.

---

## 9. Rejected alternatives (recorded so the choices are auditable)

1. **Substituting an in-process module for a live scenario.** Rejected. `tests/test_staging_capacity.py`
   replaces `shutil.disk_usage` with a fixed value and proves byte arithmetic, not a constrained
   filesystem (finding F1b); the residence module patches `get_config` and never crosses nginx or TLS
   (task 367 completion note). Both were kept as regression at their own level (jobs C, E) and the
   acceptance evidence comes from the live scenarios (jobs A, B).
2. **Building fresh images instead of `--no-build`.** Rejected after content verification: the
   acceptance images already contain this tree's `src` and `tests` byte for byte, so a rebuild would
   spend host memory and ~8 GiB of disk reproducing the same artefact.
3. **Raising the constrained bound until a successful managed upload fits.** Rejected (task 372's
   recorded reasoning): the worker reserves `managed_batch.max_intermediate_bytes` above the reserve,
   so a bound that admits a managed batch is no longer a constrained volume; no criterion asks a
   successful managed upload to run there, because a refused upload never reaches the worker.
4. **Lowering the lane's 2048 MiB start floor when the first preflight refused.** Not done. The
   refusing measurement is preserved verbatim in §3 and the measurement was re-taken instead; the
   admitting run is the lane's own gate, not an exception.

---

## 10. Residual observations for the reviewing owner (not acceptance grounds)

* The host envelope is marginal: the 2048 MiB floor is 52 % of the 3916 MiB VM, and the first
  preflight of this gate refused by 18 MiB while other checkouts were resident. The gate is only
  reproducible while ~2.1 GiB of the Docker VM is free.
* The live reserve exercised is the 4 GiB base default. It is **not** derived and **not** accepted by
  this gate (`X-3`/`X-8`).
* `disconnect_held_observed=false`: the cancellation path asserted release-to-baseline and no partial,
  but a slot observed *held* and then released by a client cancellation was not demonstrated in this
  run.
* A rule that a slot refusal must also assert the `Retry-After` **header** (rather than the retry
  horizon in the problem detail) is a test-scope question for the module's owner, not a defect found
  here: the 503 body is the documented problem, and the header is asserted on the capacity refusals.

---

## 11. `known_observations:`

Appended 2026-12-12 by the batch rework pass acting on the validator's finding 5
(`.ai/tmp/validate-batch-367-372.md` section 1). These entries are observations, **not** passes: no
criterion in section 5 rests on either of them, and none of the five criteria depends on the full
suite.

```yaml
known_observations:
  - id: full-suite-non-run
    date: '2026-12-12'
    artifact: '.ai/tasks/done/367-establish-production-acceptance-lane_DONE.yaml (tests_to_run)'
    observation: >-
      Task 367's `tests_to_run` names `.\Makefile.ps1 test`, but no artifact recorded either a
      run or a non-run of that suite. During 367 the suite hung on
      `tests/test_data_worker.py::TestReconcilerLoop::test_shutdown_waits_for_the_offloaded_sweep_before_the_lease_is_released`
      and was stopped; the isolated re-run of that class was `16 passed`. The root cause: the
      reconciler runs with `interval_seconds=0`, so it spins when cancellation is not delivered,
      and the test's `finally: await task` waits on an uncancelled spinning loop when the sweep
      never started.
    status: >-
      Not a pass. Neither a full-suite green run nor a completed full-suite non-run is claimed;
      the isolated class re-run is the only green evidence and it is narrower than the command
      listed.
    owner: >-
      The `tests/test_data_worker.py` reconciler-loop test owner - a latent test-robustness
      defect outside the 367-372 batch (the test cannot distinguish "the sweep never started" from
      "cancellation was never delivered"). Gate 282's criteria are unaffected.
```

---

## 12. record_notes:

What a reader cannot reconstruct from Git alone about how this batch's task files reached `done/`:

- **Four tasks moved byte-identical** to `done/` — 369, 371, 368, 282. Their `todo/` and `done/`
  blobs are the same object, so the recorded text is the planned text.
- **Two tasks moved with dated, attributed amendments included in the move commit** — 367 (the
  allocation decision: dynamic loopback host ports, seed-derived edge subnet, Git-bundled OpenSSL,
  build inputs, memory-quiet window) and 370 (task 369's `go-with-changes` adjustments A1-A7). Each
  amendment is recorded inside the file and is visible in the diff from `a5094139`; the move commit
  carries the amended bytes, not the planned bytes.
- **372 was added at delivery**, not planned: it was never committed to `todo/`, and `9a9fd14f`
  introduces the `done/` file as a new path. See its `provenance_note`.

This corrects the earlier over-broad statement that all six moved unchanged: four moved
byte-identical, two moved with their dated amendments, and 372 was authored at delivery.

---

## Re-run at b6d24d8e (2026-12-12)

**Why this section exists.** The original evidence above was produced at `3a57bf45`.
`287d7c4d` then changed the acceptance lane (`-StageMode` gating: the live configuration no longer
provisions or headroom-gates a bounded staging volume). This section records execution of the
changed lane at HEAD; no criterion in §5 changed.

### Configuration

| Fact | Value |
| --- | --- |
| HEAD | `b6d24d8e` |
| Docker VM | 3916 MiB |
| Live container working set | 1629–1652 MiB over 15 containers (no sibling stack stopped) |
| Available for the stack | 2264–2287 MiB against the 2048 MiB floor |
| Edge subnet | `172.31.39.0/24` |
| Edge address | `172.31.39.10` |
| TLS | by `C:\Program Files\Git\usr\bin\openssl.exe` (OpenSSL 3.5.4) |
| Pinned base image | present locally |
| apt/PyPI/npm | reachable (HTTP 200) |

### Run 1 — residence module

| Field | Value |
| --- | --- |
| Command | `.\Makefile.ps1 test-acceptance --no-build tests/test_container_legacy_upload_residence.py` |
| Result | `5 passed in 9.62s`, exit 0 |
| Lane staging configuration | **constrained** (128 MiB bound, 32 MiB reserve) |
| Runtime | `user=app`; `read_only_rootfs=true` for app/rq-worker/queue-metrics; `FORWARDED_ALLOW_IPS=172.31.39.10`; bounded volume total 134217728 B shared by app and rq-worker (same device, different from `/app/data`); real `ENOSPC` from the in-app non-preflighting write (`errno=28`, `euid=100`) |

### Run 2 — live configuration

| Field | Value |
| --- | --- |
| Command | `.\Makefile.ps1 test-acceptance --scenario joint-ingestion` |
| Result | `6 passed in 26.79s`, exit 0 |
| Preflight staging line | `Staging configuration: live, the default app_data bucket (no bounded volume is provisioned or mounted)` |
| `Bounded staging volume` line | **not** printed |
| Live staging volume | the run created and removed `mkobi-acceptance-cosmic-eagle-97a59c66_acceptance_live_staging` by compose rather than provisioning a tmpfs — the behaviour the rework introduced and the reason this re-run was required |
| Images | rebuilt from the `prod` targets at 00:50:15 because that invocation ran without `--no-build` |

Measured in run 2:

* rollover threshold 1048576, below 524288, above 2097152;
* legacy below/above `201/completed` with `logs=1 members=0 aggregates=3` each;
* managed below/above `200/completed` with `logs=0 members=1 aggregates=8` each;
* saturation: `slots=2`, `baseline_peak=1`, `final_peak=2`, `attempts=1`,
  `requests_per_attempt=3`, module refusals 1, `delta_refusals=1`;
* excess admission: `503`, `code=UPLOAD_STORAGE_UNAVAILABLE`,
  `type=https://api.mkobi.com/errors/upload_storage_unavailable`, detail "Upload storage cannot
  currently accept the upload: every multipart parser slot is in use. Retry after 30 seconds.";
* release: `baseline=0 drained=0 partials=[] disconnect_released=0`.

### Run 3 — constrained configuration

| Field | Value |
| --- | --- |
| Command | `.\Makefile.ps1 test-acceptance --no-build --scenario joint-ingestion-constrained` |
| Result | `5 passed in 16.01s`, exit 0 |
| Preflight staging line | printed the bounded volume: tmpfs 128 MiB bound, positive reserve 32 MiB |
| Lane state | `mode=constrained total=134217728 bound=134217728 reserve=33554432 free=134205440` |

The two rejection paths were distinct:

* streamed `seam=_write_admitted_block required=1048576`;
* managed known-size `seam=_preflight_member_capacity required=4194379`, member state `declared`,
  no partial, and a competing upload completed `201`.

Rejection side effects: legacy `logs=0 members=0 aggregates=0 retained=[]`, managed
`states=('declared',) partials=[] aggregates=0 in_use=0`.

Recovery after freeing capacity: `201`, `final=completed`, `logs=1`, `aggregates=3`, counters
continuous `(0, 2, 1)`.

Constrained mount: `path=/app/data/tmp_uploads total=134217728 observed_free=34603008
module_free=34603008 app_device=237 worker_device=237 shared=written-by-app`.

### Cleanup

After each run: no acceptance containers, networks or volumes remained; the bounded volume was
removed after the label assertion; `acceptance_live_staging` was removed by compose.

### Unverified

None — all three required executions ran. Correction on record: a **joint-module** path run selects
**live** (the module decides), while any **other** module path (e.g.
`tests/test_container_legacy_upload_residence.py`) defaults to the **constrained** configuration —
which is what Run 1 showed. The earlier assumption that any module path implies live was wrong.

**Scope, repeated from the report's opening.** Passing this gate accepts neither PA-ING-06 nor the
production reserve value; `X-3` (including PERF-208/PERF-209) and `X-8` remain outstanding inputs to
milestone acceptance.
