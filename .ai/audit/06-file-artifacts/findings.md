---
phase: "06"
phase_name: "file-artifacts"
id_prefix: "ART"
mode: "problems-only"
report_status: "draft"
severity_taxonomy: ".kilo/commands/audit/phases/06-audit-file-artifacts.md#severity-taxonomy"
code_ref: "d7ff8516"
---

# Audit Findings — FILE-ARTIFACTS

## Summary

Four problems were found. Two are severe: in the deployment the project actually ships, an ordinary
(non-packaged) data upload cannot be stored at all, and an upload that failed after being accepted can
stay "queued" forever with no file and nobody able to notice. The other two are slower operational
leaks: every managed import leaves one small piece of state behind that nothing ever removes, and
nothing caps how much disk the shared artefact area may consume, while the documented capacity figure
counts only one of the two kinds of import.

## Scope

**Examined:** accepted-upload staging, naming and storage (legacy `/upload` path and managed ingestion
batch path), the stale-file sweep and its two topologies, the managed-batch staging/cleanup namespace,
reconciliation between `processing_logs`/`ingestion_batches` and on-disk artefacts, the Redis one-time
temporary-password store, and the served frontend bundle (mount predicate, SPA fallback, health
component). Container-level residence was probed against the locally built production images.

**Tools:** `rg`, `docker run` (locally built `mkobi/app` and `mkobi/rq-worker` images), `git ls-files`,
`git rev-parse`.

**Not verified:** no full-stack HTTP reproduction of the upload rejection (no database, Redis and
seeded editor were started); the sweep and reconciliation loops were not executed end to end; no Linux
host run of `platformdirs` outside a container; the aggregate project gates were not re-run, because
this phase changes no code and its findings are static or container-observed. The report states each
such limit where it bears on a finding, and the container probe is recorded in Appendix B.

## Findings

| ID | Severity | Anchor | Title |
|---|---|---|---|
| ART-201 | HIGH | `utils/file_utils.py::get_user_temp_dir` | Legacy upload stage is anchored on an uncreatable, unshared per-user cache tree — every non-managed upload fails |
| ART-202 | HIGH | `services/file_processing.py::process_upload_with_session` | A committed `QUEUED` row whose input never materialises is neither reclaimed nor detected; status reports "queued" indefinitely |
| ART-203 | MEDIUM | `utils/batch_staging.py::BatchStaging.namespace_lock` | One lock file per managed batch is created outside the cleanup namespace and is never reclaimed |
| ART-204 | MEDIUM | `api/routes/upload.py::upload_file_endpoint` | No byte bound on the artefact area; batch staging is uncounted in the budget and the pre-accept check this phase owns does not exist |

#### ART-201 — [HIGH] Legacy upload stage is anchored on an uncreatable, unshared per-user cache tree — every non-managed upload fails

