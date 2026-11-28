# Managed import performance and the 99% plateau

Owner: Codex. Milestone: P01. Requested 2026-11-27. Historical functional MVP acceptance is retained; acceptable import performance is a separate, unfinished outcome.

## Verified starting point

- `IngestionBatchService.status` returns 100 only for COMPLETED; otherwise it calculates `min(99, (uploaded + prepared) * 99 // (2 * member_count))`. All files transferred and prepared therefore means 99 regardless of publication work remaining. This is not an elapsed-time estimate or browser-rendering progress.
- `publish_prepared` enters publication, writes aggregates, rebuilds filter options and records the revision/completion in one transaction. An external status read can still see PREPARING while that transaction is working. Do not break atomic publication merely to expose a phase.
- Read-only dev observation at **2026-11-27 09:56:26 UTC**: batch `99bf95db-0d49-4e37-9f8d-d5464500a8dd`, 35 members, all 35 prepared, committed status PREPARING. The worker and PostgreSQL were active. A sampled long transaction was client-waiting; the application name alone does not establish which role owns it. This snapshot proves neither a deadlock nor the dominant bottleneck.
- The dev stack uses the B07 bounds. Corrected on review: the actual worker has image-baked application code, not a Windows source bind mount; its data uses a named volume. Earlier bind-mount diagnostics describe a different runtime. Verify each role's mounts before attributing latency.
- Existing 138 batching, 139 deadline settlement, 141 timing, 142 timeout and 154 DB capacity work must be reused. More timeout, memory or CPU alone is not optimization evidence. Container lifetime I/O counters are not per-import measurements.

## Execution

| Step | Owner | Status | Outcome |
| --- | --- | --- | --- |
| [176](../../tasks/todo/176-investigate-managed-import-performance.yaml) | DeepSeek | Reopened, corrections ready | Correct attribution and complete reproducible, equivalent-workload measurements |
| Research decision | Codex | Initial review completed; recheck after corrections | Publication timeout confirmed; unsafe/unmeasured recommendations withheld |
| [178](../../tasks/todo/178-show-truthful-import-finalization-progress.yaml) | DeepSeek | Ready, independent of 176 | Replace the misleading finalization percentage with a truthful indeterminate presentation |
| [179](../../tasks/todo/179-batch-managed-runtime-verification-queries.yaml) | DeepSeek | Ready, independent of 176/178 | Reduce metadata verification round trips while retaining every verification boundary |
| `G-IMPORT-PERF` | Codex | After implementation | Compare the same workload/environment before/after and verify public-flow completion, correctness and honest progress |

176, 178 and 179 are independently actionable. No speculative blocked implementation task is created for COPY or indexes. Research is not complete merely because it recommends more research: it must identify measured bottlenecks and implementation-ready remedies. Codex reviews corrections and schedules the next batch without a new user prompt.

## Architectural constraints and change check

Keep the typed ingestion pipeline, bounded memory, cancellation, lease/generation fences, null/coverage semantics, stable aggregate grain and atomic publication. Profile transfer, preparation, publication, queries and rendering separately. First prefer removing repeated invariant work or unnecessary reads/conversions/round trips at the correct lifetime. A second source package or different machine must not require hard-coded column names, source values or global stale caches.

Compare dev bind-mounted and image-baked source using the same code/data/limits. Neither a packaging improvement alone nor faster synthetic data alone proves the production pipeline improved. If evidence warrants COPY, staging tables, indexes, new progress storage or a different aggregate representation, provide the correctness, migration, rollback and operational trade-offs for Codex's decision before production implementation. Do not build a profiling platform or task queue redesign.

Progress is a separate usability defect: show the actual observable stage and measured work units, or an indeterminate stage when remaining work is unknown. Do not invent percentages, ETA, committed rows or externally visible publication state. Research proposes the smallest truthful solution; Codex settles its interface before implementation.

## Verification and limits

Use an unchanged, identified baseline and an owned disposable environment for profiling/prototypes. Never restart, cancel, attach intrusive profilers to or write into the user's active import. Small representative measurements can begin immediately; a full inventory replay must wait for adequate resources rather than compete with the active user run. No new authorization gate is required for the already-scoped disposable workflow.

Report phase timings, work counts, SQL/serialization/metadata/I/O attribution, resource deltas and profiling overhead. Repeat representative comparisons at least three times; report every result and the median. A later full-flow check validates the selected improvement on all 35 inputs. Keep full-data invariants and prior revision on failure; test cancellation, rollback, overlap and null coverage where affected. Set a performance target from measured attainable gains; no unmeasured SLA or completion date is claimed.

Research report: `.ai/research/176-managed-import-performance.md`. Raw, sanitized local measurements and scratch prototypes: `.ai/tmp/176-managed-import-performance/`. The durable report includes enough commands, environment details and compact results to reproduce the conclusions without ignored evidence.

## Codex review on 0c8aabdd

Research verdict: **reopened**, with the publication-timeout diagnosis retained. Review covers commit `a2d5071c` and current bounded worktree edits; no ingestion production change was delivered by 176.

**Independently supported:** the 99% formula and single publication transaction; the actual worker's image-baked source mounts; the real 35-member batch `249951ee` failed after about 2400 seconds with all members prepared; raw benchmark sample medians and canonical results digest recompute correctly. Those medians establish what the scratch script recorded, not production-equivalent performance or a proven remedy.

