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
for the naming rule. The former status/result routes that exposed display-only
`filename` text were retired; the input remains transient scratch space.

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
- The same rows were formerly readable through the admin log listing,
  `GET /api/v1/admin/logs/?status_filter=QUEUED`, but that route is retired;
  read the retained `processing_logs` rows directly. The SQL query above is the
  durable inventory (it filters on `status`, not a day-granular `date_to`).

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

`cleanup_stale_temp_files()` returns a `CleanupResult` frozen dataclass with three
counts kept deliberately distinct, plus the bytes it actually unlinked:

| Field | Meaning | Log level |
| ----- | ------- | --------- |
| `deleted` | Candidates **this** process removed. Concurrent sweepers' `deleted` values sum to the number of files removed exactly once — no file is counted twice. | INFO |
| `already_gone` | Candidates that had already disappeared when this sweep reached them — the **ordinary** outcome of two reclaimers racing over one file | **DEBUG** |
| `failed` | A genuine removal failure: any `OSError` other than `FileNotFoundError`, e.g. `EACCES` | **ERROR** with a traceback |
| `reclaimed_bytes` | Bytes this sweep actually unlinked, summed only over the files whose `unlink` succeeded. The tick decrements the shared artefact counter by exactly this total | — |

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

`cleanup_stale_temp_files(max_age_hours=None, *, budget_bytes=0, staged=None, root=None, entry_budget=200, seconds_budget=5.0)`
reads the configured threshold when called with no argument. `0` deletes every file
regardless of age; a negative value is refused, logged, and returns an all-zero
`CleanupResult` without deleting anything. A missing upload directory is likewise an
all-zero result, not an error. The keyword-only `budget_bytes` and `staged` select the
oldest-first pressure sweep described below; `root` pins the bases to an explicit
staging root for the admission-path reclamation; `entry_budget` and `seconds_budget`
bound that pressure pass (the periodic tick and the refusal path pass
`cleanup_entries_per_pass` and `cleanup_pass_seconds`). `max_age_hours` stays positional
so the existing call sites are unchanged.

```python
result = cleanup_stale_temp_files()
if result.deleted > 0:
    logger.info("Cleaned up %d stale temp files", result.deleted)
```

The function returns a `CleanupResult` (files deleted, already gone, failed, and the
bytes it actually unlinked); it does not return a bare count. Every sanctioned deleter
reports the bytes it removed so the shared counter can be decremented by exactly that
total.

The `app_data` volume persists across container restarts, so stale files accumulate
until one of these mechanisms reaches them.

## The Aggregate Budget (DP-10-7-v2)

The 50 GiB `app_data` figure is now **enforced**, not declared. One aggregate budget
bounds the retained bytes the application itself writes to the shared staging volume:

```
counter + R * C_attempt + L + required <= B
```

