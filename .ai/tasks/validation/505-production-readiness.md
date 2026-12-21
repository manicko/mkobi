# Independent production-readiness validation

| | |
|---|---|
| Verification | Task **511** · batch parent **505** · milestone **PERF-03** · objective **OBJ-032** |
| Date and lane | **2026-12-21** · independent **Validator** lane (Codex-substitute gate recheck; no implementor acceptance) |
| Integrated revision | `785a3ae2757f3856ceaeb59aa6fd8b162bafd069` (current HEAD) |
| Hosted measured revision | `20d87c24c1514b983c980ddde2b84096f77176e6` |
| Reference publication | `9cedd0d6c459fde2e174ffdc7f9a027a83a339e4` |
| Preserved Codex independent analysis | `.ai/tasks/validation/511-codex-independent-verification.md` (verbatim copy of the prior `505-production-readiness.md`, SHA-256 `04fb246ae3230fed733d60a762c08adf27c4ecab56fe113329a0e1f480c6aea2`, 43,042 bytes; observed at `6b0b2e49`) |
| Final verdict | **ACCEPTED WITH ADVISORIES** |

Codex completed its independent review, then the Codex CLI hit its usage limit. Its preserved report recorded `BLOCKED` solely because the Codex sandbox denied Docker named-pipe access (`511-G1`) and NTFS hard links (`511-G2`/`511-E1`) for mandatory gates; its measured-evidence analysis was sound. This independent Validator lane re-executed every mandatory gate on the real host environment, verified the Codex hash/value claims, verified the `785a3ae2` documentation correction (`511-D1`), and resolves those environment-only findings. No product or evidence defect remains that blocks the approved bounded baseline. Non-blocking bounds and advisory items are carried forward below. No implementor acceptance was used.

## Authority, scope and independence

