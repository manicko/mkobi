# 94 — Managed upload stage observability (350 → 351 ∥ 352)

This execution addendum owns the implementation half of THF-07, THF-08 and THF-09 from [Plan 93](93-theiss-dashboard-rework-and-ingestion-observability.md). It begins from two inputs already in the tree: commit `59ed5f9f` (task 348, the THF-06 ruling artifact, which this plan does not implement) and [`.ai/research/349-managed-upload-stage-reporting.md`](../research/349-managed-upload-stage-reporting.md) (task 349, verdict `go-with-changes`, which fixes the contract that 350, 351 and 352 implement). The [development process → Plan authoring](../../docs/00-overview/development-process.md#plan-authoring) section owns the lifecycle, dispatch, the task schema and the rule that this document carries no task status; this file carries only the order, the choices already fixed, the limits the work must respect and the evidence each task owes.

- **Milestone:** `TRR-02` "Theiss dashboard follow-ups" ([roadmap document](../../docs/roadmap/r-04-theiss-row-reduction.md#trr-02)), registered with plan `.ai/plans/92-theiss-dashboard-followups-acceptance.md`, owner `tech-lead`, `review_by` 2026-12-24. Those values are read from `.ai/roadmap.yaml`; the register and its generated views are the only place they live, and this plan does not restate or move them.
- **Acceptance route:** TRR-02 closes through a per-finding disposition for every finding in addendum 93 plus the independent verification task **359**, dispatched separately from this batch. Nothing here flips a milestone, and no implementation task in this plan is its own acceptance.
- **Scope:** 350 (backend contract and persistence), 351 (progress presentation), 352 (correlated stage events). Task 348 sits beside this graph as an input with no code edge; no file it names is shared with 350–352.

## 1. Order

```mermaid
flowchart LR
    T349["349 · contract note"] --> T350["350 · backend contract + persistence"]
    T350 --> T351["351 · progress UI"]
    T350 --> T352["352 · correlated events"]
    T351 --> T359["359 · independent verification"]
    T352 --> T359
```

| Position | Task | Why it sits here |
| --- | --- | --- |
| 1 | **350** | It alone changes the wire contract, the ORM models and the schema. It runs alone in its position because a migration and a published additive contract cannot be interleaved with a consumer that assumes either shape. |
| 2 | **351 ∥ 352** | File sets are disjoint — 351 owns `frontend/src/features/upload/**`, `frontend/src/shared/types/ingestionBatch.types.ts` and `docs/07-frontend/upload-ui.md`; 352 owns the route, service, worker, `prepare_batch`, `logging_config.py` and `docs/06-backend/logging.md`. Both consume 350's stage seam, so both wait for it. |
| 3 | **359** | Outside this plan and this batch: it verifies 349–352 together on one disposable stack and is dispatched on its own. |

One Implementor executes 350, then 351, then 352, even though 351 and 352 do not overlap: 352's event fields must agree with the stage names and durations 350 just published, and the transfer-channel defect 351 fixes is diagnosed from the same status payload. Serialising them through one owner keeps that agreement in one head instead of resolving it in review.

Read-only exploration of 350's seams by 351/352 before 350 lands is allowed; editing them is not.

## 2. Fixed decisions

These are settled. `D1`–`D10` restate the Tech Lead's acceptance of 349's `go-with-changes` verdict: they are conditions, not preferences. `D11`–`D12` are limits verified while writing this plan and are binding on the same terms.

| ID | Decision | Where it binds |
| --- | --- | --- |
| **D1** | **Additive, optional, backwards-compatible contract only.** `BatchStage` is a `StrEnum` `{admitting, queued, preparing, finalizing, awaiting_confirmation}`. `BatchStatus` gains `stage: BatchStage \| None`, `stage_started_at`, `stages: tuple[BatchStageSpan, ...]` (at most 8, ordered by start, at most one open span), `created_at`, `finished_at`, `attempts`. `BatchMemberStatus` gains `preparing_started_at` and `prepared_at`. `BatchStageSpan` carries `stage`, `started_at`, `ended_at`. Every addition is optional and defaulted, so a legacy row omits them and an older client ignores unknown keys. | 350; the frontend mirror in 351; the mirror must keep the new members optional or every existing fixture stops compiling. |
| **D2** | **Persistence is five nullable batch instants and two nullable member instants**, one forward Alembic revision, no backfill, no index: batch `queued_at`, `preparation_started_at`, `preparation_completed_at`, `finalizing_started_at`, `confirmation_started_at`; member `preparing_started_at`, `prepared_at`. **Verified: the single Alembic head in `alembic/versions/` is `000000000011`** (revision `000000000004` is deliberately unused), so the new revision is `000000000012` with `down_revision = "000000000011"`. | 350 only; it is the only task allowed to touch schema. |
| **D3** | **Exactly one new statement**: a fenced, best-effort `UPDATE` writing the `finalizing` marker immediately *before* the publication transaction. The publication transaction stays one atomic commit; `enter_publication` never moves earlier; nothing commits inside it; a failed marker logs a warning and the publication proceeds. | 350; 352 logs the marker at the same seam. |
| **D4** | **Per-attempt reset and stall rule.** `claim_execution` sets `preparation_started_at` and clears `preparation_completed_at` / `finalizing_started_at`; `confirm_load` and `revoke_and_redeliver` set `queued_at` and clear the same fields; `confirmation_started_at` survives so the pause stays measurable. A stage is published only while the lease that owns it is live — otherwise `stage=None` and the projection falls back to `status`. The publication fence keeps its existing CAS predicates. | 350 (projection and writes); 351 renders the fallback, not a guess. |
| **D5** | **Task 178 is superseded narrowly, and the supersession is written down.** THF-07 replaces 178's "no telemetry, no weighted percent, no ETA, no new table" *for the managed upload path only*. 178's indeterminate presentation stays as the fallback whenever `stage` is absent; the no-ETA, no-weighted-percent, no-new-table and unchanged-polling rules are **retained**. 350 and 351 both state this in the documentation they edit. | 350 (`docs/03-processing/processing-api.md`), 351 (`docs/07-frontend/upload-ui.md`). |
| **D6** | **Measurement is not estimation.** `progress` remains a milestone ratio over member counts and stays in the payload for compatibility; once `stage` exists the surface shows the stage plus measured elapsed and stops showing a percentage during `finalizing`. No quantity without a denominator is invented. | 350's projection, 351's presentation, 352's event fields. |
| **D7** | **351 fixes the transfer channel defect.** Project the lane's real per-member byte ledger into `resolveBatchView` (preferred) or stop labelling server progress as `Transfer`; keep "N of M transferred" as its own channel and note that it counts failed members; **amend the pinned assertion** in the `finalization presentation` block of `frontend/src/features/upload/model/__tests__/managedBatchState.test.ts` (the case asserting the progress line reads `Transfer 99%`) instead of only adding cases. | 351. |
| **D8** | **352 emits one structured event per seam, on the existing sink.** Correlation is `batch_id:generation`, plus `attempt` and `execution_token` on execution-scoped events; durations come from `perf_counter()` at the seam, never from two database reads. Volume stays ≤ 2 + member count per attempt; no new sink or table; never per row, per status poll or per heartbeat. | 352; 353/354 own sinks and retention. |
| **D9** | **The overhead budget lives in a new focused module**, `tests/dashboard_packages/test_batch_stage_timing.py`, carrying 349 §8's gates: statements per execution `B − A ≤ 2`, committed rows `+0`, extra status reads `0`, status payload `≤ +2 KB` for an 11-member batch, status read p95 `≤ 10 ms` and `≤ +15 %` relative, whole-run paired median `≤ max(50 ms, 2 % of A)`. Not `test_batch_runtime_verification.py`, which measures verification-SQL counts, not stage overhead. | 350 authors it; 352 reuses its statement counter as proof that logging adds no statement. |
| **D10** | **Generated artifacts are regenerated in the same change**: `.ai/context/openapi.json`, `frontend/src/shared/api/generated/api.ts` and `.ai/context/api-inventory.json`, with `config-check --contracts` and `api-inventory -Check` clean. | 350. |
| **D11** | **The pinned migration head moves with the schema.** `tests/dashboard_packages/theiss_installed_release_check.py::PINNED_MIGRATION_HEAD` is `000000000011` and is compared against the repository's real head by `test_pinned_migration_head_is_the_tracked_head_revision`; a revision added without moving the pin fails that test for the right reason. The revision also gets its entry in the migration policy and the schema document, following the existing forward-only nullable-column pattern. | 350. |
| **D12** | **The choices that constrain future work go to the decision register before TRR-02 acceptance**, as the plan contract requires: the published stage contract (D1–D2) and the narrow 178 supersession (D5) each need one row naming the ruling and the rejected alternative. A plan is deleted at acceptance; the register is not. | Tech Lead at the 359 gate; not an implementation task. |

**Amendment (2026-12-10, recorded after batch 348–352 was accepted).** D1 and D2 were written before 350 shipped. The implementation dropped the `cleanup` stage and its two instants: owned-artifact cleanup runs only after a terminal settlement, when no execution stage is current, so the stage projection can never publish it. The shipped vocabulary is the five values in D1 and the shipped persistence is the five batch plus two member instants in D2; the timestamps themselves are owned by [Schema Processing → Managed batch stage instants](../../docs/09-database/schema-processing.md#managed-batch-stage-instants). No other condition in D1 or D2 changed, and D3–D12 are untouched.

## 3. Constraints

- **No endpoint, verb or status-code change.** No SSE, WebSocket or new transport, no extra polling slot, no new request header or context variable.
- **Atomic publication and the CAS fences are untouchable.** No commit inside the publication transaction, no earlier `enter_publication`, no stage value in a publication predicate. A stage write is observability: it may fail, and its failure may never change an outcome.
- **No new table, no per-row or substage persistence.** Publication substeps (`overlap`, `store`, `options`, revision) are measured in-process and reported as events, never committed separately.
- **Timestamps come from the database clock inside statements that already run.** No value is derived from `datetime.now()`, and a logged duration is never reconstructed from two reads.
- **The frontend mirror stays compatible.** New members of `BatchStatus`/`BatchMemberStatus` in `frontend/src/shared/types/ingestionBatch.types.ts` are optional, so existing fixtures and the `generated/api.ts` projection keep compiling; `npm --prefix frontend run build` and `npm --prefix frontend run check` must stay clean.
- **The offline guards keep their meaning.** `config-check --offline` rejects a reintroduced hardcoded upload limit in `frontend/src/features/upload/**` and a static `maxItems` on the batch DTO; neither task may satisfy its criteria by reintroducing either.
- **English only; AGENTS.md rules apply**, including no `print()`, Pydantic v2 typing on the wire, and documentation kept current in the same change. No unrelated refactor, no drive-by cleanup, no new abstraction.
- **Every task leaves the previously green checks green**, in particular the publication and recovery suites and the 178-era frontend suite, which are the regression bound for an additive contract.

## 4. Gates

Each gate is a named check with an owner; a gate that is not met returns the work, it never passes by omission.

| Gate | Exit condition | Owner |
| --- | --- | --- |
| **G-350** | New contract round-trips through the API and the worker; migration applies forward and reverses on a disposable database; `config-check --contracts` and `api-inventory -Check` clean; the §8 budget met; publication atomicity proven unchanged. | Implementor, verified by 359 |
| **G-351** | The view shows transfer completion and the true current stage, the pinned `Transfer 99%` assertion is amended with recorded before/after evidence, elapsed time ticks locally with no extra network work, and the fallback path (no `stage`) is the pre-existing presentation. | Implementor, verified by 359 |
| **G-352** | One ordered, redacted trace per success and per failure/retry case, correlated by `batch_id:generation`, with volume within the bound and statement count unchanged from G-350's arm. | Implementor, verified by 359 |
| **G-359** | Independent verification of 349–352 on one disposable stack; a called-out verdict per finding. | Codex, separate dispatch |

## 5. Evidence mapping

| Task | Evidence owed | Producing check | What the evidence proves |
| --- | --- | --- | --- |
| **350** | Focused API/worker results, typed contract snapshot, one callable lifecycle trace, baseline/modified timing, migration path exercised. | `.\Makefile.ps1 test-select tests/dashboard_packages/test_batch_api.py tests/dashboard_packages/test_batch_runtime_verification.py tests/dashboard_packages/test_batch_publication.py tests/dashboard_packages/test_batch_recovery.py` | Existing status, publication and recovery behaviour survives the additive contract. |
| **350** | Stage ordering, per-attempt reset, resume/retry ownership, terminal and legacy-payload behaviour. | `.\Makefile.ps1 test-select tests/dashboard_packages/test_batch_stage_timing.py` (callable trace and the §8 pairs in the same module) | One execution drives `admitting → queued → preparing → finalizing → completed`, a second run after `revoke_and_redeliver` starts a fresh span chain, a legacy payload without new keys still validates. |
| **350** | Measured overhead against D9. | Same module: statement counter via `before_cursor_execute`, `perf_counter()` durations inside the test container, ≥ 30 status reads per arm, `A/A` control | `B − A` statement delta ≤ 2, rows +0, payload ≤ +2 KB, p95 ≤ +10 ms and ≤ +15 %. |
| **350** | Typed contract snapshot and generated artifacts. | Extended `test_openapi_exposes_the_observation_window_on_batch_status` in `tests/dashboard_packages/test_batch_api.py`; `npm --prefix frontend run generate`; `.\Makefile.ps1 config-check --contracts`; `.\Makefile.ps1 api-inventory -Check` | New fields are published, optional and absent from `required`; the committed OpenAPI document, the generated TypeScript and the inventory agree with the live app. |
| **350** | Migration path and head pin. | `.\Makefile.ps1 migration-check`; forward/reverse rehearsal on a disposable database per `docs/09-database/migration-index-policy.md`; `.\Makefile.ps1 test-select tests/dashboard_packages/test_theiss_installed_release_check.py` | One head, no drift, both directions clean, the pinned head equals the tracked head. |
| **350** | The marker cannot change an outcome. | `tests/dashboard_packages/test_batch_publication.py` (existing atomicity assertions plus a marker-failure case) | A failed marker logs and the publication still commits as one transaction. |
| **351** | View-model and component behaviour under a fake clock and controlled poll state. | `.\Makefile.ps1 fe-test-fast BatchProgress.test.tsx ManagedBatchUploadModal.test.tsx managedBatchState.test.ts useManagedBatchController.test.ts` | Stage labels, locally ticking elapsed, frozen completed durations, transfer completion separate from processing, retry/wait/terminal wording, no extra reads while the clock ticks. |
| **351** | The pinned contradiction is corrected, not duplicated. | The amended case in the `finalization presentation` block of `managedBatchState.test.ts`, shown failing against the old view and passing against the new one | `Transfer` reports the lane's own byte ledger (or is no longer labelled as transfer), and the server percentage is no longer presented as transfer progress. |
| **351** | Callable status parity. | A view-model fixture captured from a real `BatchStatus` produced by 350's contract | The rendered stage is the server's stage; nothing is derived client-side that the server did not measure. |
| **351** | Rendered evidence and build. | Rendered captures per the [browser evidence guide](../../docs/99-reference/browser-evidence-guide.md) for active processing, finalizing and a terminal outcome; `npm --prefix frontend run build` | The screen is coherent at each stage, and the build is clean. |
| **351** | Operator-facing guidance, with the D5 supersession stated. | Updated `docs/07-frontend/upload-ui.md` | The presentation rules and their fallback are documented where an operator reads them. |
| **352** | Ordered, redacted trace across API and worker for success and for failure/retry. | `.\Makefile.ps1 test-select tests/dashboard_packages/test_batch_runtime_verification.py tests/dashboard_packages/test_batch_recovery.py tests/dashboard_packages/test_batch_publication.py`; a captured excerpt kept under `.ai/tmp` and quoted in the commit body | Stage starts, completions, durations, outcomes and reasons are retrievable in order by one correlation id, with retry and failure ordering intact. |
| **352** | Bounded volume, no per-row or per-poll logging. | Counted records per attempt in the same suites | ≤ 2 + member count events per attempt, zero from the status path and zero from heartbeat renewal. |
| **352** | Logging adds no statement and no read. | 350's statement counter re-run with logging enabled | Statement and read counts unchanged. |
| **352** | Lookup recipe. | Updated `docs/06-backend/logging.md` (managed batch correlation) | An operator can go from one batch to its ordered evidence without inventing an id. |

## 6. Failure routing

| Failure | Returns to |
| --- | --- |
| The §8 budget is missed on a deterministic gate | The design, as 349 §8 states: report the numbers and re-open the note. A budget overrun is never absorbed into the contract. |
| Contract shape has to change after 351 or 352 started | 350, then re-derive 351/352 — the contract is published before its consumers, never patched around in a consumer. |
| Publication atomicity or a CAS fence is disturbed | 350, immediately; the change is reverted to the last green state rather than repaired in a later task. |
| 351 needs a server value that does not exist | It is not computed on the client. Either 350 measures it or the surface does not show it (D6). |
| 352 needs an id, sink or table that does not exist | It does not create one. The batch identity is the correlation (D8); sinks and retention are 353/354. |
| 359 reports a mismatch for any of the three | The owning task reopens with the measured mismatch; other tasks do not absorb it. |

## 7. Dispatch inputs: task-file amendments

The task files keep their original requirements. Every change below is additive and carries an attributed comment or `addendum` block in the file, so the original scope is still readable next to the addition.

**350** — `files` gains `src/mkobi/db/models/ingestion_batch.py` (batch and member ORM classes), the new revision `alembic/versions/000000000012_add_ingestion_batch_stage_instants.py`, `src/mkobi/services/ingestion_batch_service.py` (`IngestionBatchService.status`), `tests/dashboard_packages/test_batch_api.py` (the contract snapshot case), `tests/dashboard_packages/test_batch_stage_timing.py`, `tests/dashboard_packages/theiss_installed_release_check.py` (`PINNED_MIGRATION_HEAD`), `.ai/context/openapi.json`, `frontend/src/shared/api/generated/api.ts`, `.ai/context/api-inventory.json`, `docs/03-processing/processing-api.md`, `docs/09-database/migration-index-policy.md` and `docs/09-database/schema-processing.md`; `tests_to_run` gains `test_batch_stage_timing.py`, `test_theiss_installed_release_check.py`, `api-inventory -Check` and `migration-check`; an `addendum` records the 178 supersession, the migration need, the new symbols inside already-listed files (`BatchStage`, `BatchStageSpan`) and the head pin. `blocked_by` stays `'349'`.

**351** — `blocked_by` becomes `'350'`; `files` gains the pinned test `frontend/src/features/upload/model/__tests__/managedBatchState.test.ts` and the mirror `frontend/src/shared/types/ingestionBatch.types.ts`; an `addendum` requires the transfer-ledger fix, the note that "N of M transferred" counts failed members, and the amendment of the pinned assertion rather than a new case beside it.

**352** — `blocked_by` becomes `'350'`; the duplicated `src/mkobi/services/ingestion_batch_service.py` → `IngestionBatchService.upload_member` entry is removed so the file appears once; `files` gains `src/mkobi/db/repositories/ingestion_batch_repo.py`, where the researched seam transitions (`queued`, `claimed`, `member_prepared`, `confirmation_required`, `publication_committed`, terminal writers) actually live; `tests_to_run` gains `tests/dashboard_packages/test_batch_publication.py`, where the publication success seam is proven; an `addendum` records the volume bound, the correlation shape and the reuse of 350's statement counter.

## 8. Outside this plan

Task 348's ruling (THF-06 notice lifetime and dismissal) is the maintainer's input and has no implementation task in addendum 93; its follow-up is authored after the ruling, not here. 353/354 own log sinks, rotation and retention. THF-10 through THF-13 are other batches. 359 is dispatched separately and judges this work; no task in this plan verifies itself.

## Cross-references

- [Plan 93 — Theiss dashboard rework and ingestion observability](93-theiss-dashboard-rework-and-ingestion-observability.md) — source addendum; THF-07, THF-08, THF-09 and the dispatch rules this plan follows.
- [349 — observable managed upload stages](../research/349-managed-upload-stage-reporting.md) — the execution trace, the typed contract, the persistence decision and the §8 budget.
- [Development process → Plan authoring](../../docs/00-overview/development-process.md#plan-authoring) — the contract this plan is held to.
- [Decision register](../../docs/00-overview/decision-register.md) — where D1, D2 and D5 land as rows before acceptance.
- [Migration index policy](../../docs/09-database/migration-index-policy.md) — the forward-only nullable-column pattern revision `000000000012` follows.
