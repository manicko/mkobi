# Batch 512 · Independent continuous assurance verification

**REQUIRES REWORK** — 23 December 2026 · task 518 · PERF-04 / OBJ-033

Codex, independent of the DeepSeek batch executor. No acceptance, reseed, policy change, hosted write or release. Review pin `d525b9118922ff8e147dbcacf7689d82b10306c4` in the clean hidden-lagoon worktree. Relative to merged main `26253dbf3e3999ec1e08fc74d1a5e565058389b4`, only the 522 record, docs/ROADMAP.md and tests/test_roadmap_render.py differ. Hosted runs below prove the named revisions only. Local changes after verification are planning and evidence.

## Integrated decision

The contract is the positional acceptance list in the 512 batch record. Read with plan 112, batch context, 518 and the 21 member records below. The admitted full-scale wording is bounded by the PO clarification of 20 December (519 decision at 6057cdde), the 21 December authorization recorded in plan 112 and 522 (a18666fe), and PERF-R12–R22. Only five scenarios were approved. The initial reference exception is explicitly authorized. Neither that exception nor a successful run removes the other evidence requirements.

| Criterion | Verdict | Evidence |
|---|---|---|
| AC1 | ACCEPTED | Research 513 §§2–9 inventories existing checks, benchmarks alternatives and records 20 dispositions. It retains AST, compliance and the existing runner, adds pinned knip 6.57.0 and jscpd 5.4.4 at 20 lines/100 tokens. Unused exports/types remain advisory. Canonical static-quality and performance-gate paths exist. The defect in release reuse is assessed below. |
| AC2 | REQUIRES REWORK | Every required handle ran. Static, template and frontend controls cover layers, Managed-only provisioning, single-pass, query bounds, draft isolation, Apply and parity. New path violations fail. The same-path exception can grow silently (R1). |
| AC3 | REQUIRES REWORK | The protected pin and bounded matched path work on ordinary inputs. Missing run proof, independent reference veto after reseed, multi-cell absolute reporting and release comparison have gaps (R2–R4, R7). The actual initial reference does not gate cumulative drift. |
| AC4 | REQUIRES REWORK | Normal staged cases worked. Invalid evidence and forked worker reporting failed (R8–R9). Production receiver provisioning and live observation remain operator-owned. No live query-cost or browser performance claim. |
| AC5 | REQUIRES REWORK | Positive PR and deliberately failing PR verified independently. The counterexamples below, notification receipt and unverified independent protection prevent integrated acceptance (R1–R9). |

Research 513 has a go verdict. Its original decision requests were subsequently addressed by the PO packs, toolchain choice and hosted runs, subject to the live evidence gaps below. No cancelled member. Keep 518 open for retest, 512 unaccepted and OBJ-033 open. A passing member cannot discharge this decision.

## Blocking findings

All observations apply to d525b9118922ff8e147dbcacf7689d82b10306c4. Confidence high. Each row identifies the affected member for in-batch REPLAN. External evidence gaps stay open until the named owner supplies proof.