| Finding | Evidence and consequence |
| --- | --- |
| Cross-job logs mistaken for preparation | `worker-upsert-timeline.csv` combines publication writes from three windows. Independent totals: first full attempt 622 calls / 4,955,059 rows; six-member success 129 / 985,872; latest full attempt 656 / 5,227,059. Together these are exactly 1,407 / 11,167,990. They are not member-part or merge throughput. Attribution by PID/job still needs completion. |
| Invalid phase/per-member arithmetic | 375 seconds / 6 members is 62.5 seconds per member **of whole-flow wall time**, not 14 seconds of preparation. The latest attempt wrote far more than the final 35 calls / 280,000 rows; a tail cannot be treated as its whole publication. |
| Benchmark transaction mismatch | `bench_publication.py` executes each statement in autocommit and disables autovacuum; production writes one atomic transaction. Each seed/checkpoint/cache state and durable setting needs matching or explicit controlled attribution. The script does not pin the deployed CPU/memory envelope. Multiple statements in one run are not three independent repetitions. |
| EXPLAIN compares different work | `explain_probe.py` first EXPLAIN ANALYZEs fresh inserts, then times a second execution on those same keys. VALUES is EXPLAINed after those rows already exist. The raw plans confirm 8000 inserts versus 8000 conflicts. The 696 ms plan and 1605 ms client number describe different executions and cannot partition a single elapsed interval. |
| Schema identity missing for COPY claim | The EXPLAIN plan names arbiter `uq`; the published benchmark DDL names `uq_aggregated_data_dashboard_graph_dims`. The EXPLAIN script assumes an existing table and does not create/assert the full schema. Its single COPY-plus-plain-INSERT observation does not establish an equivalent conflict-safe, indexed, atomic production improvement. |
| Unsupported exclusions | Zero conflicting tuples does not eliminate the cost of unique-index probes. A timeout was observed, not a proof that a longer deadline could never finish. Raising the deadline is not selected as an optimization, but must not be labelled scientifically refuted. PostgreSQL tuple statistics are estimates, not exact committed row counts. |
| Missing evidence and incorrect restriction | Task 176 explicitly permits bounded read-only waits/locks sampling, but the report says it was forbidden. Preparation, Python CPU/serialization, option/query/render costs and three-repeat comparisons are incomplete. Preserve these as missing evidence rather than accepting the task. |
| Unsafe optimization leap | Prepared Pydantic records are not proof of storage-canonical JSON identity. Skipping storage canonicalization or caching mutable runtime verification is not authorized. Token/generation alone does not prove all definition rows unchanged. |
| Reproducibility gap | The report points to ignored scripts, omits a clone-runnable benchmark/setup path, and cleanup commands are not ordered clearly (the removed container cannot answer a later command). Commit the minimal reproducible probe alongside corrected findings; keep private payloads and raw logs ignored. |

Raw arithmetic audit: `.ai/tmp/codex-176-evidence-audit.json`; exact durable numbers and controlling corrections are above. The report's banner links here so its unsupported claims are not mistaken for accepted guidance.

**Selected now:** 178 is a small pure presentation correction supported by the producer contract. 179 batches current definition reads (at most five verification SELECTs instead of the 21 Theiss projections), preserving the existing cadence, authorization, every validation predicate and final locked recheck. It avoids the proposed cache and proves round-trip reduction without promising an unmeasured whole-import speedup. Removing indexes, changing aggregate grain, COPY/staging, durability changes and bypassing validation remain unapproved pending corrected evidence. These are pending design choices, not external gates or tasks the user must unblock.

Current [PostgreSQL 18 EXPLAIN documentation](https://www.postgresql.org/docs/18/sql-explain.html), retrieved through Context7, confirms that ANALYZE executes modifying statements. This supports the benchmark-side-effect finding; it is not a measured cost attribution. Exact repeated measurements still require controlled equivalent physical/cache states.

## Sibling gate review completed 2026-11-28

- Independently ran the entire existing frontend suite including 175: **92 files / 1771 tests passed**, frontend lint clean, TypeScript/Vite build passed (10.36 s, existing chunk-size notice). Backend catalog/provisioning/lifecycle/resource selection: **84 passed**. No new production-code edits were made in this review.
- **170–173 accepted:** backend/catalog/client/model/picker evidence and live package keyboard selection/creation agree. Complete A01 acceptance remains open on the 174 correction and subsequent composite checks; see [Plan 71](71-admin-package-creation.md#codex-review-completed-2026-11-28).
- **174 reopened:** an owned live UI check created both modes. Package creation navigated correctly and exposed the real empty Upload dialog, but blank creation also navigated away from Admin, contrary to the confirmed compatibility rule. The task now requires mode-specific completion and a regression.
- **177 reopened:** Hide/reopen safety is retained. Two independent real `resolveBatchView` cases fail: PREPARING maps to the confirmation reason and AWAITING_CONFIRMATION maps to normal progress. `retryable` describes a different capability, not a phase. The correction must use actual status/load evidence. The full existing suite did not cover this truth table. Scratch reproduction: `.ai/tmp/codex-177-reason-regression.test.ts`; exact expected/actual values are in the task.
- The owned loopback target was usable for fresh admin checks despite the general 082 seeder rejecting its historical one-CSV V1/V2 contract assumption. It was consumed without seed fixtures, not reported as a passing 082 handoff. Its scoped teardown completed; subsequent project-labelled container/volume/network inventories were empty. No user dev/test/Qdrant resources were changed. Live responsive/paged/active-upload checks are not claimed and resume after the identified revisions.
- **All next implementation/research actions have owners:** 174, 176, 177, 178 and 179 are ready for DeepSeek. Codex immediately reevaluates their gates on delivery. No remaining current Codex check can close these gates before the named code/evidence corrections. TQ-03 alone retains its separate missing CI-runner/PR input.