**Anchor:** `utils/file_utils.py::get_user_temp_dir`
**Anchor:** `api/routes/upload.py::upload_file_endpoint`
**Anchor:** `services/file_processing.py::process_upload_with_session`
**Anchor:** `services/file_cleanup.py::cleanup_stale_temp_files`
**Disambiguator:** `"user_cache_dir"`
**Checked:** ran
**Why this band:** the admitted artefact has no residence at all in the shipped topology, so the
primary upload path for every non-packaged dashboard fails for every caller — a correctness failure
with no self-healing path (HIGH). Not CRITICAL: nothing is exposed or destroyed; the refused bytes never
land and the data store is untouched.
**Problem:** `get_user_temp_dir` resolves the in-flight and accepted-file area from
`platformdirs.user_cache_dir("mkobi", appauthor=False)`. That path is `~/.cache/mkobi/uploads/<user_id>`
on Linux, where `~` is the process home. Both shipped service images run as the Debian system user
`app`, whose home is `/nonexistent`, so the directory is `/nonexistent/.cache/...`; it does not exist,
the account cannot create `/nonexistent`, and the production `app` service additionally runs with a
read-only root filesystem. The same function is called twice on the accepting path — to create the
staging file and to compute the final name after validation — so the failure precedes any row, job or
response success. Independently of permissions, only `/app/data` is a volume shared by the `app` and
`rq-worker` containers; the cache tree is per-container, so even a writable home would leave the worker
unable to open the file the producing process named.
**Repro:** (1) `docker run --rm --entrypoint python mkobi/app:<built> -c "import os,platformdirs; print(os.environ.get('HOME'), platformdirs.user_cache_dir('mkobi', appauthor=False))"` → `HOME=/nonexistent`, cache `/nonexistent/.cache/mkobi`. (2) the same image, `--entrypoint python -c "from mkobi.utils.file_utils import get_user_temp_dir; get_user_temp_dir('<uuid>')"` → `PermissionError: [Errno 13] Permission denied: '/nonexistent'`; in the `rq-worker` image under `--read-only` the same call → `OSError: [Errno 30] Read-only file system: '/nonexistent'`. (3) the route then hits its blanket handler and answers `500 INTERNAL_ERROR`.
**Impact:** sellers/editors cannot import data into any dashboard that is not package-managed; the
frontend's legacy uploader (`features/upload/api/uploadApi.ts`) receives 500 for every attempt. The
maintainer cannot see it in CI because the test harness replaces `platformdirs.user_cache_dir` with a
writable temporary root for the whole session, and the test compose tier sets `HOME: /tmp`, so the
production residence is exercised by no test.
**Root cause:** the accepted artefact's residence was moved to `platformdirs` (TOPO-109/111) without a
settings-controlled root, while every other writable path was deliberately pinned to the `app_data`
volume (`UPLOAD__TEMP_DIR`). Nothing joins the two decisions.
**Fix:** give the per-user tree an explicit, settings-owned, shared root (for example
`UploadSettings.temp_dir` joined with `users/<user_id>`) and read it from one helper that
`get_user_temp_dir`, `cleanup_stale_temp_files` and `process_upload_with_session` all consume; the
root must be under the mounted volume, not under the process home. The sweep's per-user base is
currently a second inline `platformdirs` call and must move with it, or abandoned files become
unreachable by the only reclaimer (see ART-202).
**Verify:** new test needed: `test_legacy_upload_residence_is_writable_and_shared_in_container_image`
(the residency predicate, run against the built image rather than monkeypatched `platformdirs`).
**Related:** ART-202, ART-204
**Blocking tests:** `tests/conftest.py::_configure_upload_staging_isolation` patches
`platformdirs.user_cache_dir` for the whole session; `tests/test_streaming_size_limit.py`,
`tests/test_e2e_upload.py`, `tests/test_data_service.py` and `tests/test_upload_api.py` all patch
`get_user_temp_dir`. Those must stay green and do not prove the residence.

**Evidence — container probe of the shipped production image** *(supports: "the per-user tree resolves under a home that does not exist")*:
```text
$ docker run --rm --entrypoint python mkobi/app:codex-c01-233-dec05 -c "import os, platformdirs; print('HOME=', os.environ.get('HOME')); print('expanduser=', os.path.expanduser('~')); print('cache=', platformdirs.user_cache_dir('mkobi', appauthor=False)); import pwd; p=pwd.getpwuid(os.getuid()); print('pw_dir=', p.pw_dir, 'user=', p.pw_name)"
HOME= /nonexistent
expanduser= /nonexistent
cache= /nonexistent/.cache/mkobi
pw_dir= /nonexistent user= app
```

**Evidence — the helper cannot create the tree in either image** *(supports: "the accepting path fails before any row exists")*:
```text
$ docker run --rm --entrypoint python mkobi/app:codex-c01-233-dec05 -c "from mkobi.utils.file_utils import get_user_temp_dir; print(get_user_temp_dir('11111111-1111-1111-1111-111111111111'))"
...
FileNotFoundError: [Errno 2] No such file or directory: '/nonexistent/.cache/mkobi/uploads'
...
PermissionError: [Errno 13] Permission denied: '/nonexistent'

$ docker run --rm --read-only --entrypoint python mkobi/rq-worker:codex-c01-233-dec05 -c "... get_user_temp_dir('2222...')"
OSError: [Errno 30] Read-only file system: '/nonexistent'
```

**Evidence — only `/app/data` is shared; the cache tree is not, and both call sites use it** *(supports: "the consumer container cannot see the produced file")*:
```text
src/mkobi/utils/file_utils.py:27:    cache_dir = Path(platformdirs.user_cache_dir("mkobi", appauthor=False))
src/mkobi/utils/file_utils.py:29:    temp_dir.mkdir(parents=True, exist_ok=True)
src/mkobi/api/routes/upload.py:234:        upload_dir = get_user_temp_dir(current_user.id)
src/mkobi/services/file_processing.py:191:    upload_dir = get_user_temp_dir(user_id)
docker/docker-compose.yml:239:      - app_data:/app/data
docker/docker-compose.yml:381:      - app_data:/app/data
docker/docker-compose.yml:107:      UPLOAD__TEMP_DIR: /app/data/tmp_uploads
docker/docker-compose.test.yml:156:      HOME: /tmp
```

