# Task 349 — Observable managed upload stages: execution trace, stage contract and overhead budget

**Task:** `.ai/tasks/todo/349-design-observable-managed-upload-stages.yaml` (research gate, plan 93 finding `THF-07`, THF-08 context; milestone `TRR-02`)
**Executor:** Researcher (DeepSeek V4.1 Flash) · **Verification owner:** Codex · **Consumers:** 350 (backend contract), 351 (progress UI), 352 (operator logging), 359 (independent verification)
**HEAD:** `6116c757` (`roadmap: register Theiss rework addendum 93 under TRR-02`), worktree `C:\py_dev\mkobi\.worktrees\quick-star`
**Read-only:** no source, test, task, plan, config or document other than this note was modified. No implementation was attempted, no task file was moved, nothing was committed.

> **Verdict: `go-with-changes`** (§10). The requirement is achievable without touching the publication fence, without a new sink, without SSE and without per-row observation — but **not** by extending `BatchStatus` alone: one extra fenced observability write and a small forward migration are required, and the current `Transfer N%` channel must be treated as a defect, not as data.

---

## 0. Summary

The reported screenshot state — *"11 of 11 transferred", "Transfer 99%", "Server: preparing"* — is not a rendering glitch. Four independent, verifiable facts produce it:

1. `progress` is a **member-milestone ratio** (`min(99, (uploaded+prepared)*99 // 2n)`), so an 11-member batch pinned at `uploaded = prepared = 11` is arithmetically **exactly 99**, and no later phase can move it. Publication and queueing have no term (§3.1).
2. The server legitimately reports `status=PREPARING` for the **entire finalization**: overlap detection, aggregate storage, option rebuild and the revision commit all run inside one transaction entered *after* `detect_append_overlap`, and `PUBLISHING` is set and completed inside that same transaction — so a separate status reader never observes it at all (§2.3, §3.2).
3. The `Transfer N%` line in the dialog is **a relabel of the server percentage**: `publishResponse` calls `resolveBatchView` without the local per-member byte ledger, so `transferFor` falls back to `batch.progress`. The lane's real byte ledger (`snapshot.transfer`) is never rendered (§3.3).
4. `uploaded_members` counts every member that left `DECLARED`, **including failed members**, so "11 of 11 transferred" can coexist with a failed file (§3.4).

None of the stage durations are measurable today because `updated_at` is rewritten by every CAS *and by the 20-second lease heartbeat*, and members carry no timestamps at all. The recommendation is an additive, optional, server-clock stage contract backed by five nullable batch columns and two member columns written inside compare-and-set statements that already run, plus **one** new fenced best-effort write immediately before the publication transaction. Measured cost gate: **≤ 2 extra statements, 0 extra rows, ≤ 2 KB payload, ≤ 10 ms status p95**. *(Amended 2026-12-10 against the shipped batch 348–352: the original count was six batch columns, which included the two `cleanup` instants the implementation did not ship — see §7.1.)*

---

## 1. Evidence base

