# Theiss dashboard read acceptance — 2026-12-01

This chat owns Theiss dashboard validation and its functional roadmap. Architecture and import-performance work belong to the parallel agent. Their task queue, implementation and release qualification are outside this review. Task 184 is reviewed here as delivered research only; no new optimization is authorized or planned.

## Decision and candidate

- **182 accepted:** `b1ccaf14` plus `139039ba`. Shared callable admission covers chart, option and post-write replacement reads. Actor/session/dashboard scoping, FIFO, cancellation, finally-based release, response fences and the 45-second per-dispatch transport ceiling match the brief. No backend deadline or resource increase.
- **183 accepted:** `0ffcb5ce`. The selection transition captures labels from already accepted pages into the existing scoped store. It neither invents validity nor retains old chart data. The pure helper and its layout tests are legitimate companion changes.
- **B07 read follow-up accepted:** the retained full-data dashboard renders all eleven charts with the delivered client. Historical installed-artifact, sizing and publication evidence remains unchanged.
- **184: recorded evidence verified, with artifact findings below.** The parallel owner's existing bounded-research acceptance is not a new full-scale or implementation verdict from this chat.

Frontend code reviewed and built at `1e8ec62f`; implementation commits are listed above. Concurrent backend-only changes, including commits `7629075c` and `6808884f`, appeared during review; the frontend is unchanged across them. They were not reviewed or deployed here. The live backend remains the attributed pre-fast-path image `mkobi/codex-review:182`, digest `sha256:66bed9e11b42e2785e3b83084f2803554062f53a0152e065531b4074f9bd7416`, based on `dfd9e67a`. This acceptance does not qualify the parallel agent's newer backend candidate.

## Independent checks

| Check | Result |
| --- | --- |
| Focused admission/API/view/layout/filter/fence/query-key suites | 7 files / 236 passed |
| Full frontend suite, including PNG/PDF action regressions | 94 files / 1,840 passed |
| Frontend lint | exit 0 |
| TypeScript and production build | passed; staged bundle rebuilt from the reviewed client |
| Coverage | statements 88.23%, branches 82.17%, functions 88.79%, lines 90.74%; declared floors pass |
| Task 184 raw-record reconciliation | all 11 runs, row/digest checks and recorded residual arithmetic reconcile |
| Task 184 probe | syntax valid; containerized `--help` exits 0; Ruff has three findings, listed below |

No production code, test assertion, package, server budget or resource bound was edited by this review. The existing unrelated PDF-test newline edit was preserved. Post-write replacement admission, direct callers, authority loss, superseded waiters and Strict Mode are exercised through the real callable boundary by maintained tests. Live post-write refresh was also consumed on a separate disposable dashboard, as recorded below; the full-data reference dashboard was not written.

## Consumed full-data browser verification

Owned fixture: project `mkobi-082-review182`, loopback port 18880, dashboard `980956c6-66c4-4de1-a368-3f6cad167321`. Its retained database was restored, not reimported. DB limits remain 2 CPU / 2 GiB, with no swap; the worker was stopped during full-data read checks. Source data, revision 1, reset epoch 0 and all 7,112,420 committed aggregate rows remain intact.

The fresh production frontend ran in an isolated Chrome session. A transport observer recorded actual query dispatch and settlement without modifying request bodies, responses or server processing for the successful reads.

| Real request | HTTP | Client-observed duration |
| --- | --- | ---: |
| Initial option discovery, audience unset | 200 | 7.062 s |
| Default market: all 18+, all categories/entities | 200 | 11.405 s |
| Default structure, same scope | 200 | 21.704 s |
| Profile year 2025 | 200 | 19.702 s |
| Profile year 2024 | 200 | 20.285 s |
| Entity option search `TIS`, queued behind active structure | 200 | 1.338 s |
| Selected entity TISWELL: market | 200 | 15.007 s |
| Selected entity TISWELL: structure, 2024 | 200 | 23.170 s |

Across these eight real reads, peak concurrent client requests was **one**; every successor began after its predecessor settled. Every read completed below the unchanged 30-second server budget. Both year changes sent only structure requests, with no market refetch. The queued search returned the expected option; selecting it issued the exact entity value. Final state: eleven rendered charts and no error alert. These are observed acceptance times, not a latency SLA or a multi-user capacity claim.

**183 failure/recovery:** after accepting the real audience page, a newly selected `W 30-50` received two controlled HTTP-status-503 failures at the browser XHR boundary. This was explicit fault injection, not a claimed natural server timeout. The Select, summary and both request bodies retained `W 30-50`; the error remained visible and old charts were removed. Fault injection was disabled. Clearing to All, accepting real options and selecting the same audience again recovered through the real API: market 15.764 s, structure 23.090 s, eleven charts, no error. There is no dedicated Retry button; this checks the supported reselection recovery, consistent with the delivered tests.