#### ART-202 — [HIGH] A committed `QUEUED` row whose input never materialises is neither reclaimed nor detected; status reports "queued" indefinitely

**Anchor:** `services/file_processing.py::process_upload_with_session`
**Anchor:** `workers/data_worker.py::cleanup_stale_processing_logs`
**Anchor:** `workers/data_worker.py::mark_orphaned_uploaded_logs_failed`
**Anchor:** `services/data_service.py::get_processing_status`
**Disambiguator:** `"reclaimed by the orphan sweep"`
**Checked:** static
**Why this band:** a record names an artefact that is not there (or never was) and nothing detects it
in that direction, while the caller is told a pending state — the HIGH band's first and fourth
triggers. Not MEDIUM: there is no reader, no retry and no repair for the row, and the user-facing
answer is indistinguishable from normal queueing.
**Problem:** the accepting path commits `QUEUED` before moving the file and before enqueuing, and the
in-code justification claims "Both are reclaimed by the orphan sweep". No sweep reclaims a `QUEUED`
row. `cleanup_stale_processing_logs` updates only `PROCESSING` rows; `mark_orphaned_uploaded_logs_failed`
updates only the legacy `UPLOADED` status, which no live path writes. So an enqueue failure (the handler
unlinks the moved file and re-raises) or a process death between commit and move leaves a committed
`QUEUED` row with no file and no job, permanently. A second, more common route reaches the same state:
the job was accepted and the 201 returned, but the job is lost (worker SIGKILL before its status write,
or a broker restart before persistence); the row stays `QUEUED`, the 24-hour file sweep eventually
deletes the input, and `get_processing_status` keeps answering `status=queued`, `progress=0`, because
it reads only the row. Nothing ever reconciles the row against the queue or the filesystem.
**Repro:** static. (1) `process_upload_with_session` commits at `await db.commit()`, then
`file_path.replace(final_file_path)`, then `enqueue_processing_job`; on enqueue failure it calls
`final_file_path.unlink(missing_ok=True)` and re-raises, leaving the row at `QUEUED`. (2) the two
periodic row sweeps filter on `PROCESSING` and `UPLOADED` only (fence below). (3) `get_processing_status`
maps every non-`PROCESSING`, non-`COMPLETED` status to `progress=0`, so a lost job is reported exactly
like a queued one.
**Impact:** the uploader of a lost job sees a spinner that never resolves and cannot distinguish it
from "still queued"; an operator sees a phantom `QUEUED` row in the processing history forever and the
sweep totals never settle. Nothing can be done from the UI: there is no cancel or remove operation for a
legacy upload, so the record cannot even be withdrawn. In the shipped topology ART-201 fails earlier, so
the window is reached today in any environment whose process home is writable (a host run, the test
tier) and becomes the production window the moment ART-201 is fixed.
**Root cause:** the `QUEUED` state was introduced (TOPO-103) specifically so age alone would not fail a
legitimately queued row, but no complementary detector was added — the state has no liveness signal
(no persisted job id, no queue lookup), so the row cannot be told apart from an abandoned one, and the
surrounding comments and one cleanup document were not updated to say so.
**Fix:** add a reconciliation step for `QUEUED` rows keyed on evidence rather than age — make the
submission's broker identity deterministic from the log id (`enqueue_processing_job` already receives
`task_id`), look that identity up in the RQ registry and look the file up by the log id, and settle a row
whose job is absent and whose file is absent as `FAILED`; expose the settled count beside the existing
sweep counters. Correct the `process_upload_with_session` comment and the `file-cleanup.md` table row at
the same time.
**Verify:** new test needed: `test_queued_row_without_job_and_without_artefact_is_failed`
**Related:** ART-201, ART-204
**Blocking tests:** `tests/test_processing_logs.py::test_marker_shares_the_horizon_and_sweeps_only_its_own_status` plants a `QUEUED` row with no file and asserts it survives, and pins that age alone must not settle such a row; the fix must be absence-based and must distinguish "no job exists" from "job submitted moments ago", or that contract is broken. The SPEC row 3.45 residual `R-04-4` records this window as known; the code comment and `docs/03-processing/file-cleanup.md` contradict it and are the drift half of this finding.