| ID | Root | Axis / severity / unit | Evidence and required correction |
|---|---|---|---|
| VI-512-static-01 | VI-512-R1 | quality / major / 514,516 | Runtime, .ai/tools/static_quality_gate.py evaluate_frontend_static_quality lines 366–391. Injecting a fourth jscpd record with different fragment, starts 500/900 and 200 lines/1200 tokens in the reviewed admin file pair returned zero problems, identical to three records. Changing one path to src/mkobi/app.py failed. Path sets discard multiplicity and fragment identity. Enforce the reviewed clone fingerprints and shrink-only count, including same-file additions and replacements. |
| VI-512-perf-01 | VI-512-R2 | evidence / critical / 515 | Runtime, .ai/tools/performance_regression.py normalize_run, evaluate_comparison and execute_comparison. With two valid bounded cells, runner process 0, removing candidate revisions or run cleanup separately still gave within_regression_boundary exit 0. So did document status failed or exit_code 1. Explicit cleanup.passed false gave 1. Require complete, consistent successful evidence from each arm before comparison and confirmation. |
| VI-512-perf-02 | VI-512-R3 | delivery / major / 539 | Runtime with synthetic permitted reference, both cells at reference/base p95 100, candidate 125 then 90, median 0.8 times p95. Attempt 1 fixed and matched both regression, reversal rescinded both to exit 0. _regression_confirmation_trigger_reason accepts fixed regression and execute_comparison lines 6060–6065 checks only fixed2. Preserve the independent fixed veto across attempts under PERF-R18/R22. Initial non-permitted reference remains advisory. |
| VI-512-hosted-01 | VI-512-R4 | delivery / critical / 522 | Static performance-qualification.yml line 446 and runtime 51264122793 result.json. Single-revision qualification_runner only, per-cell metrics.targets present but no protected comparison or 515 report-level regression/target verdicts required by 522 AC1 and deployment.md 1669–1677. Integrate 515 within approved limits, expose unavailable comparisons and prove hosted outcomes. |
| VI-512-hosted-02 | VI-512-R5 | evidence / major / 522 | 522 AC3–4 and deployment.md 1691–93 require actual failure receipt. Maintainer to acknowledge 51261882462 or demonstrate another controlled delivery and recovery. No receipt in the evidence. |
| VI-512-hosted-03 | VI-512-R6 | evidence / major / 516 | Runtime ruleset 30135882 enforces checks but shows no independent approval of changes to check code, pins or workflows. No CODEOWNERS. Classic branch protection GET 403. PO to demonstrate independent enforcement or authorize a remedy. No inference that inaccessible settings are disabled. |
| VI-512-perf-03 | VI-512-R7 | delivery / major / 515 | Runtime, _target_verdict lines 2740–2760 takes the first valid read. With matched 30-sample options p95 of 40 ms on baseline_1x and 250 ms on read_3x it reports met. Swapping the values reports miss. Preserve each read's absolute outcome (testing.md 1651, 1917) independently of regression. |
| VI-512-signals-01 | VI-512-R8 | quality / critical / 517 | Reproduced via mkobi.core.operational_alerts --snapshot -. With scrape_up 1 and health_status healthy, telemetry_healthy string "false" returned a string passed value and exit 0. A 300 s options_filter_p95_ms of 1e309 passed while 201 correctly alerted. A zero window also passed. Validate scalar types, finite values and windows before evaluation. Refuse unusable evidence. |
| VI-512-signals-02 | VI-512-R9 | delivery / major / 517 | Static rq_worker_wrapper.py 229/250, ingestion_batch_worker.py 971 and operational_metrics.py 586–621 plus runtime Linux fork. The parent starts the endpoint before RQ forks. Child-only preparation_completed observations do not reach that endpoint. Preserve bounded stage observations across worker processes and prove by scraping a real job per health-api.md 490. |

## Member review

Evidence references below use the implementation commit, with the done record of the same ID as the contract. These verdicts concern the reviewed scope and do not change lifecycle state.