**182 live post-write refresh:** created disposable dashboard `6099f44c-1181-4142-8a96-3d9962735201` through the package API and temporarily resumed only the owned worker. The real Upload dialog published the synthetic `controlled-upload.csv` at revision 1. Selected its actual `A20-54` audience, then started `controlled-overlap.csv`; explicit Load confirmed replacement. Without a page reload or manual read, the same mounted dashboard adopted revision 2 and refreshed both market and structure through the shared boundary: HTTP 200, 161.2 ms / 355.2 ms, peak one active managed request, eleven charts and no error. Generation-transition reads were cancelled, not misreported as successes. SQL confirmed 2,563 rows on this dashboard and the unchanged 7,112,420 rows on the reference dashboard. The disposable dashboard was then deleted through the public API; a follow-up GET returned 404. These tiny synthetic times are refresh evidence, not a performance benchmark.

Local sanitized-control evidence and private response captures stay ignored in `.ai/tmp/codex-182-live/dec01-*`; controlling values and limitations are preserved above. The browser session was closed after consumption. The app, database and broker are returned to their initial stopped state; their owned volumes are retained so the reference can be restored without another import. User dev/test/Qdrant services were not started, stopped or edited.

## Task 184 research review and owner handoff

The actual publication/reader/storage symbols and instrumentation were inspected. The probe wraps the real worker and storage path; it does not replace the publication algorithm. Independently read all eleven existing raw run records; no new timing campaign was run:

- Seven full-instrumentation durations: **70.851, 68.794, 67.113, 72.266, 151.618, 66.074, 57.140 s**. Excluding the explicitly reported interfered 151.618 s sample leaves the reported **67.954 s** median.
- Coarse controls: **60.603 / 51.608 s**. Retained-table arm: **79.560 / 87.537 s**. These are distinct arms, not eleven interchangeable timing repetitions.
- Every record has **302,793 persisted/sent rows, 41 writes, maximum 8,000 rows**, matching content and identity digests, and coverage/pairs on every row. Final sampled readback is **164/164**. Recorded top-level accounting residuals reconcile arithmetically.
- The large per-row metric-definition cost is supported as a bounded research finding. Instrumentation overhead, float tolerance, synthetic shape differences and absent full-size attribution prevent treating its percentages as measured shares of the 35-file import. Native-reader exclusivity and substage residual labels remain estimates from instrumentation boundaries, rather than separately proven executor attribution.
- Owner-label inventories show no remaining task-184 containers, networks or volumes. The review's separate `--help` container also exited and was removed.

**Artifact findings for the parallel owner, without a new task or performance decision:**

1. The report, probe and DONE YAML are untracked at review time. Their contents exist locally; a clean clone cannot yet retrieve this delivery from Git. Preserve/commit them through their owning workflow before calling the delivery durable.
2. The reproduction recipe depends on a locally constructed `mkobi/codex-review:182` image without a standalone rebuild recipe. Its `--parse-only /raw/arm-a/run-*.json` argument is a literal wildcard passed through Docker, so it must be replaced with an exact generated filename or explicit file enumeration. The shown server command also omits the `log_temp_files=0` setting used by the temporary-file observations. The current `--help` check is not proof that the recipe reproduces every result on a fresh clone.
3. Ruff reports unused `Counter` and `AsyncSession` imports and B905 at the list comparison. The probe also uses `print()` despite the project's logging rule. These are artifact-quality findings, not evidence of incorrect production results.
4. Independently taking medians for nested components means the displayed phase-table medians are not one additive sample. Use the per-run accounting records for exact reconciliation. The report's attribution of a small negative residual to timer boundaries is not independently established here.

The existing research acceptance and downstream architecture/performance work remain under the parallel agent. This chat does not edit their research implementation, rerun their experiments or change tasks 185–188. No further Theiss coding task is justified by the verified 182/183 delivery.

## Active Theiss gates

The read follow-up closes the last open functional milestone: **16/16 accepted (100%) on the recorded baselines**. New backend work needs its own owner's qualification; it is not silently included in that percentage.

```mermaid
flowchart TD
    S["Theiss dashboard<br/>Codex · No open functional gates"]
    X["Architecture / import performance<br/>Parallel agent · Outside this chat"]
```

Accepted tasks and dependency edges remain in this record and the roadmap history; they are omitted from the active graph. No further ready Theiss validation gate remains. Repository CI inputs remain a separate external matter, not a dashboard blocker.