| Symbol | Meaning | Source |
| --- | --- | --- |
| `B` | `upload.data_volume_budget_bytes` (`UPLOAD__DATA_VOLUME_BUDGET_BYTES`), default `53 687 091 200` (50 GiB); `0` disables it and is accepted only outside a guarded tier | setting |
| `counter` | artefact bytes already written (managed `batches/**` plus the legacy `*.csv*` residence) | shared `<root>/.staged_bytes`, read and written under `volume_lock` |
| `R` | committed `PREPARING` batch rows | one indexed `count(*)`, awaited inside the volume lock |
| `C_attempt` | `max_attempts * max_intermediate_bytes` (the reservation for one batch's preparation) | derived |
| `L` | `logging.file_retention_bytes` only when the file log resolves inside the root, else `0` | derived |
| `required` | bytes this write needs | call site |

The decision is made inside the existing cross-process `volume_lock` at the three
existing preflight sites: the legacy upload block writer, the managed member block
writer, and the worker's preparation preflight. The free-space reserve is evaluated in
the same critical section and is unchanged.

### Charge order and the per-attempt charge

- **Block charges precede the write.** A legacy or managed member block charges
  `len(block)` inside the same lock acquisition that authorises it, *before*
  `handle.write` / `output.write`. A kill between charge and write leaves only an
  over-count, which refuses early and is corrected by the next complete walk; a failed
  write removes its partial and leaves the same over-count.
- **Each preparation attempt is charged its cap.** A generation directory is not
  removed when an attempt is superseded, so bytes accumulate across attempts. The
  worker charges `max_intermediate_bytes` once per attempt, on the success *and* the
  failure path, after preparation returns or raises and before settlement removes the
  row from `PREPARING`.
- **The file-log family is reserved, never measured.** `L` is held for it so a rotation
  mid-admission cannot change a decision. `staged_bytes` on health is artefact bytes
  only; an operator adds `budget_reserved_bytes` to read the whole.

### Residual and the published relations

On the fully charged normal path `total_retained <= B`. A batch whose attempt charge
did not land before settlement leaves a transient covered by the reservation and
bounded as `total_retained <= B + W * C_attempt`, with `W <= 1` in the shipped
single-worker topology (a deployment with `n` workers has `W <= n`); the next complete
walk closes it. The free-space reserve absorbs the transient in the meantime.

- Concurrent max-size managed batches inside the budget: `floor((B - L) / per_batch_ceiling)`
  — `57` at the defaults and `7` under the B07 limits.
- Retained legacy files: `511` at steady state, **minus the watermark**. A pressure pass
  may free up to 5 GiB of legacy files in one pass (ten percent of 50 GiB), so the
  runbook must not promise 511 resident files under sustained pressure.
- Volume sizing is `B + reserve + spool` ≈ `50 GiB + 4 GiB + 202 MiB`. The 50 GiB is the
  *retained* term; the volume must be sized above the sum.

### The correcting walk

The shared counter is the state; there is no admitting cache. It is measured by a
bounded `os.scandir` walk that runs **outside** the volume lock: at startup, on every
reconciler tick, and when a decision finds the counter **missing, torn or unparsable**
(`counter_is_usable` is false). In that last case every preflight site — the API route,
the managed service and the worker — runs one bounded walk *before* taking the volume
lock, so the locked decision reads the measured value instead of a silent `0`. Publish
rule: the pre-walk read is taken **under the volume lock**, so a charge-before-write
writer (which holds that lock across charge, write and flush) is either before the read
or after it; a charge that starts later changes the counter before publish and forces
the raise-only branch. If the walk completed and the counter under the lock still equals
the value read before the walk, the measured truth is written exactly (downward allowed,
so deletions converge); otherwise `max(walked, current)` is written so a concurrent
charge is never lowered away. An incomplete walk (entry or wall-clock budget,
`OSError`, lock timeout) changes nothing, records a `budget_probe_failure`, and degrades
the additive guard to the free-space reserve — never a refusal loop and never an aborted
startup. The residual is a coincidental decrement-plus-charge that nets back to the
pre-walk value; it is bounded by one reclamation pass and closed at the next walk.

When the `PREPARING` count itself cannot be read and no successful count has ever been
observed, `R = 0` and the additive guard fails open by at most
`N_preparing × C_attempt` until the next complete walk. If a prior high-water count
exists, the fallback reserves that higher value instead (stale-high), which can only
refuse early. Both bounds are accepted and closed by the next measurement.

Scope of the walk: `batches/**` is counted recursively (a deliberate conservative
over-count of the batch namespace, so a future owned file cannot fall outside the
measurement), and under `users/` only directories named by a canonical UUID are
counted, matching the sweep's ownership. A foreign `users/<name>` directory is not
counted.

The walk's entry budget is derived from the configured limits (`max_attempts`,
`max_intermediate_bytes`, members and the legacy file size), not from the 200-entry
cleanup bound, because a B07 batch can hold ~10^5 parquet parts. It is roughly 1.4 M
entries at the defaults and 2.8 M under B07, with a 60 s wall-clock ceiling. A limit
change re-derives it.

