---
id: file-cleanup
domain: processing
tags:
  - cleanup
  - temp-files
  - lifecycle
  - crash-recovery
related:
  - task-queue
  - task-queue-migration
  - processing-api
  - backend-architecture
  - docker-guide
---

# Temp File Cleanup Architecture

## Purpose

An uploaded CSV is a **transient input**: it is written to a temporary directory, read
once by the worker, and unlinked. This page describes what reclaims it on every path —
success, failure, cancellation — and, separately, what reclaims the *database row* of an
accepted upload that no worker ever ran, and what that reclamation cannot reach.

## The Terminal-State Rule

**Once a job reaches a terminal state — `COMPLETED` or `FAILED` — the input file is
removed. This is a designed property of the system, not an accident.** A row settled to
`FAILED` without a run (a definite acceptance refusal, or the cohort sweep) is the
exception: no worker holds its file, so a retained artefact is left to the age sweep.

Two consequences follow from it, and both are intended:

- The artefact is **not retained** past a terminal state.
- It therefore **cannot be reprocessed** from disk. An operator whose run failed has no
  retry path against the stored file: the only recourse is to ask the uploader for the
  file again. There is no re-run endpoint, and none is planned for this phase.

The rule is stated where it is owned — the `_process_csv_file_async` docstring in
`workers/data_worker.py` — and asserted by `tests/test_file_cleanup.py`. Nothing else
retains the input: the `processing_logs` row stores **no** name and **no** path, so
there is no durable record from which the file could be found even in principle. See
[Processing API → What a stored artefact is called](processing-api.md#what-a-stored-artefact-is-called)
for the naming rule and [Processing API → Check Processing Status](processing-api.md#check-processing-status)
for why `ProcessingStatusResponse.filename` names nothing on disk.

## Lifecycle: One File, Four Exits

| Exit | When | Where |
| ---- | ---- | ----- |
| **Success** | The pipeline finished and the main transaction **committed** | `workers/data_worker.py::_process_csv_file_async`, in the `else` branch that runs only after the `async with session.begin()` block has exited |
| **Failure** | Anything raised during the run, **including a commit failure** | The `except BaseException` handlers in the same function |
| **Cancellation** | `asyncio.CancelledError` | The same handlers |
| **Abandonment** | The process died, or the file was written but no job ever ran | Two independent age-based mechanisms plus a cohort-gated settlement sweep, below |

Every one of the first three exits removes the file. Only the fourth leaves it, and it is
reclaimed by age rather than by the job.

### The success-path unlink is *after* the commit

The success path deliberately does **not** unlink inside the transaction body. The file
is unlinked by the caller once `_run_with_transaction` has returned — in production,
after the `async with session.begin()` block has exited, which is after the commit.

The reason is a shared fate. Success removes the file **only after** the main
transaction commits, so a rollback can never destroy the only copy the aggregates were
derived from: the data would be gone and the aggregates would not exist. A process
killed *before* the commit can now only leave the file on disk with the row still at
`processing`: file and row are never out of step, so no committed row ever names a file
that has been deleted. A process killed *after* the commit but before the unlink leaves a
committed `completed` row and a present file, which the age-based sweep does reclaim.

The **failure-path unlink is retained**, and is load-bearing rather than redundant. A
commit failure makes `session.begin()`'s `__aexit__` re-raise, so the success-path line
is never reached; without the retained failure-path unlink the file would be deleted
neither way and would leak on every commit failure.

Both handlers catch **`BaseException`**, not `Exception`. `asyncio.CancelledError`
inherits `BaseException`, so an `except Exception` clause cannot reach a cancellation and
a cancelled run used to keep its file. The handlers are not bare `finally` blocks — they
`await` the threaded unlink and the compensation write — so the fix is the `except`
clause's type plus an unconditional re-raise; a swallowing handler would let a cancelled
job fall through to a normal return and report success.

### An accepted upload that no worker ran

Two things happen on the accepting path (`services/file_processing.py::process_upload_with_session`),
in this order: **commit → move the file → enqueue**. The commit is the transaction
boundary. A failure before it leaves no job in RQ and no file at a final path, and
neither effect can be retracted by a rollback.

The residual runs the other way:

| Failure between | Leaves | Reclaimed by |
| --------------- | ----- | ------------ |
| commit and move | a committed `queued` row with the staged file still present and no job | a definite move refusal compensates both (conditional `queued` → `failed`, artefact removed); if compensation loses, the cohort settlement sweep (row) and `cleanup_stale_temp_files` (file) |
| move and enqueue | a file at a final path with **no job**; the enqueue handler no longer unlinks the moved file | a definite pre-write refusal compensates both (conditional `queued` → `failed`, artefact removed); an ambiguous delivery keeps both, the cohort settlement sweep (row) and `cleanup_stale_temp_files` (file) |

A failure **before** the commit is simpler: the file is still at the
streamed staging path, named from the upload's own identity
(`upload_{uuid4()}{ext}`) — the caller's basename is never a path
component; `ext` is one of the allowed `FileExtensionEnum` values
(`.csv` or `.csv.gz`), so **every** in-flight name matches the sweep's
`*.csv*` glob, including a file whose upload is later rejected — and
the upload route's `finally` unlinks it. If the process dies before
that `finally` runs, the file survives until the age-based sweep
reaches it.

So an abandoned accepted input is reclaimed on **independent horizons**: a cohort-gated
settlement sweep may reclaim the **row** by inspecting its derived job, and the age sweep
reclaims the **file**. The settlement sweep never touches the file — it cannot derive the
per-user path.

## Two Age-Based Mechanisms and the Cohort Settlement Sweep

The two **row** age sweeps (`PROCESSING` and `UPLOADED`) are disjoint by status and share
one horizon, so they never contend for the same row and their notion of "too old" cannot
diverge; the file sweep carries its own, separate horizon. The settlement sweep is a third,
separate mechanism: it reads both the database and the broker, runs on its own cohort plus
a fixed grace, and selects the status the age sweeps deliberately exclude.

| | `cleanup_stale_temp_files` | `mark_orphaned_uploaded_logs_failed` | `settle_abandoned_legacy_deliveries` |
| --- | --- | --- | --- |
| Reclaims | **Files** on disk | **Rows** in `processing_logs` | **Rows** in `processing_logs` |
| Selects on | `upload_temp_dir.glob("*.csv*")` plus file `st_mtime` (flat compatibility dir, one level); each owned per-user residence `<UploadSettings.temp_dir>/users/<uuid>` plus the same `*.csv*` glob | rows with `status = uploaded` and `started_at < cutoff` | rows with `status = queued`, `started_at >= UPLOAD__LEGACY_DELIVERY_COHORT_STARTED_AT` and `started_at < now - 300 s`, oldest first, at most 100 per tick |
| Reads the database | No — it never consults `processing_logs`, and uses **no record identifier at all** | Yes | Yes |
| Reads the broker | No | No | Yes — the derived job is inspected as `pending`, `running`, `terminal`, `absent` or `unavailable` |
| Writes | Nothing in the database | `uploaded` → `failed` (age only) | `queued` → `failed`, conditionally, only when the job is `absent` or `terminal` |
| Runs | **On the periodic reconciler loop**, on every tick | **On the periodic reconciler loop**, on every tick | **On the periodic reconciler loop**, on every tick, inside the same lease guard |
| Age basis | `STALE_FILE_THRESHOLD_HOURS` (default 24) | `STALE_PROCESSING_TIMEOUT_MINUTES` (default 30) | Fixed `LEGACY_DELIVERY_SETTLEMENT_GRACE_SECONDS` (300 s) plus the configured cohort; unset cohort disables it and opens no broker client |

The settlement sweep is the only mechanism that resolves a retained ambiguous delivery. It
leaves a `pending` or `running` job untouched, and an `unavailable` broker or an identity
mismatch is never read as absence. Its transition is a deliberate compare-and-set on
`queued` that does not consult `ProcessingStatus.valid_transitions()` (the closed map has no
`queued → failed` edge by design). Because it carries only the log and dashboard ids, it
cannot name the per-user file: reclamation of the artefact is left to
`cleanup_stale_temp_files`.

The file sweep used to be called once from `db/starter.py` during startup. It no longer
is: it moved onto the existing lease-guarded periodic loop, so there is **one** loop and
not two. See below.

### Activating the cohort: the operator runbook

`UPLOAD__LEGACY_DELIVERY_COHORT_STARTED_AT` is the setting that turns the settlement sweep
on, and its value is not a date to choose: it is the **instant the deterministic job
identity was deployed**, the release in which submission first used `legacy-upload-{task_id}`.
Only a row created at or after that instant can be judged against the broker at all,
because a row accepted before it was submitted under a random RQ id, and no derived id can
fetch such a job. The value must carry an explicit timezone offset; an offset-less
timestamp is refused at startup, because the candidate window compares it against a
timezone-aware `started_at`.

The window is `status = queued`, `started_at >= <cohort>` and
`started_at < now - 300 s`, so both wrong directions fail silently:

| Value | Consequence |
| ----- | ----------- |
| **Earlier** than that deployment instant | A pre-cutover row enters the window. Its live job carries a random id, the derived id fetches nothing, the broker answers `absent`, and the row is settled `FAILED` while the delivery is still live. The worker's conditional claim then loses and returns before any mutation, so the accepted upload's work is silently lost. |
| **Later** than that deployment instant | Every pre-cutover `QUEUED` row is excluded by `started_at >= <cohort>`, and no age sweep covers `QUEUED` (the age sweeps reclaim `PROCESSING` and `UPLOADED` only), so an accepted upload whose delivery was lost before the cutover stays `QUEUED` for good. |

Never "now", never the day the value is finally written: the sweep compares the value with
the row's own `started_at`, so the deployment instant is the only value that separates rows
the derived identity can describe from rows it cannot. The key is forwarded to the `app`
service, which is where the reconciler runs, so changing it recreates that service — a
process still running the old value keeps sweeping by the old window until it is recreated.

**Inventory the pre-cutover rows before setting it.** These are the rows the sweep will
never judge, whatever the broker holds for them:

```sql
-- status is the processing_status enum; 'queued' is ProcessingStatus.QUEUED
SELECT id, dashboard_id, status, started_at
FROM processing_logs
WHERE status = 'queued'
  AND (started_at IS NULL OR started_at < :cohort_started_at)
ORDER BY started_at, id;
```

- The `started_at IS NULL` arm is deliberate: `started_at >= <cohort>` is never true for a
  null, so such a row is outside the window exactly like a pre-cutover one. Every row the
  accepting path writes carries a `started_at`; the arm exists so the query does not hide a
  row the sweep cannot see.
- Reconcile each row it returns against its own evidence — the durable `message`,
  `finished_at`, and whether the dashboard has a later run covering the same upload — before
  the cohort is enabled. No job id is stored, so the inventory is by `started_at`, not by the
  broker: the identity is derived (`legacy-upload-{task_id}`) and never persisted.
- The same rows are readable without SQL through the admin log listing,
  `GET /api/v1/admin/logs/?status_filter=QUEUED`, which filters on `status` and a
  day-granular `date_to`. Use the query above when the exact instant matters.

**The four counters at `0` are not evidence that no stranded row exists.** `settled_count`,
`terminal_count`, `busy_count` and `unsafe_count` read `0` in two very different states: an
unset or empty cohort makes the sweep inert (it reads no row and opens no broker client),
and a cohort set later than the deployment instant leaves every pre-cutover row outside the
window the counters describe. Both report a clean `0` while a stranded `QUEUED` row sits in
`processing_logs`. The counters are evidence about rows **inside** the window only. Check
the inventory query above — it is the only evidence about the rows the cohort excludes — and
after activation re-run the same query with `started_at >= :cohort_started_at` to see what
the sweep still owns.

### The `*.csv*` glob is an age sweep, not a selector

`cleanup_stale_temp_files` covers the flat compatibility directory (the
configured `upload_temp_dir`, one `*.csv*` level, regular files only) and each
owned per-user residence `<UploadSettings.temp_dir>/users/<uuid>`, enumerated
through the non-creating `resolve_user_temp_dir` resolver; it takes **every**
candidate either pass returns, leaves a directory it does not own untouched,
and creates and removes no directory. It names no record: it has no task id, no
log id and no database lookup, so it cannot tell one accepted upload's artefact
from another's. That is the point — it is an **age** sweep over directories, not
a per-record removal. Each residence is globbed once through the same
`_sweep_directory` helper — one level, no transitive walk — so a lost race
against a concurrent sweeper is classified identically (`FileNotFoundError` →
`already_gone`, not an error)

Nothing in the codebase does the opposite any more. `find_task_file`,
`DataService.trigger_processing` and the `IDataService.trigger_processing` protocol
declaration were **deleted**: they re-derived a path from a record that carries no name
and no path, so a removal could not name its target. **No name or path column is being
added** to `processing_logs`, and none exists — a removal therefore still cannot name
what it removed. `tests/test_file_cleanup.py::TestNoArtefactSelectorGlobRemains` asserts
that no `*.csv*` glob survives anywhere in `src/` except this age sweep.

### One periodic loop, lease-guarded — not boot-only

`cleanup_stale_temp_files` runs as the **fourth** sweep on the tick driven by
`workers/data_worker.py::start_stale_processing_cleanup_task`, after
`cleanup_stale_processing_logs`, `mark_orphaned_uploaded_logs_failed` and
`settle_abandoned_legacy_deliveries`. All four run on the same tick, under one
cancellation path, and the three age-based sweeps' counts are folded into the
same `record_success` (the settlement sweep keeps its own counters).

The sweep itself is synchronous filesystem work, so it is offloaded with
`asyncio.to_thread` and awaited exactly once per tick: a slow directory cannot delay the
heartbeat or another coroutine, while the tick still reports only after the sweep returns.
Cancellation waits for the worker thread before it propagates, so the reconciler lease is
never released while a sweep is still running.

It used to run only from `DatabaseStarter.startup`. A removal that failed there was never
retried until **a human restarted a process**. On the loop it is retried every tick.

The loop is **lease-guarded** by `core/reconciler_lease.py`, so among several replicas
only the single lease holder sweeps — one elected sweeper, not one per worker. The guard
**fails open**, and the direction is deliberate:

- **Redis unreachable → every replica sweeps.** Redis is a load-and-observability
  optimisation, never a correctness gate; skipping would silently disable the only
  sweeper of stale files and stuck rows.
- **Lease held by another replica → only the holder sweeps.** Reaching Redis and finding
  it is not mine is proof that a live sweeper exists.

### The sweep's result is a `CleanupResult`

`cleanup_stale_temp_files()` returns a `CleanupResult` frozen dataclass with three counts
kept deliberately distinct:

| Field | Meaning | Log level |
| ----- | ------- | --------- |
| `deleted` | Candidates **this** process removed. Concurrent sweepers' `deleted` values sum to the number of files removed exactly once — no file is counted twice. | INFO |
| `already_gone` | Candidates that had already disappeared when this sweep reached them — the **ordinary** outcome of two reclaimers racing over one file | **DEBUG** |
| `failed` | A genuine removal failure: any `OSError` other than `FileNotFoundError`, e.g. `EACCES` | **ERROR** with a traceback |

`FileNotFoundError` is **no longer an ERROR**. Losing that race is the expected outcome of
several sweepers, not a fault, and folding it into one count with a real failure hid the
failures. A genuine `OSError` still is.

### The orphan sweep is on the periodic loop, not only at boot

`mark_orphaned_uploaded_logs_failed` runs as the **second** sweep on the tick driven by
`workers/data_worker.py::start_stale_processing_cleanup_task`, immediately after
`cleanup_stale_processing_logs`, and both counts are folded into the same
`record_success` tick. The `PROCESSING` sweep runs first; the sweeps are disjoint by
status. This sweep never matches `queued` — a still-`queued` accepted upload is not an
orphan, and only the cohort settlement sweep may fail it.

It used to run only from `app.py::lifespan` at boot. A process that died an hour after
boot therefore left its `uploaded` row stranded until the next restart. On the loop it
is reclaimed on a clock.

The loop is **lease-guarded** by `core/reconciler_lease.py`, so among several replicas
only the single lease holder sweeps. The guard **fails open**: an unreachable Redis
still sweeps (Redis is a load-and-observability optimisation, never a correctness
gate), and the only case that skips is "reached Redis and it is not mine". On a
periodic sweep against a shared horizon the age sweep **cannot distinguish a stranded
legacy row from a merely backlogged one**: an `uploaded` row the `rq-worker` has simply
not picked up yet passes the same horizon as a genuinely abandoned one and is flipped to
`FAILED`. A long queue delay can therefore produce a **transient false failure** in a
dashboard's processing history, which the job overwrites to `PROCESSING` / `COMPLETED` when
it finally runs. The horizon bounds **time to first report**, not job lifetime. This is
precisely why `queued` is excluded from the age sweep and settled only on positive evidence
about its job.

### Horizon and where it is configured

The row sweeps take the **same** horizon, threaded from `Settings` by `app.py::lifespan`
into `start_stale_processing_cleanup_task`, and the orphan sweep falls back to the same
setting when called without an argument. The **file** sweep carries its own, separate
horizon (`STALE_FILE_THRESHOLD_HOURS`) and is *not* bounded by the reconciler's
`timeout_minutes`.

| Variable | Description | Default |
|----------|-------------|---------|
| `STALE_PROCESSING_TIMEOUT_MINUTES` | Horizon for the two **row** sweeps: an `uploaded` or `processing` row older than this is failed | 30 |
| `STALE_PROCESSING_CLEANUP_INTERVAL_SECONDS` | Interval between reconciler ticks; all four sweeps ride it | 300 |
| `STALE_FILE_THRESHOLD_HOURS` | Age before a temp **file** is considered stale | 24 |
| `LOGS_RETENTION_DAYS` | Retention period for processing logs | 90 |

```python
# src/mkobi/config.py
stale_file_threshold_hours: int = Field(default=24, alias="STALE_FILE_THRESHOLD_HOURS")
logs_retention_days: int = Field(default=90, alias="LOGS_RETENTION_DAYS")
stale_processing_timeout_minutes: int = Field(default=30, alias="STALE_PROCESSING_TIMEOUT_MINUTES")
stale_processing_cleanup_interval_seconds: int = Field(default=300, alias="STALE_PROCESSING_CLEANUP_INTERVAL_SECONDS")
```

The **worst-case horizon** for a stranded input is therefore `STALE_FILE_THRESHOLD_HOURS`
for the file (24 h) plus up to one tick of `STALE_PROCESSING_CLEANUP_INTERVAL_SECONDS`
before the next sweep reaches it. The file figure no longer needs a process restart: the
sweep runs on every tick.

## Batch Lock Lifecycle and Retirement

Managed ingestion serialises one batch's preparation, publication and cleanup with a
native per-batch mutex on the shared staging volume. The lock metadata is deliberately
outside the removable `<batch_id>` namespace:

| Path | Lifetime | Purpose |
| ---- | -------- | ------- |
| `batch_locks/stripes/<NN>.lock` | **Permanent**, never unlinked | One of a fixed pool of locator stripes. A batch UUID maps to a stripe by a fixed module constant, identical in every process. |
| `batch_locks/<batch_uuid>.lock` | Until the batch's owned namespace is durably cleaned up | The per-batch execution mutex. |

Every acquisition takes the locator stripe, opens a fresh descriptor for the per-batch
mutex, seeds its single locked byte and tries the mutex **once, non-blocking**. A busy
attempt closes the mutex descriptor *before* releasing the locator, so a waiter can
never be handed an inode that no longer names the mutex; the caller's existing bounded
wait loop retries. The locator is held only for that open and attempt, never across the
preparation or publication body.

**Retirement eligibility.** A per-batch mutex is retired only after the batch is
terminal, its cleanup is durably `COMPLETED` and no execution lease remains. The
reconciler runs retirement from `cleanup` only after `_finish` reports durable
`COMPLETED` and the execution namespace-lock context has been released. Retirement then
acquires the locator, re-verifies terminal + `COMPLETED` + lease grace under it, opens
the per-batch mutex and tries it once non-blocking. A contending holder always wins: a
busy mutex is left untouched. On success the mutex descriptor is closed **before** the
unlink (Windows cannot remove an open file) while the locator is still held. Locator
stripe files are permanent and are never unlinked.

**Bounded historical pass.** On the same tick the reconciler scans the owned lock root
for crash leftovers. The directory scan is offloaded to a thread; only canonical
`<uuid>.lock` regular files directly under `batch_locks/` match — the `stripes/`
directory, symlinks and foreign names are never candidates. The pass is bounded by a
module constant per tick and carries a cursor (the last inspected filename) so later
entries are not starved: a full page resumes after its predecessor rather than
rescanning the first entries. The batch is verified in the database before retirement
and again under the locator with a small statement budget, and a leftover is reclaimed
only when the batch record and the owned namespace are **both absent**, or when the
record is terminal with cleanup `COMPLETED` and its lease grace has passed. The pass
reuses the namespace walk's `cleanup_pass_seconds` wall-clock budget; it introduces no
new setting. Reclaimed, busy and unsafe entries are counted separately and published on
the existing reconciler health component (see
[Health API](../05-health/health-api.md#21-the-stale_processing_reconciler-component)).

The cursor is a filename comparison, not a timestamp: it is stable while files are being
created and unlinked around it, and a page that finds nothing resumes from the same
point on the next tick. Under sustained churn the per-batch lock count therefore returns
to the set of active batches plus a bounded backlog — at most one inspected page per
tick, drained across ticks in cursor order. Nothing is reclaimed by hand: a crash after
namespace removal leaves exactly one entry that the next eligible pass reclaims, and an
eligible entry that a holder still owns is left for a later pass (counted as `busy`, not
`unsafe`).

**Coordinated pause and rollback.** Because a process that opens a per-batch lock
outside the locator guard could split mutex identity with this scheme, rollout and
rollback both require a coordinated pause of **all** application, worker and reconciler
instances: stop every instance, deploy (or revert) the image, then start every instance
again. The retirement pass is bounded, so a rollback cannot leave a long tick, and the
lock directory needs no manual cleanup — a leftover is either reclaimed by an eligible
pass or retained while a holder or an unproven identity says it must be.

## What the Sweep Cannot Reach

Stating these is part of the contract; they are the accepted limits, not oversights.

- **No row sweep deletes files.** The orphan and settlement sweeps are single `UPDATE`s on `processing_logs`. They flip a row to `failed`; neither removes anything from disk. An abandoned file is reclaimed only by `cleanup_stale_temp_files`.
- **A file younger than `STALE_FILE_THRESHOLD_HOURS` survives until a later tick** that finds it past the horizon, even when its row has already been failed. The row and the file have separate horizons.
- **`cleanup_stale_temp_files` cannot tell a live file from an abandoned one.** It selects on the directory glob plus `st_mtime` and never reads `processing_logs`, so it will delete the input of a run that is still in flight if that file is older than the threshold. The two horizons are deliberately far apart, which is what keeps this from biting.
- **Only `*.csv*` in the flat compatibility directory or an owned per-user residence is considered.** A file left anywhere else, or under a name the glob does not match, is outside the sweep entirely. The sweep covers the flat `UPLOAD__TEMP_DIR` staging directory (one level) and each owned per-user residence `<UploadSettings.temp_dir>/users/<uuid>`, resolved through the non-creating resolver; a directory it does not own, and a non-regular entry such as a directory named `*.csv`, is left untouched. It creates and removes no directory.
- **The age-based row sweeps are status-scoped.** They reclaim `uploaded` and `processing` rows only; a `queued` row is never aged. A `queued` row is settled only by the cohort sweep, and only when its derived job is conclusively absent or terminal. A row already at `completed` or `failed` is never revisited, so a file left behind by a committed run waits for the file sweep alone.
- **The settlement sweep cannot reclaim the artefact.** It carries the log and dashboard ids, not the per-user path, so a settled row's file is left to `cleanup_stale_temp_files`. It also leaves `pending`, `running` and `unavailable` deliveries untouched — an unverifiable broker is never read as absence.
- **The age sweep cannot tell a stranded row from a merely backlogged one.** On a periodic clock the age sweep selects on age alone, so an `uploaded` row the `rq-worker` has not yet picked up — ordinary queue depth, not a crash — passes the horizon and is marked `FAILED`, producing a **transient false failure in the processing history** that the job later overwrites to `PROCESSING` / `COMPLETED`. The horizon bounds **time to first report**, not job lifetime.
- **Cancellation is not observable to the age sweeps.** A cancelled run is reclaimed by the worker's own handler at cancellation time; a hard kill is only ever recovered by age.
- **A failed removal has a reader but is not yet durable.** `failed` is counted and logged
  at ERROR with a traceback, and retried on the next tick. It now **has a reader**: the
  count is published as `last_failed_count` on `GET /health/detailed`, in the admin-gated
  `stale_processing_reconciler` component, alongside `last_swept_count` — a genuine
  `OSError` other than `FileNotFoundError` (`CleanupResult.failed`), kept apart from the
  swept total and never summed into it, never read as "rows disposed of". It is still
  **not persisted**: there is **no column on `processing_logs` for it and no durable
  record**, so it lives only in the in-process snapshot and the log, not in the database.
  The DDL that would make it durable (`ProcessingLog.cleanup_error`) is **phase 14's**
  (hand-over **C06-3**) and did not land here. Stated plainly so the `failed` count is not
  read as an operator-visible ledger.

## Configuration

`cleanup_stale_temp_files(max_age_hours=None)` reads the configured threshold when
called with no argument. `0` deletes every file regardless of age; a negative value is
refused, logged, and returns an all-zero `CleanupResult` without deleting anything. A
missing upload directory is likewise an all-zero result, not an error.

```python
result = cleanup_stale_temp_files()
if result.deleted > 0:
    logger.info("Cleaned up %d stale temp files", result.deleted)
```

The function returns a `CleanupResult`; it does not return a bare count.

The `app_data` volume persists across container restarts, so stale files accumulate
until one of these mechanisms reaches them.

### Retention is age-bounded; admission is reserve-bounded

Reclamation is bounded **by age only** — `STALE_FILE_THRESHOLD_HOURS` decides when a
file is removed, and nothing in the application caps how much the directory may retain
in total. There is **no chosen cumulative ceiling** on the artefact area, and none is
documented here because none exists.

Bounding that total was **deferred, not dropped**: it is owned by **plan 10** under
**C06-04** (volume layout, disk budget, backup story and alerting), whose budget is the
hard input a cumulative ceiling would need. A number written before that budget exists
would be a guess presented as a bound. The two halves have separate owners: the admission
refusal below is **plan 06**'s (`ART-204`), while the cumulative ceiling and the volume
sizing remain **plan 10**'s (`C06-04`).

Admission, by contrast, **is** bounded today — see the next section. It is worth
stating the two apart so neither is read as the other: *what may be added* holds a
free-space reserve and refuses below it; *what is already retained* is reclaimed on a
clock, with no separate size cap.

### Upload admission holds a free-space reserve

Admission is bounded even though reclamation is not. When `UPLOAD__DATA_VOLUME_RESERVE_BYTES`
(`upload.data_volume_reserve_bytes`) is positive, every staging writer refuses work the
volume cannot hold while leaving that reserve free. A guarded tier (production or
staging) refuses `0` at startup, so enforcement cannot be switched off there; the
non-guarded tiers, including the hermetic `ENV=test` harness, still accept `0` and
reproduce the previous per-file-only behaviour. A positive value is the operations
reserve, and the number itself comes from the deployment budget (plan 10's volume
budget, `C06-04`) rather than from this document.

- the legacy upload route checks the declared part length before the staging
  partial is created, and a part that carries no length is checked against the
  per-file ceiling instead;
- a managed member reserves `min(member limit, remaining batch total)` -- or its
  declared part size when the route could observe one -- before its partial
  exists, and re-admits every bounded block under the same lock;
- the cross-process volume lock is taken for the capacity decision and the
  bounded write only, and a managed member always takes it *inside* its per-batch
  mutex (strict batch -> volume order), so two concurrent writers on the volume
  cannot both consume the reserve;
- a managed worker reserves the bounded intermediate footprint before preparing,
  so an exhausted volume fails the batch with the same retryable code instead of
  disturbing the previously published generation;
- the refusal is the retryable `503` `UPLOAD_STORAGE_UNAVAILABLE` problem with a
  finite `Retry-After`, and it leaves no retained partial, no accepted row and no
  accepted member. A retry after space is freed needs no manual repair.
  Classification is by the storage condition, not by the errno text: a busy volume
  lock and a filesystem-reported `ENOSPC` map to the same capacity problem, so a
  temporary storage condition is never reported as a generic `500`.

The last decision is visible: `/health/detailed` publishes the observed free
bytes, required bytes, effective reserve and cumulative refusal count under the
existing `stale_processing_reconciler` component (see [Health API → The capacity
observation](../05-health/health-api.md#the-capacity-observation)). A refusal
therefore leaves a readable trace — a rising refusal count beside the byte
accounting — instead of only a log line.

The per-file byte limit, the per-member and per-batch managed limits, the upload
rate limit and the format checks are unchanged: the reserve is additive to them,
and with the setting at `0` only those quotas and the raw available space bound
a write. This bounds *what admission may add*; the directory's cumulative size is
still unmanaged, which is why plan 10 remains the owner of a retention ceiling.

## Retired Helpers

`services/file_cleanup.py` once held three functions. Two have been removed because no
production caller existed: a task-file reclaimer that read the in-memory queue's own
status registry (deleted along with that queue, so it lost its only data source and
re-derived a path from a loose glob that swallowed every failure), and a duplicate of
the startup log-retention sweep that arrived later as a drive-by paste and was never
wired.

This page **never named either helper**, so no claim here needed retracting. The live
retention sweep is `DatabaseStarter.cleanup_old_logs`, called from startup; it is the
copy with the `<= 0` retention guard and the deliberate engine separation. When
`finished_at` is null (e.g. a job interrupted mid-run), it falls back to `started_at`
for the age comparison so a row without a finished timestamp is still receded by the
`STALE_FILE_THRESHOLD_HOURS` horizon.

Three further selectors were removed outside this module and are documented above under
[The `*.csv*` glob is an age sweep, not a selector](#the-csv-glob-is-an-age-sweep-not-a-selector):
`find_task_file`, `DataService.trigger_processing` and the `IDataService.trigger_processing`
protocol declaration. None of them had a route caller, and each re-derived a path from a
record that carries no name — so each promised a per-record removal that could not exist.
The age sweep they left behind is the only `*.csv*` glob in `src/`.

## Cross-References

- [Processing API](processing-api.md) — Upload endpoint and processing pipeline
- [Task Queue](task-queue.md) — Historical record of the in-process queue and its removal
- [Task Queue Migration](../11-guides/task-queue-migration.md) — The RQ migration decision record and operational documentation
- [Backend Architecture](../06-backend/architecture.md) — Startup lifecycle and Clean Architecture layering
- [Docker Guide](../11-guides/docker.md) — Volume configuration and permission setup