| Member | Verdict | Evidence and limits |
|---|---|---|
| 513 | ACCEPTED | b83fad68 research comparison, pilots, rejected tools, approval record and handoffs. |
| 514 | REQUIRES REWORK | 84534dc0 layering, census and package checks pass, reviewed clone identities are insufficient (R1). |
| 515 | REQUIRES REWORK | 9668a98b and 6b0d9b85 comparison, routing and reference tests plus independent false passes R2 and R7. |
| 516 | REQUIRES REWORK | 7e56f9ba and b9c9e5ee, actual checks run. Comparator is vulnerable to silent exception growth (R1). Independent protection unverified (R6). |
| 517 | REQUIRES REWORK | 1154bf87 staged exercise, overhead and operational tests. R8 and R9 block. Live receiver and deployment remain external. |
| 522 | REQUIRES REWORK | 9529416e and d525b911, authorized dispatch and cleanup confirmed. Missing release comparison and receipt (R4, R5). |
| 525 | ACCEPTED | 1563453a shared core/metrics_http.py, queue exporter and process metrics tests, no new HTTP clone. |
| 526 | ACCEPTED | 99c335d0 qualification_runner._production_parity compares each origin with declared image and resource constraints. Cross-revision controls and hosted matched arms. |
| 527 | ACCEPTED | 8bdf0ceb per-cell failure attribution, redaction and truncation tests in test_performance_regression.py. |
| 528 | ACCEPTED WITH ADVISORIES | 1ab5b02c explicit advisory, independent single-comparison re-entry demonstrated. Confirmation interaction belongs to 539 (R3). |
| 529 | ACCEPTED | 8bea2074 median and CPU tests. Later approved PR noise threshold supersedes the earlier calibration. |
| 530 | ACCEPTED | cb453015 publication advisory, memory floor, bounded transient stack retry and diagnostics tests. |
| 531 | ACCEPTED | ff4f1b7c raw-component re-evaluation and per-attempt retry reset tests, qualification unchanged. |
| 532 | ACCEPTED | 76ac04a3 live-corpus planning tests and hosted host-contracts. |
| 533 | ACCEPTED | 9d560145 Compose v5.8.1 download and digest check, successful hosted jobs. |
| 534 | ACCEPTED | a9cac2fc git ls-files -s docker/nginx/entrypoint-render.sh reports 100755, hosted image smoke. |
| 535 | ACCEPTED | 5b484a2b mkdir before plugin download in CI, hosted install succeeded. |
| 536 | ACCEPTED | 3591627e mode guard distinguishes Git checkout and image context. Hosted backend passed after the prior exit 128. |
| 537 | ACCEPTED | 5216afc3 disposable migrate and Redis authentication path passed in ci-deployable-images. |
| 538 | ACCEPTED | 1f9951d8 external cancellation, owned timeout and overlap controls plus batch publication tests. |
| 539 | REQUIRES REWORK | bb3f86d0 reversal works on the current reference. R3 affects permitted reseeds and R2 can invalidate the second attempt. |
| 518 | BLOCKED | Independent review delivered. Tech Lead to integrate the corrections and PO/Maintainer to supply the evidence below before Codex retests. |

## Independent controls and interpretation

**Runtime and reproduced evidence.** Scratch logs and lane notes are under `.ai/tmp/validate-impl/512/`. The observations and reproduction inputs below stand independently of that ignored directory. Inputs changed only in copies or synthetic fixtures.

- Static-quality ran 19 AST tests including route imports, unimported modules, zero-reference symbols and metadata expiry. Its clean frontend result was one unused file, zero unused dependencies, three clone pairs. Running `.ai/tools/static_quality_gate.py check` with copies of the 514 knip and jscpd reports returned 0 clean, 1 for an added unused src/new.ts, 1 for a new clone path and 0 for a new region in a reviewed pair. A second reviewer reproduced R1. The registry exercise covered theiss and demo. The replay control collected the same Polars plan twice and detected two canonical executions for one member. That is structural evidence, with no speed or throughput inference.
- Reproduce R2 with `.ai/tools/performance_regression.py compare --envelope pr_bounded`. Supply 51264122793 result.json as both result inputs, both SHA arguments equal to the dispatch head, and mutate only a candidate copy. Clean returned 0. Removing metrics.sql from the first cell, setting cleanup.passed false or supplying a different revisions.revision_sha each returned 1. Substituting a non-reference document for the reference returned 3. Deleting the entire revisions or cleanup object, changing status to failed or exit_code to 1 individually returned 0. This same-input replay is a parser and verdict control only. Independent execution through the synthetic runner also returned rescinded_pass 0 after removing only the second attempt's candidate cleanup.
- Using test_performance_regression.py builders with both bounded read cells, 30 samples and the actual initial reference, matched p95 120/120 returned 0. Changing candidate full-dashboard p95 to 157 with proportional median, memory from 120 to 154 MiB, CPU from 10 to 16 percent or SQL work by 20% each returned 1. Missing tup_fetched and wrong output returned 1. Drift 0.16 returned 2. README.md and docs/guide.md routed to reviewed non-impact skip. Unknown.xyz, shared frontend and backend paths required runtime. Invalid routing, invalid identities and skipped deterministic checks have separate refusal controls.
- Protected reference 50674529338 attempt 2, revision 20d87c24c1514b983c980ddde2b84096f77176e6, canonical SHA-256 d9167f4d6ab18179b9eba9d705036ba2eb593b6fcb64b962233e7069b14865b5. PERF-R18 records inconclusive fixed comparisons with explicit non-gating reason until independently reviewed PO-authorized reseed organized by the Tech Lead. No automatic update. With a synthetic permitted reference of 100, successive 100→104→108→112 read timings gave matched pass at each step and fixed exits 0, 0, 1. This demonstrates detection under a permitted reference only.
- PERF-R22 uses one reversed confirmation for a stable matched exceedance within 900 seconds and the elapsed-plus-30-second reserve. The strict geometric ratio boundary is 1.10. Counters require the same breach twice, with 5 percentage point CPU and 32 MiB memory floors in addition to relative growth. PR noise is 15%, qualification/reference 5%. At base 100, candidate 125 then 90 was rescinded, 125 then 110 confirmed. Independent R3 isolation used full medians base/candidate/fixed 64/80/80 and options 225/225/36, then full 80/72 and options 36/36. A legitimate matched rescission also erased the unrelated first fixed breach. Flat 250 ms options in both cells produced absolute miss and regression exit 0 as intended. A miss in only the second read was obscured (R7).
## Gate ledger at handoff