### Deletion correction and the pressure sweep

Every sanctioned deleter decrements the counter by the bytes it actually unlinked,
clamped at zero, under the volume lock: `BatchStaging.cleanup_pass` reports the removed
bytes and the reconciler consumes that total exactly once (`take_removed_bytes()`);
the legacy sweep reports `reclaimed_bytes` and the tick applies the same decrement.
The counter is an upper bound on the fully charged path. During the documented `W`
transient an uncharged preparation is on disk but absent from the counter, so removing
that namespace decrements bytes the counter never held; the clamp keeps the counter at
zero, and the published bound is `total_retained <= B + W * C_attempt` until the same
tick's measurement rewrites the truth. The absolute claim is therefore **not** "a
decrement can never under-count": it is "the counter is an upper bound on charged
bytes, and the `W` residual is bounded and closed at the next complete walk".

Every admission-path reclaim — including the normal reservation- or log-caused
shortfall while `staged < B` — uses the **same** bounded pressure branch: eligible
files ordered by `st_mtime` ascending across both bases, stopping at the shortfall
target or at `B * (1 - 0.10)`, whichever is reached first. It is one bounded pass per
refusal or tick (`cleanup_entries_per_pass` and `cleanup_pass_seconds`), and base
discovery under `users/` is bounded by the same entry/second budget because the pass
runs under the volume lock. It never enters `batches/` and never shortens
`STALE_FILE_THRESHOLD_HOURS`. Managed namespaces are still reclaimed only through
`cleanup_candidates -> claim_cleanup -> namespace_lock -> cleanup_pass -> _finish`; the
budget adds no deletion authority. The pass re-scans from the first directory entry;
a base whose first `entry_budget` entries are all young can delay progress until they
age out (recorded follow-up AV-2, cleanup lane).

### Refusal path and accepted costs

A shortfall on the locked admission path runs one bounded eligible-reclamation pass,
re-reads the counter once, and still refuses with the same retryable `503`
`UPLOAD_STORAGE_UNAVAILABLE` problem and finite `Retry-After`. The earlier,
unlocked bytes-only preflight is **refuse-only**: it neither reclaims nor charges,
so a deletion and its decrement can only happen while the volume lock is held. The refusal leaves no partial, no accepted row and no accepted
member; a retry after space is freed needs no manual repair. A budget refusal advances
`budget_refusal_count` only, never the free-space `refusal_count`.

Accepted costs: one `count(*)` over the indexed status column per admission decision,
inside the cross-process lock; one 32-byte atomic counter rewrite per charged block; and,
only on the refusal path, one bounded walk and one reclamation pass. There is no new
process, table, lock, sink or sweeper.

### External sinks outside the budget

The budget covers only the application's own writes under `<UPLOAD__TEMP_DIR>`
(`app_data`). Outside it, each store has its own bound or owner:

| Sink | Bound / owner |
| --- | --- |
| Parser spool | 256 MiB tmpfs at `/run/mkobi-upload-spool`, declared capacity 256 MiB; covered by the reserve, not the budget |
| Worker `/tmp`, `queue-metrics` `/tmp` | 128 MiB / 16 MiB tmpfs; no application artefacts |
| `processing_logs` (90 days), `ingestion_batches` | `postgres_data`; rows, not files; purge is restart-applied |
| `redis_data` | broker; RQ TTLs |
| Container stdout/stderr | Docker daemon; bounded by the compose `logging:` block (10 MiB x 3) |
| nginx tmpfs (`/tmp`, `/var/cache/nginx`, `/var/run`) | kernel/cgroup; documented as an external bound, **not resized here** (no evidence-based size) |
| `batch_locks/`, `.staging_volume.lock` | design-bounded lock metadata; never reclaimed by storage pressure |

The per-file byte limit, the per-member and per-batch managed limits, the upload rate
limit and the format checks are unchanged: the budget and reserve are additive to them.
`0` on either guard disables only that guard and is accepted only outside a guarded
tier.