**Evidence — the false reclamation claim in the code** *(supports: "the in-code justification is wrong")*:
```text
src/mkobi/services/file_processing.py:223:    # failure is the other direction: a failure between this commit and the move
src/mkobi/services/file_processing.py:224:    # leaves a committed QUEUED row with no file and no job, and a failure
src/mkobi/services/file_processing.py:225:    # between the move and the enqueue leaves a file with no job. Both are
src/mkobi/services/file_processing.py:226:    # reclaimed by the orphan sweep.
src/mkobi/services/file_processing.py:230:    # this point, so a move failure leaves a committed QUEUED row with no file;
src/mkobi/services/file_processing.py:231:    # the sweep reclaims it. No rollback is attempted here: the commit cannot be
```

**Evidence — no sweep selects a `QUEUED` row** *(supports: "nothing detects it in that direction")*:
```text
src/mkobi/workers/data_worker.py:504:                ProcessingLog.status == ProcessingStatus.PROCESSING,
src/mkobi/workers/data_worker.py:521:                        ProcessingLog.status == ProcessingStatus.PROCESSING,
src/mkobi/workers/data_worker.py:591:                ProcessingLog.status == ProcessingStatus.UPLOADED,
src/mkobi/workers/data_worker.py:609:                        ProcessingLog.status == ProcessingStatus.UPLOADED,
src/mkobi/services/data_service.py:551:            progress=50 if log.status == ProcessingStatus.PROCESSING else 100 if log.status == ProcessingStatus.COMPLETED else 0,
```

**Evidence — the documentation contradicts itself** *(supports: "a record naming a missing artefact, presented as reclaimed")*:
```text
docs/03-processing/file-cleanup.md:95:| commit and move | a committed `uploaded` row with **no file** and no job | the orphan sweep (row) |
docs/SPEC.md:248 (row 3.45): ... documented residual `R-04-4`: a post-commit move or enqueue failure leaves a
committed `QUEUED` row the sweep will not reclaim ...
```

#### ART-203 — [MEDIUM] One lock file per managed batch is created outside the cleanup namespace and is never reclaimed

**Anchor:** `utils/batch_staging.py::BatchStaging.namespace_lock`
**Anchor:** `utils/batch_staging.py::BatchStaging.cleanup_pass`
**Anchor:** `services/ingestion_batch_reconciliation.py::IngestionBatchReconciler.cleanup`
**Disambiguator:** `"batch_locks"`
**Checked:** static
**Why this band:** a bounded resource that is never reclaimed and is unbounded in count, in an area no
component enumerates or reports — the MEDIUM operability band. Not HIGH: nothing is corrupted, no
record/artefact mismatch is created, and each residual item is one empty byte.
**Problem:** `namespace_lock` creates `<upload_root>/batch_locks/<batch_id>.lock`, a sibling of the
`<upload_root>/batches` tree, and deliberately never unlinks it. `cleanup_pass` validates and removes
only entries under `BatchStaging.root` and at depth 0 accepts only the two directories `originals` and
`generations`, so the lock directory is outside every path the cleanup walk can reach. Nothing else
enumerates `batch_locks`: the age sweep globs `*.csv*` at the top level of the upload root and inside
per-user directories, so a `.lock` file there is invisible to it; `BatchStaging.remove` cannot address
it because `resolve` refuses any reference that escapes `root`. Every managed batch therefore adds at
least one permanent inode, including batches that completed normally and whose files were fully
reclaimed. No documentation describes the directory.
**Repro:** static. (1) `namespace_lock` opens `lock_root / f"{batch_id}.lock"` and its `finally` only
closes the descriptor. (2) `cleanup_pass`'s depth-0 predicate is
`entry.name in ("originals", "generations")`; anything else raises "Unexpected batch cleanup shape", so
the walk cannot be pointed at the sibling directory. (3) `rg -n "batch_locks" docs` matches nothing.
**Impact:** the maintainer inherits an append-only directory inside the shared data volume whose size
grows with lifetime batch count and which no health signal reports; a large deployment eventually
carries one entry per import ever accepted. Because the volume is also the upload scratch area, this is
permanent occupancy of the resource bounded elsewhere by age (ART-204).
**Root cause:** the lock was correctly placed outside the removable namespace to keep the mutex stable
while the tree underneath is deleted, but no owner was given to the lock's own removal; the shipped
test asserts the residue instead of the cleanup contract.
**Fix:** reap lock files for batches whose record is terminal and whose `cleanup_status` is
`COMPLETED` and which have been settled for longer than the cleanup lease, from the same
`IngestionBatchReconciler` pass that already knows both facts; never unlink a lock that is held, and
never unlink one whose batch can still be claimed. Record the removal count beside the existing
cleanup counters so the area is observable.
**Verify:** new test needed: `test_lock_file_is_reclaimed_after_batch_cleanup_completes`
**Related:** ART-204
**Blocking tests:** `tests/dashboard_packages/test_batch_namespace_cleanup.py` asserts
`(tmp_path / "batch_locks" / f"{batch_id}.lock").exists()` after a completed cleanup; that assertion
pins the residue and must be replaced, not deleted silently.