Pinned HEAD rechecked at d525b9118922ff8e147dbcacf7689d82b10306c4 before writing. No prior 512 acceptance. The earlier hosted failures led to 536–539, and the later positive run cleared the original failures. R1–R9 remain open. No external actions taken.

| Makefile.ps1 target | Local runtime evidence |
|---|---|
| test-up | Healthy isolated hidden-lagoon PostgreSQL and Redis. |
| template-compliance | 162 passed, 102.91 s. |
| config-check --contracts | Clean, including live OpenAPI and TypeScript projection. |
| fe-test | 2,256 passed in 100 files on host. Initial sandbox lacked hard links for four PNG/PDF alias tests. |
| fe-build | Exit 0, Vite large-chunk warning. |
| static-quality | Exit 0 on host after sandbox uv cache refusal. |
| test-all | IN PROGRESS at handoff, 6,341 selected. Default excludes one installed-release wheelhouse test. No final result claimed. |
| template-compliance --negative-control forbidden-dependency | Queued after test-all. Require expected targeted exit 1. |

Read `.ai/tmp/validate-impl/512/backend-results.txt`, test-all.log and negative.log before rerunning. The backend command already queues the negative. Record final totals, failures, coverage and skip reasons. Separate test-select not yet run. The focused host pytest run for test_performance_regression, test_qualification_runner, test_ci_assurance_workflow and test_performance_qualification_workflow passed 466 of 470 initially. The four workflow subprocess failures cleared on the host with all 24 workflow tests passing. No claim of production delivery or a new hosted run.

## Operational evidence

Two identical staged runs of tests/operational_alert_recovery_exercise.py passed nine snapshots covering healthy, capacity refusal, correctness failure, missing data, 250 ms SLO breach and intervening recoveries. tests/operational_metrics_overhead.py measured synthetic ASGI medians 4.86045 to 5.0291 ms (+3.47%), p95 7.746 to 7.406 ms, 1,500 requests per arm after 200 warmups. No production inference. Request histograms, bounded labels, revision, queue and cgroup signals are implemented. T2 query cost and frontend performance remain unmeasured under the approved scope. Maintainer manicko owns escalation, Tech Lead owns the runbook. No live receiver asserted.

For R9, docker exec inside test-app confirmed rq 3.0.1 Worker.fork_work_horse uses os.fork. Recording 77 ms preparation_completed in a child produced histogram count 1 in the child, absent in the parent after waitpid. Direct parent observation yielded 1. This isolated registry probe establishes the process boundary. A real RQ job scrape remains required.

## Hosted evidence

Runtime 521, scoped GH_READ_TOKEN only. gh api repos/manicko/mkobi/actions/runs/{id}/attempts/1, /attempts/1/jobs, /artifacts, gh run view --attempt 1 --log, archive GET and Get-FileHash matched all five SHA256 digests below. All completed attempt 1 at https://github.com/manicko/mkobi/actions/runs/{id}. Saved PR positive and qualification JSON matched downloads byte-for-byte.