The [511 verification record](../todo/511-independently-qualify-production-readiness.yaml), [505 parent](../todo/505-architecture-and-production-readiness.yaml), [plan 111](../../plans/111-architecture-production-readiness.md#integrated-acceptance) and [519 PO decision](../../research/519-po-capacity-decision.md) govern this review.

The 511 `verifies` list at HEAD is 506, 507, 508, 509, 510, 520, 521, 523 and 524 (after RECONCILE commit `6b0b2e49`). 519 is a closed PO decision-preparation research gate (`research_verdict: go`, `b0e9bf12`) and remains an **authority input** for this review, not a re-verified member; all verified members were executed by DeepSeek, while this verification lane is independent of DeepSeek. No member is cancelled. All ten batch-505 members are terminal in their records; only 511 remains pending at this review.

Only the two required validation report files and scratch under `.ai/tmp/validate-impl/511/` were written by this lane. No source, test, migration, documentation, task record, plan, roadmap, `.kilo/agent-manager.json` entry or other file was modified, staged or committed. No hosted Actions dispatch, rerun, push or write was performed; Git evidence was read-only. The Codex scratch directory `.ai/tmp/511-codex/` and hosted artifact `.ai/tmp/qualification-run-50674529338/attempt-2/` were read only.

## Revision and workspace evidence

- `git rev-parse HEAD` returned `785a3ae2757f3856ceaeb59aa6fd8b162bafd069`.
- Initial `git status --porcelain --untracked-files=all` returned only ` M .kilo/agent-manager.json` (pre-existing, untouched) and `?? .ai/tasks/validation/505-production-readiness.md` (the preserved Codex report).
- Final status after this report and preservation copy: the same pre-existing `.kilo/agent-manager.json` modification plus the two untracked validation reports; gate logs/scripts are in ignored `.ai/tmp/validate-impl/511/`. `git diff --check` exited 0; `git diff --check 9cedd0d6 HEAD` exited 0.
- `git diff --name-status 20d87c24 HEAD` contains only the 510 lifecycle move, 511 verifier metadata, `docs/06-backend/testing.md`, `docs/10-deployment/deployment.md`, `docs/ROADMAP.md`, `tests/dashboard_packages/fixtures/qualification-first-stage.reference.json`, `tests/dashboard_packages/test_qualification_first_stage_reference.py` and `tests/test_roadmap_render.py`. No production source, frontend, workflow, Compose, qualification runner, scenario or manifest file changed after the measured revision.
- `git diff --name-status 9cedd0d6 HEAD` contains exactly:
  - `R058 .ai/tasks/todo/510-publish-qualified-reproducible-readiness-reference.yaml -> .ai/tasks/done/510-publish-qualified-reproducible-readiness-reference_DONE.yaml`
  - `M .ai/tasks/todo/511-independently-qualify-production-readiness.yaml`
  - `M docs/10-deployment/deployment.md`
  - `M docs/ROADMAP.md`
  - `M tests/test_roadmap_render.py` (only the `LIVE_REGION_SHA256` pin value)
- `git diff --name-status 9cedd0d6 HEAD` therefore shows no behavioral production or suite change except the roadmap-render expectation pin; the changed roadmap-render and task-move tests were executed independently at HEAD (90 passed; see gate ledger).

## Member dispositions

Recorded closure revisions are from the done records; implementation/fix commits are the integrated equivalents where they differ. Every member below is terminal in its record. The dispositions judge delivered scope against AC1–AC4; they are not closure edits.

| Member | Disposition | Observed basis |
|---|---|---|
| 506 | **ACCEPTED** | Research `go`, closure `e800e260`; [census](../../research/506-architecture-census.md), registry/template inventory, call-site classification and owned dispositions checked against plan 111. No code migrated. |
| 507 | **ACCEPTED WITH ADVISORIES** | Research `go`, closure `ce798106`; bounded diagnostics and proposed protocol. The documented 269,892-row options 491.0 ms p95 miss stays owned by 382/504 DAI-01; no full matrix or capacity claim. [Diagnostic report](../../research/507-capacity-baseline.md) |
| 508 | **ACCEPTED** | Integrated source fix `e607fafd` / `76effade`: fused G03 census and derived G05 scope census, dead helpers removed. `test_dashboard_query_coverage`, query calculations/comparable-YTD/structure slices passed in the container selection. [Done record](../done/508-remediate-measured-managed-read-path-waste_DONE.yaml) |
| 509 | **ACCEPTED** | Closure `e09996c0`: bounded handoff/disposition record. Confirmed the 523/524 corrections, `A-506-OVERLAP-REPEAT`/TRR-R15 accepted_as_bound by 519, `A-506-REBUILD-OPTIONS` bounded deferral retained, and `A-506-LEGACY-RETENTION` verified_no_change per ADR-009. [Done record](../done/509-resolve-remaining-confirmed-architecture-and-code-waste_DONE.yaml) |
| 510 | **ACCEPTED WITH ADVISORIES** | Implementation `75a2f3bd`/`20d87c24`, closure `9cedd0d6` via the lifecycle move at `041b4383`: durable manifest/reference, hosted attempt-2 evidence and documentation. `511-D1` docs wording corrected by `785a3ae2` and verified. Remaining items are scope/noise/artifact-lifecycle bounds, not defects. [Done record](../done/510-publish-qualified-reproducible-readiness-reference_DONE.yaml) · [Reference](../../../tests/dashboard_packages/fixtures/qualification-first-stage.reference.json) |
| 519 | **AUTHORITY INPUT** | Research `go`, PO decision recorded at `b0e9bf12`; [PO decision](../../research/519-po-capacity-decision.md) supplies verbatim PO answers, approved limited first stage, manual dispatch boundary and retained targets. It is not re-verified as a batch slice after the `6b0b2e49` independence repair. [Done record](../done/519-obtain-po-capacity-and-benchmark-environment-decision_DONE.yaml) |
| 520 | **ACCEPTED** | Implementation completion `f7cd7e58`: approved manual-dispatch workflow, bounded smoke run `50656923356` at `f7cd7e58` recorded, workflow present at `.github/workflows/performance-qualification.yml`; attempt-2 job `156565272189` completed successfully through suitability, workload, cleanup and artifact-upload steps. [Done record](../done/520-prepare-approved-actions-benchmark-workflow_DONE.yaml) |
| 521 | **ACCEPTED** | Implementation `f7cd7e58`: read-only `GH_READ_TOKEN` evidence procedure and Recipe 17; saved read-only API responses independently rechecked for exact run/attempt revision, actor, job steps and artifact digests. [Done record](../done/521-enable-agent-read-only-actions-evidence_DONE.yaml) · [Evidence procedure](../../research/521-actions-evidence.md) |
| 523 | **ACCEPTED** | Integrated removal `35f2533f` / `aeebdc88`: current `git grep` over `src` returns no matches for `segment_key_overlap`, `represented_dates_for_graph`, `GraphKeyOverlap`, `_census_coverage`, `scope_census_with_missing` or `comparable_ytd_census`; live date-only two-stage path and confirmation/revision/digest fences retained. [Done record](../done/523-remove-dead-segment-key-overlap-probe-surface_DONE.yaml) |
| 524 | **ACCEPTED** | Integrated dedup `e5d2d2a9` / `d7f3fbdf`: storage manager and aggregation model reuse the single parsed coverage model and validated incoming coverage; exact parity/refusal/storage tests passed in the container selection. [Done record](../done/524-deduplicate-additive-merge-write-path-python-work_DONE.yaml) |

## AC1 · Architecture census, classification and dispositions

**Decision: ACCEPTED.**

- 506's revision-pinned census traces Theiss 2.0.0 (11 chart definitions / 8 stored graphs) and Demo 1.0.0 (2 charts / 1 stored graph) from catalog/activation through upload, RQ admission, single transformation, shared graph parts, atomic publication, repeatable-read/options queries, stable applied chart reads and export, with registry and route registration as anchors. Intentional distinct semantics (publication vs read roles, G11 independent census, per-year/profile scopes, renewal, derived vocabulary) are distinguished from duplication.
- Material findings have owned dispositions: 508 (G03/G05 census and dead helpers), 523 (dead segment-key probe surface), 524 (bounded additive merge Python dedup), 519/PO (bounded confirmed-attempt date repeat accepted_as_bound; `rebuild_options` retained while the mandatory `max_filter_dim_values` refusal and legacy readers depend on it; legacy route-less internals ADR-009; options access path owned by 382/504 DAI-01; guard promotion 514 in blocked batch 512). No finding is closed merely by moving a task.
- Evidence: [506 census](../../research/506-architecture-census.md), [507 baseline §8](../../research/507-capacity-baseline.md#8-material-findings-and-residual-dispositions), [519 decision](../../research/519-po-capacity-decision.md), [plan 111 dispositions](../../plans/111-architecture-production-readiness.md#finding-dispositions-and-planning-handoff), done records 506/507/509/519. Current source confirms the removed dead surfaces and the retained production storage/query modules. The owned deferrals retain their review/owner conditions and are carried under advisories below.

## AC2 · Reproducible hosted workload and measured envelope

**Decision: ACCEPTED WITH ADVISORIES.** The hosted attempt-2 evidence is valid for the five PO-approved first-stage cells and the explicit resource/disk envelope; it is a bounded initial baseline, not a full-capacity or 10× qualification.

### Hosted reference identity and fidelity

- Read-only GitHub API metadata in `.ai/tmp/511-codex/actions-attempts-{1,2}.json`, `actions-attempts-{1,2}-jobs.json`, `actions-artifacts.json` and the preserved ZIPs were independently re-read. Repository `manicko/mkobi`, workflow `performance-qualification`, event `workflow_dispatch`, branch `main`, actor/triggering actor `manicko`, run `50674529338`, attempt `2`, revision `20d87c24c1514b983c980ddde2b84096f77176e6`, status completed, conclusion `success`.
- Job `156565272189` ran `2026-12-21T05:45:08Z`–`05:53:57Z` on `ubuntu-24.04` (`20261129.29.1`); suitability, workload, cleanup and artifact-upload steps all succeeded. Artifact `17411017977`, `performance-qualification-first-stage-50674529338-2`, is 36,629 bytes and its API digest `sha256:8a82df1989231e35715d07dd993efc1047f00a4d3e12862c379e60b49dcaebf7` matches the preserved ZIP SHA-256. The ZIP contains exactly three members; each member matches the attempt-2 local copy byte-for-byte.
- Published metrics/data and hashes verified:

| File | SHA-256 |
|---|---|
| `attempt-2/dispatch.json` (also ZIP member) | `0ab40d9e9da2e4ff8d1746c09a6b6e291f3d82747c4121ce77d59ecd3be9d4f9` |
| `attempt-2/result.json` (also ZIP member) | `e38b9a628848233294c26eb340743fd7ca455fe8e3bbe3718d968cf5ba25bf84` |
| `attempt-2/suitability.json` (also ZIP member) | `caa815afffd8148ba109129ae35727aaa934621dacc2d1421bb0a40dbbe5d5e4` |
| `qualification-first-stage.manifest.yml` | `780cab456193016d1084627ff6e116cf24db6fb099616da36d18fc99eaaac91b` |
| `qualification-first-stage.reference.json` | `32453d13b2de2230200981496822328f87619e85b70840098d1628d45b6e979d` |

- Dispatch is schema `mkobi.qualification-dispatch/v1`, status `valid`, revision and manifest path bound. Result is `mkobi.qualification-result/v1`, `status: passed`, exit 0, empty failures/blockers. Suitability is `mkobi.qualification-suitability/v1`, passed with 22/22 checks; its embedded object equals the ZIP member JSON object, and its canonical SHA-256 equals `result.suitability_sha256` (`32f50ef8...`). The manifest is `mkobi.qualification-manifest/v1`, budget 5,400 s, five cells, timeout bounds 1500/720/900/900/780 s; the canonical recipe digest recomputed from the fixture module equals the pinned `6152abea9430d3004ab086fd8bc02cab5024addc23074ceb038a863465767af6`. The reference is `mkobi.qualification-reference/v1`, `reference_status: completed`, populated from attempt 2. All `capacity_claim` fields in result and reference are `none`.
- All five cells report `status: passed`, empty failures/blockers, exact-oracle correctness and cleanup passed; positive check counts are 46, 46, 46, 54 and 57 respectively. Every cell has `task_362: blocked`, OBJ-011/C1 and C2 `unmeasured`, and refusal `unmeasured`.
- Suitability/parity: 4 CPUs, 16,759,283,712 B total / 15,493,382,144 B available memory, 154,894,188,544 B filesystem with 90,401,644,544 B free; Ubuntu 24.04 image `20261129.29.1`, Python 3.12.3, Docker 28.0.4, Compose v2.38.2, uv 0.11.16, Git 2.56.1. Production-parity images/limits: `db` 1 CPU/1 GiB, `app` 1 CPU/1 GiB, `rq-worker` 0.5 CPU/512 MiB, Redis 0.5 CPU/256 MiB; PostgreSQL 18.6 (`version_num 180006`), max connections 100, 3 reserved; stock `bidb` database and `default` RQ queue inside the isolated project. Started services were only `db redis migrate app rq-worker`; `nginx`/`queue-metrics` and edge/TLS/queue-exporter telemetry are unmeasured.

### Recomputed and observed measurements

- This lane independently sorted the archived raw samples and recomputed median, min, max, spread, nearest-rank p95 (`values[ceil(0.95n)-1]`, only for `n >= 15`), chronological-half drift and duplicate-pair interleaved drift for every cell shape and for the 34-request concurrent aggregate. Exact matches were obtained for all reported medians, min/max, p95 and counts; retained `raw_ms` are rounded to 3 decimals by the producer while statistics are computed from full-precision timings, so the largest recomputation residuals are 0.0010 ms spread and 0.000017 drift fraction, consistent with that rounding. Full output: `.ai/tmp/validate-impl/511/independent_check.log` (301 checks passed, SHA-256 `2b7f223163f25e54cda08ce4c190c55924c12c418f12a2b4fc89aea2c21891f0`).
- Key values (also independently present in the published reference):

| Approved cell | Read shape | n | Median ms | p95 ms | State / observation |
|---|---|---:|---:|---:|---|
| `baseline_1x` | full dashboard | 30 | 151.091 | 253.972 | FRESH publish 8,858.079 ms; 10.303 req/s measured request-wall throughput |
| `baseline_1x` | options-only | 30 | 30.855 | 32.967 | DIA target point on bounded fixture |
| `read_3x` | full dashboard | 30 | 272.832 | 369.070 | 3× FRESH setup 27,051.603 ms; 6.092 req/s |
| `read_3x` | options-only | 30 | 41.324 | 46.356 | DIA target point on bounded fixture |
| `fresh` | full dashboard / options | 1 / 1 | 320.956 / 38.907 | not computed | FRESH 9,465.018 ms |
| `append` | full dashboard / options | 1 / 1 | 183.251 / 49.273 | not computed | FRESH 9,454.582 ms + disjoint APPEND 5,074.549 ms |
| `concurrent_load` | mixed 4-client aggregate | 34 | 258.843 | 766.930 | 7.503 s window; 4.531 req/s; 452.059 rows/s; revisions 3/31; 0 errors; no mixed generation |

- Setup/timing bounds independently confirmed: cold image build 101,900.646 ms; reused-image build 363.831–391.962 ms; migrations 7,557.497–7,751.198 ms; stack readiness 25,987.5–27,077.807 ms; publish spans create 33.176–44.805 ms, upload 72.357–122.682 ms, finalize 38.450–705.328 ms; queue wait is a client-observed poll approximation (1,023.040–27,051.602 ms) with stage spans recorded. PostgreSQL `pg_stat_database` deltas are recorded per cell; live SQL statement counts are typed unavailable.
- Resources/storage/queue: across all cells, 5 s `docker stats --no-stream` sampling recorded memory peaks app 133.8 MiB/1 GiB, db 223.5 MiB/1 GiB, worker 279.2 MiB/512 MiB, Redis 4.5 MiB/256 MiB with zero unavailable samples, and raw CPU percentages app 36.99%, db 65.44%, worker 54.27%, Redis 6.29%. The worker 54.27% sample exceeds its nominal 0.5 CPU (50%) point, so the call cannot prove CPU headroom or absence of throttling; limits were not changed. Peak owned scratch 807,034 B against 3 GiB; minimum free disk 87,799,021,568 B against the 6 GiB reserve. Database bytes: 43,136,703–43,235,007 (1×), 100,497,087 (3×), 57,816,767–57,882,303 (post-append). Every sampled queue depth was 0; oldest-job wait is `oldest_job_read_unavailable`; depth is not a capacity proof.
- Exactness: queries returned 11 complete charts or 7 option pages with `output_limit_reached: false`; returned-row totals 170 (fresh/3×) and 218 after append; all correctness checks passed (46/46/46/54/57). The published reference's cell statistics, check counts, query summaries and database bytes were cross-checked against the archive and result; the `capacity_claim` is `none` throughout.
- Noise: `baseline_1x` (A/A 0.031993, host duty 0.050050), `read_3x` (0.058166, 0.080859), `fresh` (A/A unavailable, 0.125000) and `append` (unavailable, 0.085101) are `rejected` under the 5% rule; `concurrent_load` is `stable` on its host probe (0.005), with mixed aggregate chronological drift 0.270566 and pair drift 0.059155; `comparison_permitted` is `false` everywhere. Noise rejection does not change exact-oracle correctness or create a comparison permission.
- Attempt-1 caveat: attempt 1 of the same run (artifact `17387216440`) exited failed; its preserved result bytes hash `3400f63c51f7932b7f09468ecc62608c90a515c1447d0f5cba3625c1348fb857`; only `read_3x` failed pre-workload at `stack:up_app` (`app/rq-worker failed to become healthy`), while baseline_1x, fresh, append and concurrent_load passed. It is recorded only as an unexplained hosted-harness transient; no attempt-1 value is used.

## AC3 · Evidence-selected remedies, exactness and target truthfulness

**Decision: ACCEPTED WITH ADVISORIES.**

- **508** (`e607fafd`/`76effade`): G03 complete/refusal share the full-relation census with cutoff bounds; G05 derives census/missing facts from profile-scope segments with bounded fallback; G11's separate census and the limit-bounded duration pass remain. Code inspection and container selections passed, including `test_dashboard_query_coverage.py` and query calculation/comparable-YTD/structure slices (see gate ledger).
- **523** (`35f2533f`/`aeebdc88`): dead segment-key probe surface is absent from `src`; live date-only two-stage bounds/date/overlap/revision/digest and confirmation fences remain; date-mode and publication tests passed in the 459-test container selection. Provable before/after values in the done record remain bounded diagnostic evidence; no live SQL shape/limits changed.
- **524** (`e5d2d2a9`/`d7f3fbdf`): local Python dedup in additive merge with one model-parse boundary per validated coverage, incoming-coverage reuse, stored-row validation and measure-key equality preserved. Storage/additive contract tests passed in the 459-test container selection. The matched before/after fixture deltas in the done record are bounded witness evidence, not capacity data.
- Current `git grep` over `src` returned no matches for the removed dead surfaces (`segment_key_overlap`, `represented_dates_for_graph`, `GraphKeyOverlap`, `_census_coverage`, `scope_census_with_missing`, `comparable_ytd_census`); production storage/query modules remain present. Exactness, additive semantics, access guard, atomic publication/admission, DIA rules, caps/thresholds and the stored-row/response shape remain intact. No schema/index/envelope change was introduced by these focused fixes.

| Target or question | Actual verdict and owner |
|---|---|
| DIA 200 ms p95 | **MET on the bounded first-stage fixture only** (options-only 30-sample p95 32.967 ms baseline_1x, 46.356 ms read_3x). It is not comparable to the documented 269,892-row shape, whose 507 diagnostic measured 491.0 ms p95 (miss); that access-path decision remains 382/504 DAI-01. No capacity claim follows. |
| OBJ-011/C1 — 10× full-dashboard read within 30 s | **UNMEASURED** at the corrected revision. First stage only measured 1× and 3× row-volumes at fixed cardinality, fresh 1×, one disjoint APPEND and one bounded 4-client concurrent window. Owner: Product Owner via 519 continuation; not inferred from structural witnesses. |
| OBJ-011/C2 — exact cardinality refusal | **UNMEASURED** in the approved fixture and at the production target envelope. Fixture stays below unchanged production caps; caps were not relaxed. Forced-refusal unit tests exercise semantics at bounded test limits and do not substitute for the C2 target. |
| Task 362 | **BLOCKED** pending independent integrated 505 acceptance and a separate PO continuation decision. Historical proof reference retained. |
| Other axes | Distinct cardinality/period growth, overlap-confirmation performance, repeated APPEND load, extended soak/sustained load/spikes, browser render/Apply/export, edge/TLS, queue-exporter and per-request SQL plans/counters remain unmeasured. Owners: Product Owner under 519/111; 515 owns later matched revisions; 514 owns guard promotion in blocked 512. |

## AC4 · Versioned reference and independent reproduction

**Decision: ACCEPTED WITH ADVISORIES.**

### Durable artifacts and documentation

- `tests/dashboard_packages/fixtures/qualification-first-stage.manifest.yml` and `qualification-first-stage.reference.json` are durable versioned fixtures published by `9cedd0d6`; the reference records canonical recipe digest, fixture/oracle digests, candidate/workflow revision, hosted run/artifact identity, exact per-cell outputs, timing statistics/noise, host resources, budgets, storage/queue/PostgreSQL deltas, targets/refusals/limitations and the attempt-1 caveat. Raw per-request arrays are not committed in the durable reference; they remain in the expiring hosted artifact and scratch.
- Documentation obligations observed: [testing guidance](../../../docs/06-backend/testing.md#first-stage-implementation-task-510) records the first-stage protocol, fixture, oracles, noise rule and limitations; [deployment envelope](../../../docs/10-deployment/deployment.md#measured-operating-envelope-first-stage-reference) records the measured operating envelope and its limits; backend architecture, processing API and the read-only Actions playbook were updated by the owning members. Frontend architecture remains the DIA authority and was not changed. No new normative decision is required for this bounded initial reference.

### Codex independent recomputation and local reproduction (preserved; spot-checked)

- The preserved Codex report (`.ai/tasks/validation/511-codex-independent-verification.md`) records an independent recipe/fixture/oracle rebuild, canonical JSON digest check, per-member count/digest and arithmetic checks, archive verification, raw-sample statistics and drift recomputation, PostgreSQL delta subtraction and cleanup inspection; its outputs are in `.ai/tmp/511-codex/recompute.log` (SHA-256 `0280ebec63b1a7040b6531793c466497713cfe79ea43a7e5ab629459ca9406e6`).
- Its bounded local exact probe (`.ai/tmp/511-codex/test_local_exact.py`, log `.ai/tmp/511-codex/local-exact-final.log`, SHA-256 `23fc8f86da9cfad59caa4af8d928a20e3488e550525f43c8ff7edd25e885ceed`) activated Theiss through the real service/worker path on a disposable PostgreSQL 19.0/Redis 8.2.12/host Python 3.14 stack (RQ delivery replaced by the test harness no-op, worker invoked directly) and reproduced the exact FRESH revision-1 and disjoint-APPEND revision-2 outputs. This lane did not rerun that local probe; it independently recomputed all four canonical response digests from the preserved payloads after only canonical dashboard-id/reference-date normalization, and all four matched the published reference oracle hashes (`cc0518f5…`, `54e3e1fe…`, `aa7c1e41…`, `bfa4492f…`).
- This lane's independent check also verified: all archive/file/manifest hashes, ZIP membership equality, result/reference schema and status, all capacity_claim=`none` and comparison_permitted=`false` values, five cells' check counts and database bytes, reference-vs-result shape statistics, attempt-1 failure evidence, API job/step metadata, both wheel tests in the rebuilt full log, and the deployment doc correction. Result: 301 checks passed (`independent_check.log` hash above). It did not initiate any network or workload execution.

### Gate execution ledger (real host environment, sequential)

All commands ran from `C:\py_dev\mkobi` on the current checkout; logs and exit markers are under `.ai/tmp/validate-impl/511/`. Every pytest invocation used `-p no:cacheprovider`.

| Command | Observed result / bound | Log (SHA-256) |
|---|---|---|
| `.\Makefile.ps1 template-compliance` | **PASSED**, exit 0; 157 passed in 76.52 s. Replaces Codex's sandbox-denied result. | `.ai/tmp/validate-impl/511/template-compliance.log` (`f21c33a2a65c935ff20bfbecb2d4eb744e7415db4198eb08f252f6d5e8252319`) |
| `.\Makefile.ps1 fe-test` | **PASSED**, exit 0; 100 test files, 2,256 tests passed. Replaces Codex's sandbox hard-link failures. | `.ai/tmp/validate-impl/511/fe-test.log` (`a5e2223a09f4515e5585d96342c917dd20d746c11c635dc1050738a63c12df13`) |
| `.\Makefile.ps1 fe-build` | **PASSED**, exit 0; production TypeScript/Vite build completed in 6.12 s with only chunk-size warnings. | `.ai/tmp/validate-impl/511/fe-build.log` (`12ea25a9d6eb7bee01426741bd94bc852f97a325a6fe783fd5684ef2aaa3c44d`) |
| `.\Makefile.ps1 config-check --contracts` | **PASSED**, exit 0; `verdict: clean`, contracts Docker engine 29.10.2, OpenAPI export and TypeScript projection all pass. | `.ai/tmp/validate-impl/511/config-check-contracts.log` (`9d63a09d0e86e9233859cbc6168b882219c8c2a2baff388864690934981c49b7`) |
| `.\Makefile.ps1 test-select -p no:cacheprovider tests/dashboard_packages/test_dashboard_query_coverage.py tests/dashboard_packages/test_batch_date_overlap.py tests/test_storage_manager.py tests/test_additive_coverage_contract.py tests/test_qualification_runner.py tests/test_performance_qualification_workflow.py` | **PASSED**, exit 0; 459 passed in 92.63 s. Includes `test_suitability_report_decode_and_parse_failures_are_structured[...-suitability_report_invalid_json]` PASSED on the pinned test container, resolving Codex's host Python 3.14 511-E1 failure. | `.ai/tmp/validate-impl/511/targeted-container.log` (`7ded40243b49ef69f663929d1cac3e9c4cf9f7cde831e61b7f48d7aaf2ec67ec`) |
| `.\Makefile.ps1 test-select -p no:cacheprovider tests/dashboard_packages/test_qualification_first_stage_reference.py tests/dashboard_packages/test_qualification_first_stage_scenario.py` | **PASSED**, exit 0; 42 passed in 6.07 s. | `.ai/tmp/validate-impl/511/first-stage-tests.log` (`f5debb0d7d2b3a7a1fa97d39b6d250d0c196ce4760b729fefd634a4c61b41517`) |
| `.\Makefile.ps1 test-select -p no:cacheprovider tests/dashboard_packages/test_dashboard_query_calculations.py tests/dashboard_packages/test_dashboard_query_comparable_ytd.py tests/dashboard_packages/test_dashboard_query_structure.py` | **PASSED**, exit 0; 187 passed in 60.23 s. | `.ai/tmp/validate-impl/511/query-slices-extra.log` (`929ad2743134f1da2e46935706556e45fc4a9c8f1cf61847b9f4231c298d0b74`) |
| `.\Makefile.ps1 roadmap-check` | **PASSED**, exit 0; `0 fail, 51 warn` (pre-existing closure/schema warnings only). | `.ai/tmp/validate-impl/511/roadmap-check.log` (`c2e6274f4904e365dbb3cda3757ece74ee8981c73846883b854090a9c205d18b`) |
| `.venv\Scripts\python.exe -m pytest -p no:cacheprovider -q tests/test_roadmap_render.py tests/test_check_task_move.py` | **PASSED**, exit 0; 90 passed in 55.58 s; covers the only changed test pin and the 510 lifecycle move at HEAD. | `.ai/tmp/validate-impl/511/roadmap-render-tests.log` (`f033f9b82916d8c6c1b3633b16235b9b5faa5617e03e285aaea5e8319a4e10a6`) |
| `.venv\Scripts\python.exe .ai\tmp\validate-impl\511\independent_check.py` | **PASSED**, exit 0; 301 assertions passed. | `.ai/tmp/validate-impl/511/independent_check.log` (`2b7f223163f25e54cda08ce4c190c55924c12c418f12a2b4fc89aea2c21891f0`) |
| `.\Makefile.ps1 test-all` | **BOUNDED — recorded run verified, not rerun by this lane.** Recorded at behavior-equivalent `9cedd0d6`: exit marker `TEST_ALL_AFTER_REBUILD_EXIT=0`; log summary `5815 passed, 211 skipped, 1 deselected, 60 warnings in 2196.36s (0:36:36)`. Earlier stale-image log had `5813 passed, 2 errors`; rebuilt log explicitly records both `test_built_wheel_isolated_imports_and_resources PASSED` and `test_built_wheel_missing_installed_resource_fails_same_probe PASSED`. | `.ai/tmp/510-hosted-reference/test-all-after-rebuild.log` (`9cd56d40b633a834f7abaad1de6772c2a19ff611ade882f3921b92468c3743fb`), exit marker `test-all-after-rebuild.exit` |

Behavior-equivalence of the recorded full suite to HEAD is established by `git diff --name-status 9cedd0d6 HEAD` above: only 510 lifecycle metadata, 511 verifier metadata, `docs/ROADMAP.md` render output, the single `LIVE_REGION_SHA256` test pin and the deployment documentation wording differ, with no production, frontend, schema, migration, workflow or harness change. The changed roadmap pin test was independently run at HEAD (90 passed). The rebuild log is therefore valid bounded evidence for the full gate, not a claim of a fresh full-suite execution at the exact HEAD timestamp.

Final workspace check after all gates: `git status --porcelain --untracked-files=all` returned only ` M .kilo/agent-manager.json` (pre-existing, untouched), `?? .ai/tasks/validation/505-production-readiness.md` and `?? .ai/tasks/validation/511-codex-independent-verification.md`; `git diff --check` exited 0. No tracked file was changed by this lane.

## Findings and advisories

| Severity / ID | Disposition, owner and re-entry |
|---|---|
| Resolved blocking / 511-G1 | Codex reported Docker API denial in its sandbox for `template-compliance`, `config-check --contracts` and container selections. On this host Docker Server `29.10.2` is reachable: `template-compliance` 157 passed, `config-check --contracts` clean, and container selections 459 + 187 + 42 passed. Environment-only; no product defect. |
| Resolved blocking / 511-G2 | Codex's `fe-test` sandbox failed four temporary-volume hard-link assertions. Independent host `fe-test` passed 2,256/2,256 across 100 files; `fe-build` passed. Environment-only; no product defect. |
| Resolved advisory / 511-D1 | Corrected by `785a3ae2` in `docs/10-deployment/deployment.md`: verified stale "sampled peaks stayed below the declared limits" sentence absent, memory peaks stated against limits, raw Docker CPU percentages recorded, worker 54.27% explicitly above nominal 0.5 CPU (50%), headroom/throttling not proven, quotas unchanged. Owner 510/docs maintainer; verified. |
| Resolved advisory / 511-E1 | Container-backed qualification runner tests passed 459/459 selection including the previously failing `suitability_report_invalid_json` classification case. Host Python 3.14 still showed a host-only classification difference in Codex's earlier run; owning runner path is the pinned container Python 3.12.3. Re-enter only if host Python 3.14 test support is required. |
| Advisory / unmeasured targets | OBJ-011/C1 10×/30 s and OBJ-011/C2 exact cardinality refusal remain **unmeasured**; task 362 remains **blocked**; no 503/truncated/partial/structural witness is credited as success. DIA 200 ms p95 is **met only on the bounded fixture**; the 269,892-row options miss (491.0 ms p95 in 507) remains owned by 382/504 DAI-01. Owners: Product Owner via 519/111, 382/504, 362; re-entry only under existing authorization. |
| Advisory / noise and comparison | Four cells (`baseline_1x`, `read_3x`, `fresh`, `append`) are noise-rejected and `concurrent_load` is stable on a host probe, but `comparison_permitted` is `false` in every cell; mixed concurrent sequence is not an A/A comparison arm. No speedup, throughput capacity or future-revision comparison claim may use this baseline; owner 515/PO for future matched runs. |
| Advisory / unavailable telemetry | Oldest-job wait is typed `oldest_job_read_unavailable`; live SQL statement counts/plans are typed unavailable; only PostgreSQL `pg_stat_database` deltas and response structural counts are recorded. Queue depth sampled 0 does not prove sustained queue capacity; edge/TLS and `queue-metrics` were not started/measured. Owner 510/520/PO; explicit unavailable values remain in reference/cells. |
| Advisory / attempt-1 transient | Attempt 1 (`artifact 17387216440`, result `3400f63c…`) failed only `read_3x` pre-workload at `stack:up_app`; other four cells passed; cause is not established and no attempt-1 values are used. Residual hosted-harness caveat only; re-enter on material recurrence under 519 boundary. |
| Advisory / full-suite bound | `test-all` was not rerun at exact HEAD; recorded 5,815-passed run at behavior-equivalent `9cedd0d6` plus independent HEAD roadmap/task-move tests (90) and targeted gates support the behavior equivalence. Owner Tech Lead/CI; rerun full suite at exact HEAD only if repository policy requires a fresh exact-timestamp run. |
| Advisory / raw samples expiry | `raw_ms` arrays and full per-cell raw samples live only in the hosted artifact (expires `2026-12-28T05:53:54Z` per reference) and ignored scratch; durable reference retains statistics, digests, deltas and limitations, not raw arrays. Owner 510/docs; preserve artifact before expiry or accept summary-level audit. |
| Advisory / documentation precision | `docs/06-backend/testing.md` summarizes the runner as "~15.6 GiB RAM"; that is total memory (15,493,382,144 B is available, ~14.4 GiB). Suitability/reference record both values; non-blocking precision note for the owning docs maintainer. |
| Owned deferrals retained | `A-506-REBUILD-OPTIONS` (tech-lead, review by 2027-01-15), `A-365-10X-CAPACITY`/`A-507-UNMEASURED-AXES` (Product Owner, review by 2027-01-15), `A-507-OPTIONS-P95-MISS` (pending_decision tech-lead via 382/504 DAI-01), ADR-009 legacy retention, and 514 guard work in blocked 512 remain unchanged and appropriately labeled. |

### Required Fixes

**None.** All previously blocking findings are environment-only and resolved by real gate execution; `511-D1` is already corrected by `785a3ae2`. No mandatory acceptance criterion of OBJ-032 is being relabeled as met where it is unmeasured; the unmeasured product targets and task 362 remain owned residuals, not silent passes.

### Advisory Recommendations

- Preserve the expiring hosted artifact (or a sanitized raw-sample excerpt) before `2026-12-28` only if later audits require reproducing exact raw-sample dispersion; otherwise the published summary reference is the durable baseline.
- If host Python 3.14 becomes a supported test environment, address the runner's JSON-depth classification difference separately; the pinned container path is currently clean.
- For any future comparison, scale, soak, repeated-APPEND or cardinality-refusal qualification, obtain the separate PO authorization through 519 and retain the existing 5% noise rejection and truthful refusal gates; do not infer capacity from this bounded reference.
- Optionally clarify the testing summary RAM figure as total vs available memory.

## Closure recommendation

**Task 511 can close `done` on this report, and batch parent 505 can be accepted with `closed_by: validator` at integrated revision `785a3ae2757f3856ceaeb59aa6fd8b162bafd069`, subject to the recorded advisories and only for the explicitly accepted measured first-stage envelope.** The independent validator is not the batch executor (505 executor is DeepSeek) and no implementor acceptance is used. All verified members are terminal, all parent acceptance criteria are mapped once below, a durable validation report exists, research/audit members are disposed, no member verifies another member of the same executor after the `6b0b2e49` RECONCILE, and no cancelled member is present. The Tech Lead/authorized closure actor must perform the actual task/queue transitions; this report does not edit tasks or closure files.

The single evidence map for the 505 closure helper follows:

```text
AC1: .ai/tasks/validation/505-production-readiness.md — revision-pinned cross-template census, source boundaries and owned dispositions for 506/507/509/519/523/524; intentional distinct semantics preserved.
AC2: .ai/tasks/validation/505-production-readiness.md — independently authenticated hosted attempt-2 reference at 20d87c24 (run 50674529338 attempt 2, artifact 17411017977, result e38b9a628848233294c26eb340743fd7ca455fe8e3bbe3718d968cf5ba25bf84, reference 32453d13b2de2230200981496822328f87619e85b70840098d1628d45b6e979d) with measured resource envelope and explicit noise/unmeasured bounds.
AC3: .ai/tasks/validation/505-production-readiness.md — focused 508/523/524 remedies and independent contract/target checks at 785a3ae2; DIA 200 ms p95 met on the bounded fixture only, OBJ-011/C1 10x/30 s and C2 cardinality refusal unmeasured, task 362 blocked, capacity_claim none.
AC4: .ai/tasks/validation/505-production-readiness.md — durable versioned first-stage reference and deployment/testing envelope, preserved Codex independent analysis and reproduction, independent Validator recomputation and clean gate ledger at 785a3ae2 for the bounded measured envelope.
```
