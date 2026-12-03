# Managed import performance and the 99% plateau

Owner: Codex. This file tracks the managed import performance branch and the app-memory follow-up discovered during verification. B07 release evidence remains in the functional roadmap.

**P01 review at `dfd9e67a` on 2026-11-28.** 180/181 and B06 accepted. The full-size candidate/control comparison and independent value checks close G-IMPORT-PERF / P01. B07 reopened on the newly reproduced default concurrent-read failure.

**Performance branch, reviewed at `3859bcad` on 2026-12-02.** [P08](#p08-dashboard-deletion-and-retention) and [P10](#p10-shared-dashboard-config-projection) are accepted. [P09](#p09-processing-log-retention-policy) policy and migration are accepted in the repository. Production measurement remains open. Codex owns architecture and acceptance.

## Verified starting point

- `IngestionBatchService.status` returns 100 only for COMPLETED; otherwise it calculates `min(99, (uploaded + prepared) * 99 // (2 * member_count))`. All files transferred and prepared therefore means 99 regardless of publication work remaining. This is not an elapsed-time estimate or browser-rendering progress.
- `publish_prepared` enters publication, writes aggregates, rebuilds filter options and records the revision/completion in one transaction. An external status read can still see PREPARING while that transaction is working. Do not break atomic publication merely to expose a phase.
- Read-only dev observation at **2026-11-27 09:56:26 UTC**: batch `99bf95db-0d49-4e37-9f8d-d5464500a8dd`, 35 members, all 35 prepared, committed status PREPARING. The worker and PostgreSQL were active. A sampled long transaction was client-waiting; the application name alone does not establish which role owns it. This snapshot proves neither a deadlock nor the dominant bottleneck.
- The dev stack uses the B07 bounds. Corrected on review: the actual worker has image-baked application code, not a Windows source bind mount; its data uses a named volume. Earlier bind-mount diagnostics describe a different runtime. Verify each role's mounts before attributing latency.
- Existing 138 batching, 139 deadline settlement, 141 timing, 142 timeout and 154 DB capacity work must be reused. More timeout, memory or CPU alone is not optimization evidence. Container lifetime I/O counters are not per-import measurements.

## Execution

| Step | Owner | Status | Outcome |
| --- | --- | --- | --- |
| [176](../../tasks/done/176-investigate-managed-import-performance_DONE.yaml) | DeepSeek; Codex reviewed | Accepted as research | Corrected attribution; repeatable bounded JSON-bind prototype, with remaining limits explicit |
| Research decision | Codex | Complete | Select one typed JSON document; preserve indexes, canonicalization and all guards |
| [178](../../tasks/done/178-show-truthful-import-finalization-progress_DONE.yaml) | DeepSeek; Codex reviewed | Accepted | Truthful indeterminate finalization projection and accessible rendering |
| [179](../../tasks/done/179-batch-managed-runtime-verification-queries_DONE.yaml) | DeepSeek; Codex reviewed | Accepted | Five metadata verification reads without caching or skipped guards |
| [180](../../tasks/done/180-use-single-json-bind-for-aggregate-publication_DONE.yaml) | DeepSeek; Codex reviewed | Accepted | Actual-driver median improves 36.62% empty / 32.92% retained; all five pairs per size are faster and value-identical |
| `G-IMPORT-PERF` | Codex | Accepted | Candidate published in 2,096.597 s; matched old-writer control exhausted the 2,400 s execution budget, rolled back and left zero rows. Independent source/value/warning checks pass. |

180 and 181 are accepted. Codex completed repeated-admission and full-inventory/control branches in the same review. New full-data read defects justify only 182/183; their implementation is now the next dependency.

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

## Review of batch 62 and task 180 authorization

Candidate `4cfcd3cc`, with only the pre-existing PDF test line-ending edit outside scope. Implementation of 175 is now committed in `30bd9d8c`; no uncommitted lifecycle patch is needed to reproduce the delivered app. No production source was changed during this review.

**Independent checks:** 92 frontend files / **1789 tests passed** (the observed count supersedes the report's 1788), lint clean, TypeScript/Vite build passed in 9.95 s. Backend selection passed **129 tests**, including the 16 SQL-count/guard cases. The two previously failing reason-discriminator probes now both pass. Source review confirms mode-aware creation completion, proper state-derived action reasons, typed indeterminate finalization and the unchanged metadata-verification fences.

**176 accepted as research:** the corrected report withdraws the invalid old comparisons, separates job windows and uses atomic, value-checked experiments. Independent rerun: `reproduce.py --name mkobi-176-codex180 --reps 3 --writes 4 --retained 0 --arms upsert_unnest,recordset_prototype --out .ai/tmp/codex-180-reproduction`. Each arm persisted 32,000 matching rows per repetition, zero conflicts. Median of per-run write medians: **1863.3 ms arrays / 1168.6 ms JSON document**, about **37% lower**; WAL approximately 3590 B/row in both. The first repetition overlapped other review startup work and was slower (array medians 4094.8 / 1863.3 / 1812.7; document 1222.7 / 1168.6 / 844.6). Thus this supports the candidate direction, not an absolute latency target or a controlled whole-import speedup. Canonical result digest: `c69720b8701724d2e0f5d1925e71eff925a95a010c81ef9020b4c86ea2d756ab`.

The benchmark uses raw asyncpg; production uses SQLAlchemy's JSONB codecs and separate SELECT unnest expressions. **180 must prove the gain through the actual writer**, preserve `ROWS_PER_STATEMENT` and the managed 8000 ceiling, and keep every canonical value, guard, conflict index and transaction boundary. Target a conservative 20% matched improvement rather than promising the prototype's full gain. PostgreSQL's [documented deterministic ON CONFLICT behavior](https://www.postgresql.org/docs/18/sql-insert.html) also corrects one report phrase: duplicate canonical keys within one statement raise a cardinality error; they must not silently become last-write-wins. No COPY, index removal, staging relation, durability reduction or timeout increase is authorized.

**Live A01 accepted:** the fresh, separately owned `mkobi-082-review180` target was started without the obsolete V1/V2 one-CSV seeder. Blank creation stayed in Admin and refreshed its list. At 390x844, the package dialog occupied x=0..390 with no horizontal overflow; keyboard package selection and edited name survived a real no-match search (the selected descriptor remained explicitly labelled Selected). Package submission froze controls, sent exactly one apply and navigated to `fdc9c70e-3d32-422d-bcc2-42c9847128a4`. Upload data opened without audience/data. Large-catalog/paging/stale-result/uncertainty coverage is provided by the maintained integration/API cases in the independent suite; live catalog was a single registered package, not fabricated multi-page counts. Desktop continuation was checked at 1920x1080.

**177 accepted; B06 remains open on new 181:** the first real synthetic import was held queued by stopping only the owned worker. Hide/reopen returned to the same batch, froze draft/Start/Reset and sent no extra mutation: exactly one create, one PUT and one finalize. After the owned worker resumed, automatic reads observed completion, revision 1 and 237 source / 233 eligible / 4 excluded / 2563 aggregate rows; normal controls re-enabled. However, explicitly choosing a second file in that same mounted lane created a new server batch and sent neither its PUT nor finalize. The controller retained the first batchId and rejected the new id; the UI continued showing the old completed member/result. This is task 181, not a reason to undo 175 or 177. Expected preparing/confirmation reasons pass the real projection probes; a live overlap/Load check must follow the 181 repair because the second-admission defect prevented reaching it.

**178/179 accepted in their scope:** meaningful independent projection/UI/ARIA/guard tests pass and the first public-flow synthetic publication succeeded. No full-size live finalization-duration or throughput improvement is claimed. G-IMPORT-PERF still needs actual-writer 180 evidence and the owned 35-member public flow under the unchanged approved B07 envelope. Codex owns candidate attribution, exact row/value/null/coverage comparisons, phase/resource timing and scoped teardown after delivery; these are pending Codex actions, not external blockers.

Synthetic source SHA-256: `97192713f2886691d9465f5780f93d5d37c99c92d7ada36ba8d35fefd9d80f82`. Scratch evidence is in `.ai/tmp/codex-180-*`; the controlling numbers, outcomes and limitations are recorded here for clone durability. The browser session was closed; the exact owned Compose project and probe container were removed. Post-cleanup project-label container, volume and network inventories and the probe-name container inventory were empty. Existing user dev/test/Qdrant stacks were not changed. No ready Codex acceptance remains before the two named implementation changes; external TQ-03 CI inputs remain separate.

## Batch 180/181 independent acceptance

Reviewed `dfd9e67a` on 2026-11-28. Preserved unrelated `.opencode/opencode.jsonc` and newline-only PDF-test edits. No production implementation changes made by Codex.

- **180 accepted:** `5a48a014` plus chunk-bound test `a8a2266f`. One typed JSONB document and dashboard UUID; declared record fields; canonicalization, exact conflict target, metrics-only updates, duplicate-key refusal, atomic publication, 16,383 storage ceiling and 8,000 managed ceiling preserved. Independent PostgreSQL storage/publication run: **79 passed**; lint clean; typecheck **148 files** clean. Recomputed all ten matched pairs from the recorded actual-driver samples: empty median 5.2919 → 3.3538 s (**36.62% lower**), 250k retained 5.9414 → 3.9854 s (**32.92% lower**), matching full-table digests and 32,000 committed rows per pair. This validates the recorded experiment, not an independent benchmark rerun or an end-to-end speedup claim. Additional storage cases live in `test_storage_set_based_write.py`; task file list reconciled. The benchmark stayed in ignored scratch and uses logging; the unrelated permanent prototype was not edited.
- **181 accepted:** `197bea82` and headless regression `c7062f5b`; **337 focused frontend cases** pass independently. Terminal/current-authority/no-ambiguity retirement preserves monotonic fences and unknown intents. Real browser on the baked candidate: first batch `e5d2b079-8e70-4f48-ab2b-33fd1509beb9` completed at revision 1; Hide/reopen added no mutation. Second batch `e31fb05f-15e7-4575-82fb-f0cc542e8f8d` used its own member, stopped at awaiting_confirmation with prior 2,563 rows intact, and completed at revision 2 only after explicit Load. Both publications: 237 source / 233 eligible / 4 excluded / 2,563 aggregate rows. Confirmed Reset removed all rows from this dashboard; unrelated dashboard/data untouched. Browser session closed after consumption.
- **Full-run execution record (completed):** owned project `mkobi-082-review182`; fresh dashboard `980956c6-66c4-4de1-a368-3f6cad167321`, batch `09c6d874-93b2-432d-9e01-3b7da5c2bcf3`. Current source baked into `mkobi/codex-review:182` over an attributed existing dependency image; no source bind mounts. All 35 gzip inputs (352,112,434 compressed bytes) uploaded once, one finalize, finite read-only observation with renewed authentication. Worker 4 CPU / 5 GiB no swap, DB 2 CPU / 2 GiB no swap, managed deadline 2,400 s; B07 byte/row limits unchanged. App-data free-space floor checked. The completed candidate/control results are recorded below. The control is removed; the consumed candidate fixture is deliberately retained read-only for the next acceptance.

The batch report's FU-1 through FU-7 are recorded in plan 63; they are not seven automatically approved implementation tasks. A reset/readmission call-site change, exposing internal fence counters, extra scripts and broad documentation cleanup require a demonstrated need. Existing `setFiles`/headless `start` retirement already covers the next admission after a settled reset. Current clear behavior preserves the prior batch's historical outcome and clears published data. No speculative fence rewrite or performance setting change is authorized.

## Full-data query follow-up

**Candidate measurement:** `dfd9e67a`, image `sha256:66bed9e11b42e2785e3b83084f2803554062f53a0152e065531b4074f9bd7416`; 35 uploads **14.721 s**, finalize to observed completion **2,096.597 s** (34m 56.6s), total **2,111.575 s**, revision 1. Exactly **893** storage calls, maximum **8,000**, sum **7,112,420**. All members prepared by the 455.981 s status sample; first and last completed storage flush at approximately 471.19 / 2,025.19 s after finalize (worker timestamps have one-second precision). This is not a claim that the entire interval after the final write was SQL or rendering: filter-save log messages occur over the following minute and terminal polling adds observation delay.

The pinned PostgreSQL runtime is **18.6**, seven aggregate indexes, `fsync=on`, `synchronous_commit=on`; worker **4 CPU / 5 GiB / no swap**, DB **2 CPU / 2 GiB / no swap**, managed deadline **2,400 s**. Sampled worker memory peak **2,359,074,816 bytes**, swap zero; sampled worker CPU delta **2,589.58 CPU-s** over **2,096.52 s**. Post-merge staging observation **1,794,524,273 bytes** is a retained-size observation, not an independently sampled peak. The original input order/content digest is exactly `d8340def9050137b938578cf8de31f310580e81a12eb1e47465a3b7304984564`.

**Independent value check passed:** a separate streaming CSV/Decimal scan used the declared numeric mappings and blank policy, without the production processor/reducer. All **11 graphs** match all four source rating sums (relative tolerance 1e-10, absolute floor 1e-6), exact observed counts and exact eligible-fact counts. The eligible population is **2,152,877** of **3,421,233** source records. Per-measure observed counts: TVR and standardized TVR **2,149,700** each; sales and standardized sales **2,141,195** each. Every member's blank-cell totals, affected-record count, column counts and first three sample ordinals match the independent scan. This is aggregate/value/count reconciliation, not a claim of an independent full row-by-row key comparison. Local raw proof is under `.ai/tmp/codex-182-live/`; it is ignored/private and not committed.

**New release-read defect:** the normal browser selected `all 18+`, all categories/entities, complete published date range. The market (G01–G04) and structure (G05–G11) requests both returned **503 at about 30.07 s**. The real view starts both `useQuery` calls independently. Replaying the exact saved payloads sequentially through the public API succeeds: **16.888 s** and **22.431 s**. Both contain the same expected generation; only their documented chart/options scopes differ. The first options-only request succeeded in about **8.19 s**. This establishes a concurrent-load failure, not which SQL statement or coordination remedy is optimal. No query deadline, CPU, memory, filter or result cap was raised.

**Secondary UI defect:** after that 503 the heading/request retains `all 18+` but the audience Select is blank. Existing retained-label capture derives labels from pages for *already selected* values; replacing the key can remove the source page before the newly selected label enters that map. [183](../../tasks/todo/183-retain-selected-option-label-when-chart-query-fails.yaml) captures known presentation evidence at the selection transition while preserving validity and authority boundaries. It is independent of backend profiling.

**Codex architecture decision:** [182](../../tasks/todo/182-serialize-owned-managed-dashboard-reads.yaml) admits one managed query at a time per captured actor/session/dashboard at the shared callable `requestManagedV2Query` boundary. This covers chart, option-page, direct client and post-write fence reads; a component-only gate would miss `refreshAfterBatch → replaceScopedRead`. Preserve each request's independent body, generation checks and failure handling. The small cancellation-aware lease utility keeps only active/waiting metadata, removes aborted waiters and idle scopes, and releases after actual request settlement. No global cross-scope lock, response cache or scheduling framework is needed. A named **45,000 ms managed-read-only client timeout**, starting at dispatch after admission, bounds the previous unlimited Axios default while leaving the **30 s server budget** unchanged. Preserve existing no-retry policy and use per-request clarifyTimeoutError so ETIMEDOUT is distinct from native cancellation/auth errors.

**Alternative and trade-off:** gating structure on market success invents a domain dependency; toggling `enabled` also does not cancel active work and misses direct/fence callers. Current TanStack [query source](https://github.com/TanStack/query/blob/main/packages/query-core/src/query.ts), Axios [configuration documentation](https://github.com/axios/axios/blob/v1.x/README.md) and installed sources were checked (exact declared documentation versions were unindexed in Context7). The selected policy serializes same-dashboard reads; sampled total chart-read time becomes about 39 s. It does not make SQL faster or promise server-wide multi-user capacity. Later measured SQL improvements can revise the local policy.

**Implementation ownership:** 182 owns the client/model admission and API/fence tests. [183](../../tasks/todo/183-retain-selected-option-label-when-chart-query-fails.yaml) owns selection-label capture and its view/filter tests. Both are ready without a dependency on the other. No further research/approval gate is required. Codex owns live full-data load, scope-change, failure/retry and post-write acceptance after delivery.

## Whole-flow control acceptance

**G-IMPORT-PERF / P01 accepted** on the bounded evidence, 2026-11-28. The candidate used `dfd9e67a`; the control was the same baked source except the previous storage writer (`3d4da7b4`), image `sha256:1b881688425e3e904c4c20cdbd109ab027d3cd4438cf5bdf9120ea2cd5bd0519`. AST inspection confirms other functions match after excluding documentation. Both used fresh logically empty databases after the same two-publication/reset warmup, identical 35 inputs, PostgreSQL 18.6, seven indexes, durability on and unchanged B07 resource/byte/row/deadline limits. Candidate services were stopped during the control. Original input bytes were re-hashed after both runs and are unchanged.

| Observation | Candidate: JSON document | Control: previous arrays |
| --- | --- | --- |
| Publication | Completed, revision 1 | FAILED, no published result |
| Finalize to observed terminal | 2,096.597 s | 2,414.770 s, including polling delay |
| Worker execution limit | 2,400 s, not exhausted | Owned asyncio timeout fired at 2,400 s; worker returned in 2,400.357 s |
| Completed storage calls / rows sent | 893 / 7,112,420 | 856 / 6,818,863 before rollback |
| Largest write | 8,000 | 8,000 |
| Committed aggregate rows | 7,112,420 | **0**, independently counted after failure |
| Sampled worker memory peak | 2,359,074,816 B | 2,254,348,288 B |
| Swap | 0 | 0 |

The control log traces `asyncio.timeout(job_timeout_seconds)` to TimeoutError during the old writer's SQL execution. Its public error is the deliberately generic PROCESSING_FAILED; neither broker `Job OK` nor the display shell's exit status is evidence of publication success. The completion-asserting control driver exits its Python run with AssertionError after saving the truthful FAILED evidence. No bytes/rows were partially committed.

This is **one controlled full-flow pair**, corroborating the five matched actual-driver pairs per size. Because the control did not complete, no completed-run end-to-end speedup percentage, general SLA or future import ETA is claimed. The candidate completes within the same budget the previous writer exhausts; individual-writer medians remain 36.62% / 32.92% lower on the repeated matched workloads.

**Operational disposition:** `mkobi-082-review182-control` is removed, with zero remaining containers, volumes or networks verified. The candidate full-data fixture is restored at loopback `http://127.0.0.1:18880`, project `mkobi-082-review182`, for read-only 182/183 acceptance. Worker stays stopped; app/database/broker are healthy. Codex owns lifecycle and teardown after consuming the next acceptance; it can restore retained volumes rather than re-importing. The local operational handoff is `.ai/tmp/codex-182-live/read-fixture-handoff.json`. User dev/test/Qdrant services remain untouched.

**Current checks:** independent 79 backend storage/publication cases, 337 focused frontend cases, backend/frontend lint, 148-file backend typecheck and the freshly built staged frontend pass. New YAML task schemas/links and the active graph are synchronized. No production implementation was changed by Codex. Remaining actions require the two named DeepSeek implementations; the only independent external blocker is TQ-03's CI-maintainer runner/PR input.

**Fixture cleanup completion:** the restored publication initially still reported its independently retryable incomplete cleanup pass. Codex invoked the existing namespace-owned reconciler cleanup callable repeatedly, without changing its 200-entry/5-second pass limits or lease/CAS checks. After **16 bounded passes**, status is **cleanup completed**; published revision 1 and the 7,112,420-row result remain intact. Only disposable staging copies were removed. The worker was resumed for inspection and is stopped again for the retained read-only fixture. No cleanup code defect or additional implementation task is asserted from an expected bounded retry.

## Current publication cost decomposition

The original [184 brief](../../tasks/done/184-decompose-current-managed-publication-cost_DONE.yaml) requested a decomposition of the remaining first-to-last aggregate-write window. [The bounded profile](../../research/184-managed-publication-profile.md) identified per-row package metric resolution and coverage construction. The measured shares describe the pre-186 implementation.

The traced path is `publish_prepared`, `store_prepared`, `iter_prepared_graph_chunks`, `aggregate_record/_stored_coverage`, buffering, then `StorageManager.save_aggregates` through ownership validation and the JSON-bind PostgreSQL upsert. Lease renewals run before and after reads and before flushes. Publication reads merged Parquet aggregates and constructs coverage and record objects for each row before insertion.

The **1,554-second observed window** starts after the first `Upserted` call completes and ends when the last completes. It includes intervening file I/O, row/model construction, buffer/dict work, validation, ownership/lease SQL, canonicalization, serialization, driver/transport and PostgreSQL execution/index/WAL work. It excludes the first flush's preceding work and subsequent option rebuilding, revision/completion bookkeeping and commit. The latter stay separate in 184's measurements.

**Research design:** one consistent representative workload supplies the per-stage timings, with three matched repetitions and an instrumentation-overhead control. Use real worker/storage code and valid prepared files; preserve every invariant. Start bounded, add retained-table scale evidence when justified, and keep any private export/probe database separate from the read-only fixture. A small clone-runnable synthetic probe and durable sample table prevent another result that depends on transient scripts. `db.execute` elapsed is inclusive, not proof that all its time is in PostgreSQL. No old bind-cost share is reused after 180.

**Decision boundary:** report verified costs, uncertainty and minimal compatible alternatives. Codex decides implementation from that report; data grain, schema/index, validation and transaction changes are not pre-authorized. Source/provider-specific input values remain adapter/fixture concerns. There is no supported research ETA or additional whole-import speed target yet.

## Processing scope architecture comparison

The original [185 brief](../../tasks/done/185-compare-member-and-batch-processing-scope_DONE.yaml) requested a comparison of member, group and batch execution. [The synthetic study](../../research/185-processing-scope-comparison.md) confirmed that member parts already feed a global merge. Its grouped prototype used the old repeated-parse baseline.

Wider execution scopes can reduce intermediate work. A group design would also need to account for per-member admission, warning attribution, artifact ownership and progress. Eager whole-batch residency can exceed the worker limit because B07 admits up to 5 GiB expanded before frame overhead.

The comparison informs P02. Grouped preparation stays parked until evidence on the accepted single-parse baseline shows that additional preparation work merits the extra memory and coordination.

## P02 adopt the measured fast paths

DeepSeek delivered [186](../../tasks/done/186-adopt-ingestion-fast-paths-cached-pairing-single-decode_DONE.yaml) at `29421a82`. Codex accepted the implementation after checking the seven-commit range, matching the source SHA-256 to the Validator's copy, and rerunning the 29 preparation tests and scoped Ruff checks. The final delivery reported 123 passing Linux tests across the five batch modules. The production change is confined to `package_batch.py`. The archive commit precedes the follow-up fixes, so use the final revision for verification.

**187 and P02 accepted.** The isolated Linux suite passed 123 tests. On the `_18` and `_19` pair, baseline `1e8ec62f` and candidate `29421a82` published 571,683 rows and merged 1,116 cross-member chart keys. Codex reran the comparison on the two database exports and all 11 captured chart payloads. No float fell outside the `1e-10` relative and `1e-12` absolute tolerance. This real pair had no blank numeric diagnostics. The focused suite covers that path. The candidate RQ job peaked at 651.62 MiB of its 5 GiB cap, with zero worker OOM kills or restarts. Both net reverse patches restored their target Git blobs in an independent scratch replay. [Archived 187](../../tasks/done/187-verify-ingestion-fast-paths-adoption_DONE.yaml) · [Verification record](../../tmp/187-evidence/VERIFICATION.md) · [Codex parity recheck](../../tmp/187-evidence/codex-parity-recheck.json)

The app restarted once after an OOM in each arm. The eventual HTTP 200 responses establish chart payload parity. [P04](#p04-app-memory-during-dashboard-reads) records the diagnosis and fix for the app OOM. The two-member timing is observational because host load differed between arms.

| Decision | Architecture constraint |
| --- | --- |
| Cache pairing by measure tuple | Use the process-immutable packaged definition. Resolve each distinct tuple once on the serial path. |
| Decode each member's CSV rows once | Keep the gzip size and archive preflight and the independent length-only CSV plan. Drop the member's frames and lazy references before scanning the next member. Keep streaming chart reductions through the existing writer and global merge. |
| Accept on bounded correctness evidence | Reuse focused tests and run one two-member baseline/candidate pair under B07. Check typed limits, exact keys and coverage counts, tolerant float parity, actual worker peak and rollback. Keep leases and atomic publication. |

Spend up to 2 hours on 186's focused checks and up to 8 hours on 187's verification, including setup, triage and reporting. Allow one active load-generating step at a time across the branch. Read-only code review and research can run in parallel. Use owned disposable resources and leave the reference stack read-only. At the cap, record which gates passed, failed or remain open. Use these P02 checks for 186 and 187 in place of the earlier P01 benchmark repetitions.

The previous 35-file pair observed 1,974.459 s versus 862.640 s with unequal host load. The MVP gate requires equivalent output, reduced work and a bounded worker. Measuring a production speedup percentage can wait for a release decision that needs it. Record host occupancy when measuring comparative performance.

## P03 residual publication cost

**188 research accepted. Implementation parked.** Codex recomputed both replays from their raw receipts at `29421a82`. Row construction accounted for 34.97% and 35.48% of publication on the bounded fixture. The proposed mapping shortcut removes only a fraction of that work and has a small projected whole-import payoff. A local reproduction confirmed that integer-valued coverage sums serialize as `1000` under the proposed shortcut where the current validated path emits `1000.0`. Python mapping equality misses the change. Reopen under the report's scale or adjacent-change triggers and require serialized JSON byte parity plus rejection parity. [Archived 188](../../tasks/done/188-profile-residual-ingestion-publication-cost_DONE.yaml) · [Research and reopen criteria](../../research/188-residual-ingestion-publication-cost.md#64-reopen-trigger-and-the-ready-made-acceptance-criterion)

## P04 app memory during dashboard reads

| Milestone | Status | Next action | Owner |
| --- | --- | --- | --- |
| P04 | Accepted at `1f93cbde` | Bounded legacy aggregate reads and graph metadata lookups. [190 evidence](../../tmp/190-evidence/REPORT.md) | Codex |
| P05 | Accepted at `36a6aa68` | Package-query conflict and frontend error vocabulary parity. [Archived 193](../../tasks/done/193-return-managed-package-query-required_DONE.yaml) | Codex |
| P06 | Accepted at `341f6ac0` | Bounded public graph creation and package apply create seam. [Archived 192](../../tasks/done/192-bound-graph-creation-metadata-reads_DONE.yaml) | Codex |
| P07 | Accepted at `c9c71567` | Bounded dashboard update reads and correct metadata read-back. [Archived 194](../../tasks/done/194-bound-dashboard-update-metadata-reads_DONE.yaml) | Codex |
| P08 | Accepted at `fbcaddd3` | Bounded dashboard deletion with retention parity. [Archived 196](../../tasks/done/196-bound-dashboard-deletion-with-retention-parity_DONE.yaml) | Codex |
| P09 | Accepted in repository at `9e4d5690` | Processing-log CASCADE. Production detached-log count pending. [Archived 197](../../tasks/done/197-decide-processing-log-retention-policy_DONE.yaml) | Production database owner measures. |
| P10 | Accepted at `10f25736` | Shared scalar dashboard configuration read. [Archived 198](../../tasks/done/198-share-dashboard-config-projection_DONE.yaml) | Codex |

**189 accepted at `29421a82`.** Codex checked the raw request, cgroup, Docker and SQL records. The managed-only control returned 200 on all 19 transactions (login plus 18 reads) with 125.0 MiB peak app anonymous memory. The legacy-only GET produced zero response bytes in 172.355 s and OOM-killed the app with 1,018.3 MiB peak anonymous memory. The recorded selectin query on `aggregated_data.graph_id IN (...)` had neither a row limit nor a dashboard predicate. The counters increased by one sequential scan and 434,001 tuples read before termination. [Archived 189](../../tasks/done/189-isolate-dashboard-read-app-oom_DONE.yaml) · [Research](../../research/189-dashboard-read-app-oom.md)

**190 and P04 accepted at `1f93cbde`.** Seven graph lookups now use query-local relationship refusals. Codex checked the recorded SQL, counters, response bytes and cgroup samples. Both legacy request forms reached the existing 404 in 0.593/0.604 s at 133.0/131.8 MiB app anonymous memory on the 571,683-row incident fixture. Sequential scans and sequential tuples read stayed unchanged. Both unmanaged response bodies matched byte for byte. The 23,100-row fixture served exactly 20,000 with truthful counts. The focused suite and the independent Validator checked graph mutations and delete-orphan behavior. The batch used that Validator checkpoint without a separate audit. [Archived 190](../../tasks/done/190-prevent-graph-metadata-aggregate-hydration_DONE.yaml) · [Independent checkpoint](../../tmp/validate-190.md)

## P05 legacy response for managed dashboards

**191 contract accepted.** The legacy route will return RFC 9457 HTTP 409 `DASHBOARD_PACKAGE_QUERY_REQUIRED` on a package-bound dashboard. Access, filter validation and graph ownership checks precede the refusal, which issues zero aggregate statements and points callers to POST `package-query`. Both unmanaged forms retain their response. [Archived 191](../../tasks/done/191-decide-managed-coverage-legacy-response_DONE.yaml) · [Recorded decision](../../research/191-managed-coverage-legacy-response.md#10-recorded-contract-decision)

**193 and P05 accepted through `36a6aa68`.** Both legacy forms refuse a readable, package-bound dashboard with the documented 409 without querying aggregates. Missing and foreign graph error bodies match. A reupload-required binding still fails the existing compatibility check before graph lookup with `DASHBOARD_PACKAGE_DATA_INCOMPATIBLE`. That earlier error is a compatibility exception to the planned ordering for the new refusal. Both unmanaged 200 bodies match their pre-change captures. The change updated the four contract documents and OpenAPI. The frontend fix restored enum and message parity. The recorded frontend gate passed 1,841 tests. Codex independently reran the two affected frontend files (51 tests) and compared the raw response captures. [Backend checkpoint](../../tmp/validate-193.md) · [Frontend gate](../../tmp/193-evidence/fe-test-after-fix.log)

## P06 graph creation

**192 and P06 accepted at `341f6ac0`.** Codex reopened the statement captures. Both repository create variants fell from 13 statements to one, and the public POST fell from 31 to seven without aggregate reads. The ORM supplies a UUID before the insert when needed. PostgreSQL returns the database-generated `created_at`. The create seam in package apply stopped reading aggregates. The four remaining aggregate row queries in the full changing apply originate in the dashboard update. The delivery used independent Validator checkpoints without a separate audit. [SQL evidence](../../tmp/192-evidence/SUMMARY.md) · [Validator checkpoint](../../tmp/validate-192.md)

## P07 dashboard update metadata reads

**194 and P07 accepted at `c9c71567`.** Codex re-counted the raw SQL from all five cases. Aggregate reads fell from four to zero in each case. The guard-preloaded PUT fell from 39 statements to 15, and changing package apply from 58 to 34. The package repair retained all 40 aggregate rows and advanced the definition revision to 2. The task moved byte-identically in `b18510d4`. [SQL evidence](../../tmp/194-evidence/SUMMARY.md) · [Validator checkpoint](../../tmp/validate-194.md)

The metadata read-back refreshes the trigger-generated `updated_at` on the identity-mapped instance and provides the current layout. The returned instance is used for scalar fields and `layout`. Other previously loaded to-one relationships can remain stale. The explicit layout option documents the response dependency while the current mapper also loads it by default.

## P08 dashboard deletion and retention

**195 research accepted.** Codex opened the raw captures and confirmed seven tree reloads in the managed route: one in the lock lookup, five in owned filter and layout checks, and one in the repository. The 1,980-aggregate HTTP fixture issued 146 statements and fetched 27,874 graph and aggregate rows. In the separate 19,800-row synthetic measurement, the current service seam fetched 277,354 rows in 34.149 s. The repository-only candidate ran two statements in 0.043 s and fetched zero graph or aggregate rows. Full-route timing of the composite remains open. [Archived 195](../../tasks/done/195-decide-bounded-dashboard-deletion_DONE.yaml) · [Research and decisions](../../research/195-dashboard-delete-retention.md)

**196 and P08 accepted.** The full managed DELETE fixture fell from 152 to 31 SQL statements and from seven executemany calls to zero. Processing logs are deleted before the parent. The service removes unreferenced owned filters and layouts, and detached ingestion batches keep their members and cleanup responsibility. The retention suite checks the bidirectional FK inventory, post-delete references, shared objects, rollback and non-admin worker settlement. [Capture and checks](../../tmp/196-evidence/EVIDENCE.md)

## P09 processing log retention policy

**197 and the ratified Option A accepted.** The model and revision `000000000005` enforce `ON DELETE CASCADE` for attached processing logs. Dashboard deletion overrides their 90-day retention window. The explicit log delete stays in place for mixed-version rollout. Comparison of the two saved captures found the same dispositions and 31 statements on both FK versions. The release pin and role-evidence defaults reference revision 005. The focused Linux evidence includes deletion, concurrency and installed-release checks. [Policy decision](../../research/197-processing-log-retention-policy.md) · [Disposition comparison](../../tmp/196-evidence/fk-cascade/disposition-compare.txt)

**Production release check.** The database owner runs the status-count query on the approved production database using read-only access. No count is available in the repository evidence. Keep existing detached rows and obtain separate approval for any cleanup. Schedule revision 005 for a suitable rollout window. The `DROP CONSTRAINT` lock is held through validation and transaction commit under the current Alembic configuration. Confirm the intended table and current FK in the target schema before rollout. [PostgreSQL lock semantics](https://www.postgresql.org/docs/18/explicit-locking.html)

```sql
SELECT status, count(*)
FROM processing_logs
WHERE dashboard_id IS NULL
GROUP BY status;
```

The historical P3 GIN-index prototype remains parked. If scheduled, rebase its migration onto the then-current head. With head `000000000005`, the P3 revision must be `000000000006` with parent `000000000005`.

## P10 shared dashboard config projection

**198 and P10 accepted at `10f25736`.** Both service paths share the scalar `Dashboard.config` read. Codex reopened all 19 capture pairs. SQL, counts and outcomes matched, with only seeded UUIDs differing in five request parameter maps. A missing dashboard and a stored NULL config both return `None` after one projection. The compatibility check now constructs the default data-state model for a missing dashboard and has no observed side effect. [Archived 198](../../tasks/done/198-share-dashboard-config-projection_DONE.yaml) · [Evidence](../../tmp/198-evidence/README.md)

Legacy precedence is access, filter payload parsing and shape validation, the config read and `DASHBOARD_PACKAGE_DATA_INCOMPATIBLE`, filter admissibility by declared type, graph ownership, `DASHBOARD_PACKAGE_QUERY_REQUIRED`, then aggregates. Both captures return the incompatibility 409 for a missing graph on a reupload-required dashboard, with zero graph SELECTs. The statement mutation establishes that the raw cross-path equality assertion catches drift. The mutation retargeted that test to a scratch probe and did not establish that the NULL/missing test catches drift.

Both capture manifests report the same Git HEAD. The after manifest records modified source files and supplies no tested-source digest. For any future dirty-tree comparison, record the tested source identity alongside HEAD. Keep the config helper in its present module. Reconsider extracting `dashboard_config_rules` when a fourth production consumer needs the stored-config contract.

The cleanup-phase queries are bounded and remain parked. Malformed package bindings, unmanaged null dimensions, the legacy deadline, stale comments and harness portability remain in the backlog. The independent test-workflow merge is complete under [202](../../tasks/done/202-merge-qualified-test-gate-into-feat-react_DONE.yaml). The merged-tree API inventory check passed. TQ-03 still needs the CI maintainer to confirm the hosted runner and mapped PR.

## P11 remaining managed-import cost

**200 accepted. The current MVP throughput round is complete.** The production ceiling stays at 8,000 rows. The archive move is byte-identical in `dbf8a17d`. The source used for measurement was pinned at `3859bcad`. [Archived 200](../../tasks/done/200-measure-managed-publication-write-cost_DONE.yaml) · [Report](../../research/200-managed-publication-write-cost.md)

The two-member 187 candidate at `29421a82` logged 75 successful writes. Its first-to-last successful write window was **83 s of a 94.167 s worker job** at the resolution of the log timestamps. The earlier 35-member combined prototype logged 893 writes over **768 s of an 862.863 s worker job**. The window includes the intervening reads from prepared parts, row construction, lease and ownership checks, encoding and database calls. The prototype used different source and host conditions. Its client also recorded 11.316 s from batch creation to uploaded members, outside the worker job. The earlier W35 warm-up recorded 44.4 s rebuilding options. Keep that phase visible when comparing workloads with different retained volume. [187 worker log](../../tmp/187-evidence/arms/candidate/rq-worker.log) · [P12 T35 worker log](../../tmp/t24-evidence/P12-T35/rq-worker.log) · [T35 client result](../../tmp/t24-evidence/P12-T35/driver/result.json)

| Candidate | Evidence and decision |
| --- | --- |
| Avoid temporary-file I/O in the aggregate writer | Task 200 reduced temp bytes from 584,526,604 to 342,876,204 at 4,000 rows. Writes increased from 75 to 148. Wall time changes sign across defensible sample selections. The measured server execute delta was 2.64 s. Extrapolating the observed cost per MB to removal of all measured temp bytes gives 6.39 s, or 6.8% of the older 94.011 s reference import. That estimate assumes a linear spill cost. Park the 4,000-row candidate. |
| Cheaper record construction | 188 measured about 35% of bounded publication. Its specific shortcut was estimated to save roughly 10% of publication and changes serialized coverage for integer-valued sums. Keep it parked under the existing reopen criteria. |
| Prepare the canonical frame once per member | P2 tried it before adoption. A Windows preparation replay at `3859bcad` used the unchanged `package_batch.py` and a scratch-only processor wrapper on the real 100,000-row `_18` file. Sequential baseline/candidate/candidate/baseline timings were 8.858/7.445/6.133/7.817 s, about 1.55 s or 19% lower median preparation time. The first pair matched all 308,305 prepared records across 11 charts at the 187 tolerance, with exact counts, keys, nulls, zeros and diagnostic digest. The 187 worker reached its first successful write about 11 s into a 94 s job, so the end-to-end opportunity on that workload is small. A Windows process peak is only a local observation. Park until a workload shows a materially larger preparation share. [Local receipts and probe](../../tmp/200-local-screen/) |
| Wider preparation scope, alternative write transport and the GIN index | 185 used the older preparation baseline. Wider scopes add memory and artifact ownership costs. The corrected COPY comparison in 176 showed little margin over JSON binding, and the P3 GIN result fell inside observed variation. Reconsider only if new measurements identify a material bottleneck there. |

Codex reopened all 11 fresh and both retained replay receipts. All 571,683 rows matched on the fixed artifact with identical serialized metrics and coverage. The 136 filter options recomputed from the prepared parts match both stored digests that use stable control IDs. The induced failure after two successful flushes left zero committed rows and options and no published revision. The scratch path stopped in `preparing` before the worker's terminal failure settlement. The two independent whole-path imports on the task 200 fixture spent about 43–44% of their time in publication with `POLARS_MAX_THREADS=1`. Keep those measurements separate from 187's faster worker run. [Raw validation](../../tmp/200-evidence/work/) · [Independent review](../../tmp/validate-200.md)

## P12 retained-table write ceiling

**203 accepted at `27d8aae2`. The 8,000-row publication ceiling is retained.** Four serial replays at `b0d71cb8` used the confirmed-overlap flow against comparable retained starting states. The 16,000-row candidate reduced aggregate writes from 75 to 39 and lease renewals from 669 to 633. The two paired savings were −13.04 s and +7.05 s against a 22.41 s within-arm spread. Mean server execute time rose from 39.43 s to 40.14 s. The preregistered trigger for further tests did not fire. [Archived 203](../../tasks/done/203-test-larger-managed-writes-on-retained-data_DONE.yaml) · [Report](../../research/203-retained-managed-publication-write-ceiling.md)

Codex reconciled the four PostgreSQL logs to the flush ledger. Both ceilings produced exactly 584,526,604 temporary bytes. The same 565,977 rows spilled, with only the 1,961- and 3,745-row tails below the threshold. Each arm recorded five checkpoint starts and five completions. Mean WAL increased by 0.20% at 16,000 rows. Checkpoint phase differed across arms, and the slow candidate replay included one unusually large checkpoint. The retained pair from task 200 remains a separate observation. [Raw receipts](../../tmp/203/receipts/README.md) · [Task 200 retained comparison](../../research/200-managed-publication-write-cost.md#34-the-retained-reversal-decomposed---raw-result-first)

All four replays updated the same 571,683 keys with matching serialized metrics, coverage, 136 normalized filter options, published revision 2 and completed batch and member states. The per-arm DB memory capture failed, so the recorded campaign peak cannot compare the two ceilings. The stock retained-import baseline, fresh-insert regression and real-worker failure-settlement checks were conditional on a credible signal and remained unrun. [Independent review](../../tmp/validate-203.md)

The performance queue is empty. Reopen the write-ceiling decision only if a new representative workload or a changed write path gives a measurable reason to expect a material whole-import gain. The escaped-text overhead remains a payload observation with no timing attribution. The production detached-log count remains with the database owner as a separate release check.

```mermaid
flowchart TD
    D["Detached-log count · DB owner · Pending"]
    P["Cleanup decision · Product Owner · After count"]
    D -.-> P
```