**Evidence — the lock is created outside the removable namespace and never unlinked** *(supports: "no reclaimer exists")*:
```text
src/mkobi/utils/batch_staging.py:94:        """Hold a stable native mutex outside the removable namespace; never unlink it."""
src/mkobi/utils/batch_staging.py:95:        lock_root = self.temp_root / "batch_locks"
src/mkobi/utils/batch_staging.py:99:        lock_path = lock_root / f"{self.batch_id}.lock"
src/mkobi/utils/batch_staging.py:102:        descriptor = os.open(lock_path, os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
src/mkobi/utils/batch_staging.py:179:                        self.resolve(reference).unlink(missing_ok=True)
src/mkobi/utils/batch_staging.py:189:                self.resolve(directory.relative_to(self.root).as_posix()).rmdir()
```

**Evidence — the cleanup walk refuses anything outside the two known subdirectories** *(supports: "the cleanup cannot reach it")*:
```text
src/mkobi/utils/batch_staging.py:157:                        valid = is_directory and entry.name in ("originals", "generations")
src/mkobi/utils/batch_staging.py:170:                        raise AppException(ErrorCode.VALIDATION_ERROR, detail="Unexpected batch cleanup shape")
$ rg -c "batch_locks" docs
(no matches, exit 1)
$ rg -n "batch_locks" tests/dashboard_packages/test_batch_namespace_cleanup.py
96:    assert (tmp_path / "batch_locks" / f"{staging.batch_id}.lock").exists()
```

#### ART-204 — [MEDIUM] No byte bound on the artefact area; batch staging is uncounted in the budget and the pre-accept check this phase owns does not exist

**Anchor:** `api/routes/upload.py::upload_file_endpoint`
**Anchor:** `services/ingestion_batch_service.py::IngestionBatchService.upload_member`
**Anchor:** `services/file_cleanup.py::cleanup_stale_temp_files`
**Disambiguator:** `"max_file_size"`
**Checked:** static
**Why this band:** the artefact area is bounded by age and by per-request bytes, but not in aggregate;
exhausting it stops every write to the shared volume, which is wider than one upload — the MEDIUM
bounded-resource band. Not HIGH: no correctness failure, no undetected loss; the consequence is a
service-wide refusal that is loud once the disk is full.
**Problem:** admission bounds are per artefact and per caller, never per area. The legacy route caps one
file at `UPLOAD__MAX_FILE_SIZE_MB` (100 MiB default) and one caller at 100 requests per hour, so a single
uploader can place up to ~10 GiB per hour in the staging tree and the sweep retains it for 24 hours
(~240 GiB) whenever the consumer is not draining. The managed path bounds one member at 100 MiB and one
batch at 512 MiB compressed plus a 128 MiB intermediate budget, and retains the whole tree until the
batch is terminal, which can be the full 24-hour lifetime. Nothing consults free space before accepting
a byte; the shared `app_data` volume also carries the processing-log term and, if an operator enables it,
rotating log files, so its exhaustion stops every upload path, every batch preparation and every batch
publication at once. The documented 50 GB capacity derivation counts only "upload scratch ... bounded by
the 24-hour horizon times the observed accept rate" and never counts managed-batch staging, which is the
larger term.
**Repro:** static. (1) the only byte controls are `config.max_file_size` in the route and the
per-member/per-batch ceilings in `ManagedBatchSettings`; (2) `cleanup_stale_temp_files` is the only
reclaimer and selects on `st_mtime` alone; (3) `rg "statvfs|disk_usage|free_space" src/mkobi` matches
nothing, so no admission can be refused for lack of space.
**Impact:** the on-call developer meets a volume that fills without warning between sweeps; every upload
answers 500 (legacy already does, for the reason in ART-201; managed batches start failing too) while
`/health` stays green because it checks only the database, so orchestration does not restart or alert.
Recovery requires an operator to delete files by hand, which the artefact area's design forbids as a
routine operation.
**Root cause:** the capacity ceiling was ruled as a declared figure (phase 10/11 ownership) and the
enforcement half was handed to this phase as `FAB-5`, but no check was implemented and the derivation
was never extended when managed-batch staging was added under the same volume.
**Fix:** add one pre-accept byte check, expressed against the resolved upload root and called from both
write surfaces before the first byte is written (`upload_file_endpoint` before creating the staging
file, `IngestionBatchService.upload_member` before opening the partial), refusing with a stable RFC 9457
error when free space minus the configured headroom cannot hold the declared size; publish the resolved
root and the headroom as settings. Extend the budget derivation to count the managed-batch
compressed-plus-intermediate term, which is phase 10's figure and should be corrected there.
**Verify:** new test needed: `test_upload_is_refused_when_free_space_cannot_hold_the_declared_size`
**Related:** ART-201, ART-203
**Blocking tests:** `docs/11-guides/docker-capacity.md` publishes the accepted per-batch values; a refusal path
must not change the advertised capability shape pinned by `tests/dashboard_packages/test_batch_api.py`.