- ci.yml pull_request #1 head bb3f86d0b7ed7a3a060c852c591f7563f81c0f58, base 4cec23ebb90c5c5fdc56d0c139781bc2cf05db84, 51149123536 success ce637602d3b6638b7695d6aa4214b838b8fe3cb07d1ecc609b647288c6ae12c1. Eight successes, zero steps skipped, including Compose setup and disposable smoke. Performance 157964640066 verified reference, comparison prohibited. Report regression_confirmation baseline_1x options_only +12.6699%, reversed +0.1998%, combined 1.062521 rescinded_pass exit 0. Attempts took 395.226 and 377.904 s.
- Earlier #1 9529416ebb86caee5562278a7dcc1b7c98f93456, 51108263066 failure 48f76c8ee729d195acccab7fd1571bb493053ba29809a4926a9158406e3a8cec. Backend test-all, disposable production smoke and bounded performance regression_boundary_exceeded exit 1 failed.
- PR #2 c4798e552dba26694dc0c12f0f2f046e093702c0, 50848290457 failure ee4ff19a324d20722d882c47c8562f2730e3efb9914249491d1ba788a83e6abd. Job 156938246820 Deterministic static-quality gate logged unlisted unimported module mkobi.core.controlled_negative_probe. Performance independently runner_unavailable exit 2.
- performance-qualification.yml workflow_dispatch main 26253dbf3e3999ec1e08fc74d1a5e565058389b4. 51261882462 failure daf61774f83c505cab8fe5f7ec7a5a4da915228b7058df41bd71903a76bd83a7, Run approved qualification mode, smoke A/A 0.068452 > 0.05, cleanup passed. 51264122793 success 919e302eda9b8118cfbec38888343a407fe297055e91ccd722797e96e66d37eb. Job 158352980864 no skips. All five cells passed with cleanup, four rejected noise, concurrent_load stable, all comparison_permitted false. No capacity claim. Zero schedule events. Static lines 63–99,487 match approved cron, serialization, hosted runner, timeout and retention.


Ruleset in-required-ci 30135882 on main showed no bypass and eight required statuses. The positive run returned ci-postgresql18-parity, ci-assurance-static, ci-assurance-performance, ci-backend-tests, ci-host-contracts, ci-deployable-images, ci-config and ci-static-and-frontend successfully. See R6 for the separate approval question.

The authorized Monday 06:17 UTC schedule and approved manual release dispatch share ubuntu-24.04, serialized execution, 120 minutes, 5,400 s measurement budget and 30-day small / 7-day bulky retention. The manual event satisfies the event alternative only. Smoke failed under the existing 5% rule. No proposed threshold change is approved here. In 51264122793, metrics.targets reported options p95 30.561 and 45.626 ms for baseline_1x and read_3x. Client-wall rates were 10.224 and 5.876 requests/s. Fresh and append throughput was null. The four-client concurrent_load window measured 5.588 requests/s and 561.044 rows/s. Cleanup proved absence of containers, networks and volumes and removal of owned scratch and secrets. No sustained, production, 269,892-row, 10x/30 s, refusal or rejected four-hour matrix capacity claim. Task 362 remains blocked.

## REPLAN handoff

Drafts only under `.ai/tmp/validate-impl/512/draft/`. No tracked planning transitions or commit at this handoff. Have the planner reconcile and validate before dispatch. Preserve decisions, thresholds, reference, resource limits and authorization. Keep all rework inside batch 512. Suggested draft mapping follows.

- 540 R1 clone identities. 541 R2 complete arm proof, then 542 R3 fixed veto, 543 R7 per-read absolute results, 544 R4 scheduled/release integration.
- 545 R8 alert snapshot validation. 546 R9 fork-visible worker metrics.
- R5 Maintainer receipt and R6 PO independent enforcement proof remain external. PO supplies authorized hosted runs after corrections. Codex repeats 518 against a new integrated pin. No parent acceptance or objective transition.