| Evidence | Source | Result | Confidence |
|---|---|---|---|
| Status contract | `src/mkobi/models/ingestion_batch.py:915-975` | `BatchStatus` carries `status`, `members[]`, `uploaded_members`, `prepared_members`, `progress`, `admission_deadline`, `server_time`, `observation_window_seconds`, `overlap`, `result`; **no `created_at`, no `finished_at`, no stage, no attempts** | HIGH (source) |
| Persistence | `src/mkobi/db/models/ingestion_batch.py:34-120, 128-174` | batch: `created_at`, `updated_at`, `admission_deadline`, `expires_at`, `finished_at`, `generation`, `attempts`, `execution_token`, `lease_deadline`; members: **no timestamp column at all** | HIGH (source) |
| `updated_at` is not a stage start | `src/mkobi/db/repositories/ingestion_batch_repo.py:143-159` + `renew_execution:261-275` | every `_change` sets `updated_at=clock_timestamp()`; the heartbeat calls it every `heartbeat_seconds` (default 20 s) | HIGH (source) |
| Progress formula | `src/mkobi/services/ingestion_batch_service.py:414-427` | `progress = 100 if COMPLETED else min(99, (uploaded+prepared)*99 // (2*len(members)))`; `uploaded = sum(m.status != DECLARED)` → 11 files: 49 → 99 | HIGH (source) |
| Publication is one transaction | `src/mkobi/workers/ingestion_batch_worker.py:393-498` | `detect_append_overlap` → `enter_publication` → `store_prepared` → `rebuild_options` → `complete_publication` → **one `db.commit()`** | HIGH (source) |
| Ordering inside it | same, `406-451` | overlap detection runs **before** `enter_publication`, i.e. while the committed status is still `PREPARING` | HIGH (source) |
| Preparation is sequential per member | `src/mkobi/data/processing/package_batch.py:826-872` | `for declaration in admission.members:` … `on_member_prepared(member)`; two committed writes per member (`start_member`, `record_prepared_member`) | HIGH (source) |
| Delivery timeout | `src/mkobi/core/task_queue.py:122,154-156`; `config.py:1489` | `job_timeout_seconds` default **900**, delivery grace 60; the observation window is admitted duration + 300 | HIGH (source) |
| Transfer channel is a relabel | `frontend/src/features/upload/model/useManagedBatchController.ts:1457` + `managedBatchState.ts:1017-1051` | `resolveBatchView({ dashboardId, batch, now, overlap })` — no `transfer` input, so `transferFor` returns `authoritative` = `batch.progress` | HIGH (source) |
| Finalization projection (178) | `managedBatchState.ts:1087-1111`, `BatchProgress.tsx:272-284, 429-512` | all-prepared non-terminal → server percentage withheld, indeterminate bar + evidence-only notice | HIGH (source, and 178's recorded tests) |
| 178's accepted constraint | `.ai/tasks/done/178-show-truthful-import-finalization-progress_DONE.yaml`, recovered from git (`73c46999` added it; readable at `28ad617c^`); batch validation entry in `.ai/plans/62-...md` at `4cfcd3cc` | "No new telemetry table, status polling loop, weighted percent or ETA" | HIGH (git) |
| No request correlation id | grep `Request-Id`, `x-request-id`, `request_id` under `src/mkobi` | only `registration_requests.id`; **no request-id middleware, no header, no context var** | HIGH (source) |
| Structured logging exists | `src/mkobi/core/logging_config.py:115-189` | `JSONFormatter` merges `logger.info(msg, extra={...})` keys into the JSON event | HIGH (source) |
| Task-required checks | `.\Makefile.ps1 test-select tests/dashboard_packages/test_batch_runtime_verification.py`; `.\Makefile.ps1 fe-test-fast BatchProgress.test.tsx` | **16 passed in 7.37 s**; **1 file, 37 tests passed**, 3.87 s | HIGH (measured, §11) |

External references used are listed in §12; each claim drawn from them is quoted or paraphrased from the cited page.

---

## 2. Execution path, end to end

### 2.1 Admission (client-driven, server-owned state)

1. `POST /dashboards/{id}/ingestion-batches` → `IngestionBatchService.create` (`ingestion_batch_service.py:494-543`) writes the batch row (`status=ADMITTING`, `created_at=updated_at=now`, `admission_deadline`, `expires_at=now+lifetime`, `generation=1`, `attempts=0`) and one member row per declaration (`DECLARED`). **`created_at` is the only stage instant that exists today.**
2. `PUT …/members/{member_id}` → `upload_member` (`:545-751`) streams 8 KiB chunks under the volume reserve, validates the file, then `record_uploaded_member` CASes `DECLARED → UPLOADED` and stores `compressed_bytes`. Its `_change` sets `updated_at`, which is then overwritten by every later CAS.
3. `POST …/finalize` → `accept_admission` CASes `ADMITTING → QUEUED` (only when every member is `UPLOADED`, inside `admission_deadline`), then `_deliver` submits one RQ job whose `job_timeout` is the admitted execution duration + 60 (`task_queue.py:154-156`).

### 2.2 Worker claim and preparation

4. `process_ingestion_batch` → `run_ingestion_batch` (`worker:579-835`). `claim_execution` (`repo:229-259`) CASes `QUEUED → PREPARING`, increments `attempts`, mints `execution_token`, sets `lease_deadline`.
5. Preparation runs off-loop in a thread (`prepare_owned` → `prepare_batch`). Per member, in ordinal order: `start_member` CASes `UPLOADED → PREPARING` (committed), the Polars decode/aggregate/write runs, then `record_prepared_member` CASes `PREPARING → PREPARED` with the counts (committed). **Two short commits per member already exist** — this is the only per-file observation the system has, and it is enough.
6. A heartbeat task renews the lease every 20 s through the same `_change`, so `updated_at` moves for reasons unrelated to progress.

### 2.3 Finalization (one atomic transaction — the blind spot)

7. After all members are prepared, `publish_prepared` opens **one** session and:
   - locks the dashboard (`managed_target(lock=True)`),
   - stops the heartbeat, renews the lease,
   - runs `detect_append_overlap` — a streaming `segment_key_overlap` probe over every prepared chunk — **while the committed status is still `PREPARING`**,
   - on `KEY_OVERLAP` without a matching confirmation, CASes to `AWAITING_CONFIRMATION` and **commits** (the only visible exit),
   - otherwise `store_overlap_report` + `enter_publication` (`→ PUBLISHING`), `store_prepared` (chunked `INSERT … SELECT`, lease renewal per chunk), `rebuild_options` (one `DISTINCT` read per filter control), the revision bump, then `complete_publication` (`→ COMPLETED`, `finished_at`), and **one commit**.

Consequence: from an independent connection the batch stays `PREPARING` for the entire finalization, and `PUBLISHING` is never observable. A plain `SELECT` reads the last committed version (MVCC), so it does not block on the transaction's row lock; it simply cannot see what the transaction has written.

### 2.4 Terminal outcomes and cleanup

8. Failure/expiry/cancel settle through `_terminal` / `settle_deadline_failure` (`repo:560-651`), writing `status`, `error`, `finished_at`, clearing the token. A new generation is minted by `confirm_load` (Load) and by `revoke_and_redeliver` (reconciler), both of which reset members to `UPLOADED` and invalidate prepared outputs.
9. Cleanup is a separate claim (`cleanup_status`, `cleanup_deadline`, `cleanup_token`), driven by the reconciler loop, with `finish_cleanup` recording the outcome.

---

## 3. Why the screen contradicts itself

### 3.1 `progress` stops at 99 by construction

For `n = 11`, `uploaded = 11`, `prepared = 11`: `(11 + 11) * 99 // 22 = 99`. The ratio has exactly two terms and both are member counts, so:
- queue wait and publication contribute **nothing**;
- 99 is reachable *before* the expensive half of the run begins;
- 100 is reserved for `COMPLETED`, which cannot be known until the commit.

The number is a **milestone completion count**, not an estimate of time and not a measurement of work done.

### 3.2 `PREPARING` covers the whole finalization

Because `enter_publication` is set inside the same transaction (§2.3), and because overlap detection runs before it, every second of the long tail is reported as `Server: preparing` (`BatchProgress.tsx:61-71`). The frontend's `publishing` phase and 178's `PUBLISHING` branch are effectively unreachable in live reads — they exist in the model and are covered by tests, but a status reader never sees that status. This is why the stage wording looks "inconsistent": there is no committed state that says "prepared, now finalizing".

### 3.3 The `Transfer` percentage is not a transfer percentage

`publishResponse` (`useManagedBatchController.ts:1432-1466`) projects the batch without passing the lane's byte ledger, so `transferFor(batch, undefined)` (`managedBatchState.ts:1017-1040`) returns `{mode:'authoritative', percent: batch.progress}`. The dialog then prints `Transfer 99% · server 99%`, and 178's finalization projection prints only `Transfer 99%`. The genuinely local measurement (`state.progress`, per member, `patchTransfer`) is stored in the snapshot and never reaches the view. **Byte 99 of the last file and "milestone 99" are therefore indistinguishable on screen.**

### 3.4 "11 of 11 transferred" can include a failure

`uploaded = sum(m.status != DECLARED)` counts `FAILED` members as uploaded (`ingestion_batch_service.py:414`). That is deliberate (`docs/07-frontend/upload-ui.md:315-321`: "the server received it even when that member then failed"), but the sentence "N of N files transferred to the server" reads as readiness. 351 must not pair it with an all-clear.

---

## 4. Stage model

Stages are an **observational** vocabulary. `status` stays the authoritative state machine; `stage` answers "what is the server doing right now", and the two are deliberately not identical (§6.1 explains the one gap stage must fill).

### 4.1 Batch stages

| Stage | Entered by | Server-owned | Committed visibility today | Proposed instant | What is measured |
|---|---|---|---|---|---|
| `admitting` | `create_admission` | yes | `ADMITTING` | `created_at` (exists) | time since admission; per-file PUT latency is client-side |
| `queued` | `accept_admission`, `confirm_load`, `revoke_and_redeliver` | yes | `QUEUED` | new `queued_at` | **queue wait** = `preparation_started_at − queued_at` |
| `preparing` | `claim_execution` | yes | `PREPARING` | new `preparation_started_at` | decode + aggregate + write per member |
| — per member | `start_member` / `record_prepared_member` | yes | member `PREPARING` / `PREPARED` | new member `preparing_started_at` / `prepared_at` | per-file processing time, throughput (rows/s) |
| `finalizing` | new marker immediately before the publication transaction | yes | **invisible today** (masked by `PREPARING`) | new `finalizing_started_at` | overlap detection + store + options + revision, as one measured span |
| `awaiting_confirmation` | `await_confirmation` | yes | `AWAITING_CONFIRMATION` | new `confirmation_started_at` | user think-time (not server work) |
| `completed` / `failed` / `cancelled` / `expired` | `complete_publication` / `_terminal` | yes | terminal | `finished_at` (exists) | total wall clock, outcome |

> **Amendment (2026-12-10, against the shipped batch 348–352).** The proposed `cleanup` row is removed: owned-artifact cleanup runs only after a terminal settlement, when no execution stage is current, so the stage projection can never publish it. The closed vocabulary is the five values above; `claim_cleanup`/`finish_cleanup` keep their own `cleanup_status`/token columns and are never a stage.

Transitions are strictly server-owned and already fenced by CAS predicates on `(id, generation, execution_token, lease_deadline)`; no proposed stage introduces a new transition authority.

### 4.2 Publication substeps: measured, not live

`overlap_checked`, `aggregates_stored`, `options_rebuilt` happen inside the atomic transaction and **must not be committed separately** (that would break atomic publication and the rollback guarantee). They are therefore captured as in-process durations from `time.perf_counter()` and reported by **352's log events** (and, if ever needed for the UI, only after completion). The UI is told "finalizing" with an elapsed clock — it is not told which SQL step is running.

### 4.3 Per-file stages: keep two, not six

`UPLOADED → PREPARING → PREPARED → COMPLETED` already exists and is enough:
- preparation is strictly sequential in ordinal order (`package_batch.py:826`), so **the single member in `PREPARING` is the file being processed** — an inference from a durable invariant, not an estimate;
- `preparing_started_at` gives that file's elapsed time; `prepared_at` gives its duration and, with `counts`, its rows/second.

Sub-file stages (read / aggregate / write) would need 3 committed writes per file or a per-member JSONB rewritten 3× per file, for a message ("this file is still being read") that no user action depends on. **Rejected** (§5.2).

### 4.4 Wall clock vs active processing

- **Wall clock (what the user waits):** every instant is a PostgreSQL `clock_timestamp()` value written by the statement that performs the transition. `clock_timestamp()` returns the actual current time and changes within a transaction, unlike `now()`/`transaction_timestamp()` which return the transaction start (PostgreSQL 17, §9.9.5, §12). It is the same clock basis as the existing `server_time`/`admission_deadline` pair, so a client may subtract them without host skew.
- **Active processing (what 352 measures):** in-process `time.perf_counter()` deltas around each stage body. It excludes queue wait, lock wait and user think-time. `perf_counter()` is documented as the highest-resolution clock for short durations and, on CPython 3.13+, is the same clock as `monotonic()` (Python 3.15 docs, §12); the worker already uses `time.monotonic()` for deadlines.
- **Never mixed:** a persisted instant is never derived from a Python wall clock, and a logged duration is never derived from two database reads (round-trip latency would be included).

---

## 5. Options compared

### 5.1 Transport: bounded polling vs push

Today's polling contract (`managedBatchObservationPolicy.ts`, `OBSERVATION_LIMITS`): 2 s for the first 60 s, 15 s afterwards, hard cap 300 reads, window = `observation_window_seconds` clamped to 60 min.

| Run length (admitted) | Advertised window | Reads needed at the shipped cadence | Under the 300 cap? |
|---|---|---|---|
| 900 s (default) | 1200 s | 30 + 1140/15 = 106 | yes |
| 2400 s (B07) | 2700 s | 30 + 2640/15 = 206 | yes |
| 3600 s (client ceiling) | 3600 s | 30 + 3540/15 = 266 | yes |

Because the client anchors an absolute server instant once and renders elapsed time locally (exactly the existing `anchoredAdmissionDeadline` pattern for `admission_deadline`/`server_time`), the *clock on screen* ticks smoothly at any poll cadence; only a **stage name change** can lag, and stage changes are minutes-scale. Push (SSE/WebSocket) would add a streaming endpoint, proxy buffering/timeout configuration, reconnect and `Last-Event-ID` semantics, auth revalidation mid-stream and a new test surface — and it still could not report the in-transaction substeps, because nothing may commit them. There is also no request-scoped event bus today; only Redis pub/sub would be available.

**Recommendation: keep bounded polling, add nothing to the transport.** If a future audit shows a stage-name lag that matters, shorten the steady interval for the `finalizing` stage only (one constant, no protocol change) — but do not do that pre-emptively.

### 5.2 Observation granularity: stage boundary vs per-row

| Approach | Writes per 11-file batch | Value | Verdict |
|---|---|---|---|
| Stage boundaries (proposed) | 0 new on the happy path + **1** fenced marker before publication; 2 per member already exist | queue wait, per-stage elapsed, per-file elapsed, publication span | **adopt** |
| Per-member substeps (read/aggregate/write) | +3 per member (33 statements) or a rewritten JSONB per member | "which sub-step of which file" | reject |
| Per-row telemetry | O(rows) — up to `max_aggregate_rows` | none: no user action, and it would saturate DB and logs | reject (also forbidden by "never log per-row") |
| SSE event per row | O(rows) messages | none | reject |

### 5.3 Knowable vs estimated

| Quantity | Kind | Basis |
|---|---|---|
| members uploaded / prepared / total | measurement | stored member statuses |
| per-file rows (`source`, `eligible`, `excluded`, `aggregate`) and bytes | measurement | `IngestionBatchMember.counts`, `expanded_bytes`, `intermediate_bytes` |
| queue wait | measurement (after the change) | `preparation_started_at − queued_at` |
| preparation duration, finalization duration, per-file duration | measurement (after the change) | DB instants |
| overall elapsed, elapsed per completed stage | measurement | `server_time − created_at` / stage instants |
| confirmation wait | measurement (after the change) | `queued_at − confirmation_started_at` |
| published revision, committed counts | measurement | `result` |
| remaining preparation time, remaining publication time | **not knowable** | data-dependent; no honest estimator exists |
| "percent of publication" | **not knowable** | one transaction, no intermediate commit |
| overall ETA | **not knowable** | must not be extrapolated from member counts |

Rule for 350/351: a number is either a **measured instant/count** or it is **not shown**. `progress` may remain in the payload for compatibility, but it is a milestone ratio and must not be presented as time or as near-completion once `stage` exists.

---

## 6. Recommended typed contract (additive, backwards compatible)

### 6.1 The one gap stage must fill

`admitting`, `queued`, `preparing` and `awaiting_confirmation` map 1:1 to `status`. The only reason a separate field is needed is the state the status machine cannot express: **member preparation is finished and the atomic finalization is running**. Today that state is indistinguishable from ordinary preparation, and it is where a 15–20 minute wait is reported as `Server: preparing` at 99 %.

### 6.2 Backend models (`src/mkobi/models/ingestion_batch.py`)

```python
class BatchStage(StrEnum):
    """What the server is doing now. Observational only; never a state machine."""
    ADMITTING = "admitting"
    QUEUED = "queued"
    PREPARING = "preparing"
    FINALIZING = "finalizing"          # members prepared; verify + store + options + revision
    AWAITING_CONFIRMATION = "awaiting_confirmation"
    # No CLEANUP member shipped: cleanup runs after a terminal settlement, so no
    # execution stage exists to publish (amended 2026-12-10, batch 348–352).


class BatchStageSpan(BatchContract):
    stage: BatchStage
    started_at: datetime               # database clock
    ended_at: datetime | None = None   # None for the current stage


class BatchMemberStatus(BatchContract):
    ...                                # unchanged
    preparing_started_at: datetime | None = None
    prepared_at: datetime | None = None


class BatchStatus(BatchContract):
    ...                                # every existing field unchanged
    created_at: datetime | None = None
    finished_at: datetime | None = None
    stage: BatchStage | None = None            # None when terminal or unknown
    stage_started_at: datetime | None = None   # present exactly when stage is present
    stages: tuple[BatchStageSpan, ...] = ()    # current generation, ordered, bounded
    attempts: int | None = None
```

Rules (enforced with `model_validator(mode="after")`, tolerant of legacy rows):

- `stage is None` ⇔ terminal status **or** the stage is unknown (older row, expired lease). A legacy row simply omits every new field.
- `stage_started_at is not None` ⇔ `stage is not None`.
- `len(stages) <= 8`; ordered by `started_at`; at most one open span; the open span's `stage` equals `stage` when both are present.
- `stages` describes the **current generation only** (a retry starts a new span chain; `attempts` states how many runs preceded it).
- a member's `prepared_at` is set only for `PREPARED`/`COMPLETED`; `preparing_started_at` only for `PREPARING`/`PREPARED`/`COMPLETED`.
- every instant is timezone-aware and produced by `clock_timestamp()`; no value is ever computed from `datetime.now()`.

Defaults mean an **older server answer stays valid** for a new client (`stage` absent → `null` → fall back to today's phase label + 178's indeterminate finalization), and an **older client ignores unknown JSON members**. No endpoint, verb or status code changes; `.ai/context/api-inventory.json` must be regenerated by 350.

### 6.3 Frontend mirror (`frontend/src/shared/types/ingestionBatch.types.ts`)

```ts
export type BatchStage =
  | 'admitting' | 'queued' | 'preparing' | 'finalizing'
  | 'awaiting_confirmation'

export interface BatchStageSpan {
  stage: BatchStage
  started_at: string
  ended_at: string | null
}

export interface BatchStatus {
  // ...existing fields unchanged
  created_at?: string | null
  finished_at?: string | null
  stage?: BatchStage | null
  stage_started_at?: string | null
  stages?: BatchStageSpan[]
  attempts?: number | null
}
```

`resolveBatchView` gains a pure `resolveStagePresentation(view, now)` that returns the current stage label, its locally ticking elapsed time (anchored once on the injected monotonic clock, like `anchorAdmissionDeadline`), the completed span list and the overall elapsed time. When `stage` is absent it returns exactly today's presentation, so 178's behaviour is preserved as the fallback.

### 6.4 What 350 must **not** do

- Do not commit inside the publication transaction, and do not move `enter_publication` earlier to "make PUBLISHING visible": that would publish a `publishing` status before the overlap gate decides, and would re-introduce contradictory wording.
- Do not add a publication weight to `progress` (that is an estimate, not a measurement).
- Do not add `stage` transitions to the CAS predicates that gate publication; stage is not a fence.
- Do not let a failed observability write fail the batch.

---

## 7. Persistence and migration decision

### 7.1 Decision: five nullable batch columns + two nullable member columns, one forward migration

`alembic/versions/000000000012_add_ingestion_batch_stage_instants.py` (next free revision number, `down_revision = "000000000011"`), following the existing narrow pattern of `000000000011_add_ingestion_batch_confirmed_report_digest.py` — nullable, no default, **no backfill**:

| Column | Table | Written by (existing statement unless marked) | Read as |
|---|---|---|---|
| `queued_at` | `ingestion_batches` | `accept_admission` CAS; also `confirm_load` and `revoke_and_redeliver` (new generation) | queue wait start |
| `preparation_started_at` | `ingestion_batches` | `claim_execution` CAS | worker start |
| `preparation_completed_at` | `ingestion_batches` | `record_prepared_member`, only when the last member is recorded | preparation end |
| `finalizing_started_at` | `ingestion_batches` | **one new fenced best-effort `UPDATE`** immediately before the publication transaction | finalization start |
| `confirmation_started_at` | `ingestion_batches` | `await_confirmation` CAS | pause start |
| `preparing_started_at` | `ingestion_batch_members` | `start_member` CAS | per-file start |
| `prepared_at` | `ingestion_batch_members` | `record_prepared_member` CAS | per-file end |

**Amendment (2026-12-10, against the shipped batch 348–352).** The proposed `cleanup_started_at`/`cleanup_finished_at` pair was not shipped. `cleanup` is not a stage: it runs only after a terminal settlement, so the projection can never publish it, and `cleanup_status`/`cleanup_token` already describe it. Revision `000000000012` therefore adds **five** batch instants, not six — five batch plus two member columns, seven in total.

`finished_at` already exists and serves as the terminal instant; `created_at` already exists and is simply published. Publication substeps (`overlap_checked`, `stored`, `options_rebuilt`) are **not persisted**.

### 7.2 Why typed columns and not a JSONB timeline

| Criterion | Typed nullable timestamptz | Bounded JSONB timeline |
|---|---|---|
| Migration cost | one revision, 7 nullable columns, no backfill | one revision, 1–2 JSONB columns |
| Write cost | each value is added to a `values(...)` in a statement that already runs; **zero extra statements** | needs read-modify-write of the document in the same CAS, or a fetch+rewrite |
| Typing | ORM + Pydantic scalar, no parser | needs a Pydantic model and legacy-shape tolerance (the repo has precedent: `member_counts_of`, `build_overlap_report`) |
| Operator queries / indexes | direct SQL, indexable | `->>` extraction only |
| Extensibility | a new stage = a new nullable column (small churn; the stage set is closed at five) | new keys, no migration |
| Lost-update risk | none (disjoint columns) | a stale document copy can drop an entry |

The stage set is **closed and small**, and the payload is a client-shaped document only for `result`, `overlap_report` and `counts`. Stage instants are scalar facts, so typed columns win. Choose JSONB only if 350's design review expects more than ~10 stage types — it does not.

### 7.3 Attempt, resume and retry semantics (must be preserved)

- **Reset rule:** `claim_execution` sets `preparation_started_at` and **clears** `preparation_completed_at` / `finalizing_started_at`; `confirm_load` and `revoke_and_redeliver` set `queued_at` and clear the same fields. `queued_at` therefore always describes the newest attempt, and `confirmation_started_at` is kept so the pause duration stays computable. `attempts` tells the UI/operator that earlier runs existed; their detail is in 352's log events, not in the row.
- **Generation fencing:** the new marker write uses the existing claim predicate (`id`, `generation`, `execution_token`, `status IN EXECUTING`, live lease). A stale worker cannot write a stage into a superseded generation.
- **Stall rule:** a stage is published only while the execution lease that owns it is live. If `lease_deadline <= server_time` and the status is non-terminal, the projection returns `stage=None` (fall back to status). That prevents a hard-killed worker's last `finalizing` marker from being shown as "still publishing" until the reconciler redelivers.
- **Publication fence is untouched:** the marker is written *before* the transaction and commits nothing about the publication. A failed publication rolls back; a new generation resets the marker. Best-effort: a marker failure logs a warning and the publication proceeds (observability never changes an outcome). A missing span means "unknown", never "zero".
- **Anchoring:** for a client, `stage_started_at`/`server_time` is used exactly like `admission_deadline`/`server_time` — one anchor on the monotonic clock, never rebased by a later read.

### 7.4 Cost statement

- Migration: one revision, 7 nullable columns on two existing tables, no data backfill, no index (`ix_ingestion_paging` on `updated_at` is unaffected). Downgrade drops the columns.
- Runtime: **+1 statement per execution** (the pre-publication marker); the other six values ride existing CAS updates; +0 rows; status payload grows by a bounded list (≤ 8 spans), measured in §8.
- Risk: none to the publication transaction; the only new failure mode is a best-effort write that is deliberately non-fatal.

---

## 8. Pre-registered overhead comparison (the budget 350 must meet)

**Module:** `tests/dashboard_packages/test_batch_stage_timing.py` — new focused module. The task file's current check (`test_batch_runtime_verification.py`) is about verification SQL counts and tampering and cannot host this budget; 350 must add the new module to its `tests_to_run`.

**Workload (deterministic):** three members generated with the existing `input_bytes(rows)` / admission helpers from `tests/dashboard_packages/test_batch_preparation.py`, 250 source rows each, the shipped Theiss-derived test definition, `ManagedBatchSettings()` defaults (`chunk_rows=2000`), one full `run_ingestion_batch` through claim → prepare → publish on the test stack. Small on purpose: the subject is per-stage overhead, not throughput (THF-12 owns throughput).

**Arms:** A = `6116c757` (baseline, captured before 350 lands), B = the change. Paired, alternating A/B/A/B per repeat, same process, same database, no concurrency.

**Repeats:** 10 pairs + 1 discarded warm-up pair per arm.

**Precision:**
- **Statements** counted with a SQLAlchemy `before_cursor_execute` listener on the engine (deterministic, zero variance) — the primary gate, because round trips, not CPU, are what a stage write adds.
- **Wall clock** with `time.perf_counter()` inside the Linux test container (Python 3.12). DB instants from `clock_timestamp()`, which is the correct within-transaction clock (PostgreSQL 17 §9.9.5).
- **Status read** latency from ≥ 30 `IngestionBatchService.status` calls per arm, p50 and p95.

**Acceptance budget (fixed before measuring):**

| Gate | Budget | Rationale |
|---|---|---|
| Statements per execution, B − A | **≤ 2** | exactly one new fenced marker; the other values ride existing CAS updates. Zero variance, so no statistical escape is needed |
| Committed rows | **+0** | no new table, no per-row write |
| Extra status reads / poll changes | **0** | transport unchanged (§5.1) |
| Status payload size | **≤ +2 KB** for an 11-member batch | ≤ 8 spans + 8 instants, measured as serialized JSON length |
| Status read p95, B − A | **≤ 10 ms and ≤ +15 % relative** | one row with 8 more columns; ~65 ms baseline p50 is measured in `docs/02-dashboards/dashboards-api.md:769` |
| Whole-run median paired delta | **≤ max(50 ms, 2 % of A's median)**; if the A/A control's median paired delta exceeds 50 ms, report the timing arm **inconclusive** and gate on the deterministic rows above | a sub-second fixture cannot resolve < 5 % reliably; the deterministic gates decide, timing is a safety net |

**Reported by 350:** the four deterministic numbers, the p95 pair, the median/σ of the paired delta, and the A/A control. A failing budget returns the design to this note rather than being absorbed.

---

## 9. Event seams and correlation for 352 (no new sink)

**Seams** (one structured event per boundary, `logger.info("managed_batch_stage", extra={...})`; the existing `JSONFormatter` merges `extra` keys — `logging_config.py:154-189`):

| Event | Where | Fields (all bounded) |
|---|---|---|
| `queued` | `accept_admission` / `confirm_load` / `revoke_and_redeliver` | `stage`, `batch_id`, `generation`, `attempt` |
| `claimed` | `claim_execution` | + `queued_wait_ms` |
| `member_prepared` | `record_prepared_member` path (`progress` closure) | + `ordinal`, `source_rows`, `eligible_rows`, `aggregate_rows`, `expanded_bytes`, `intermediate_bytes`, `duration_ms` |
| `preparation_completed` | after the last member | + totals, `duration_ms` |
| `confirmation_required` / `confirmed` | `await_confirmation` / `confirm_load` | + `level`, `matching`, `identical` (report totals only) |
| `finalizing_started` | the new marker | + `prepared_members` |
| `publication_committed` | `complete_publication` | + `revision`, `counts`, `overlap_ms`, `store_ms`, `options_ms` |
| `settled` | every terminal writer | + `status`, `error_code`, `duration_ms` |

**Correlation:** the API tier has no request id and no middleware that mints one (verified by grep: the only `request_id` symbols are `registration_requests.id`). The only stable key that already exists is the batch identity:

```text
correlation_id = f"{batch_id}:{generation}"     # one logical run
attempt token  = execution_token (UUID)         # the exact execution, when a claim exists
```

Log `batch_id`, `generation` and `attempt` on every event; add `execution_token` on execution-scoped events. Do **not** invent a new id, header or context var, and do not put the same identity in a new table.

**Volume:** ≤ 2 + `member_count` events per attempt (13 for 11 files) + terminal, i.e. ≤ ~20 lines per batch. **Never** per row, **never** per status poll (the client can poll 266 times per run; nothing in the status path logs), **never** on heartbeat renewal (4 500 lines/day per stuck batch). Substage durations (`overlap_ms`, `store_ms`, `options_ms`) are measured in-process with `perf_counter()` at the seams above.

---

## 10. Verdict: `go-with-changes`

`go-with-changes` to 350 (backend contract + persistence), and 351 must implement the presentation rules below. The changes are mandatory conditions, not preferences:

1. **Additive contract only.** New fields optional and defaulted; no endpoint or status change; regenerate `.ai/context/api-inventory.json`.
2. **One extra statement, forward migration.** Five batch + two member nullable instants (the `cleanup` pair was dropped at implementation; see §7.1); one fenced, best-effort marker before the publication transaction; explicit per-attempt reset rules (§7.3).
3. **Publication stays atomic.** No commit inside the publication transaction, no earlier `enter_publication`, no weighted `progress`, no ETA, no "percent of publication".
4. **Measurement ≠ estimate.** `progress` remains a milestone ratio; once `stage` exists the UI shows stage + measured elapsed, and stops presenting a percentage during `finalizing`.
5. **Fix the transfer channel (351).** Either project the lane's own per-member byte ledger into `resolveBatchView` (preferred) or stop labelling server progress as `Transfer`. Today's label is a defect, not a design.
6. **Transport unchanged.** No SSE, no new endpoint, no extra reads; elapsed time ticks locally from one anchored instant.
7. **No per-row or substage persistence.** Rejected in §5.2; substage durations belong to logs.
8. **Meet the §8 budget.** A failed budget re-opens the design.

### 178 supersession — stated plainly

Task 178 (accepted 2026-11-28, `73c46999`; validated in the plan-62 batch entry at `4cfcd3cc`) deliberately decided: *no new telemetry table, no status polling loop, no weighted percent, no ETA*, and showed the honest indeterminate finalization that this note preserves as the fallback. **THF-07 supersedes that constraint for the managed upload path**: the maintainer's current directive is that stages and durations must be *measurable*, which the indeterminate presentation alone cannot deliver. The supersession is narrow and must be recorded in 350/351's docs:

- 178's projection stays as the **fallback** whenever `stage` is absent (old server, legacy row, stalled lease);
- 178's notice text ("the server is still finishing publication") stays truthful for `preparing`→`finalizing` transitions and is **kept alongside** the named stage rather than replaced by it: the shipped presentation gates the indeterminate finalization on its own state (every member prepared while the status is still `preparing`/`publishing`), not on the presence of `stage`, and the notice is the only explanation of why the server percentage is withheld. *(Amended 2026-12-10 against the shipped `BatchProgress.tsx` and `managedBatchState.ts`: the earlier wording said the notice "must be replaced by the named stage once `stage` exists", which the delivered behaviour does not do — the finalizing capture shows the notice and `Server: finalizing publication` together.)*
- 178's prohibition of a weighted percent and an ETA is **retained** — this note adds measurement, not estimation;
- 178's prohibition of a "new telemetry table" is retained: the change adds columns and log events, no table;
- the polling loop is retained unchanged.

---

## 11. Checks run (actual results)

| Command | Result |
|---|---|
| `.\Makefile.ps1 test-select tests/dashboard_packages/test_batch_runtime_verification.py` | Docker test image built (`mkobi-test-quick-star-65844d62-test-app`), run id `2cf0ac4e`; **16 collected, 16 passed in 7.37 s** (pytest 9.1.0, Python 3.12.15) |
| `.\Makefile.ps1 fe-test-fast BatchProgress.test.tsx` | Vitest 4.1.7; **1 file passed, 37 tests passed**, 3.87 s (transform 302 ms, tests 1.54 s) |

Neither command exercises stage timing (none exists yet); the first is 350's regression baseline, the second is the 178/021 regression baseline that any contract change must keep green.

---

## 12. References

Read on 2026-12-10:

- PostgreSQL 17, *Date/Time Functions and Operators* §9.9.5 "Current Date/Time" — `clock_timestamp()` "returns the actual current time, and therefore its value changes even within a single SQL statement", while `now()`/`transaction_timestamp()`/`CURRENT_TIMESTAMP` return the transaction start. https://www.postgresql.org/docs/17/functions-datetime.html
- Python 3.15, `time` — `perf_counter()`: "a clock with the highest available resolution to measure a short duration"; `monotonic()` is the non-decreasing clock used for deadlines and, on CPython 3.13+, `perf_counter()` uses the same clock. https://docs.python.org/3/library/time.html
- Repository: `docs/07-frontend/upload-ui.md:297-349` (the deliberate 178 behaviour and the aggregate transfer-count rule), `docs/03-processing/processing-api.md:133-196` (atomic publication and why aggregates, vocabulary and terminal status share one transaction).

---

## 13. Overlap points 350 / 351 / 352 must honour

| Owner | Must do | Must not do |
|---|---|---|
| **350** | additive `BatchStage`, `BatchStageSpan`, `created_at`, `finished_at`, `attempts`, member instants; migration `000000000012`; set instants inside the existing CAS statements; one fenced best-effort marker before the publication transaction; per-attempt reset; stall rule (`stage=None` when the lease is dead); regenerate the API inventory; add `tests/dashboard_packages/test_batch_stage_timing.py` and meet §8 | touch the publication transaction's atomicity or the CAS predicates; add a weighted percent/ETA; persist substeps; add a table; add an endpoint |
| **351** | render stage + locally ticking elapsed + per-stage history from `stage`/`stages`/`stage_started_at`; keep 178's indeterminate presentation as the no-`stage` fallback; project the lane's real per-member byte ledger into the transfer channel (or drop the `Transfer` label); keep "N of M transferred" separate from processing and note that it includes failed members; keep terminal outcomes named | derive a percentage locally; present `progress` as time; merge transfer and server channels; add a poll loop or a timer that reads the server |
| **352** | one structured event per seam with `batch_id`+`generation`(+`attempt`,`execution_token`); durations from `perf_counter()`; volume ≤ 2 + member count per attempt | add a sink or table (353 owns that); log per row, per poll or per heartbeat; invent a correlation id or header |

---

## 14. Confidence

| Claim | Confidence | Basis |
|---|---|---|
| `progress` = 99 at 11 uploaded + 11 prepared; no publication/queue term | HIGH | formula read verbatim |
| Finalization (overlap, store, options, revision) is invisible to a reader; `PUBLISHING` never committed as an observable state | HIGH | single `db.commit()` after all five steps |
| `Transfer N%` is a relabel of server progress in the production controller | HIGH | `resolveBatchView` call site has no `transfer` argument; `transferFor` fallback |
| `updated_at` cannot serve as a stage start | HIGH | `_change` on every CAS including the heartbeat |
| No request/correlation id exists in the API tier | HIGH | grep across `src/mkobi` |
| New columns can be written with zero extra statements at six of seven boundaries | HIGH | each boundary already performs an `UPDATE` on the same row |
| One extra statement is required for the finalization start | HIGH | the transaction that finalizes is entered once and commits once |
| The overhead budget is achievable | MEDIUM | derived from the statement count, not yet measured; 350 must measure it against §8 |
| Five stages are sufficient (no substage persistence needed) | MEDIUM | follows from the atomicity of publication; if 353/359 later require substage evidence in the API, this note's §5.2 rejection must be revisited |