**Evidence — per-artefact and per-caller bounds only, no aggregate check** *(supports: "a time bound and a count do not bound bytes")*:
```text
src/mkobi/api/routes/upload.py:187:        if file.size is not None and file.size > config.max_file_size:
src/mkobi/api/routes/upload.py:206:            f"upload:{current_user.id}",
src/mkobi/api/routes/upload.py:208:            max_attempts=100,
src/mkobi/services/ingestion_batch_service.py:531:                                    if (
src/mkobi/services/ingestion_batch_service.py:532:                                        size > member_compressed_limit
src/mkobi/services/ingestion_batch_service.py:533:                                        or total + size
src/mkobi/services/ingestion_batch_service.py:534:                                        > policy.max_total_compressed_bytes
$ rg -n "statvfs|disk_usage|free_space" src/mkobi --glob "*.py"
(no matches)
```

**Evidence — the capacity derivation and the missing check** *(supports: "batch staging is uncounted and the check is assigned here")*:
```text
docs/10-deployment/deployment.md:749:- **Upload scratch (24-hour retention).** Uploads are admitted at up to
docs/10-deployment/deployment.md:751:  state or by the 24-hour stale sweep; the live set is bounded by the 24-hour
docs/10-deployment/deployment.md:752:  horizon times the observed accept rate.
docs/10-deployment/deployment.md:776:does not. **Nothing currently enforces the ceiling.** There is no `disk_usage`,
docs/10-deployment/deployment.md:778:directory — is phase 06's `FAB-5`; this section owns the **budget** figure and
docker/docker-compose.yml:211:      MANAGED_BATCH__MAX_TOTAL_COMPRESSED_BYTES: "${MANAGED_BATCH__MAX_TOTAL_COMPRESSED_BYTES:-536870912}"
docker/docker-compose.yml:214:      MANAGED_BATCH__MAX_INTERMEDIATE_BYTES: "${MANAGED_BATCH__MAX_INTERMEDIATE_BYTES:-134217728}"
```

## Distribution

| Severity | Count | Findings |
|---|---|---|
| CRITICAL | 0 | — |
| HIGH | 2 | ART-201, ART-202 |
| MEDIUM | 2 | ART-203, ART-204 |
| LOW | 0 | — |

| Audit block | Result |
|---|---|
| 1. Accepted artefact's identity | No finding (inventory in Appendix A) |
| 2. Residence and bounds | ART-201, ART-204 |
| 3. Reconciliation in both directions | ART-202, ART-203 |
| 4. Removal and the failure record | No separate finding (ART-202 carries the stuck-record case) |
| 5. One-time secret outside the database | No finding (lifecycle in Appendix A) |
| 6. Built interface bundle | No finding (predicate verified statically) |
| 7. Reclaiming processes | ART-203 |
| 8. Artefact returned to a caller | No finding (inventory empty; ART-202 carries the pending answer) |

## Fix Order