The last decision is visible: `/health/detailed` publishes the artefact counter, the
configured budget, the reservation, and the two budget counters beside the reserve
observation under the existing `stale_processing_reconciler` component (see [Health API
→ The capacity observation](../05-health/health-api.md#the-capacity-observation)).

### Per-deployment controls

| Deployment | `B` / reserve | File log | stdout bound | Spool | `processing_logs` |
| --- | --- | --- | --- | --- | --- |
| Base production (`docker-compose.yml`, profile `production`) | `53687091200` / `4294967296` | `LOGGING__LOG_FILE` unset; `L = 0` | compose `local` 10 MiB × 3 on `migrate`, `app`, `rq-worker`, `queue-metrics`, `nginx`, `db`, `redis` | 256 MiB tmpfs; covered by the reserve | 90 days, startup purge |
| Dev override (`docker-compose.override.yml`) | inherited base values; `LOGGING__LOG_FILE=""` | blank path → no handler; `L = 0` | same base services plus `frontend` (10 MiB × 3) | inherited tmpfs | 90 days |
| B07 overlay (`docker-compose.b07.override.yml`) | same `B`, B07 managed limits (`per_batch_ceiling = 6845104128`) | as base | as base | spools onto `app_data`; covered by the reserve, not the budget | 90 days |
| Test (`docker-compose.test.yml`) | harness: `conftest.py` sets `UPLOAD__DATA_VOLUME_RESERVE_BYTES=0` and `UPLOAD__DATA_VOLUME_BUDGET_BYTES=0` | not enabled | no `logging:` block (non-operational stack) | run-scoped temp root | not exercised |
| Parity (`docker-compose.parity.yml`) | harness: zeroed as the test tier | not enabled | no `logging:` block | tmpfs | not exercised |

The test and parity stacks are non-operational harnesses: zeroing the budget and
reserve is what keeps them independent of host free space, and they intentionally do
not declare a container `logging:` bound. Criterion 2 applies to the deployable forms
(production, dev, B07); the harness forms are recorded here so the omission is explicit,
not silent.

## Retired Helpers

`services/file_cleanup.py` once held three functions. Two have been removed because no
production caller existed: a task-file reclaimer that read the in-memory queue's own
status registry (deleted along with that queue, so it lost its only data source and
re-derived a path from a loose glob that swallowed every failure), and a duplicate of
the startup log-retention sweep that arrived later as a drive-by paste and was never
wired.

This page **never named either helper**, so no claim here needed retracting. The live
retention sweep is `DatabaseStarter.cleanup_old_logs`: it is **restart-applied** (called
once from startup, not on the reconciler tick), it keeps the `<= 0` retention guard and
the dedicated engine, and its `DELETE` is now chunked and capped per run so one long
statement cannot hold a lock on a large table. When `finished_at` is null (e.g. a job
interrupted mid-run), it falls back to `started_at` for the age comparison against the
`LOGS_RETENTION_DAYS` window.

Three further selectors were removed outside this module and are documented above under
[The `*.csv*` glob is an age sweep, not a selector](#the-csv-glob-is-an-age-sweep-not-a-selector):
`find_task_file`, `DataService.trigger_processing` and the `IDataService.trigger_processing`
protocol declaration. None of them had a route caller, and each re-derived a path from a
record that carries no name — so each promised a per-record removal that could not exist.
The age sweep they left behind is the only `*.csv*` glob in `src/`.

## Cross-References

- [Processing API](processing-api.md) - Managed ingestion batch contract and processing pipeline
- [Task Queue](task-queue.md) — Historical record of the in-process queue and its removal
- [Task Queue Migration](../11-guides/task-queue-migration.md) — The RQ migration decision record and operational documentation
- [Backend Architecture](../06-backend/architecture.md) — Startup lifecycle and Clean Architecture layering
- [Docker Guide](../11-guides/docker.md) — Volume configuration and permission setup