- **Dependencies:** ART-201 lands before ART-202's detector is verified and before ART-204's check is written, because both must be expressed against whatever root ART-201 settles; if the root moves under the mounted volume, the detector and the free-space check are written once against the new root instead of twice. ART-203 is independent.
- **Merge candidates:** ART-201 and ART-204 share one root and one resolved-directory owner; ART-202 and ART-203 share the root cause "a state has no owner that ever looks at it".
- **Conflicting evidence:** None. ART-202's static proof (no `QUEUED` predicate exists) and the shipped `R-04-4` residual describe the same state; they do not conflict.
- **Cross-phase conflicts:** ART-204's capacity figure and the volume layout/alerting belong to phase 10 (`C06-04`), and its cost model to phase 11; the report files only the missing admission check, which the deployment guide explicitly assigns to this phase (`FAB-5`). ART-203's answer (reap a terminal batch's lock) is code-side; the directory's backup story is phase 10's.
- **Rollout risk:** ART-201 — moving the tree invalidates the sweep's per-user base, so writer, sweeper and the session-wide `platformdirs` patch must change together; residue at `/nonexistent` does not exist because writes fail there, so no migration is needed, but the new root must not sit inside the legacy flat directory the sweep also walks. ART-202 — a jobless row exists transiently between commit and submission, so the detector needs a grace longer than that window and must remain absence-based, or the shipped "age never fails a queued row" test breaks. ART-203 — unlinking a lock that a concurrent opener is about to take splits the mutex across two inodes; only terminal, fully cleaned and settled batches may be reaped. ART-204 — a refusal path must stay RFC 9457 and must not change the advertised capability, and the configured headroom must exceed the largest single artefact or the check itself refuses every upload.

## Appendices

### Appendix A — Coverage record per audit block

**Block 1 — accepted artefact identity (no finding).** Two classes exist. *Legacy class*: the caller's
multipart name is used only as a membership predicate against the allowed suffix, and the stored
extension is `MimeTypeEnum.extension` of the libmagic verdict, so the staged name
(`upload_<uuid4>.<csv|csv.gz>`) and the final name (`<processing_log_id>.<csv|csv.gz>`) both follow the
bytes. *Managed class*: the caller declares `filename` + `extension`; the stored locator is
`originals/<member_id>.<extension>` and admission refuses when the detected MIME's extension differs from
the declared one. Deciding identity in both classes: content. The undetectable-type branch admits
`text/plain` only when the first ten rows parse as at least two CSV columns, and otherwise refuses with
`415`. Disagreement example: `data.csv.gz` carrying plain CSV is admitted by the name and stored as
`<log_id>.csv`; the reverse is stored `.csv.gz`.

**Block 2 — residence and bounds.** Legacy: per-file 100 MiB, per-caller 100 requests/hour, retention
24 h by `st_mtime`, no aggregate byte or concurrency bound (ART-201 for residence, ART-204 for bytes).
Managed: 100 MiB per member, 512 MiB compressed per batch, 128 MiB intermediate budget, member count
capped, admission 120 s, lifetime 24 h, no aggregate byte bound (ART-204). Shared volume: `app_data`
carries upload scratch, the managed-batch tree and any rotating log file; its exhaustion stops every
write to the artefact area at once while `/health` remains green because it checks the database only.

**Block 3 — reconciliation, both directions.** *Legacy, file→record*: detected and repaired by the age
sweep, which selects on `*.csv*` and `st_mtime` and never reads a record; excluded are every non-matching
name and every path outside the legacy flat directory and the per-user tree. *Legacy, record→file*: the
worker detects absence only if its job runs (a missing file becomes a typed failure); a row whose job is
gone has no detector and no repair (ART-202). *Managed, file→record*: no in-process orphan is possible
because the row is committed before any directory is created; a directory whose row is absent is
unreachable by the record-driven cleaner and by the age sweep, and has no detector (only reachable by a
database restore to an earlier point; recorded, not graded separately). *Managed, record→file*: expiry
settles the row and the cleanup pass treats a missing tree as complete, so absence is detected and
repaired. *Naming rules*: the worker consumes the absolute path it was handed; the sweep selects
`*.csv*`; the managed cleaner selects the fixed shape `originals/*` and `generations/<n>/<uuid>/*`. The
legacy pair agrees on every name the admission path produces.

**Block 4 — removal and the failure record (no separate finding).** Removal exists for the worker at a
terminal state, for the reconciler on a terminal batch, and for the age sweep; an editor can cancel a
managed batch, and no audience can cancel or remove a legacy upload. A sweep removal that fails is
counted, logged at ERROR and published as `last_failed_count` on the admin-gated detailed health, but is
not durable; a managed removal that fails is retained on the batch as `cleanup_status=FAILED` with
`cleanup_error`, retried every tick and readable through the batch status. Neither has an alert.

**Block 5 — one-time secret (no finding).** Generated with `secrets`, hashed into the user row, committed,
then written to Redis under `temp_pwd:<uuid4>`; the write is fail-open and its verdict is returned as
`credential_stored`, so a creation failure is visible to the caller. Collection is one MULTI `GET`+`DELETE`
(body-carried handle; the deprecated path form still serves), absent/spent → `404`, store fault → `503`,
and a collection that returns nothing consumes nothing. No revocation path exists; that is a documented,
ruling-backed risk owned by phases 04 and 10, not re-filed here.

**Block 6 — built bundle (no finding).** `resolve_frontend_bundle` is the single predicate (directory
exists and carries `index.html`); the catch-all mount is registered at application creation only when it
holds, and the admin-gated health component re-evaluates the same helper per request. Under the mount,
real files are served first, `/api*` and undeclared first segments answer RFC 9457 404, and the six
client-router segments fall back to the shell. Absent and present-but-wrong produce the same route table
and the same unavailable verdict, which is the ART-007 fix. Observed limit, not filed: the route table is
decided once at boot while health is re-evaluated per request, so a bundle added or removed without a
restart makes the two disagree; the shipped topology bakes the bundle and nginx serves it, so there is no
runtime consequence today.

**Block 7 — reclaiming processes.** `app` (uvicorn, four workers; the lease holder runs the three legacy
sweeps and the managed reconciler tick), `rq-worker` (data jobs unlink inputs; batch jobs prepare and
publish under the namespace lock), `migrate` (one-shot). A second legacy remover records `already_gone`
at DEBUG; a second managed remover loses the CAS claim or finds the tree missing and completes. The only
unowned outcome is the lock residue (ART-203).

**Block 8 — returning surface (no finding).** No accepted artefact is ever returned; the only disk read
made to answer a request is the SPA shell. Status and result endpoints answer from the record only, and
the worker reads storage without answering a request. The inventory is empty; the consequence of an
absent artefact being reported as "pending" is carried by ART-202.

### Appendix B — Container probe of the per-user tree (verbatim, ANSI colour codes stripped)

```text
$ docker version --format '{{.Server.Version}}'
29.9.2
$ docker run --rm --entrypoint sh mkobi/app:codex-c01-233-dec05 -c "id; env | grep -i home; ls -ld /nonexistent 2>&1; ls -ld /app/data"
uid=100(app) gid=101(app) groups=101(app)
HOME=/nonexistent
ls: cannot access '/nonexistent': No such file or directory
drwxr-xr-x 5 app app 4096 Nov 13 13:40 /app/data
$ docker run --rm --entrypoint python mkobi/app:codex-c01-233-dec05 -c "from mkobi.utils.file_utils import get_user_temp_dir; print(get_user_temp_dir('11111111-1111-1111-1111-111111111111'))"
Traceback (most recent call last):
  File "/usr/local/lib/python3.12/pathlib.py", line 1311, in mkdir
    os.mkdir(self, mode)
FileNotFoundError: [Errno 2] No such file or directory: '/nonexistent/.cache/mkobi/uploads/11111111-1111-1111-1111-111111111111'
...
PermissionError: [Errno 13] Permission denied: '/nonexistent'
$ docker run --rm --read-only --entrypoint python mkobi/rq-worker:codex-c01-233-dec05 -c "import os, platformdirs; print('HOME=', os.environ.get('HOME')); print('cache=', platformdirs.user_cache_dir('mkobi', appauthor=False)); from mkobi.utils.file_utils import get_user_temp_dir; print(get_user_temp_dir('22222222-2222-2222-2222-222222222222'))"
HOME= /nonexistent
cache= /nonexistent/.cache/mkobi
Traceback (most recent call last):
  File "/usr/local/lib/python3.12/pathlib.py", line 1311, in mkdir
...
OSError: [Errno 30] Read-only file system: '/nonexistent'
```
*(supports: ART-201 — the residence resolves under a home that does not exist and cannot be created in either shipped image)*

### Appendix C — Identifier namespace note

`ART-001`…`ART-009`, `ART-101`, `ART-102`, `ART-104` and `ART-105` are already referenced by shipped
tests, `src/mkobi/app.py` and `docs/SPEC.md`. The earlier `06-file-artifacts` report itself is not in
version control — `git ls-files .ai/audit` prints nothing, because every `.ai/audit/` directory is
untracked — and no `06-file-artifacts` directory existed in this tree before this run. Minting in the
`2xx` band continues the single `ART-` namespace without reusing a referenced identifier; nothing is
renumbered and no second prefix is created.

```text
$ git ls-files .ai/audit
(no output)
$ git ls-files .ai/audit | Select-String "06-"
(no output)
```
*(supports: "the earlier report is not available for collision checking; the referenced identifiers were avoided")*

